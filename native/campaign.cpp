// Player-visible adapter to Reloaded's campaign controller. The tactical runner
// owns the map, RNG and private scratch working directory for the whole session.
#include "player.h"
#include "map.h"
#include "forms/form_level.h"
#include "forms/strategic/level_internal.h"
#include <filesystem>
#include <iostream>
#include <sstream>
#include <stdexcept>

namespace fs = std::filesystem;
using Frame = StrategicLevelFrame;

namespace {
LevelData firstChapter(SpellMap& map) {
    // Only the standalone opening has no parent strategic context. Never
    // silently create a fresh campaign from a loaded mid-campaign battle.
    const fs::path common = fs::path("temp") / "COMMON";
    if (fs::path(map.GetTopPath()).stem() != "M01_01A")
        throw std::runtime_error("expected standalone campaign opener");
    auto load = [&](const fs::path& file) {
        LevelData level;
        std::string error;
        if (file != file.filename() || file.extension() != ".DEF" ||
            !LevelLoader().LoadLevelDef(common / file, level, &error))
            throw std::runtime_error("cannot load campaign level: " + error);
        return level;
    };
    const auto opening = load("LEVEL_01.DEF");
    for (const auto& mission : opening.missions)
        if (spellcross_level_detail::to_upper(mission.name) == "M01_01A")
            return load(mission.next_level_def.empty() || mission.next_level_def == "none"
                ? opening.next_level_def : mission.next_level_def);
    throw std::runtime_error("opening mission not in chapter");
}

std::string text(const wxString& value) {
    return jsonString(value.ToStdString(wxConvUTF8));
}
}

class CampaignSession {
    Frame frame;
    enum class Kind { EndTurn, Allocate, Research };
    struct Order { std::string label; Kind kind; int value = 0; };
    std::vector<Order> actions;

    std::string observe() {
        actions.clear();
        std::ostringstream s;
        s << std::boolalpha << R"({"phase":"strategy","chapter":)"
          << spellcross_level_detail::StrategicLevelNumberFromPath(frame.m_level.source_path)
          << ",\"turn\":" << frame.m_turn << ",\"rank\":" << frame.m_player.rank
          << ",\"money\":" << frame.m_money << ",\"income\":" << frame.GetCurrentStrategicPointIncome()
          << ",\"allocation\":" << frame.m_resourcesGlobalResearch << ",\"territories\":[";
        bool comma = false;
        for (const auto& t : frame.m_level.territories) {
            if (t.id <= 0 || !frame.m_visibleTerritory.at(t.id)) continue;
            const auto& owned = frame.m_ownedTerritories;
            const bool ours = std::find(owned.begin(), owned.end(), t.id) != owned.end();
            if (comma) s << ',';
            comma = true;
            s << "{\"number\":" << t.id << ",\"owned\":" << ours
              << ",\"attackable\":" << frame.CanLaunchTerritoryBattle(t.id);
            if (ours) s << ",\"remaining\":" << frame.m_territoryResources.at(t.id).remaining;
            s << '}';
        }
        s << "],\"companies\":[";
        for (size_t i = 0; i < frame.m_playerUnits.size(); ++i) {
            const auto& company = frame.m_playerUnits[i];
            const auto& state = frame.m_unitStates.at(i);
            if (i) s << ',';
            s << "{\"name\":" << text(frame.GetUnitDisplayName(company.unit_id))
              << ",\"health\":" << company.health << ",\"level\":" << state.level
              << ",\"temporary\":" << state.temporary << ",\"cooldown\":" << state.cooldown_turns << '}';
        }
        s << "],\"messages\":[";
        for (size_t i = 0; i < frame.m_pendingStrategicEventTexts.size(); ++i) {
            if (i) s << ',';
            s << text(frame.m_pendingStrategicEventTexts[i]);
        }
        s << "],\"officers\":[";
        for (size_t i = 0; i < frame.m_availableCommanders.size(); ++i) {
            if (i) s << ',';
            const auto& officer = frame.m_availableCommanders[i];
            s << "{\"name\":" << jsonString(officer.name) << ",\"rank\":" << officer.rank << '}';
        }
        s << "],\"projects\":[";
        int row = 0;
        for (size_t i = 0; i < frame.m_researchDb.size(); ++i) {
            const auto& item = frame.m_researchDb[i];
            if (!frame.IsResearchAvailable(item)) continue;
            const auto& progress = frame.m_researchProgressById;
            const bool active = frame.m_researchActiveId == item.id;
            if (row++) s << ',';
            s << "{\"name\":" << text(item.title) << ",\"cost\":" << item.cost
              << ",\"progress\":" << (progress.contains(item.id) ? progress.at(item.id) : 0)
              << ",\"active\":" << active << '}';
            if (!active) actions.push_back({"research " + std::to_string(row), Kind::Research, int(i)});
        }
        for (int n = 0; n <= frame.GetCurrentStrategicPointIncome() / 3; ++n)
            if (n != frame.m_resourcesGlobalResearch)
                actions.push_back({"allocate " + std::to_string(n), Kind::Allocate, n});
        // Never answer a destructive confirmation on the player's behalf.
        if (!frame.m_resourcesGlobalResearch || frame.m_researchActiveId >= 0)
            actions.push_back({"end_turn", Kind::EndTurn});
        s << "],\"actions\":[";
        for (size_t i = 0; i < actions.size(); ++i) {
            if (i) s << ',';
            s << jsonString(actions[i].label);
        }
        return s.str() + "]}";
    }

    void dispatch(const Order& order) {
        frame.m_pendingStrategicEventTexts.clear();
        switch (order.kind) {
        case Kind::EndTurn: {
            wxCommandEvent event;
            frame.OnEndTurn(event);
            break;
        }
        case Kind::Allocate:
            frame.SetGlobalResearchAllocation(order.value);
            break;
        case Kind::Research:
            if (!frame.StartResearchIndex(order.value)) throw std::runtime_error("research start failed");
            break;
        }
    }

public:
    explicit CampaignSession(SpellMap& map) : frame(*map.spelldata, firstChapter(map)) {
        const auto losses = map.GetMissionLossStats();
        frame.StartFreshGameMode(Frame::EarnedCompanies(map));
        frame.RecordStandaloneMissionStatistics(
            {losses.alliance_light, losses.alliance_heavy, losses.alliance_air, losses.alliance_commanders},
            {losses.enemy_light, losses.enemy_heavy, losses.enemy_air, losses.enemy_commanders}, true);
        frame.EnsureResearchLoaded();
    }

    void run() {
        auto state = observe();
        bool ok = true;
        unsigned decision = 0;
        for (;;) {
            // Fixed private destinations. The player cannot select a save path,
            // read a checkpoint or use it to roll back a decision.
            if (!frame.SaveStrategicGameToPath(fs::path("strategy") / (std::to_string(decision++) + ".json"), false))
                throw std::runtime_error("cannot write strategic checkpoint");
            std::cout << (ok ? R"({"ok":true,"state":)" : R"({"ok":false,"error":"illegal_action","state":)")
                      << state << '}' << std::endl;
            if (!std::cout) throw std::runtime_error("campaign output closed");
            std::string line;
            if (!std::getline(std::cin, line)) break;
            if (line.ends_with('\r')) line.pop_back();
            ok = line == "observe";
            if (ok) continue;
            const auto it = std::find_if(actions.begin(), actions.end(),
                [&](const Order& order) { return order.label == line; });
            if (it == actions.end()) continue;
            dispatch(*it);
            state = observe();
            ok = true;
        }
        if (!std::cin.eof()) throw std::runtime_error("campaign input failed");
    }
};

void PlayCampaign(SpellMap& map, const ReplayAdvance& advance) {
    if (!PlayBattle(map, advance, true)) return;
    SpellMap::MissionEndRequest end;
    if (!map.ConsumeMissionEndRequest(end)) throw std::runtime_error("missing mission result");
    if (!end.success || end.campaign_defeat) {
        std::cout << R"({"ok":true,"state":{"phase":"defeat","actions":[]}})" << std::endl;
        return;
    }
    CampaignSession(map).run();
}
