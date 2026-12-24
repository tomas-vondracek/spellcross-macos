// Player channel for a trusted local tactical fixture. Only the replay driver
// writes diagnostic snapshots. Nothing on stdin names a file or an engine ID.
#include "player.h"
#include "map.h"
#include "other.h"
#include "tactical_navigation_rules.h"
#include "unit_health_display.h"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>

std::string jsonString(const std::string& text) {
    std::string result = "\"";
    constexpr char hex[] = "0123456789abcdef";
    for (unsigned char c : text) {
        if (c < 32) {
            result += "\\u00";
            result += hex[c >> 4];
            result += hex[c & 15];
        } else {
            if (c == '"' || c == '\\') result += '\\';
            result += c;
        }
    }
    return result + '"';
}

void replyToPlayer(const std::string& state, bool ok) {
    if (desktopChannel && !desktopChannel->output(state,ok)) return;
    std::cout << (ok ? R"({"ok":true,"state":)" : R"({"ok":false,"error":"illegal_action","state":)")
              << state << '}' << std::endl;
    if (!std::cout) throw std::runtime_error("player channel closed");
}

bool readPlayerOrder(std::string& line) {
    if (desktopChannel) return desktopChannel->input(line);
    if (!std::getline(std::cin, line)) {
        if (!std::cin.eof()) throw std::runtime_error("player channel read failed");
        return false;
    }
    if (line.ends_with('\r')) line.pop_back();
    return true;
}

namespace {
enum class Kind { Select, Focus, Member, Move, GroupMove, ReserveMove, Attack, Object, Special, Heal, EndTurn, Retreat };
using Special = void (SpellMap::*)();

// The same five actions offered by the original middle HUD button.
Special specialAction(SpellMap& map, MapUnit* u) {
    if (!u || !u->unit || u->is_enemy || !u->isActive() || !u->CanSpecAction()) return nullptr;
    auto* type = u->unit;
    using A = SpellMap::QuickGroupAction;
    if (type->isActionTurretDown() || type->isActionTurretUp())
        return map.CanStartUnitAction(u, type->isActionTurretDown() ? A::TurretDown : A::TurretUp) ? &SpellMap::OnHUDturretToggle : nullptr;
    if (type->isActionToggleRadar())
        return map.CanStartUnitAction(u, u->radar_up ? A::RadarOff : A::RadarOn) ? &SpellMap::OnHUDradarToggle : nullptr;
    if (type->isActionLand() || type->isActionTakeOff())
        return map.CanStartUnitAction(u, type->isActionLand() ? A::Land : A::Takeoff) ? &SpellMap::OnHUDairLandTakeOff : nullptr;
    if (type->isActionToFortres() || type->isActionFromFortres())
        return map.CanStartUnitAction(u, type->isActionToFortres() ? A::Deploy : A::Undeploy) ? &SpellMap::OnHUDfortresToggle : nullptr;
    if (type->isActionCreateUnit() && !u->child && type->gr_action && type->gr_base && type->action_ap >= 0)
        return &SpellMap::OnHUDcreateUnit;
    return nullptr;
}
struct Order {
    std::string text;
    Kind kind;
    MapXY tile;
    bool air = false;
};
struct Observation {
    std::string json;
    std::vector<Order> actions;
    bool canMarch = false;
};

// Reloaded accepts a formation command point before looking for a path.
// Resolve just this one private order; never enumerate unseen tiles or
// consult their terrain, reachability or occupants to decide eligibility.
bool fogMarch(SpellMap& map, const std::string& line, Order& order) {
    std::istringstream input(line);
    std::string verb;
    int x, y;
    if (!(input >> verb >> x >> y) || (verb != "group_move" && verb != "reserve_move") ||
        x < 0 || x >= map.x_size || y < 0 || y >= map.y_size ||
        line != verb + ' ' + std::to_string(x) + ' ' + std::to_string(y) ||
        map.unit_view->view.at(map.ConvXY(x,y)) >= 2) return false;
    order = {line, verb == "group_move" ? Kind::GroupMove : Kind::ReserveMove, MapXY(x,y)};
    return true;
}

// Report the same counts and next label as the tactical report, never event
// positions, trigger IDs, scripted actions or the rest of the mission script.
void objectives(std::ostream& out, SpellMap& map) {
    int count = 0, done = 0;
    SpellMapEventRec* next = nullptr;
    if (map.events) for (auto* event : map.events->GetEvents()) {
        if (!event || !event->is_objective) continue;
        ++count;
        // isDone() may complete an event; observation must not do that.
        if (event->is_done && !event->HasPendingActions()) ++done;
        else if (!next) next = event;
    }
    out << "\"objectives\":{\"done\":" << done << ",\"total\":" << count << ",\"next\":"
        << (next ? jsonString(wstring2string(next->label)) : "null") << '}';
}

const char* terrain(const MapSprite& tile) {
    const auto flags = tile.L1->GetFlags();
    if (tile.flags == 0x90) return "forest";
    if (tile.flags == 0x70 || (flags & (Sprite::IS_BRIDGE | Sprite::IS_WOOD_BRIDGE))) return "bridge";
    if (tile.L2) return "object";
    if (flags & Sprite::IS_DIRT_ROAD) return "dirt_road";
    if (flags & Sprite::IS_ROAD) return "road";
    if (flags & Sprite::IS_WATER) return "water";
    if (flags & Sprite::IS_CLIFF) return "cliff";
    if (flags & (Sprite::IS_GRASS | Sprite::IS_DGRASS)) return "grass";
    return tile.flags == 0 ? "ground" : "other";
}

MapUnit* memberAt(SpellMap& map, MapXY tile, bool air) {
    if (auto* u = map.GetSelectableUnit(tile, air, true)) return u;
    // A panicking member cannot take orders, but can still be removed so
    // the rest of the group can move. Never grant it ordinary selection.
    for (auto* u : map.units)
        if (u && u->unit && !u->is_enemy && !u->hide && !u->isDead() && u->panic_turns > 0 &&
            u->coor == tile && bool(u->unit->isAir()) == air && map.IsUnitInActiveGroup(u)) return u;
    return nullptr;
}

Observation observe(SpellMap& map, bool allowRetreat, bool desktop, bool afterAttack = false) {
    if (!map.isGameMode() || map.IsShowMapCheatEnabled() || map.IsDeploymentMode() ||
        (map.IsGroupMode() && !desktop) || !map.unit_view || !map.unit_range)
        throw std::runtime_error("unsupported player session");
    const auto& end = map.m_mission_end_req;
    if (end.pending)
        return {end.success ? R"({"phase":"victory","actions":[]})" :
                              R"({"phase":"defeat","actions":[]})", {}};
    if (!map.CanSavePausedBattle() || map.IsQuickGroupActionRunning())
        throw std::runtime_error("player does not own the input phase");

    // Only the simulation thread queues work. Drain both workers before
    // inspecting the published view, without holding map or result locks.
    auto* selected = map.GetSelectedUnit();
    if (selected && (!selected->unit || selected->is_enemy || selected->isDead() || selected->hide))
        throw std::runtime_error("invalid player selection");
    if (selected) {
        // A preview started when AP was spent can still include the target
        // as a blocker after impact. Its cache key only covers unit/AP/position.
        // Queue a fresh range on the settled board before advertising moves.
        if (afterAttack) map.unit_range->FindRange(selected);
        if (!map.RefreshSelectedMovePreview())
            throw std::runtime_error("movement preview unavailable");
        map.unit_view->CalcAttackRange(selected, true);
    }
    map.unit_range->WaitIdle();
    if (map.unit_view->WaitIdle() || (selected && !map.unit_range->HasCachedMoveRange(selected)))
        throw std::runtime_error("player range workers unavailable");
    const auto& sight = map.unit_view->view;
    if (sight.size() != map.tiles.size() || sight.size() != size_t(map.x_size) * map.y_size)
        throw std::runtime_error("incomplete player view");

    Observation result;
    std::ostringstream out;
    out << "{\"phase\":\"player\",\"mission\":"
        << jsonString(std::filesystem::path(map.GetTopPath()).stem().string())
        << ",\"turn\":" << std::abs(map.GetTacticalRound()) << ',';
    objectives(out, map);
    const bool group = map.IsGroupMode();
    bool hasMembers = false, blockedMember = false;
    if (group) out << ",\"group\":" << (map.IsBoxGroupMode() ? -1 : map.GetActiveGroup());
    if (allowRetreat) out << ",\"size\":[" << map.x_size << ',' << map.y_size << ']';
    out << ",\"markers\":[";
    bool first = true;
    for (auto marker : map.GetPlayerGoalMarkers()) {
        if (!first) out << ',';
        first = false;
        out << '[' << marker.x << ',' << marker.y << ']';
    }
    out << "],\"units\":[";
    first = true;
    for (auto* u : map.units) {
        if (!u || !u->unit || u->hide || u->isDead()) continue;
        auto pos = u->coor;
        if (pos.x < 0 || pos.x >= map.x_size || pos.y < 0 || pos.y >= map.y_size) continue;
        if (u->is_enemy && !spellcross_tactical::CanTargetVisibleOpponent(
                false, u->hide, u->is_visible, sight[map.ConvXY(pos)])) continue;
        const bool air = u->unit->isAir();
        const std::string target = std::to_string(pos.x) + ' ' + std::to_string(pos.y) + (air ? " air" : " land");
        if (!first) out << ',';
        first = false;
        const auto name = char2wstringCP895(u->name.empty() ? u->unit->name : u->name.c_str());
        const auto bars = spellcross_health::GetBars(u->unit->cnt, u->man, u->wounded, u->damage_remainder, 112);
        out << "{\"name\":" << jsonString(wstring2string(name)) << ",\"x\":" << pos.x << ",\"y\":" << pos.y
            << ",\"layer\":" << (air ? "\"air\"" : "\"land\"") << ",\"healthBar\":" << bars.active
            << ",\"men\":" << u->man << ",\"wounded\":" << u->wounded;
        if (u->is_enemy) {
            out << ",\"side\":\"enemy\"";
            if (!group && selected && (air ? map.CanUnitAttackAir(pos) : map.CanUnitAttackLand(pos)) == u)
                result.actions.push_back({"attack " + target, Kind::Attack, pos, air});
        } else {
            out << ",\"side\":\"friendly\",\"selected\":" << (u == selected ? "true" : "false")
                << ",\"ap\":" << u->GetAP() << ",\"shots\":" << u->GetFireCount();
            if (allowRetreat) {
                // The normal confirmation lists friendly companies that would
                // be lost. Do not disclose any additional terrain or markers.
                const bool safe = std::any_of(map.start.begin(), map.start.end(),
                    [&](const MapXY& tile) { return tile.x == pos.x && tile.y == pos.y; });
                out << ",\"retreatLoss\":" << (safe ? "false" : "true")
                    << ",\"formation\":{\"level\":" << u->formation_level
                    << ",\"attack\":" << u->formation_attack_bonus << ",\"defence\":" << u->formation_defence_bonus
                    << ",\"host\":" << (u->formation_commander_mask ? "true" : "false") << '}'
                    << ",\"equipment\":{\"move\":" << u->upgrade_move_bonus
                    << ",\"defence\":" << u->upgrade_defence_bonus << ",\"attack\":" << u->upgrade_attack_bonus
                    << ",\"shots\":" << u->upgrade_attack_count_bonus << ",\"range\":" << u->upgrade_range_bonus << '}';
            }
            if (group && map.IsUnitInActiveGroup(u)) {
                out << ",\"member\":true";
                hasMembers = true;
                if (u->panic_turns > 0) blockedMember = true;
            }
            if (group && memberAt(map, pos, air) == u)
                result.actions.push_back({"member " + target, Kind::Member, pos, air});
            if (map.GetSelectableUnit(pos, air, true) == u) {
                if (group) result.actions.push_back({"focus " + target, Kind::Focus, pos, air});
                else result.actions.push_back({"select " + target, Kind::Select, pos, air});
            }
        }
        out << '}';
    }
    result.canMarch = group && hasMembers && !blockedMember;
    out << "],\"tiles\":[";
    first = true;
    for (int y = 0; y < map.y_size; ++y) for (int x = 0; x < map.x_size; ++x) {
        const int index = map.ConvXY(x, y);
        if (sight[index] < 1) continue;
        const auto& tile = map.tiles[index];
        if (!first) out << ',';
        first = false;
        out << '[' << x << ',' << y << ',' << (sight[index] >= 2 ? 2 : 1) << ','
            << tile.elev << ",\"" << terrain(tile) << "\"]";
        MapXY pos(x, y);
        if (group) {
            // Advertise command points, not individual destinations. The
            // engine sorts and replans the formation as each member moves.
            if (result.canMarch && sight[index] >= 2) {
                const auto point = std::to_string(x) + ' ' + std::to_string(y);
                result.actions.push_back({"group_move " + point, Kind::GroupMove, pos});
                result.actions.push_back({"reserve_move " + point, Kind::ReserveMove, pos});
            }
            continue;
        }
        if (desktop && sight[index] >= 2 && selected && pos != selected->coor &&
            map.CanUnitAttackObject(pos) && !map.CanUnitAttackLand(pos))
            result.actions.push_back({"object " + std::to_string(x) + ' ' + std::to_string(y), Kind::Object, pos});
        if (sight[index] >= 2 && selected && pos != selected->coor && map.CanUnitMove(pos))
            result.actions.push_back({"move " + std::to_string(x) + ' ' + std::to_string(y), Kind::Move, pos});
    }
    if (!group && desktop && specialAction(map, selected)) result.actions.push_back({"special", Kind::Special, {}});
    if (!group && selected && selected->isActive() && selected->CanHeal())
        result.actions.push_back({"heal", Kind::Heal, {}});
    if (allowRetreat && !map.start.empty())
        result.actions.push_back({"confirm_retreat", Kind::Retreat, {}});
    result.actions.push_back({"end_turn", Kind::EndTurn, {}});
    out << "],\"actions\":[";
    for (size_t i = 0; i < result.actions.size(); ++i) {
        if (i) out << ',';
        out << jsonString(result.actions[i].text);
    }
    out << "]}";
    result.json = out.str();
    return result;
}

// Independent, verifier-only inputs to the contact rule, captured at the
// same settled decisions as stdout, including selections and rejections.
void recordContacts(SpellMap& map) {
    std::ofstream file("contacts.jsonl", std::ios::app | std::ios::binary);
    file << '[';
    bool first = true;
    for (const auto* unit : map.units) {
        if (!unit || !unit->unit || !unit->is_enemy || unit->isDead()) continue;
        const auto pos = unit->coor;
        if (pos.x < 0 || pos.x >= map.x_size || pos.y < 0 || pos.y >= map.y_size) continue;
        if (!first) file << ',';
        first = false;
        file << '[' << pos.x << ',' << pos.y << ',' << int(unit->unit->isAir()) << ','
             << int(unit->hide) << ',' << int(unit->is_visible) << ','
             << int(map.unit_view->view.at(map.ConvXY(pos.x, pos.y))) << ']';
    }
    file << "]\n";
    file.close();
    if (!file) throw std::runtime_error("cannot write contact evidence");
}

bool dispatch(SpellMap& map, const Order& order, const ReplayAdvance& advance,
              const std::function<void()>& retreat) {
    switch (order.kind) {
    case Kind::Focus:
    case Kind::Select: {
        auto* unit = map.GetSelectableUnit(order.tile, order.air, true);
        if (!unit) return false;
        if (order.kind == Kind::Focus) map.SetActiveGroup(0);
        return map.SelectUnit(unit) == unit;
    }
    case Kind::Member: {
        auto* unit = memberAt(map, order.tile, order.air);
        if (!unit || !map.IsGroupMode()) return false;
        map.SelectUnit(unit); // toggles membership without replacing the solo selection
        return true;
    }
    case Kind::GroupMove:
    case Kind::ReserveMove:
        if (!map.IsGroupMode() || map.MoveUnit(order.tile, order.kind == Kind::ReserveMove)) return false;
        break;
    case Kind::Move:
        if (map.MoveUnit(order.tile)) return false;
        break;
    case Kind::Special: {
        auto action = specialAction(map, map.GetSelectedUnit());
        if (!action) return false;
        (map.*action)();
        break;
    }
    case Kind::Object:
        if (map.CanUnitAttackLand(order.tile) || !map.CanUnitAttackObject(order.tile)) return false;
        [[fallthrough]];
    case Kind::Attack:
        if (map.Attack(order.tile, order.air ? 1 : 0)) return false;
        break;
    case Kind::Heal: {
        auto* unit = map.GetSelectedUnit();
        if (!unit || unit->is_enemy || !unit->isActive() || !unit->CanHeal()) return false;
        map.OnHUDhealUnit();
        if (!unit->healing || unit->GetAP() != 0) return false;
        break;
    }
    case Kind::Retreat:
        retreat();
        if (!map.m_mission_end_req.pending) throw std::runtime_error("retreat rejected");
        advance(ReplayAction::Boundary);
        return true;
    case Kind::EndTurn:
        advance(ReplayAction::EndTurn);
        return true;
    }
    advance(ReplayAction::Unit);
    return true;
}
} // namespace

bool PlayBattle(SpellMap& map, const ReplayAdvance& advance, bool campaign,
                const std::function<void()>& retreat,
                const TranslateOrder& translator) {
    const auto& translate = desktopChannel ? desktopChannel->tactical : translator;
    auto state = observe(map, bool(retreat), bool(translate));
    if (retreat) {
        // The launch itself receives the first tactical observation.
        advance(ReplayAction::Boundary);
        recordContacts(map);
        replyToPlayer(state.json, true);
    }
    std::string line;
    while (readPlayerOrder(line)) {
        const auto findOrder = [&](const std::string& text) {
            return std::find_if(state.actions.begin(), state.actions.end(),
                [&](const Order& order) { return order.text == text; });
        };
        if (translate) {
            auto* before = map.GetSelectedUnit();
            line = translate(line, [&](const auto& text) {
                return text == "march_point" ? state.canMarch : findOrder(text) != state.actions.end();
            });
            // Switching air/ground preference can select the other friendly layer.
            if (before != map.GetSelectedUnit() || (desktopChannel && desktopChannel->selectionChanged))
                state = observe(map, bool(retreat), true);
        }
        bool ok = line == "observe";
        if (!ok) {
            // Exact membership prevents malformed coordinates, hidden target
            // probes and arbitrary commands from reaching the engine.
            const auto found = findOrder(line);
            const Order* it = found == state.actions.end() ? nullptr : &*found;
            Order march{};
            if (!it && desktopChannel && desktopChannel->resolvedMarch && state.canMarch && fogMarch(map, line, march))
                it = &march;
            ok = it && dispatch(map, *it, advance, retreat);
            const bool selection = ok && (it->kind == Kind::Select || it->kind == Kind::Member || it->kind == Kind::Focus);
            if (ok && translate && !selection && it->kind != Kind::Retreat)
                map.FinishDesktopNotifications();
            if (ok && desktopChannel && desktopChannel->training) desktopChannel->training();
            if (ok && campaign && map.m_mission_end_req.pending) return true;
            if (ok) {
                const auto kind = it->kind;
                const bool changed = kind == Kind::Attack || kind == Kind::Object || kind == Kind::Special;
                state = observe(map, bool(retreat), bool(translate), changed);
                if (selection || (translate && changed))
                    advance(ReplayAction::Refresh); // include the newly settled move range
            }
        }
        if (retreat) recordContacts(map);
        replyToPlayer(state.json, ok);
    }
    return false;
}

void PlaySession(SpellMap& map, const ReplayAdvance& advance) {
    PlayBattle(map, advance, false);
}
