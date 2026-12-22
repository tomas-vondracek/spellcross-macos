// Deterministic offscreen views of an idle tactical turn. Called inside the
// fresh replay scratch directory; no wxApp, Cocoa window or desktop capture.
#include "map.h"
#include "display_settings.h"
#include "tactical_zoom.h"
#include <png.h>
#include <fstream>
#include <stdexcept>

namespace {
// Canvas inside the pinned Wine window, excluding the menu and status bar.
constexpr int width = 1090, height = 652;

void writePng(const std::string& path, const std::vector<uint8_t>& bgr) {
    png_image image{};
    image.version = PNG_IMAGE_VERSION;
    image.width = width;
    image.height = height;
    image.format = PNG_FORMAT_BGR;
    if (bgr.size() != width * height * 3 ||
        !png_image_write_to_file(&image, path.c_str(), 0, bgr.data(), 0, nullptr))
        throw std::runtime_error("cannot write " + path + ": " + image.message);
}
}

void RenderReplayFrames(SpellMap& map, unsigned tick) {
    using namespace spellcross_tactical;
    using namespace spellcross_display;
    auto* unit = map.GetSelectedUnit();
    if (!unit || unit->is_enemy || unit->isDead())
        throw std::runtime_error("expected a selected player unit");
    map.SetRender(true, true, true, true, true, true, false, false, false, false);
    auto& camera = map.scroller;
    camera.SetSurface(LogicalExtent(width), LogicalExtent(height));
    camera.SetPos(0, 0);
    if (map.RenderPrepare()) throw std::runtime_error("camera setup failed");
    const auto [left, top] = map.GetSurfPos(unit->coor);
    const int cx = left + 40, cy = top + 24;
    std::ofstream log("frames.tsv", std::ios::app);
    log.exceptions(std::ios::failbit | std::ios::badbit);
    if (!tick) log << "tick\tview\tzoom\tscroll_x\tscroll_y\tpixel_x\tpixel_y\ttile_x\ttile_y\n";
    auto view = [&](const char* name, int zoom, int x, int y) {
        camera.SetPos(x, y);
        camera.Move(-1, -1);
        std::vector<uint8_t> pixels;
        if (map.Render(pixels, width, height, zoom, Current().scale_percent))
            throw std::runtime_error(std::string("render failed: ") + name);
        const auto [sx, sy] = camera.GetScroll();
        const int px = ToDevice(((cx - sx) * zoom + 99) / 100);
        const int py = ToDevice(((cy - sy) * zoom + 99) / 100);
        if (px < 0 || px >= width || py < 0 || py >= height || ToLogical(py) >= map.GetHUDtop(ToLogical(px)))
            throw std::runtime_error("unit center outside playable viewport");
        camera.Move(MapPixel(ToLogical(px), zoom), MapPixel(ToLogical(py), zoom));
        auto hit = map.GetSelection();
        if (hit != unit->coor || map.GetCursorUnit() != unit)
            throw std::runtime_error("screen-to-tile round trip failed");
        writePng(std::string(name) + ".png", pixels);
        log << tick << '\t' << name << '\t' << zoom << '\t' << sx << '\t' << sy << '\t'
            << px << '\t' << py << '\t' << hit.x << '\t' << hit.y << std::endl;
        camera.Move(-1, -1);
        map.GetSelection();
    };
    const int x = cx - LogicalExtent(width) / 2, y = cy - LogicalExtent(height) / 2;
    if (!tick) {
        view("pan", 100, left, top);
        view("zoom", 150, cx - MapExtent(LogicalExtent(width), 150) / 2,
             cy - MapExtent(LogicalExtent(height), 150) / 2);
        // Negative control: the same camera must show a change when the
        // engine suppresses original sprite shadows, without changing the HUD.
        const auto original = Current();
        auto control = original;
        control.original_shadows = false;
        Set(control);
        view("no-shadows", 100, x, y);
        Set(original);
    }
    view(tick ? "after" : "before", 100, x, y);
}
