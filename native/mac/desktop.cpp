// Player-controlled viewport for the private Cocoa app. Screen input is
// converted to ordinary orders *before* PlayBattle checks their legality.
#include "canvas.h"
#include "../player.h"
#include "map.h"
#include "tactical_range_input.h"
#include "cursors.h"
#include "overview.h"
#include <array>
#include <clocale>
#include "overlays.h"
#include "slots.h"
#include "menu.h"
#include "main.h"
#include "strategy.h"
#include "media.h"
#include <chrono>
#include <iostream>
#include <sstream>
#include <thread>

namespace {
using namespace spellcross_display;
using namespace spellcross_tactical;
using Clock = std::chrono::steady_clock;

struct Hit {
    std::string action;
    std::string cursor = "pointer";
    std::string unit; // public x, y and layer only; no engine identifier
};

struct Viewport {
    Zoom zoom;
    Overview overview;
    Overlays overlays;
    GameSlots slots;
    NativeStrategy strategy;
    DesktopMedia media;
    std::string battleMusic;
    bool lesson = false;
    MainFrame* training = nullptr;
    int lessonStep = 0;
    bool rightHeld = false, moveHeld = false;
    bool placement = false, drawPlacement = false;
    int nextPick = 0;
    bool slotPanel = false, writing = false;
    std::string selectionJournal;
    bool fastCheck = std::getenv("SC_FAST_PROBE") != nullptr;
    int confirm = -1, menuRow = -1;
    std::unique_ptr<MainMenu> menu;
    bool paused = false, startup = false;
    std::vector<bool> audible;
    void updateLoops(SpellMap& map, bool restoring = false) {
        if (!SpellSound::desktopSamples || !map.sounds) return;
        audible.resize(map.sounds->list.size());
        for (size_t i = 0; i < audible.size(); ++i) {
            bool playing = map.IsAudibleLoop(int(i));
            if (playing && !audible[i] && !restoring) slots.presentationDraw();
            audible[i] = playing;
        }
    }
    // The desktop blocks between orders instead of ticking a hidden map.
    // Service elapsed ambience at a player input boundary. Replay consumes
    // the journalled draws without consulting a clock, device or viewport.
    void ambience(SpellMap& map, long long elapsed) {
        if (elapsed < slots.ambientMs) {
            slots.ambientMs -= int(elapsed);
            return;
        }
        if (slots.ambientMs && map.sounds) {
            double left, right;
            if (auto* sound = map.GetRandomSound(&left,&right)) {
                slots.recordSample(); // GetRandomSound selected a map entry
                if (auto* sample = sound->GetSample()) {
                    slots.presentationDraw();
                    media.effect(*map.spelldata,nullptr,sample,left,right);
                }
            }
        }
        slots.ambientMs = (slots.presentationDraw() % 20) * 1000;
    }
    std::vector<uint8_t> behindMenu;
    std::vector<std::wstring> intro;
    Clock::time_point next{};
    bool focusNext = false;
    MapXY preview; // tile drawn by the original cursor layer, including empty terrain
    std::vector<uint8_t> pixels;

    void center(SpellMap& map) const {
        auto* unit = map.GetSelectedUnit();
        if (!unit || unit->is_enemy || unit->isDead() || !unit->coor.IsSelected()) return;
        centerOn(map,unit->coor);
    }

    void centerOn(SpellMap& map, MapXY tile) const {
        auto& camera = map.scroller;
        const int w = MapExtent(LogicalExtent(CanvasWidth), zoom.Percent());
        const int h = MapExtent(LogicalExtent(CanvasHeight), zoom.Percent());
        camera.SetSurface(w, h);
        camera.SetPos(0, 0);
        if (map.RenderPrepare()) throw std::runtime_error("cannot position camera");
        const auto [x, y] = map.GetSurfPos(tile);
        camera.SetPos(x + 40 - w / 2, y + 24 - MapExtent(LogicalExtent(CanvasHeight) - 80, zoom.Percent()) / 2);
    }

    void zoomAt(SpellMap& map, int x, int y, int steps) {
        const int old = zoom.Percent();
        if (!zoom.Wheel(steps, 1)) return;
        const int current = zoom.Percent();
        const auto [sx, sy] = map.scroller.GetScroll();
        map.scroller.SetSurface(MapExtent(LogicalExtent(CanvasWidth), current),
                                MapExtent(LogicalExtent(CanvasHeight), current));
        map.scroller.SetPos(AnchoredScroll(sx, x, old, current), AnchoredScroll(sy, y, old, current));
        map.InvalidateHUDbuttons();
    }

    enum class WheelResult { Invalid, Idle, Zoomed };
    WheelResult wheel(SpellMap& map, const std::string& line, const CanOrder& allowed) {
        std::istringstream input(line);
        std::string verb, extra;
        int x, y, steps;
        if (!(input >> verb >> x >> y >> steps) || (input >> extra) ||
            x < 0 || x >= CanvasWidth || y < 0 || y >= CanvasHeight || !steps || steps < -8 || steps > 8)
            return WheelResult::Invalid;
        const int before = zoom.Percent();
        if (ToLogical(y) < map.GetHUDtop(ToLogical(x))) zoomAt(map, ToLogical(x), ToLogical(y), steps);
        if (zoom.Percent() == before) {
            ui("wheel_idle"); // a queued click still addresses the same camera
            return WheelResult::Idle;
        }
        // Prepare the new projection before picking, so the first zoom frame
        // already includes the tile under the pointer, even near map edges.
        if (map.RenderPrepare()) throw std::runtime_error("cannot prepare zoomed camera");
        preview.Clear();
        if (!placement) pointerHit(map, x, y, allowed, "hover", &preview);
        return WheelResult::Zoomed;
    }

    static void sendFrame(std::vector<uint8_t>& bgr) {
        if (bgr.size() != FrameBytes) throw std::runtime_error("wrong frame size");
        std::vector<uint8_t> rgb(bgr);
        for (size_t i = 0; i < rgb.size(); i += 3) std::swap(rgb[i], rgb[i + 2]);
        std::cout << "RGB\n";
        std::cout.write(reinterpret_cast<const char*>(rgb.data()), rgb.size()).flush();
        if (!std::cout) throw std::runtime_error("window closed");
    }

    // Suspend the actual handler. Never re-enter Tick or render a partially
    // updated map from a notification; use the last presented surface.
    bool message(SpellMap& map, const std::wstring& text, bool question = false, bool explicitAnswer = false) const {
        auto* font = map.spelldata->font;
        std::vector<std::wstring> lines;
        std::wstring current;
        int width = 0;
        for (wchar_t c : text) {
            if (c == L'\r') continue;
            const int advance = c == L'\n' ? 0 : font->GetSymbolWidth(c);
            if (c == L'\n' || width+advance > 406) {
                auto split = c == L'\n' ? std::wstring::npos : current.find_last_of(L' ');
                lines.push_back(current.substr(0,split));
                current = split == std::wstring::npos ? L"" : current.substr(split+1);
                auto rest = wstring2stringCP895(current);
                width = font->GetTextWidth(rest);
            }
            if (c != L'\n') { current += c; width += advance; }
        }
        if (!current.empty()) lines.push_back(current);
        const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
        constexpr int count = 19;
        int start = 0;
        for (;;) {
            int rows = std::min(count, int(lines.size())-start);
            const int height = 72+rows*16;
            RetailPanel dialog(map, 450, height);
            dialog.frame();
            for (int i = 0; i < rows; ++i) dialog.label(20, 17+i*16, 410, 16, lines[start+i]);
            bool more = start+rows < int(lines.size());
            if (question && !more) {
                dialog.label(25, height-41, 190, 24, cz ? L"[ Ne ]" : L"[ No ]", 232);
                dialog.label(235, height-41, 190, 24, cz ? L"[ Ano ]" : L"[ Yes ]", 253);
            } else dialog.label(25, height-41, 400, 24, more ? L"[ > ]" : L"[ OK ]", 232);
            auto frame = pixels;
            int left = (CanvasWidth-675)/2, top = (CanvasHeight-height*3/2)/2;
            dialog.blit(frame, left, top, 1.5);
            sendFrame(frame);
            ui("message");
            replyToPlayer(question && !more ? R"({"phase":"message","question":true})" :
                                              R"({"phase":"message","question":false})", true);
            std::string input, verb, extra;
            if (!std::getline(std::cin,input)) throw std::runtime_error("notification closed");
            std::istringstream parser(input);
            int x, y;
            bool clicked = (parser >> verb >> x >> y) && verb == "click" && !(parser >> extra) &&
                x >= left && x < left+675 && y >= top && y < top+height*3/2;
            if (input == "dismiss" && !explicitAnswer) return false;
            if (question && !more) {
                if (!clicked || y < top+(height-41)*3/2 || y >= top+(height-17)*3/2) continue;
                if (x >= left+352 && x < left+637) return true;
                if (x >= left+37 && x < left+322) return false;
                continue;
            }
            if (!clicked && input != "accept") continue;
            if (!more) return true;
            start += count;
        }
    }

    void render(SpellMap& map) {
        if (slots.replaying || (fastCheck && !pixels.empty())) return;
        if (pixels.empty()) {
            ExportCursors(map.spelldata->gres);
            map.SetRender(true, true, true, true, true, true, false, false, false, false);
        }
        if (!placement && (pixels.empty() || focusNext)) center(map);
        focusNext = false;
        if (!preview.IsSelected()) map.scroller.Move(-1, -1);
        std::this_thread::sleep_until(next);
        next = Clock::now() + std::chrono::milliseconds(32);
        if (overview.active) overview.render(map, pixels, zoom.Percent());
        else if (map.Render(pixels, CanvasWidth, CanvasHeight, zoom.Percent(), Current().scale_percent))
            throw std::runtime_error("cannot render battlefield");
        if (pixels.size() != FrameBytes) throw std::runtime_error("wrong frame size");
        if (!overlays.panel.empty()) overlays.render(map, pixels);
        if (!startup) sendFrame(pixels);
    }

    Hit pick(SpellMap& map, int x, int y, const CanOrder& allowed, MapXY* highlight = nullptr,
             std::string_view gesture = {}) const {
        if (x < 0 || x >= CanvasWidth || y < 0 || y >= CanvasHeight) return {};
        x = ToLogical(x);
        y = ToLogical(y);
        if (y >= map.GetHUDtop(x)) {
            // RenderHUD's button origins, relative to the original LISTA panel.
            const auto& graphics = map.spelldata->gres;
            x -= (LogicalExtent(CanvasWidth) - graphics.wm_hud->x_size) / 2;
            y -= LogicalExtent(CanvasHeight) - graphics.wm_hud->y_size;
            const auto* button = graphics.wm_btn_idle;
            struct Control { int left, top; const char* action; };
            static constexpr Control controls[] = {
                {246,26,"unused"}, {282,26,"next"}, {318,26,"special"}, {354,26,"heal"},
                {413,29,"map"}, {449,29,"layer"}, {485,29,"roster"}, {534,29,"end_turn"},
                {413,63,"bars"}, {449,63,"info"}, {485,63,"settings"}, {534,63,"leave"}
            };
            for (auto [left, top, action] : controls) {
                if (x >= left && y >= top && x < left + button->x_size + button->x_ofs &&
                    y < top + button->y_size + button->y_ofs)
                    return {action, (std::string_view(action) == "heal" || std::string_view(action) == "special") &&
                        !allowed(action) ? "pointer" : "button", {}};
            }
            return {};
        }
        map.scroller.Move(MapPixel(x, zoom.Percent()), MapPixel(y, zoom.Percent()));
        const auto tile = map.GetSelection();
        if (!tile.IsSelected()) return {};
        // RenderHUD also reads live destructible health at the cursor. Never
        // feed it a tile that is only remembered under fog.
        const bool visible = map.unit_view->view.at(map.ConvXY(tile.x, tile.y)) >= 2;
        if (highlight && visible) *highlight = tile;
        const auto pos = std::to_string(tile.x) + ' ' + std::to_string(tile.y);
        if (map.IsGroupMode() && gesture != "inspect") {
            const bool airOnly = gesture == "group_air";
            const auto move = (gesture == "group_reserve" ? "reserve_move " : "group_move ") + pos;
            if (!visible) {
                // Never query occupants or disclose a command point on blind hover.
                if (airOnly || !allowed("march_point")) return {};
                const bool commit = gesture == "click" || gesture == "group_reserve";
                return {commit ? move : "","move",{}};
            }
            if (auto* own = map.GetGroupCursorUnit(airOnly)) {
                const auto target = pos + (own->unit->isAir() ? " air" : " land");
                const auto toggle = "member " + target;
                return allowed(toggle) && !own->hide ? Hit{toggle,"select",target} : Hit{};
            }
            return !airOnly && allowed(move) ? Hit{move,"move",{}} : Hit{};
        }
        auto* unit = map.GetCursorUnit();
        if (unit && unit->unit && !unit->hide && !unit->isDead() &&
            (!unit->is_enemy || CanTargetVisibleOpponent(false, unit->hide, unit->is_visible,
                                                      map.unit_view->view.at(map.ConvXY(tile.x, tile.y))))) {
            const auto target = pos + (unit->unit->isAir() ? " air" : " land");
            const std::string verb = unit->is_enemy ? "attack" : "select";
            const auto action = verb + ' ' + target;
            if (allowed(action)) return {action, verb, target};
            return {"inspect", "info", target};
        }
        if (allowed("object " + pos)) return {"object " + pos, "attack", {}};
        const auto move = "move " + pos;
        return allowed(move) ? Hit{move, "move", {}} : Hit{};
    }

    Hit pointerHit(SpellMap& map, int x, int y, const CanOrder& allowed, const std::string& verb,
                   MapXY* highlight = nullptr) {
        auto hit = pick(map, x, y, allowed, highlight, verb);
        if (map.IsGroupMode() && verb != "inspect") return hit;
        if (x < 0 || x >= CanvasWidth || y < 0 || y >= CanvasHeight || ToLogical(y) >= map.GetHUDtop(ToLogical(x)))
            return hit;
        if (training && verb == "click" && lessonStep == 7) {
            auto tile = map.GetSelection();
            if (tile.IsSelected()) lessonStep = training->AdvanceTraining(false,false,map.ConvXY(tile));
        }
        // Tall sprites allow inspection above their tiles, never a larger attack
        // hit box. Restore the original pick if the lower tile has no unit.
        if (hit.unit.empty() && (hit.action.empty() || verb == "inspect")) {
            MapXY lowerTile;
            const int below = y + ToDevice(20 * zoom.Percent() / 100);
            auto lower = pick(map, x, below, allowed, &lowerTile, verb);
            if (!lower.unit.empty()) {
                if (highlight) *highlight = lowerTile;
                return {"inspect", "info", lower.unit};
            }
            map.scroller.Move(MapPixel(ToLogical(x), zoom.Percent()), MapPixel(ToLogical(y), zoom.Percent()));
        }
        return hit;
    }

    // Separate presentation metadata from the canonical simulation reply.
    void ui(const std::string& panel, const Hit& hit = {}) const {
        const auto& settings = Current();
        std::cout << "{\"desktop\":{\"panel\":" << jsonString(panel) << ",\"cursor\":" << jsonString(hit.cursor)
                  << ",\"overlay\":" << jsonString(slotPanel ? "slots" : menu ? "menu" : overlays.panel)
                  << ",\"unit\":" << jsonString(overlays.panel == "inspect" ? overlays.inspected() : hit.unit)
                  << ",\"action\":" << jsonString(hit.action)
                  << ",\"reaction\":" << jsonString(slots.enhanced ? "enhanced" : "original")
                  << ",\"screen\":" << (strategy.active() ? strategy.page() : -1)
                  << ",\"zoom\":" << zoom.Percent()
                  << ",\"gamma\":" << int(settings.gamma * 10 + 0.5) << ",\"shadows\":" << int(settings.original_shadows)
                  << ",\"smooth\":" << int(settings.smooth_scaling);
        if (panel == "new_game") std::cout << ",\"stream\":" << jsonString(std::to_string(rng::LegacyState()));
        if (training) std::cout << ",\"training\":" << lessonStep;
        media.report();
        std::cout << "}}\n";
    }

    bool regroup(SpellMap& map, const std::string& input) {
        if (!map.CanQuickSelectGroup()) return false;
        if (input.size() == 7 && input.starts_with("group ") && input[6] >= '0' && input[6] <= '8') {
            map.SetActiveGroup(input[6] - '0');
        } else if (input == "group_all" && map.IsGroupMode()) {
            map.AddAllUnitsToActiveGroup();
        } else if (input.starts_with("members ") && slots.replaying) {
            // Recreate a validated box from its friendly roster, independent
            // of the camera, zoom and rendering disabled during slot replay.
            std::istringstream parser(input.substr(8));
            std::vector<int> ids;
            int id;
            while (parser >> id) ids.push_back(id);
            if (!parser.eof() || ids.empty() || map.SelectQuickUnitGroup(ids, false) != int(ids.size())) return false;
        } else if (input.starts_with("box ") && !slots.replaying) {
            std::istringstream parser(input.substr(4));
            int x, y, endX, endY;
            std::string extra;
            if (!(parser >> x >> y >> endX >> endY) || (parser >> extra) ||
                x < 0 || x >= CanvasWidth || endX < 0 || endX >= CanvasWidth ||
                y < 0 || y >= CanvasHeight || endY < 0 || endY >= CanvasHeight ||
                ToLogical(y) >= map.GetHUDtop(ToLogical(x))) return false;
            const auto point = [&](int p) { return MapPixel(ToLogical(p), zoom.Percent()); };
            int count = map.SelectUnitsInScreenRect(NormalizeSelectionRect(point(x), point(y), point(endX), point(endY)));
            if (count < 0) return false;
            selectionJournal = count ? "members" : "group 0";
            for (auto* u : map.units) if (map.IsUnitInActiveGroup(u)) selectionJournal += ' ' + std::to_string(u->id);
            return true;
        } else return false;
        selectionJournal = input;
        return true;
    }

    std::string translate(SpellMap& map, const ReplayAdvance& advance, std::string input, const CanOrder& allowed) {
        const bool grouping = input.starts_with("group ") || input == "group_all" ||
                              input.starts_with("box ") || input.starts_with("members ");
        if (slots.replaying && input != "layer" && !grouping) return input;
        focusNext = false;
        std::istringstream parser(input);
        std::string verb, extra;
        int x = 0, y = 0;
        const bool pair = (parser >> verb >> x >> y) && !(parser >> extra);
        const auto refresh = [&] { advance(ReplayAction::Refresh); return "observe"; };
        if (overview.active) {
            if (pair && verb == "click" && overview.contains(x, y)) overview.jump(map.scroller, x, y, zoom.Percent());
            else if (input != "map" && input != "dismiss" && input != "map_right") return {};
            overview.active = false;
            ui("back");
            return refresh();
        }
        if (!overlays.panel.empty()) {
            if (pair && verb == "hover") {
                bool redraw = overlays.hover(x, y);
                ui("hover", {"", overlays.hot() ? "button" : "pointer", {}});
                return redraw ? refresh() : "observe";
            }
            if (!(pair && verb == "click") && input != "dismiss" && input != "previous" && input != "next" &&
                input != "up" && input != "down" && input != "text" && input != "accept") return {};
            auto result = overlays.action(map, verb, x, y);
            if (result.empty()) { ui(overlays.panel); return refresh(); }
            if (result.starts_with("focus ") && !allowed(result) && !allowed("select " + result.substr(6))) {
                ui(overlays.panel);
                return refresh();
            }
            const bool choice = overlays.panel == "choice";
            overlays.panel.clear();
            if (result == "close" && allowed("confirm_retreat")) return "confirm_retreat";
            if (result == "close" || result == "dismiss") { ui(result); return refresh(); }
            if (result == "save_menu" || result == "load_menu") {
                refresh();
                storage(map,result);
                return "observe";
            }
            if (choice) {
                if (allowed(result)) return result;
                ui("dismiss");
                return refresh();
            }
            if (result.starts_with("focus ")) {
                ui("focus");
                focusNext = true;
                return map.IsGroupMode() ? result : "select " + result.substr(6);
            }
            input = result;
            verb = "display";
        }
        if (grouping) {
            if (!regroup(map, input)) return {};
            return refresh();
        }
        if (verb == "wheel") {
            const auto result = wheel(map, input, allowed);
            if (result == WheelResult::Invalid) return {};
            return result == WheelResult::Idle ? "observe" : refresh();
        }
        if (verb == "held" || verb == "cancel_right" || input == "cancel_ranges") {
            // Recovery is not a tutorial release. Losing just the pointer
            // preserves the physical M/A keys, unlike losing window focus.
            const bool cancel = verb != "held";
            if (verb == "cancel_right" && input.starts_with("cancel_right "))
                input = "held 0" + input.substr(13);
            else if (input == "cancel_ranges") input = "held 000";
            if (input.size() != 8 || !input.starts_with("held ") ||
                input.find_first_not_of("01", 5) != std::string::npos) return {};
            const bool right = input[5] == '1';
            const bool move = input[6] == '1';
            const bool attack = input[7] == '1';
            const bool pressedM = move && !moveHeld, releasedRight = rightHeld && !right;
            moveHeld = move;
            rightHeld = right;
            switch (RequestedRangeMode(right, move, attack, map.IsGroupMode())) {
                case TemporaryRangeMode::Move: map.BeginTemporaryUnitRangeViewMode(SpellMap::UNIT_RANGE_MOVE); break;
                case TemporaryRangeMode::Attack: map.BeginTemporaryUnitRangeViewMode(SpellMap::UNIT_RANGE_ATTACK); break;
                case TemporaryRangeMode::None: map.EndTemporaryUnitRangeViewMode(); break;
            }
            if (training && !cancel && (pressedM || releasedRight))
                lessonStep = training->AdvanceTraining(pressedM, releasedRight);
            ui("range");
            return refresh();
        }
        Hit hit;
        const bool modifiedGroup = verb == "group_air" || verb == "group_reserve";
        if (modifiedGroup && !map.IsGroupMode()) return {};
        if (pair && (verb == "click" || modifiedGroup || verb == "hover" || verb == "inspect")) {
            MapXY highlight;
            hit = pointerHit(map, x, y, allowed, verb, &highlight);
            if (SpellSound::desktopSamples && (verb == "hover" || verb == "click")) {
                const auto button = hit.cursor == "button" ? hit.action : "";
                const auto& aux = map.spelldata->sounds->aux_samples;
                auto play = [&](SpellSound* sound) {
                    if (!sound) return;
                    slots.recordSample();
                    SpellSound(*sound).Play();
                };
                if (!button.empty() && button != slots.hudButton) play(aux.btn_hover);
                if (!button.empty() && verb == "click") play(aux.btn_end_turn);
                slots.hudButton = button;
            }
            if (verb == "hover") {
                ui("hover", hit);
                if (preview == highlight) return "observe";
                preview = highlight;
                return refresh(); // original tile diamond and right-hand unit HUD
            }
            if (map.IsGroupMode() && verb != "inspect" && hit.action.empty()) return "observe";
            if (verb == "click" && (hit.action.starts_with("move ") || hit.action.starts_with("object ") ||
                                    hit.action.starts_with("attack ") || hit.action.starts_with("select "))) {
                const auto tile = hit.unit.empty() ? hit.action.substr(hit.action.find(' ')+1) :
                                                    hit.unit.substr(0,hit.unit.rfind(' '));
                if (overlays.choose(map, allowed, tile, x, y)) {
                    preview.Clear();
                    ui("choice");
                    return refresh();
                }
            }
            input = verb == "inspect" ? (hit.unit.empty() ? "" : "inspect") : hit.action;
        }
        const bool hadPreview = preview.IsSelected();
        preview.Clear();
        map.scroller.Move(-1, -1);
        if (input == "inspect" || input == "settings" || input == "roster" || input == "leave") {
            if (!overlays.open(map, input, hit.unit, allowed)) return {};
            ui(input, hit);
            return refresh();
        }
        if (input == "info") {
            ui(input);
            return hadPreview ? refresh() : "observe";
        }
        if (input == "report") {
            std::wstring report = map.spelldata->GetTextLanguage() == SpellLang::CZE ? L"CÍLE MISE\n" : L"MISSION OBJECTIVES\n";
            if (map.events) for (auto* e : map.events->GetEvents()) if (e && e->is_objective)
                report += L"\n" + e->label + (e->is_done && !e->HasPendingActions() ? L" {" : L" |");
            message(map, report);
            return refresh();
        }
        if (input == "map") {
            overview.active = true;
            ui("map");
        } else if (verb == "display") {
            int gamma, shadows, smooth;
            std::istringstream settings(input);
            if (!(settings >> verb >> gamma >> shadows >> smooth) || (settings >> extra) ||
                gamma < 7 || gamma > 20 || (shadows != 0 && shadows != 1) || (smooth != 0 && smooth != 1)) return {};
            auto value = Current();
            value.original_shadows = shadows;
            value.smooth_scaling = smooth;
            Set(value);
            map.SetGamma(gamma / 10.0);
            ui("display");
        } else if (pair && verb == "pan" && x >= -2048 && x <= 2048 && y >= -2048 && y <= 2048)
            map.scroller.PanBy(MapPixel(x, zoom.Percent()), MapPixel(y, zoom.Percent()));
        else if (input == "bars") map.OnHUDswitchUnitHUD();
        else if (input == "layer" && !map.IsGroupMode()) { map.OnHUDswitchAirLand(); selectionJournal = "layer"; }
        else if (input == "range" && !map.IsGroupMode()) map.SetUnitRangeViewMode(SpellMap::UNIT_RANGE_INCREMENT);
        else if (input == "center") center(map);
        else if (input == "zoom_in" || input == "zoom_out") {
            zoomAt(map, LogicalExtent(CanvasWidth) / 2, (LogicalExtent(CanvasHeight) - 80) / 2,
                   input == "zoom_in" ? 1 : -1);
        } else if (input == "next" || input == "unused") {
            auto& units = map.units;
            const auto start = std::find(units.begin(), units.end(), map.GetSelectedUnit()) - units.begin();
            for (size_t i = 1; i <= units.size(); ++i) {
                auto* u = units[(start + i) % units.size()];
                if (!u || !u->unit || u->is_enemy || u->hide || u->isDead() || !u->coor.IsSelected() ||
                    (input == "unused" && !u->GetAP())) continue;
                const auto action = "select " + std::to_string(u->coor.x) + ' ' + std::to_string(u->coor.y) +
                    (u->unit->isAir() ? " air" : " land");
                if (!allowed(action)) continue;
                focusNext = true;
                return action;
            }
            return {};
        } else {
            if (input.starts_with("focus ")) {
                focusNext = true;
                return "select " + input.substr(6);
            }
            if (hadPreview && !allowed(input)) refresh();
            return input;
        }
        return refresh();
    }

    void strategic(const wxImage& canvas) {
        if (!canvas.IsOk()) throw std::runtime_error("no strategic screen");
        const int width = canvas.GetWidth()*CanvasHeight/canvas.GetHeight();
        if (width > CanvasWidth) throw std::runtime_error("invalid strategic canvas");
        auto img = canvas.Scale(width,CanvasHeight,spellcross_display::ResizeQuality());
        pixels.assign(FrameBytes,0);
        for (int y=0;y<CanvasHeight;++y) for (int x=0;x<width;++x) {
            auto* p = img.GetData()+3*(y*width+x);
            auto* dst = pixels.data()+3*(y*CanvasWidth+(CanvasWidth-width)/2+x);
            dst[0]=p[2]; dst[1]=p[1]; dst[2]=p[0];
        }
        if (!slots.replaying) sendFrame(pixels);
    }

    void deploy(SpellMap& map, bool first) {
        strategy.detach();
        placement = true;
        if (slots.replaying) return;
        if (first) {
            preview.Clear();
            pixels.clear();
            nextPick = 0;
            if (map.start.empty()) throw std::runtime_error("empty deployment zone");
            centerOn(map,map.start.front());
        }
        if (first || drawPlacement) render(map);
        drawPlacement = false;
    }

    std::string place(SpellMap& map, const std::string& line, const CanOrder& allowed) {
        if (slots.replaying) return line;
        drawPlacement = true;
        if (line == "end_turn") return allowed("finish") ? "finish" : allowed("auto") ? "auto" : "observe";
        if (line == "next") {
            for (int i=0; i<128; ++i) {
                nextPick = nextPick % 128 + 1;
                auto pick = "pick " + std::to_string(nextPick);
                if (allowed(pick)) return pick;
            }
            return "observe";
        }
        std::istringstream input(line);
        std::string verb;
        int x,y;
        if (!(input >> verb >> x >> y)) return line;
        if (verb == "wheel") {
            const auto result = wheel(map, line, allowed);
            drawPlacement = result == WheelResult::Zoomed;
            return result == WheelResult::Invalid ? "" : "observe";
        }
        if (verb == "pan") {
            map.scroller.PanBy(MapPixel(std::clamp(x,-2048,2048),zoom.Percent()),
                               MapPixel(std::clamp(y,-2048,2048),zoom.Percent()));
            return "observe";
        }
        if (verb != "hover" && verb != "click") return line;
        std::string action;
        if (x>=0 && x<CanvasWidth && y>=0 && y<CanvasHeight) {
            const int lx=ToLogical(x), ly=ToLogical(y);
            if (ly >= map.GetHUDtop(lx)) {
                const auto button = pick(map,x,y,allowed).action;
                if (button == "unused" || button == "next") action = "next";
                if (button == "special") action = "end_turn";
            } else {
                map.scroller.Move(MapPixel(lx,zoom.Percent()),MapPixel(ly,zoom.Percent()));
                const auto tile = map.GetSelection();
                const auto pos = std::to_string(tile.x) + ' ' + std::to_string(tile.y);
                for (auto prefix : {"place ","swap "}) if (allowed(prefix+pos)) action = prefix+pos;
            }
        }
        if (verb == "hover") {
            drawPlacement = false;
            ui("hover",{action,action.empty() ? "pointer" : "move",{}});
            return "observe";
        }
        if (action == "next" || action == "end_turn") return place(map,action,allowed);
        return action.empty() ? "observe" : action;
    }

    void movie(SpellMap& map, const std::string& name) {
        if (!slots.replaying) media.movie(*map.spelldata,name,sendFrame);
    }
    void openingMedia(SpellMap& map, bool intro) {
        LevelData level;
        if (!media.enabled || !LevelLoader().LoadLevelDef("temp/COMMON/LEVEL_01.DEF",level)) return;
        if (intro) for (const auto& clip : level.intro_videos) movie(map,clip);
        for (const auto& mission : level.missions) if (mission.name == "M01_01A") battleMusic = mission.music;
    }
    void begin(SpellMap& map) {
        if (!lesson) openingMedia(map,true);
        mission(map,true);
    }
    void mission(SpellMap& map, bool opening) {
        if (opening) {
            strategy.detach();
            placement = false;
            audible.clear();
            map.m_start_text_pending = false;
            if (slots.replaying) return;
            slots.hudButton.clear();
            media.music(*map.spelldata,battleMusic);
            preview.Clear();
            pixels.clear();
            render(map);
            auto* texts = map.spelldata->texts;
            if (texts && !map.params.start_text.empty()) {
                if (auto* text = texts->GetText(map.params.start_text)) message(map, text->text);
            }
            for (const auto& text : intro) message(map,text);
            intro.clear();
            if (training) lessonStep = training->AdvanceTraining();
        } else if (!slots.replaying) {
            if (map.sounds) map.sounds->StopLoops();
            auto& end = map.m_mission_end_req;
            if (end.text) message(map, end.text->text);
            if (!end.movie_path.empty()) {
                if (SpellSound::desktopSamples) rng::LegacyDraw();
                movie(map,std::filesystem::path(end.movie_path).filename().string());
            }
        }
    }

    // Keep the live map and the last presented surface while paused. A fresh
    // campaign requested during play is opened in a separate candidate child.
    void mainMenu(SpellMap& map, const std::string& line) {
        const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
        if (!menu) {
            paused = !startup;
            startup = false;
            behindMenu = std::move(pixels);
            media.music(*map.spelldata,"MUS00",true);
            // The initially prepared map is just a placeholder behind the
            // menu. None of its load-time draws belong to the player's game.
            if (!paused && slots.live) rng::SeedLegacy(1);
            menu = std::make_unique<MainMenu>();
            menuRow = -1;
            strategic(menu->draw(menuRow));
            ui("menu");
            return;
        }
        std::istringstream parser(line);
        std::string verb;
        int x, y;
        constexpr int width = 640*CanvasHeight/480, left = (CanvasWidth-width)/2;
        int row = -1;
        if ((parser >> verb >> x >> y) && x >= left && x < left+width && y >= 0 && y < CanvasHeight)
            row = menu->hit((x-left)*640/width,y*480/CanvasHeight);
        // A click can arrive before AppKit's coalesced hover. Entering a
        // different row and activating it are distinct Windows sound events.
        auto pip = [&] {
            auto* sample = map.spelldata->sounds->GetSample("1-PIP1");
            if (!sample) return;
            if (slots.live) slots.presentationDraw();
            media.effect(*map.spelldata,nullptr,sample);
        };
        if ((verb == "click" || verb == "hover") && menuRow != row) {
            if (row >= 0) pip();
            menuRow = row;
            strategic(menu->draw(row));
        }
        if (row >= 0 && verb == "click") pip();
        if (verb == "hover") {
            ui("hover", {"", row >= 0 ? "button" : "pointer", {}});
            return;
        }
        if (line == "accept") row = menuRow < 0 ? (paused ? 1 : 0) : menuRow;
        else if (line == "dismiss" && paused) row = 1;
        else if (verb != "click") row = -1;
        if (menu->tutorial || (!cz && row == 3)) {
            if (menu->tutorial && line != "dismiss" && row >= 0) {
                if (!paused || message(map,L"Start training? Unsaved progress will be lost.",true)) {
                    ui("new_game",{"TUT0"+std::to_string(row+1),"pointer",{}});
                    return;
                }
            } else if (!menu->tutorial || line == "dismiss") menu->tutorial = !menu->tutorial;
            menuRow = -1;
            strategic(menu->draw(-1));
            ui("menu");
            return;
        }
        if (row == 0 && (paused || slots.live)) {
            if (!paused || message(map, cz ? L"Zahájit novou hru? Neuložený postup bude ztracen." :
                                             L"Start a new game? Unsaved progress will be lost.", true)) {
                ui("new_game");
                return;
            }
            sendFrame(pixels);
        } else if (row == 0 || (row == 1 && paused)) {
            menu.reset();
            pixels = std::move(behindMenu);
            if (!paused) begin(map);
            else media.resume(*map.spelldata);
            sendFrame(pixels);
            ui("back");
            return;
        } else if (row == 1 || row == 2) {
            int latest = row == 1 ? slots.latest() : -1;
            storage(map,latest < 0 ? "load_menu" : "restore " + std::to_string(latest));
            return;
        } else if (row == (cz ? 5 : 6)) {
            if (!paused || message(map, cz ? L"Ukončit hru bez uložení?" : L"Quit without saving?", true)) {
                ui("close");
                return;
            }
            sendFrame(pixels);
        } else if (row == (cz ? 3 : 4) || row == (cz ? 4 : 5)) {
            if (SpellSound::desktopSamples) slots.presentationDraw();
            movie(map,row == (cz ? 3 : 4) ? spellcross_menu_video::Credits(cz) : spellcross_menu_video::Intro(cz));
            sendFrame(pixels);
        }
        ui("menu");
    }

    void slotScreen(SpellMap& map) const {
        auto copy = pixels;
        const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
        RetailPanel panel(map, 360, 232);
        panel.frame();
        panel.label(20,15,320,18,writing ? (cz ? L"ULOŽIT HRU" : L"SAVE GAME") : (cz ? L"NAHRÁT HRU" : L"LOAD GAME"),229);
        for (int n=0; n<=4; ++n) {
            const bool exists = slots.available(n);
            auto label = n ? std::to_wstring(n) : L"Auto";
            label += L"   -   ";
            if (n == confirm) label += cz ? L"Přepsat? Klikněte znovu" : L"Overwrite? Click again";
            else if (!exists) label += cz ? L"Volné" : L"Empty";
            else label += slots.description(n);
            panel.label(15,42+30*n,330,24,label,n==confirm ? 253 : (writing ? n!=0 : exists) ? 232 : 215);
        }
        panel.label(15,194,330,20,L"[ Esc ]");
        panel.blit(copy,275,152,1.5);
        sendFrame(copy);
    }
    bool storage(SpellMap& map, const std::string& line) {
        std::string verb, extra;
        int x=0,y=0,n=-1;
        std::istringstream input(line);
        input >> verb;
        if (lesson && (line=="save_menu" || verb=="store")) {
            message(map,L"Training missions do not use campaign saves.");
            sendFrame(pixels);
            ui("dismiss");
            return true;
        }
        if (slotPanel) {
            if (verb=="click" && (input>>x>>y) && x>=297 && x<793 && y>=215 && y<440)
                n=(y-215)/45;
            if (n<0 || (writing ? !n : !slots.available(n))) {
                if (line=="dismiss" || (verb=="click" && x>=297 && x<793 && y>=443 && y<473)) {
                    slotPanel=false;
                    sendFrame(pixels);
                    ui("dismiss");
                } else ui("slots");
                return true;
            }
            if (writing && slots.available(n) && confirm!=n) {
                confirm=n;
                slotScreen(map);
                ui("slots");
                return true;
            }
            slotPanel=false;
            sendFrame(pixels);
        } else if (verb=="write_slot" && strategy.active() && (input>>n) && n>=1 && n<=4) {
            writing=true;
            if (slots.available(n)) {
                slotPanel=true;
                confirm=n;
                slotScreen(map);
                ui("slots");
                return true;
            }
        } else if (line=="save_menu" || line=="load_menu") {
            slotPanel=true;
            writing=line=="save_menu";
            confirm=-1;
            slotScreen(map);
            ui("slots");
            return true;
        } else {
            if ((verb!="store" && verb!="restore") || !(input>>n) || (input>>extra) || n<0 || n>4 ||
                (verb=="store" && !n)) return false;
            writing=verb=="store";
        }
        auto result = writing ? (slots.save(n) ? "saved" : "save_failed") : (slots.available(n) ? "restore" : "load_failed");
        if (strategy.active() && !menu && writing) strategic(strategy.draw());
        ui(result,{std::to_string(n),"pointer",{}});
        return true;
    }
};
}

int RunDesktop(const std::vector<std::wstring>& args) {
    if (!std::setlocale(LC_CTYPE, "en_US.UTF-8")) throw std::runtime_error("UTF-8 character locale unavailable");
    Viewport view;
    namespace fs = std::filesystem;
    CampaignSave campaign;
    campaign.seed = args[5];
    campaign.mode = args[7];
    auto& slots = view.slots;
    slots.start(campaign);
    auto replayArgs = args;
    replayArgs[7] = campaign.mode; // restored slots override the new-game preference
    campaign.progress.stopMarch = [&](unsigned elapsed) {
        // Reloaded dispatches movement on a 10 ms timer. Do not execute a
        // burst of four tile steps before accepting the next keyboard event.
        if (!slots.replaying && !view.fastCheck) {
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
            view.next = Clock::now(); // this tick was already paced
        }
        return slots.stopMarch(elapsed);
    };
    view.startup = slots.retail && !slots.replaying;
    const char* training = std::getenv("SC_LESSON");
    const std::string mission = training ? training : "M01_01A";
    if (training && (!std::getenv("SC_ENGLISH") || mission.size()!=5 || !mission.starts_with("TUT0") ||
                     mission.back()<'1' || mission.back()>'4' || slots.replaying)) return 2;
    view.lesson = training != nullptr;
    if (view.lesson) slots.writable = false;
    rng::SetRetailStream(slots.live);
    if (slots.retail) campaign.progress.newGame = [mission,&slots](SpellMap& map) {
        if (slots.live) {
            rng::SeedLegacy(slots.initial);
            // MainFrame opens the chapter movie before LoadMapFromDefPath.
            // Its single audio sample uses MODE_RAND even if later skipped.
            LevelData level;
            if (SpellSound::desktopSamples && mission == "M01_01A" &&
                LevelLoader().LoadLevelDef("temp/COMMON/LEVEL_01.DEF",level) &&
                !level.intro_video.empty() && level.intro_video != "none") rng::LegacyDraw();
        }
        auto path = fs::absolute("temp/COMMON/" + mission + ".DEF").wstring();
        if (map.Load(path, map.spelldata)) throw std::runtime_error("cannot start " + mission + ": " + map.GetLastError());
        map.SetGamma(Current().gamma);
        MainFrame controller(&map,map.spelldata);
        controller.StartTacticalGame();
        if (map.unit_view->WaitIdle() || !map.RefreshSelectedMovePreview())
            throw std::runtime_error("cannot prepare opening mission");
        map.m_start_text_pending = false;
    };
    if (slots.replaying) {
        std::string first;
        if (!std::getline(std::cin,first) || first != "observe") return 2;
    }
    const auto aux = fs::absolute(args[3]);
    const auto retail = fs::absolute(args[1]);
    if (slots.live && slots.samples && !fs::is_regular_file(retail/"SAMPLES.FS"))
        throw std::runtime_error("retail sample archive missing");
    campaign.progress.desktopSamples = slots.samples && fs::is_regular_file(retail/"SAMPLES.FS");
    SpellSound::desktopSamples = slots.live && campaign.progress.desktopSamples;
    return RunTacticalReplay(replayArgs, [&](SpellMap& map, unsigned) {
        view.render(map);
    }, [&](SpellMap& map, const ReplayAdvance& advance) {
        if (std::getenv("SC_ENGLISH") && map.spelldata->GetTextLanguage() != SpellLang::ENG)
            throw std::runtime_error("expected English retail data");
        view.media.start(retail);
        fs::create_directory("data");
        for (auto file : {"C_NAMES.DEF", "units.json"}) fs::copy_file(aux/file,fs::path("data")/file);
        fs::create_directory("locales");
        for (auto file : {"cs.lang", "en.lang"}) fs::copy_file(aux.parent_path()/"locales"/file,fs::path("locales")/file);
        map.SetMessageInterface([&](SpellTextRec* text, bool question, std::function<void(bool)> done) {
            if (slots.replaying && question) throw std::runtime_error("unexpected saved prompt");
            if (SpellSound::desktopSamples && text && text->audio) rng::LegacyDraw();
            if (view.startup && !question && text) view.intro.push_back(text->text);
            const bool answer = !slots.replaying && !view.startup && text && view.message(map, text->text, question);
            if (done) done(answer);
        }, [] { return false; });
        // Resolve initial sight triggers before accepting orders. The Czech
        // opener has no T01_01A.S; its first text is a SeePlace event.
        if (slots.retail && !campaign.progress.resume) {
            if (slots.live) {
                // map_tick.cpp schedules its first delay even without samples.
                const int delay = (rng::LegacyDraw() % 20) * 1000;
                if (!slots.replaying) slots.ambientMs = delay;
            }
            advance(ReplayAction::Unit);
        }
        DesktopChannel driver;
        std::unique_ptr<MainFrame> guide;
        if (mission == "TUT01") {
            guide = std::make_unique<MainFrame>(&map,map.spelldata);
            view.training = guide.get();
            guide->trainingMessage = [&](const std::wstring& text) {
                // The modal consumes key-ups. Reset both endpoints before
                // blocking, without fabricating a tutorial button release.
                view.moveHeld = view.rightHeld = false;
                map.EndTemporaryUnitRangeViewMode();
                view.message(map,text);
                view.sendFrame(view.pixels);
            };
            guide->trainingCenter = [&](MapXY tile) { view.centerOn(map,tile); view.render(map); };
            driver.training = [&] { view.lessonStep = guide->AdvanceTraining(); };
        }
        auto enableEffects = [&] {
            if (!view.media.enabled) return;
            SpellSound::desktopAudio = [&](SpellSound* owner, SpellSample* sample, double left, double right) {
                return view.media.effect(*map.spelldata,owner,sample,left,right);
            };
            SpellSound::desktopPan = [&](SpellSound* owner, double left, double right) {
                MacAudio::pan(owner,map.spelldata->sounds->channels->GetVolume()*std::max(left,right),right-left);
            };
        };
        if (!slots.replaying) enableEffects();
        bool stable = false, awaitingActivation = false;
        driver.input = [&](std::string& line) {
            for (;;) {
                const auto waiting = Clock::now();
                if (!slots.input(line)) return false;
                if (slots.replaying || !view.overlays.panel.empty() || view.overview.active) return true;
                // A candidate child must stay silent until the old child has exited.
                if (view.startup && line == "prepare") {
                    if (!view.lesson) (void)MainMenu().draw(-1);
                    replyToPlayer(R"({"phase":"ready"})",true);
                    continue;
                }
                if (awaitingActivation) {
                    awaitingActivation = false;
                    enableEffects();
                    if (!view.strategy.active() && !campaign.progress.resume) view.openingMedia(map,false);
                    view.media.music(*map.spelldata,view.strategy.active() ? view.strategy.music() : view.battleMusic);
                    if (line == "activate") { slots.pending.clear(); replyToPlayer(slots.state,true); continue; }
                }
                if (view.startup && line == "begin") {
                    view.startup = false;
                    view.begin(map);
                    view.sendFrame(view.pixels);
                    view.ui("back");
                    slots.pending.clear();
                    line = "observe";
                    return true;
                }
                if (stable && slots.live && !view.strategy.active() && !view.menu && !view.slotPanel && !view.placement) {
                    view.updateLoops(map);
                    if (!view.media.offline) view.ambience(map,
                        std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now()-waiting).count());
                }
                if (stable && view.strategy.active() && !view.menu && !view.slotPanel) {
                    const bool hover = line.starts_with("hover ");
                    line = view.strategy.input(line);
                    if (line == "redraw") { view.strategic(view.strategy.draw()); line = "observe"; }
                    if (hover) view.ui("hover",{"",view.strategy.hot() ? "button" : "pointer",{}});
                    slots.pending = line;
                }
                if (!view.slotPanel && (view.startup || view.menu || (stable && line == "menu"))) {
                    view.mainMenu(map,line);
                    if (slots.state.empty()) { line = "observe"; return true; }
                } else if ((!stable && !view.menu) || !view.storage(map,line)) return true;
                slots.pending.clear();
                replyToPlayer(slots.state,true);
            }
        };
        driver.output = [&](const std::string& state, bool ok) {
            if (state.starts_with(R"({"phase":"movie")") || state.starts_with(R"({"phase":"ready")")) return true;
            if (state.starts_with(R"({"phase":"message")")) { stable=false; return true; }
            const bool loading = slots.replaying;
            if (!slots.settled(state,ok)) return false;
            const bool tactical = state.starts_with(R"({"phase":"player")");
            stable = tactical || state.starts_with(R"({"phase":"strategy")");
            if (loading) {
                awaitingActivation = true;
                if (tactical) {
                    view.pixels.clear();
                    view.render(map);
                    view.updateLoops(map,true); // resuming isn't a fresh sample selection
                }
                else { ExportCursors(map.spelldata->gres); view.sendFrame(view.pixels); }
                view.ui("loaded");
            }
            return true;
        };
        driver.tactical = [&](const std::string& line, const CanOrder& allowed) {
            view.selectionJournal.clear();
            auto order = view.translate(map,advance,line,allowed);
            driver.resolvedMarch = slots.replaying || line.starts_with("click ") || line.starts_with("group_reserve ");
            driver.selectionChanged = !view.selectionJournal.empty();
            slots.pending = driver.selectionChanged ? view.selectionJournal : order;
            return order;
        };
        driver.movie = [&](const std::string& clip) {
            // Launch orders replay the controller's authored clips even
            // when the candidate child suppresses their presentation.
            if (SpellSound::desktopSamples) rng::LegacyDraw();
            view.movie(map,clip);
        };
        driver.music = [&](const std::string& alias) { view.battleMusic = alias; };
        driver.ending = [&](bool won) {
            if (won) {
                const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
                for (auto clip : spellcross_menu_video::Victory(cz)) view.movie(map,clip);
            } else view.movie(map,spellcross_menu_video::Defeat());
        };
        driver.mission = [&](SpellMap& battle, bool opening) { view.mission(battle,opening); };
        driver.checkpoint = [&](bool ready) { slots.strategy(ready); };
        driver.dialog = [&](const std::wstring& text, bool question) {
            if (slots.replaying) throw std::runtime_error("prompt while restoring settled checkpoint");
            // A negative counterattack answer immediately surrenders the sector.
            return view.message(map,text,question,question);
        };
        driver.strategy = [&](StrategicLevelFrame& frame) {
            view.strategy.attach(frame,slots);
            view.strategic(view.strategy.draw());
            view.focusNext = true;
            const auto notifications = view.strategy.notifications();
            if (!slots.replaying) {
                view.media.music(*map.spelldata,view.strategy.music());
                for (const auto& text : notifications) view.message(map,text);
                if (!notifications.empty()) view.sendFrame(view.pixels);
                view.ui("strategy");
            }
        };
        driver.deployment = [&](SpellMap& battle, bool first) { view.deploy(battle,first); };
        driver.place = [&](const std::string& line, const CanOrder& allowed) {
            return slots.pending = view.place(map,line,allowed);
        };
        desktopChannel = &driver;
        struct Reset { ~Reset(){ SpellSound::desktopPan={}; SpellSound::desktopAudio={}; desktopChannel=nullptr; } } reset;
        if (view.lesson) PlayBattle(map,advance,false);
        else PlayCampaign(map,advance,campaign,false);
    }, &campaign.progress);
}
