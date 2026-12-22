#include "campaign_hierarchy.h"
#include "forms/form_level.h"
#include "forms/strategic/level_original_ui_internal.h"
#include <algorithm>
#include <ostream>
#include <sstream>
#include <stdexcept>
#include <unordered_set>

CampaignHierarchy::CampaignHierarchy(StrategicLevelFrame& level) : frame(level) {
    // Register the original two pages before the save loader resolves hosts.
    for (int page : {1, 2})
        for (const auto& cell : spellcross_original_ui_detail::OriginalHierarchySlotsForPage(page))
            frame.RegisterHierarchySlot(cell.id, cell.commander ? "commander" : "unit", nullptr, {});
}

auto CampaignHierarchy::observe(std::ostream& out) -> const std::vector<Choice>& {
    choices.clear();
    const auto& officers = frame.m_playerCommanders;
    std::unordered_set<uint32_t> posted, appointed, deployable;
    for (const auto& unit : frame.m_unitStates)
        if (!frame.IsRosterUidOnCooldown(unit.uid)) deployable.insert(unit.uid);
    for (const auto& slot : frame.m_hierarchySlots) {
        if (slot.commander_uid) appointed.insert(slot.commander_uid);
        if (slot.unit_uid && slot.id.find("_unit_") != std::string::npos) posted.insert(slot.unit_uid);
    }
    auto company = [&](uint32_t uid) {
        const int row = frame.FindUnitIndexByUid(uid) + 1;
        if (row <= 0) throw std::runtime_error("orphaned formation member");
        return row;
    };
    auto slot = [&](const std::string& id) -> const auto& {
        return frame.m_hierarchySlots.at(frame.m_hierarchySlotIndex.at(id));
    };
    out << ",\"formations\":[";
    bool comma = false;
    for (const auto& command : frame.m_hierarchySlots) {
        if (command.type != "commander") continue;
        const auto base = command.id.substr(0, command.id.rfind('_'));
        const auto tier = base.substr(0, base.find('_'));
        const auto number = base.substr(base.find('_') + 1);
        const bool battalion = tier == "battalion";
        std::vector<int> members;
        if (battalion) {
            std::string free;
            for (int i = 1; i <= 4; ++i) {
                const auto& cell = slot(base + "_unit_" + std::to_string(i));
                if (cell.unit_uid) {
                    const int row = company(cell.unit_uid);
                    members.push_back(row);
                    choices.push_back({"withdraw " + std::to_string(row), Kind::Clear, cell.id});
                } else if (free.empty()) free = cell.id;
            }
            if (!free.empty()) {
                // The original controller transfers the battalion officer
                // to the newly posted company. Require explicit consent.
                const std::string verb = command.commander_uid ? "post_host " : "post ";
                for (int i = 0; i < int(frame.m_unitStates.size()); ++i)
                    if (!frame.IsTemporaryUnitIndex(i) && !posted.contains(frame.m_unitStates[i].uid))
                        choices.push_back({verb + std::to_string(i + 1) + ' ' + number, Kind::Post, free, i});
            }
        }
        const auto uid = command.commander_uid;
        int officer = 0;
        bool active = false, ready = false;
        if (!uid) {
            for (int i = 0; i < int(officers.size()); ++i)
                if (!appointed.contains(officers[i].uid) && officers[i].rank >= frame.HierarchyRequiredRank(command.id))
                    choices.push_back({"appoint " + std::to_string(i + 1) + ' ' + tier + ' ' + number,
                                       Kind::Appoint, command.id, i});
            if (members.empty()) continue;
        } else {
            const auto it = std::find_if(officers.begin(), officers.end(), [&](const auto& c) { return c.uid == uid; });
            if (it == officers.end()) throw std::runtime_error("orphaned officer");
            officer = int(it - officers.begin()) + 1;
            const auto row = std::to_string(officer);
            choices.push_back({"relieve " + row, Kind::Clear, command.id});
            const auto host = (battalion ? command.id : base) + "_unit";
            if (command.assigned_unit_uid) choices.push_back({"unhost " + row, Kind::Clear, host});
            bool addsMembers = false;
            for (auto member : frame.GetUnitsUnderCommander(uid)) {
                const int n = company(member);
                if (!battalion) members.push_back(n);
                if (member != command.assigned_unit_uid)
                    choices.push_back({"host " + row + ' ' + std::to_string(n), Kind::Post, host, n - 1});
                if (deployable.contains(member) && !frame.m_selectedUnitsForMission.contains(member))
                    addsMembers = true;
            }
            active = frame.IsCommanderFormationActive(uid);
            ready = active && frame.IsCommanderFormationActive(uid, &deployable);
            if (active && addsMembers) choices.push_back({"formation " + row, Kind::Select, {}, officer - 1});
        }
        if (comma) out << ',';
        comma = true;
        out << "{\"tier\":\"" << tier << "\",\"number\":" << number << ",\"commander\":" << officer
            << ",\"host\":" << (command.assigned_unit_uid ? company(command.assigned_unit_uid) : 0)
            << ",\"active\":" << active << ",\"ready\":" << ready << ",\"members\":[";
        for (size_t i = 0; i < members.size(); ++i) out << (i ? "," : "") << members[i];
        out << "]}";
    }
    out << ']';
    return choices;
}

void CampaignHierarchy::dispatch(int index) {
    const auto& c = choices.at(index);
    // Show the affected page even after clearing its last occupied slot.
    for (int page : {1, 2})
        for (const auto& cell : spellcross_original_ui_detail::OriginalHierarchySlotsForPage(page))
            if (cell.id == c.slot) frame.m_originalHierarchyPage = page;
    switch (c.kind) {
    case Kind::Post: {
        const auto name = frame.GetUnitDisplayName(frame.m_playerUnits.at(c.row).unit_id);
        if (!frame.AssignUnitToHierarchySlot(c.slot, frame.m_unitStates.at(c.row).uid, name))
            throw std::runtime_error("formation assignment failed");
        break;
    }
    case Kind::Appoint: {
        const auto& officer = frame.m_playerCommanders.at(c.row);
        if (!frame.AssignCommanderToHierarchySlot(c.slot, officer.uid, officer.rank, wxString::FromUTF8(officer.name)))
            throw std::runtime_error("officer assignment failed");
        break;
    }
    case Kind::Clear:
        frame.ClearHierarchySlot(c.slot);
        break;
    case Kind::Select:
        // One-way shortcut. Only the resulting company selections persist;
        // the player may then deselect individual companies as usual.
        frame.ToggleCommanderFormationForMission(frame.m_playerCommanders.at(c.row).uid);
        frame.m_selectedCommandersForMission.clear();
        break;
    }
}

// Component-only roster. It cannot reach the campaign slot, tactical map or
// player channel. Equal names force every assignment to use officer identity.
void CampaignHierarchy::checkBrigade(const StrategicLevelFrame& source, std::ostream& out) {
    out << std::boolalpha;
    StrategicLevelFrame fixture(*source.m_spellData, source.m_level);
    CampaignHierarchy hierarchy(fixture);
    LevelData::PlayerUnitAdd infantry;
    infantry.health = 100;
    fixture.m_playerUnits.assign(12, infantry);
    fixture.m_unitStates.clear();
    fixture.NormalizeStrategicUnitInstances();
    for (uint32_t i = 1; i <= 7; ++i) {
        const int rank = i <= 4 ? 1 : i <= 6 ? 3 : 6;
        fixture.m_playerCommanders.push_back({100 + i, "Tester", rank, 0});
    }
    auto order = [&](const std::string& label, bool allowed = true) {
        std::ostringstream view;
        const auto& options = hierarchy.observe(view);
        const auto it = std::find_if(options.begin(), options.end(), [&](const Choice& c) { return c.label == label; });
        if ((it != options.end()) != allowed) throw std::runtime_error("unexpected brigade action: " + label);
        if (allowed) hierarchy.dispatch(int(it - options.begin()));
    };
    order("appoint 1 regiment 1", false);
    order("appoint 5 brigade 1", false);
    for (int i = 1; i <= 12; ++i)
        order("post " + std::to_string(i) + ' ' + std::to_string(1 + (i - 1) / 3));
    for (int i = 1; i <= 4; ++i) {
        const auto row = std::to_string(i);
        order("appoint " + row + " battalion " + row);
        order("host " + row + ' ' + std::to_string(3 * i - 2));
    }
    order("appoint 5 regiment 1");
    order("host 5 7", false);
    order("host 5 1");
    order("appoint 6 regiment 2");
    order("host 6 7");
    order("appoint 7 brigade 1");
    order("host 7 1");
    auto record = [&](const char* name, int omit = 0) {
        std::unordered_set<uint32_t> present;
        for (int i = 1; i <= 12; ++i)
            if (i != omit) present.insert(fixture.m_unitStates.at(i - 1).uid);
        // Check the real shortcut, including filtering out the company on
        // cooldown. Detached formations must not offer brigade selection.
        const bool active = omit == 3 || std::string(name) == "full";
        order("formation 7", active);
        if (active && fixture.m_selectedUnitsForMission != present)
            throw std::runtime_error("incorrect brigade selection");
        fixture.m_selectedUnitsForMission.clear();
        out << "{\"case\":\"" << name << '"';
        hierarchy.observe(out);
        out << ",\"meta\":[";
        bool comma = false;
        for (int i = 1; i <= 12; ++i) {
            if (i == omit) continue;
            const auto m = fixture.GetHierarchyBattleMeta(fixture.m_unitStates.at(i - 1).uid, present);
            if (comma) out << ',';
            comma = true;
            out << '[' << i << ',' << m.formation_id << ',' << m.formation_level << ',' << m.attack_bonus
                << ',' << m.defence_bonus << ',' << int(m.commander_host_mask) << ']';
        }
        out << "]}\n";
    };
    record("full");
    order("unhost 7");
    record("no_brigade");
    order("host 7 1");
    order("unhost 5");
    record("no_first_regiment");
    order("host 5 1");
    fixture.m_unitStates.at(2).cooldown_turns = 1;
    record("short", 3);
    fixture.m_unitStates.at(2).cooldown_turns = 0;
    order("withdraw 1");
    record("withdrawn", 1);
}
