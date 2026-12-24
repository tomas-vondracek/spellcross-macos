// Player-visible adapter to Reloaded's campaign controller. The tactical runner
// owns the map, RNG and private scratch working directory for the whole session.
#include "player.h"
#include "campaign_save.h"
#include "campaign_hierarchy.h"
#include "tactical_rng.h"
#include "main.h"
#include "strategic_unit_timer_rules.h"
#include "game_dialogs.h"
#include "original_music_rules.h"
#include "spell_ui_locale.h"
#include "forms/form_level.h"
#include "forms/strategic/level_internal.h"
#include <algorithm>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>

namespace fs = std::filesystem;
using Frame = StrategicLevelFrame;

namespace {
LevelData firstChapter(SpellMap& map, const CampaignSave& slot) {
    // Only the standalone opening has no parent strategic context. Never
    // silently create a fresh campaign from a loaded mid-campaign battle.
    const fs::path common = fs::path("temp") / "COMMON";
    if (!slot.progress.resume && fs::path(map.GetTopPath()).stem() != "M01_01A")
        throw std::runtime_error("expected standalone campaign opener");
    auto load = [&](const fs::path& file) {
        LevelData level;
        std::string error;
        if (file != file.filename() || file.extension() != ".DEF" ||
            !LevelLoader().LoadLevelDef((common / file).generic_string(), level, &error))
            throw std::runtime_error("cannot load campaign level: " + error);
        return level;
    };
    if (slot.progress.resume) {
        const auto prefix = slot.chapter < 10 ? "LEVEL_0" : "LEVEL_";
        return load(prefix + std::to_string(slot.chapter) + ".DEF");
    }
    const auto opening = load("LEVEL_01.DEF");
    if (desktopChannel && map.m_mission_end_req.movie_path.empty())
        for (const auto& clip : opening.outro_videos) desktopChannel->movie(clip);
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

namespace { struct DecisionEof {}; }

void spellcross_dialog_ui::ReplayInformation(const wxString& message) {
    if (desktopChannel && !message.empty()) desktopChannel->dialog(message.ToStdWstring(),false);
}

int spellcross_dialog_ui::ReplayDecision(const wxString& title, const wxString& message) {
    // Suspend the production handler at its modal decision. No other orders
    // or checkpoints are allowed while the strategic turn is half applied.
    if (message.empty()) throw std::runtime_error("empty strategic decision");
    if (desktopChannel) return desktopChannel->dialog(message.ToStdWstring(),true) ? wxYES : wxNO;
    const auto state = R"({"phase":"decision","title":)" + text(title) + ",\"message\":" + text(message) +
                       R"(,"actions":["yes","no"]})";
    bool ok = true;
    for (;;) {
        replyToPlayer(state, ok);
        std::string line;
        if (!readPlayerOrder(line)) throw DecisionEof{};
        if (line == "yes") return wxYES;
        if (line == "no") return wxNO;
        ok = line == "observe";
    }
}

class CampaignSession {
    MainFrame controller;
    // A formation view is bound to its own frame for its entire lifetime.
    struct Chapter {
        Frame frame;
        CampaignHierarchy hierarchy{frame};
        Chapter(SpellData& data, const LevelData& level) : frame(data, level) {}
    };
    std::unique_ptr<Chapter> current;
    const ReplayAdvance& advance;
    CampaignSave& slot;
    bool lastWon = true;
    enum class Kind { Save, Hierarchy, EndTurn, Allocate, Research, Company, Launch, Deploy,
                      Buy, Hire, Recruit, Rearm, Upgrade, Cancel, Disband };
    struct Order { std::string label; Kind kind; int value = 0; int option = -1; };
    std::vector<Order> actions;

    void shop(std::ostream& s, const std::vector<Frame::OriginalBuyRow>& rows) {
        auto& frame = current->frame;
        s << ",\"commanders\":[";
        for (size_t i = 0; i < frame.m_playerCommanders.size(); ++i) {
            if (i) s << ',';
            const auto& c = frame.m_playerCommanders[i];
            s << "{\"name\":" << jsonString(c.name) << ",\"rank\":" << c.rank << '}';
        }
        s << "],\"shop\":[";
        int row = 0;
        for (const auto& item : rows) {
            if (item.kind == Frame::OriginalBuyRowKind::Unit) {
                if (row++) s << ',';
                s << "{\"name\":" << text(item.label) << ",\"cost\":" << frame.GetUnitBuyCost(item.id) << '}';
                if (item.enabled) actions.push_back({"buy " + std::to_string(row), Kind::Buy, item.id});
            } else if (item.kind == Frame::OriginalBuyRowKind::Commander && item.enabled) {
                actions.push_back({"hire " + std::to_string(item.id + 1), Kind::Hire, item.id});
            }
        }
        s << ']';
    }

    void unitOptions(std::ostream& s, int index) {
        auto& frame = current->frame;
        const auto& u = frame.m_playerUnits.at(index);
        const auto& st = frame.m_unitStates.at(index);
        const auto row = std::to_string(index + 1);
        bool cancel = st.pending_kind && st.pending_cancelable;
        for (int k = 0; k < 3; ++k)
            cancel |= st.pending_upgrade_id[k] >= 0 && st.pending_upgrade_cancelable[k];
        if (cancel) actions.push_back({"cancel " + row, Kind::Cancel, index});
        auto modules = [&](const auto& ids) {
            bool comma = false;
            s << '[';
            for (int id : ids) {
                if (id < 0) continue;
                if (comma) s << ',';
                comma = true;
                s << text(frame.m_upgradeDefs.at(id).title);
            }
            s << ']';
        };
        s << ",\"installed\":";
        modules(st.upgrades);
        s << ",\"pendingUpgrades\":";
        modules(st.pending_upgrade_id);
        bool comma = false;
        auto quote = [&](const std::string& label, Kind kind, int option, const wxString& target, int cost, int turns) {
            if (comma) s << ',';
            comma = true;
            s << "{\"order\":" << jsonString(label) << ",\"target\":" << text(target)
              << ",\"cost\":" << cost << ",\"turns\":" << turns;
            if (kind == Kind::Rearm)
                s << ",\"clearsUpgrades\":true,\"experienceLoss\":" << st.experience / 5;
            s << '}';
            if (cost <= frame.m_money) actions.push_back({label, kind, index, option});
        };
        s << ",\"options\":[";
        if (spellcross_strategy::CanStartExclusiveUnitOperation(st.cooldown_turns, st.pending_kind, st.pending_upgrade_id)) {
            quote("confirm_disband " + row, Kind::Disband, -1, "", -std::max(0, frame.GetUnitBuyCost(u.unit_id)) / 2, 0);
            if (u.health < 100) {
                for (int q = 0; q < Frame::RECRUIT_QUALITY_COUNT; ++q)
                    quote("recruit " + row + ' ' + std::to_string(q + 1), Kind::Recruit, q,
                          Frame::RECRUIT_QUALITY_NAMES[q], frame.GetRecruitCost(index, q), frame.GetRecruitTime(q));
            }
            int n = 0;
            for (int id : frame.GetAvailableUnitTypesForUpgrade(u.unit_id)) {
                if (id <= 0) continue; // OnUnitsAction requires a positive re-arm target
                quote("confirm_rearm " + row + ' ' + std::to_string(++n), Kind::Rearm, id,
                      frame.GetUnitDisplayName(id), frame.GetUpgradeCost(u.unit_id, id), frame.GetUpgradeTime(id));
            }
        }
        int n = 0;
        for (int id : frame.GetAvailableUpgradesForUnit(u.unit_id)) {
            const auto& def = frame.m_upgradeDefs.at(id);
            if (!spellcross_strategy::CanQueueTechUpgrade(st.cooldown_turns, st.pending_kind,
                    st.pending_upgrade_id, int(def.kind) - 1) ||
                std::find(st.upgrades.begin(), st.upgrades.end(), id) != st.upgrades.end()) continue;
            quote("upgrade " + row + ' ' + std::to_string(++n), Kind::Upgrade, id,
                  def.title, frame.GetTechUpgradeCost(id),
                  spellcross_strategy::ExtendUnitCooldown(st.cooldown_turns, frame.GetTechUpgradeTime(id)));
        }
        s << ']';
    }

    std::string observe() {
        auto& frame = current->frame;
        actions.clear();
        actions.push_back({"save", Kind::Save});
        const auto offers = frame.BuildOriginalBuyRows();
        std::ostringstream s;
        s << std::boolalpha << R"({"phase":"strategy","chapter":)"
          << spellcross_level_detail::StrategicLevelNumberFromPath(frame.m_level.source_path)
          << ",\"lastBattle\":" << jsonString(lastWon ? "victory" : "defeat")
          << ",\"turn\":" << frame.m_turn << ",\"rank\":" << frame.m_player.rank
          << ",\"money\":" << frame.m_money << ",\"income\":" << frame.GetCurrentStrategicPointIncome()
          << ",\"allocation\":" << frame.m_resourcesGlobalResearch << ",\"territories\":[";
        bool comma = false;
        for (const auto& t : frame.m_level.territories) {
            if (t.id <= 0 || !frame.m_visibleTerritory.at(t.id)) continue;
            const auto& owned = frame.m_ownedTerritories;
            const bool ours = std::find(owned.begin(), owned.end(), t.id) != owned.end();
            const bool attackable = frame.CanLaunchTerritoryBattle(t.id);
            if (comma) s << ',';
            comma = true;
            s << "{\"number\":" << t.id << ",\"owned\":" << ours
              << ",\"attackable\":" << attackable;
            if (ours) s << ",\"remaining\":" << frame.m_territoryResources.at(t.id).remaining;
            s << '}';
            if (!frame.m_selectedUnitsForMission.empty() && attackable) {
                const auto token = frame.ResolveMissionTokenForTerritory(t.id);
                if (!frame.ResolveBattleDefPath(t.id, token).empty() ||
                    !frame.ResolveMapDtaPathForMissionToken(token).empty()) {
                    actions.push_back({"launch " + std::to_string(t.id), Kind::Launch, t.id});
                    actions.push_back({"deploy " + std::to_string(t.id), Kind::Deploy, t.id});
                }
            }
        }
        s << "],\"companies\":[";
        for (size_t i = 0; i < frame.m_playerUnits.size(); ++i) {
            const auto& company = frame.m_playerUnits[i];
            const auto& state = frame.m_unitStates.at(i);
            if (company.count != 1 || !state.uid || state.uid != frame.m_rosterRowUids.at(i))
                throw std::runtime_error("inconsistent roster identity");
            if (i) s << ',';
            s << "{\"name\":" << text(frame.GetUnitDisplayName(company.unit_id))
              << ",\"health\":" << company.health << ",\"level\":" << state.level << ",\"experience\":" << state.experience
              << ",\"temporary\":" << state.temporary << ",\"cooldown\":" << state.cooldown_turns
              << ",\"selected\":" << frame.m_selectedUnitsForMission.contains(state.uid);
            unitOptions(s, int(i));
            s << '}';
            if (!frame.IsRosterUidOnCooldown(state.uid))
                actions.push_back({"company " + std::to_string(i + 1), Kind::Company, int(i)});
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
        s << ']';
        shop(s, offers);
        int choice = 0;
        for (const auto& entry : current->hierarchy.observe(s))
            actions.push_back({entry.label, Kind::Hierarchy, choice++});
        s << ",\"projects\":[";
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

    // Placement pauses tactical time. Only expose selected roster rows and
    // their legal START actions, never the contents of the underlying map.
    bool deploy() {
        enum class Action { Pick, Place, Swap, Finish, Auto };
        struct Choice { std::string label; Action kind; size_t index = 0; MapXY tile{}; };
        const auto& units = controller.m_deployment_units;
        const auto& placed = controller.m_deployment_placed;
        const auto& frame = current->frame;
        const auto& rows = frame.m_pendingMission.sent_unit_indices;
        auto& map = *controller.GetSpellMap();
        bool first = true;
        if (units.empty() || units.size() != placed.size() || units.size() != rows.size())
            throw std::runtime_error("invalid deployment queue");
        bool ok = true;
        for (;;) {
            std::vector<Choice> choices;
            std::ostringstream s;
            s << std::boolalpha << R"({"phase":"deployment","companies":[)";
            for (size_t i = 0; i < units.size(); ++i) {
                const auto row = rows[i];
                const auto* u = units[i];
                if (!u || u->strategic_uid != frame.m_rosterRowUids.at(row) ||
                    std::count(map.units.begin(), map.units.end(), u) != int(placed[i]))
                    throw std::runtime_error("deployment ownership mismatch");
                const bool selected = controller.m_deployment_selection == int(i);
                if (i) s << ',';
                s << "{\"row\":" << row + 1 << ",\"selected\":" << selected << ",\"tile\":";
                if (placed[i]) s << '[' << u->coor.x << ',' << u->coor.y << ']';
                else s << "null";
                s << '}';
                if (!selected) choices.push_back({"pick " + std::to_string(row + 1), Action::Pick, i});
            }
            for (auto tile : map.start) {
                const auto action = controller.ResolvePlacement(tile, true).action;
                const bool swap = action == MainFrame::Placement::Swap;
                if (!swap && action != MainFrame::Placement::Place) continue;
                const auto label = std::string(swap ? "swap " : "place ") + std::to_string(tile.x) + ' ' + std::to_string(tile.y);
                if (std::none_of(choices.begin(), choices.end(), [&](const Choice& c) { return c.label == label; }))
                    choices.push_back({label, swap ? Action::Swap : Action::Place, 0, tile});
            }
            if (desktopChannel && std::find(placed.begin(), placed.end(), true) == placed.end())
                choices.push_back({"auto", Action::Auto});
            if (std::find(placed.begin(), placed.end(), false) == placed.end())
                choices.push_back({"finish", Action::Finish});
            s << "],\"actions\":[";
            for (size_t i = 0; i < choices.size(); ++i)
                s << (i ? "," : "") << jsonString(choices[i].label);
            if (desktopChannel) desktopChannel->deployment(map,first);
            first = false;
            replyToPlayer(s.str() + "]}", ok);
            std::string line;
            if (!readPlayerOrder(line)) return false;
            if (desktopChannel) line = desktopChannel->place(line, [&](const std::string& action) {
                return std::any_of(choices.begin(), choices.end(), [&](const Choice& c) { return c.label == action; });
            });
            const auto it = std::find_if(choices.begin(), choices.end(), [&](const Choice& c) { return c.label == line; });
            ok = line == "observe" || it != choices.end();
            if (it == choices.end()) continue;
            switch (it->kind) {
            case Action::Pick: controller.SelectDeploymentUnit(it->index); break;
            case Action::Place: controller.PlaceDeploymentUnit(it->tile); break;
            case Action::Swap: controller.PlaceDeploymentUnit(it->tile, true); break;
            case Action::Auto:
                if (controller.AutoDeployUnits()) return true;
                ok = false;
                break;
            case Action::Finish: controller.FinishDeployment(); return true;
            }
        }
    }

    bool battle(int territory, bool manual) {
        auto& frame = current->frame;
        auto& map = *controller.GetSpellMap();
        // OnLaunch clears the selection. Match exact identities across all
        // three representations before accepting any tactical command.
        const auto selected = frame.m_selectedUnitsForMission;
        frame.m_selectedTerritory = territory;
        wxCommandEvent event;
        frame.OnLaunch(event);
        const auto pending = frame.m_pendingMission;
        if (!pending.valid || pending.territory_id != territory || pending.sent_unit_uids.size() != selected.size() ||
            !map.IsLoaded() || !map.isGameMode() || !map.IsDeploymentMode())
            throw std::runtime_error("strategic launch failed");
        if (manual) {
            if (!deploy()) return false;
        } else if (!controller.AutoDeployUnits()) {
            throw std::runtime_error("incomplete strategic deployment");
        }
        if (map.IsDeploymentMode()) throw std::runtime_error("deployment did not finish");
        auto unsent = selected;
        for (auto uid : pending.sent_unit_uids)
            if (!unsent.erase(uid)) throw std::runtime_error("pending company mismatch");
        auto missing = selected;
        for (const auto* unit : map.units)
            if (unit && !unit->is_enemy && unit->strategic_uid && !missing.erase(unit->strategic_uid))
                throw std::runtime_error("unexpected deployed company");
        if (!missing.empty()) throw std::runtime_error("missing deployed company");
        frame.m_pendingMission.verified_roster = true;
        if (desktopChannel) {
            const auto token = spellcross_level_detail::to_upper(fs::path(pending.mission_token).stem().string());
            const auto* mission = frame.FindMissionByNameUpper(token);
            if (!mission && !token.empty() && std::isdigit(static_cast<unsigned char>(token.back())))
                mission = frame.FindMissionByNameUpper(token + "A");
            std::string fallback;
            for (const auto& t : frame.m_level.territories) if (t.id == territory) fallback = t.music;
            desktopChannel->music(spellcross_original_music::MissionAlias(mission ? mission->music : "",fallback));
        }
        if (desktopChannel) desktopChannel->mission(map, true);
        if (!PlayBattle(map, advance, true, [&] { controller.OnTacticalRetreat(); })) return false;
        if (desktopChannel) desktopChannel->mission(map, false);
        SpellMap::MissionEndRequest end;
        if (!map.ConsumeMissionEndRequest(end)) throw std::runtime_error("lost battle result");
        if (end.campaign_defeat) {
            if (desktopChannel) desktopChannel->ending(false);
            replyToPlayer(R"({"phase":"defeat","actions":[]})", true);
            return false;
        }
        lastWon = end.success;
        frame.HandleMissionResult(territory, end.success, pending.mission_token);
        if (frame.m_pendingMission.valid) throw std::runtime_error("unconsumed battle");
        return true;
    }

    void manage(const Order& order) {
        auto& frame = current->frame;
        const auto index = order.value;
        const auto& st = frame.m_unitStates.at(index);
        frame.m_unitsSelectedUnit = index;
        wxCommandEvent event;
        if (order.kind == Kind::Disband) {
            const auto count = frame.m_playerUnits.size();
            frame.OnUnitsDisband(event);
            if (frame.m_playerUnits.size() + 1 != count) throw std::runtime_error("disband failed");
            return;
        }
        if (order.kind == Kind::Cancel) {
            if (!frame.CancelPendingUnitOperation(index, false)) throw std::runtime_error("cancellation failed");
            return;
        }
        frame.m_unitsCurrentTab = order.kind == Kind::Recruit ? Frame::UNITS_TAB_RECRUIT : Frame::UNITS_TAB_UPGRADE;
        frame.m_unitsSelectedRearmUnitId = order.kind == Kind::Rearm ? order.option : -1;
        frame.m_unitsSelectedUpgrade = order.kind == Kind::Rearm ? -1 : order.option;
        frame.OnUnitsAction(event);
        const bool queued = order.kind == Kind::Upgrade
            ? std::find(std::begin(st.pending_upgrade_id), std::end(st.pending_upgrade_id), order.option) != std::end(st.pending_upgrade_id)
            : st.pending_kind == (order.kind == Kind::Recruit ? 1 : 3) && st.pending_value == order.option;
        if (!queued || st.cooldown_turns <= 0) throw std::runtime_error("company order failed");
        frame.m_selectedUnitsForMission.erase(st.uid);
    }

    void publish(const fs::path& checkpoint) {
        auto& frame = current->frame;
        slot.chapter = spellcross_level_detail::StrategicLevelNumberFromPath(frame.m_level.source_path);
        slot.nextUnit = frame.m_nextRosterUid;
        slot.nextOfficer = frame.m_nextCommanderUid;
        slot.lastWon = lastWon;
        const auto& selected = frame.m_selectedUnitsForMission;
        slot.selection.assign(selected.begin(), selected.end());
        std::sort(slot.selection.begin(), slot.selection.end());
        slot.messages.clear();
        for (const auto& m : frame.m_pendingStrategicEventTexts) slot.messages.push_back(m.ToStdString(wxConvUTF8));
        slot.publish(checkpoint);
    }

    void restore() {
        auto& frame = current->frame;
        // Never follow a path supplied by the save. The slot carries the
        // engine JSON itself, staged only in this fresh replay directory.
        std::ofstream out("resume.json", std::ios::binary);
        out << slot.json;
        out.close();
        if (!out || !frame.LoadStrategicStateFromPath("resume.json") || !frame.m_gameModeEnabled ||
            frame.m_ownedTerritories.empty()) throw std::runtime_error("invalid strategic state");
        frame.ApplyTerritoryVisibility();
        frame.m_nextRosterUid = std::max(frame.m_nextRosterUid, slot.nextUnit);
        frame.m_nextCommanderUid = std::max(frame.m_nextCommanderUid, slot.nextOfficer);
        for (auto uid : slot.selection) {
            if (frame.FindUnitIndexByUid(uid) < 0 || frame.IsRosterUidOnCooldown(uid) ||
                !frame.m_selectedUnitsForMission.insert(uid).second)
                throw std::runtime_error("invalid saved selection");
        }
        for (const auto& m : slot.messages) frame.m_pendingStrategicEventTexts.push_back(wxString::FromUTF8(m));
        lastWon = slot.lastWon;
        spellcross_tactical::rng::RestoreStreams(slot.streams);
    }

    bool dispatch(const Order& order, const fs::path& checkpoint) {
        auto& frame = current->frame;
        auto previousMessages = std::move(frame.m_pendingStrategicEventTexts);
        frame.m_pendingStrategicEventTexts.clear();
        switch (order.kind) {
        case Kind::Save:
            frame.m_pendingStrategicEventTexts = std::move(previousMessages);
            publish(checkpoint);
            return true;
        case Kind::Hierarchy:
            current->hierarchy.dispatch(order.value);
            break;
        case Kind::Company: {
            const auto uid = frame.m_unitStates.at(order.value).uid;
            auto& selection = frame.m_selectedUnitsForMission;
            if (!selection.erase(uid)) selection.insert(uid);
            break;
        }
        case Kind::Buy:
        case Kind::Hire:
            if (!frame.PurchaseOriginalBuyRow(order.kind == Kind::Buy ? Frame::OriginalBuyRowKind::Unit :
                                              Frame::OriginalBuyRowKind::Commander, order.value))
                throw std::runtime_error("shop transaction failed");
            break;
        case Kind::Recruit:
        case Kind::Rearm:
        case Kind::Upgrade:
        case Kind::Cancel:
        case Kind::Disband:
            manage(order);
            break;
        case Kind::Launch:
        case Kind::Deploy:
            return battle(order.value, order.kind == Kind::Deploy);
        case Kind::EndTurn: {
            wxCommandEvent event;
            const int turn = frame.m_turn;
            frame.OnEndTurn(event);
            if (frame.m_turn == turn) frame.m_pendingStrategicEventTexts = std::move(previousMessages);
            break;
        }
        case Kind::Allocate:
            frame.SetGlobalResearchAllocation(order.value);
            break;
        case Kind::Research:
            if (!frame.StartResearchIndex(order.value)) throw std::runtime_error("research start failed");
            break;
        }
        return true;
    }

    static void loadTables(Frame& frame) {
        frame.EnsureResearchLoaded();
        if (!frame.EnsureUnitCostsLoaded() || !frame.EnsureUpgradeDefsLoaded())
            throw std::runtime_error("missing army prices or upgrade definitions");
    }

    void chapterMedia(bool intro) {
        if (!desktopChannel) return;
        auto& frame = current->frame;
        frame.nativeMovie = desktopChannel->movie;
        if (intro) for (const auto& name : frame.m_level.intro_videos) frame.PlayVideo(name);
    }

    void enterNextChapter() {
        auto& old = current->frame;
        auto next = std::make_unique<Chapter>(*old.m_spellData, *old.m_nextChapter);
        next->frame.m_main = &controller;
        old.TransferCampaignTo(next->frame);
        controller.m_strategicLevel = &next->frame;
        current = std::move(next);
        chapterMedia(true);
        current->frame.RunDeferredChapterIntroEvents();
        loadTables(current->frame);
    }

    // A separate controller fixture exercises the result handler's gate. It
    // has no tactical map, player channel or slot publisher. Synthetic result
    // inputs here must never award anything to the campaign under test.
    static void checkFinalMissionChain(Frame& source, const fs::path& base) {
        Chapter fixture(*source.m_spellData, source.m_level);
        auto& frame = fixture.frame;
        if (!frame.LoadStrategicStateFromPath(base.string() + ".json"))
            throw std::runtime_error("cannot load chapter result fixture");
        const int territory = frame.m_level.end_territory;
        std::ofstream chain(base.string() + ".chain");
        for (int stage = 0; stage < 2; ++stage) {
            const auto token = frame.ResolveMissionTokenForTerritory(territory);
            if (!frame.FindMissionByNameUpper(spellcross_level_detail::to_upper(token)))
                throw std::runtime_error("missing terminal mission definition");
            frame.m_pendingMission.valid = true;
            frame.m_pendingMission.territory_id = territory;
            frame.m_pendingMission.mission_token = token;
            frame.HandleMissionResult(territory, true, token);
            const auto& owned = frame.m_ownedTerritories;
            const bool conquered = std::find(owned.begin(), owned.end(), territory) != owned.end();
            const int next = frame.m_nextChapter ?
                spellcross_level_detail::StrategicLevelNumberFromPath(frame.m_nextChapter->source_path) : 0;
            chain << token << ' ' << conquered << ' ' << frame.m_money << ' ' << frame.m_player.experience
                  << ' ' << next << ' ' << frame.m_campaignCompleted << '\n';
            if (!chain || frame.m_pendingMission.valid) throw std::runtime_error("unsettled final mission");
            if (frame.m_campaignCompleted || frame.m_nextChapter) return;
            if (conquered) throw std::runtime_error("premature conquest in mission chain");
        }
        throw std::runtime_error("incomplete terminal mission chain");
    }

public:
    CampaignSession(SpellMap& map, const ReplayAdvance& step, CampaignSave& save)
        : controller(&map, map.spelldata), current(std::make_unique<Chapter>(*map.spelldata, firstChapter(map, save))),
          advance(step), slot(save) {
        auto& frame = current->frame;
        frame.m_main = &controller;
        controller.m_strategicLevel = &frame;
#if defined(__APPLE__) && defined(SPELLCROSS_SILENT_REPLAY)
        // Reloaded seeds the CRT in the first strategic window constructor.
        // A restored campaign already has its two saved streams.
        if (!slot.progress.resume && spellcross_tactical::rng::RetailStream())
            spellcross_tactical::rng::SeedLegacy(static_cast<uint32_t>(std::time(nullptr)));
#endif
        chapterMedia(!slot.progress.resume);
        if (!slot.progress.resume) {
            const auto losses = map.GetMissionLossStats();
            frame.StartFreshGameMode(Frame::EarnedCompanies(map));
            frame.RecordStandaloneMissionStatistics(
                {losses.alliance_light, losses.alliance_heavy, losses.alliance_air, losses.alliance_commanders},
                {losses.enemy_light, losses.enemy_heavy, losses.enemy_air, losses.enemy_commanders}, true);
        }
        loadTables(frame);
        if (slot.progress.resume) restore();
    }

    // Component probe only: no tactical result or rewards. A scripted intro
    // defence prompt still needs an explicit answer through ReplayDecision.
    // Start from a real slot and exercise each retail loader and transfer.
    void checkTransfers() {
        if (slot.chapter != 2) throw std::runtime_error("expected chapter 2 transfer fixture");
        fs::create_directory("chapters");
        const auto streams = spellcross_tactical::rng::CaptureStreams();
        std::ofstream brigade("chapters/brigade.jsonl", std::ios::binary);
        CampaignHierarchy::checkBrigade(current->frame, brigade);
        brigade.close();
        if (!brigade) throw std::runtime_error("cannot write brigade diagnostics");
        if (streams != spellcross_tactical::rng::CaptureStreams())
            throw std::runtime_error("brigade probe changed campaign randomness");
        for (int n = 2; n <= 10; ++n) {
            auto& frame = current->frame;
            const auto base = fs::path("chapters") / std::to_string(n);
            if (spellcross_level_detail::StrategicLevelNumberFromPath(frame.m_level.source_path) != n ||
                !frame.SaveStrategicGameToPath(base.string() + ".json", false))
                throw std::runtime_error("unexpected chapter transfer");
            std::ofstream state(base.string() + ".public", std::ios::binary);
            state << observe();
            state.close();
            if (!state) throw std::runtime_error("cannot write chapter observation");
            publish(base.string() + ".json");
            fs::rename("campaign.scstrategy", base.string() + ".scstrategy");
            checkFinalMissionChain(frame, base);
            frame.AdvanceToNextLevel();
            if (n == 10 && frame.m_campaignCompleted && !frame.m_nextChapter) return;
            if (frame.m_campaignCompleted || !frame.m_nextChapter) break;
            enterNextChapter();
        }
        throw std::runtime_error("unexpected campaign ending");
    }

    void render(const fs::path& checkpoint, const Order& last) {
        // The original UI can normalize companies, change the selected row
        // and rebuild hierarchy caches. Give it its own windowless controller.
        const auto streams = spellcross_tactical::rng::CaptureStreams();
        const auto& source = current->frame;
        Chapter display(*source.m_spellData, source.m_level);
        auto& view = display.frame;
        loadTables(view);
        if (!view.LoadStrategicStateFromPath(checkpoint)) throw std::runtime_error("invalid spectator checkpoint");
        view.ApplyTerritoryVisibility();
        view.m_selectedUnitsForMission = source.m_selectedUnitsForMission;
        view.m_selectedCommandersForMission = source.m_selectedCommandersForMission;
        using Screen = Frame::OriginalStrategicScreen;
        switch (last.kind) {
        case Kind::Allocate: view.m_originalStrategicScreen = Screen::Resources; break;
        case Kind::Research:
            view.m_originalStrategicScreen = Screen::Research;
            view.m_researchBrowseIndex = view.m_researchActiveIndex;
            break;
        case Kind::Hierarchy:
            view.m_originalStrategicScreen = last.label.starts_with("formation ") ? Screen::Map : Screen::Hierarchy;
            view.m_originalHierarchyPage = source.m_originalHierarchyPage;
            break;
        case Kind::Buy:
        case Kind::Hire: view.m_originalStrategicScreen = Screen::Buy; break;
        case Kind::Recruit:
        case Kind::Rearm:
        case Kind::Upgrade:
        case Kind::Cancel:
        case Kind::Disband:
            view.m_originalStrategicScreen = Screen::Units;
            view.m_unitsSelectedUnit = last.value;
            view.m_unitsCurrentTab = source.m_unitsCurrentTab;
            view.m_unitsSelectedUpgrade = source.m_unitsSelectedUpgrade;
            view.m_unitsSelectedRearmUnitId = source.m_unitsSelectedRearmUnitId;
            break;
        default: view.m_originalStrategicScreen = Screen::Map; break;
        }
        // GUI labels follow the retail edition. Keep that setting local to
        // rendering: spectator presence must not translate protocol messages.
        struct ScopedLocale {
            spellcross_ui_locale::Catalog previous = std::move(spellcross_ui_locale::State());
            ~ScopedLocale() { spellcross_ui_locale::State() = std::move(previous); }
        } locale;
        spellcross_ui_locale::State() = {};
        spellcross_ui_locale::SetLanguageFromEdition(spellcross_level_detail::strategic_english(source.m_spellData));
        wxImage image;
        view.RefreshOriginalStrategicView(&image);
        if (streams != spellcross_tactical::rng::CaptureStreams())
            throw std::runtime_error("spectator changed strategic randomness");
        PublishStrategicFrame(image);
    }

    void run(bool spectate) {
        auto state = observe();
        Order last{"", Kind::EndTurn};
        bool ok = true;
        unsigned decision = 0;
        bool dirty = true;
        for (;;) {
            // Fixed private destinations. The player cannot select a save path,
            // read a checkpoint or use it to roll back a decision.
            const auto checkpoint = fs::path("strategy") / (desktopChannel ? "live.json" : std::to_string(decision) + ".json");
            if (!desktopChannel || dirty) {
                const bool saved = current->frame.SaveStrategicGameToPath(checkpoint, false);
                if (!desktopChannel && !saved) throw std::runtime_error("cannot write strategic checkpoint");
                if (desktopChannel) {
                    bool ready = saved;
                    try { if (saved) publish(checkpoint); }
                    catch (const std::exception&) { ready = false; }
                    desktopChannel->checkpoint(ready);
                    dirty = !ready;
                }
                if (desktopChannel) desktopChannel->strategy(current->frame);
                else if (spectate) render(checkpoint, last);
            }
            // A fresh campaign owes a reply to the winning tactical order.
            // A resumed session waits for its first command (usually observe).
            if (decision != 0 || !slot.progress.resume) replyToPlayer(state, ok);
            ++decision;
            std::string line;
            if (!readPlayerOrder(line)) return;
            ok = line == "observe";
            if (ok) continue;
            if (desktopChannel && line == "screen_changed") {
                state = observe();
                dirty = ok = true;
                continue;
            }
            const auto it = std::find_if(actions.begin(), actions.end(),
                [&](const Order& order) { return order.label == line; });
            if (it == actions.end() && desktopChannel && line == "end_turn") {
                // The original handler explicitly confirms unused research.
                dispatch({line,Kind::EndTurn},checkpoint);
            } else if (it == actions.end()) continue;
            else {
                if (it->kind != Kind::Save) last = *it;
                if (!dispatch(*it, checkpoint)) return;
            }
            if (current->frame.m_campaignCompleted) {
                if (desktopChannel) desktopChannel->ending(true);
                replyToPlayer(R"({"phase":"victory","actions":[]})", true);
                return;
            }
            if (current->frame.m_nextChapter) enterNextChapter();
            if (current->frame.m_ownedTerritories.empty()) {
                if (desktopChannel) desktopChannel->ending(false);
                replyToPlayer(R"({"phase":"defeat","actions":[]})", true);
                return;
            }
            state = observe();
            dirty = true;
            ok = true;
        }
    }
};

void CheckChapterTransfers(SpellMap& map, const ReplayAdvance& advance, CampaignSave& slot) {
    try {
        CampaignSession(map, advance, slot).checkTransfers();
    } catch (const DecisionEof&) {
        throw std::runtime_error("chapter probe requires an explicit intro decision");
    }
}

void PlayCampaign(SpellMap& map, const ReplayAdvance& advance, CampaignSave& slot, bool spectate) {
    if (!slot.progress.resume) {
        if (!PlayBattle(map, advance, true)) return;
        if (desktopChannel) desktopChannel->mission(map, false);
        SpellMap::MissionEndRequest end;
        if (!map.ConsumeMissionEndRequest(end)) throw std::runtime_error("missing mission result");
        if (!end.success || end.campaign_defeat) {
            if (desktopChannel) desktopChannel->ending(false);
            replyToPlayer(R"({"phase":"defeat","actions":[]})", true);
            return;
        }
    }
    try {
        CampaignSession(map, advance, slot).run(spectate);
    } catch (const DecisionEof&) {
        // No answer: close the disposable session without choosing a side.
    }
}
