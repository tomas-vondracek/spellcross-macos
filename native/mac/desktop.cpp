// Player-controlled viewport for the private Cocoa app. Screen input is
// converted to ordinary orders *before* PlayBattle checks their legality.
#include "canvas.h"
#include "../player.h"
#include "map.h"
#include "cursors.h"
#include "overview.h"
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
    Clock::time_point next{};
    bool focusNext = false;
    std::string preview;
    std::vector<uint8_t> pixels;

    void center(SpellMap& map) const {
        auto* unit = map.GetSelectedUnit();
        if (!unit || unit->is_enemy || unit->isDead() || !unit->coor.IsSelected()) return;
        auto& camera = map.scroller;
        const int w = MapExtent(LogicalExtent(CanvasWidth), zoom.Percent());
        const int h = MapExtent(LogicalExtent(CanvasHeight), zoom.Percent());
        camera.SetSurface(w, h);
        camera.SetPos(0, 0);
        if (map.RenderPrepare()) throw std::runtime_error("cannot position camera");
        const auto [x, y] = map.GetSurfPos(unit->coor);
        camera.SetPos(x + 40 - w / 2, y + 24 - MapExtent(LogicalExtent(CanvasHeight) - 80, zoom.Percent()) / 2);
    }

    void render(SpellMap& map) {
        if (pixels.empty()) {
            ExportCursors(map.spelldata->gres);
            map.SetRender(true, true, true, true, true, true, false, false, false, false);
        }
        if (pixels.empty() || focusNext) center(map);
        focusNext = false;
        if (preview.empty()) map.scroller.Move(-1, -1);
        std::this_thread::sleep_until(next);
        next = Clock::now() + std::chrono::milliseconds(32);
        if (overview.active) overview.render(map, pixels, zoom.Percent());
        else if (map.Render(pixels, CanvasWidth, CanvasHeight, zoom.Percent(), Current().scale_percent))
            throw std::runtime_error("cannot render battlefield");
        if (pixels.size() != FrameBytes) throw std::runtime_error("wrong frame size");
        for (size_t i = 0; i < pixels.size(); i += 3) std::swap(pixels[i], pixels[i + 2]);
        std::cout << "RGB\n";
        std::cout.write(reinterpret_cast<const char*>(pixels.data()), pixels.size()).flush();
        if (!std::cout) throw std::runtime_error("window closed");
    }

    Hit pick(SpellMap& map, int x, int y, const CanOrder& allowed) const {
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
                {246,26,"unused"}, {282,26,"next"}, {354,26,"heal"},
                {413,29,"map"}, {449,29,"layer"}, {485,29,"roster"}, {534,29,"end_turn"},
                {413,63,"bars"}, {449,63,"info"}, {485,63,"settings"}, {534,63,"leave"}
            };
            for (auto [left, top, action] : controls) {
                if (x >= left && y >= top && x < left + button->x_size + button->x_ofs &&
                    y < top + button->y_size + button->y_ofs)
                    return {action, std::string_view(action) == "heal" && !allowed(action) ? "pointer" : "button", {}};
            }
            return {};
        }
        map.scroller.Move(MapPixel(x, zoom.Percent()), MapPixel(y, zoom.Percent()));
        const auto tile = map.GetSelection();
        if (!tile.IsSelected()) return {};
        const auto pos = std::to_string(tile.x) + ' ' + std::to_string(tile.y);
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
        const auto move = "move " + pos;
        return allowed(move) ? Hit{move, "move", {}} : Hit{};
    }

    // Separate presentation metadata from the canonical simulation reply.
    void ui(const std::string& panel, const Hit& hit = {}) const {
        const auto& settings = Current();
        std::cout << "{\"desktop\":{\"panel\":" << jsonString(panel) << ",\"cursor\":" << jsonString(hit.cursor)
                  << ",\"unit\":" << jsonString(hit.unit) << ",\"action\":" << jsonString(hit.action)
                  << ",\"gamma\":" << int(settings.gamma * 10 + 0.5) << ",\"shadows\":" << int(settings.original_shadows)
                  << ",\"smooth\":" << int(settings.smooth_scaling) << "}}\n";
    }

    std::string translate(SpellMap& map, const ReplayAdvance& advance, std::string input, const CanOrder& allowed) {
        focusNext = false;
        std::istringstream parser(input);
        std::string verb, extra;
        int x = 0, y = 0;
        const bool pair = (parser >> verb >> x >> y) && !(parser >> extra);
        const auto refresh = [&] { advance(ReplayAction::Refresh); return "observe"; };
        if (overview.active) {
            if (pair && verb == "click" && overview.contains(x, y)) overview.jump(map.scroller, x, y, zoom.Percent());
            else if (input != "map" && input != "dismiss") return {};
            overview.active = false;
            ui("back");
            return refresh();
        }
        Hit hit;
        if (pair && (verb == "click" || verb == "hover" || verb == "inspect")) {
            hit = pick(map, x, y, allowed);
            // Tall sprites extend above their tiles. Allow inspection of the
            // upper body, but never expand an attack hit box onto another tile.
            if (x >= 0 && x < CanvasWidth && y >= 0 && y < CanvasHeight && hit.unit.empty() &&
                (hit.action.empty() || verb == "inspect") && ToLogical(y) < map.GetHUDtop(ToLogical(x))) {
                const int below = y + ToDevice(20 * zoom.Percent() / 100);
                auto lower = pick(map, x, below, allowed);
                if (!lower.unit.empty()) {
                    hit = {"inspect", "info", lower.unit};
                    y = below;
                }
            }
            if (verb == "hover") {
                ui("hover", hit);
                if (hit.unit == preview) return "observe";
                preview = hit.unit;
                return refresh(); // original right-hand HUD follows the visible unit
            }
            input = verb == "inspect" ? (hit.unit.empty() ? "" : "inspect") : hit.action;
        }
        const bool hadPreview = !preview.empty();
        preview.clear();
        map.scroller.Move(-1, -1);
        if (input == "inspect" && !hit.unit.empty()) {
            preview = hit.unit;
            // Restore the hit after clearing the previous pointer.
            map.scroller.Move(MapPixel(ToLogical(x), zoom.Percent()), MapPixel(ToLogical(y), zoom.Percent()));
            ui("inspect", hit);
            return refresh();
        }
        if (input == "settings" || input == "info" || input == "roster" || input == "leave") {
            ui(input);
            return hadPreview ? refresh() : "observe";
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
        else if (input == "layer") map.OnHUDswitchAirLand();
        else if (input == "range") map.SetUnitRangeViewMode(SpellMap::UNIT_RANGE_INCREMENT);
        else if (input == "center") center(map);
        else if (input == "zoom_in" || input == "zoom_out") {
            const int old = zoom.Percent();
            zoom.Wheel(input == "zoom_in" ? 1 : -1, 1);
            const auto [sx, sy] = map.scroller.GetScroll();
            map.scroller.SetPos(AnchoredScroll(sx, LogicalExtent(CanvasWidth) / 2, old, zoom.Percent()),
                                AnchoredScroll(sy, (LogicalExtent(CanvasHeight) - 80) / 2, old, zoom.Percent()));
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
};
}

int RunDesktop(const std::vector<std::wstring>& args) {
    Viewport view;
    return RunTacticalReplay(args, [&](SpellMap& map, unsigned) { view.render(map); },
        [&](SpellMap& map, const ReplayAdvance& advance) {
            PlayBattle(map, advance, false, {}, [&](const std::string& line, const CanOrder& allowed) {
                return view.translate(map, advance, line, allowed);
            });
        });
}
