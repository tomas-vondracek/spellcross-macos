// Player-controlled viewport for the private Cocoa app. Screen input is
// converted to ordinary orders *before* PlayBattle checks their legality.
#include "canvas.h"
#include "../player.h"
#include "map.h"
#include "display_settings.h"
#include "tactical_zoom.h"
#include <chrono>
#include <iostream>
#include <sstream>
#include <thread>

namespace {
using namespace spellcross_display;
using namespace spellcross_tactical;
using Clock = std::chrono::steady_clock;

struct Viewport {
    Zoom zoom;
    Clock::time_point next{};
    bool focusNext = false;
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
        if (pixels.empty()) map.SetRender(true, true, true, true, true, true, false, false, false, false);
        if (pixels.empty() || focusNext) center(map);
        focusNext = false;
        map.scroller.Move(-1, -1);
        std::this_thread::sleep_until(next);
        next = Clock::now() + std::chrono::milliseconds(32);
        if (map.Render(pixels, CanvasWidth, CanvasHeight, zoom.Percent(), Current().scale_percent) ||
            pixels.size() != FrameBytes) throw std::runtime_error("cannot render battlefield");
        for (size_t i = 0; i < pixels.size(); i += 3) std::swap(pixels[i], pixels[i + 2]);
        std::cout << "RGB\n";
        std::cout.write(reinterpret_cast<const char*>(pixels.data()), pixels.size()).flush();
        if (!std::cout) throw std::runtime_error("window closed");
    }

    std::string click(SpellMap& map, int x, int y) const {
        if (x < 0 || x >= CanvasWidth || y < 0 || y >= CanvasHeight) return {};
        x = ToLogical(x);
        y = ToLogical(y);
        if (y >= map.GetHUDtop(x)) {
            // RenderHUD's button origins, relative to the original LISTA panel.
            const auto& graphics = map.spelldata->gres;
            x -= (LogicalExtent(CanvasWidth) - graphics.wm_hud->x_size) / 2;
            y -= LogicalExtent(CanvasHeight) - graphics.wm_hud->y_size;
            const auto* button = graphics.wm_btn_idle;
            const auto hit = [&](int left, int top) {
                return x >= left && y >= top && x < left + button->x_size + button->x_ofs &&
                       y < top + button->y_size + button->y_ofs;
            };
            if (hit(534, 29)) return "end_turn";
            if (hit(354, 26)) return "heal";
            if (hit(282, 26)) return "next";
            if (hit(246, 26)) return "unused";
            if (hit(485, 29)) return "center";
            return {};
        }
        auto& camera = map.scroller;
        camera.Move(MapPixel(x, zoom.Percent()), MapPixel(y, zoom.Percent()));
        auto tile = map.GetSelection();
        auto* unit = map.GetCursorUnit();
        camera.Move(-1, -1);
        map.GetSelection();
        if (!tile.IsSelected()) return {};
        const auto pos = std::to_string(tile.x) + ' ' + std::to_string(tile.y);
        if (!unit) return "move " + pos;
        return (unit->is_enemy ? "attack " : "select ") + pos + (unit->unit->isAir() ? " air" : " land");
    }

    std::string translate(SpellMap& map, const ReplayAdvance& advance, std::string input) {
        focusNext = false;
        std::istringstream parser(input);
        std::string verb, extra;
        int x, y;
        if ((parser >> verb >> x >> y) && !(parser >> extra)) {
            if (verb == "click") input = click(map, x, y);
            if (verb == "pan" && x >= -2048 && x <= 2048 && y >= -2048 && y <= 2048) {
                map.scroller.PanBy(MapPixel(x, zoom.Percent()), MapPixel(y, zoom.Percent()));
                advance(ReplayAction::Refresh);
                return "observe";
            }
        }
        if (input == "range") map.SetUnitRangeViewMode(SpellMap::UNIT_RANGE_INCREMENT);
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
                focusNext = true;
                return "select " + std::to_string(u->coor.x) + ' ' + std::to_string(u->coor.y) +
                    (u->unit->isAir() ? " air" : " land");
            }
            return {};
        } else return input;
        advance(ReplayAction::Refresh);
        return "observe";
    }
};
}

int RunDesktop(const std::vector<std::wstring>& args) {
    Viewport view;
    return RunTacticalReplay(args, [&](SpellMap& map, unsigned) { view.render(map); },
        [&](SpellMap& map, const ReplayAdvance& advance) {
            PlayBattle(map, advance, false, {}, [&](const std::string& line) {
                return view.translate(map, advance, line);
            });
        });
}
