#pragma once
#include "canvas.h"
#include "frame.h"
#include "map.h"
#include "display_settings.h"
#include "tactical_zoom.h"
#include "tactical_navigation_rules.h"

// Like the original minimap, sample the actual battlefield with the HUD off.
// Tile the render so neither a huge bitmap nor a relaxed render limit is needed.
class Overview {
    int left = 0, top = 0, width = 0, height = 0;
    int worldWidth = 0, worldHeight = 0;
    int xAt(int x) const { return left + x * width / worldWidth; }
    int yAt(int y) const { return top + y * height / worldHeight; }
public:
    bool active = false;

    bool contains(int x, int y) const {
        return x >= left && x < left + width && y >= top && y < top + height;
    }

    void jump(TScroll& camera, int x, int y, int zoom) const {
        const auto [w, h] = camera.GetSurface();
        const int panel = spellcross_tactical::MapExtent(80, zoom);
        camera.SetPos((x - left) * worldWidth / width - w / 2,
                      (y - top) * worldHeight / height - (h - panel) / 2);
    }

    void render(SpellMap& map, std::vector<uint8_t>& bgr, int zoom) {
        using namespace spellcross_display;
        using namespace spellcross_tactical;
        const auto saved = map.scroller;
        const auto [sx, sy] = map.scroller.GetScroll();
        const auto [sw, sh] = map.scroller.GetSurface();
        std::tie(worldWidth, worldHeight) = map.GetMapSurfaceSize();
        const double scale = std::min(double(CanvasWidth - 32) / worldWidth, double(CanvasHeight - 32) / worldHeight);
        width = int(worldWidth * scale);
        height = int(worldHeight * scale);
        left = (CanvasWidth - width) / 2;
        top = (CanvasHeight - height) / 2;
        bgr.assign(FrameBytes, 20);
        const int hud = map.SetHUDstate(false);
        constexpr int sampleZoom = 50;
        const int dx = MapExtent(LogicalExtent(CanvasWidth), sampleZoom);
        const int dy = MapExtent(LogicalExtent(CanvasHeight), sampleZoom);
        std::vector<uint8_t> tile;
        for (int y = 0; y < worldHeight; y += dy) {
            for (int x = 0; x < worldWidth; x += dx) {
                map.scroller.SetPos(x, y);
                map.scroller.Move(-1, -1);
                if (map.Render(tile, CanvasWidth, CanvasHeight, sampleZoom, Current().scale_percent))
                    throw std::runtime_error("overview render failed");
                // The last tile is clamped to the map edge and overlaps its neighbour.
                const auto [ox, oy] = map.scroller.GetScroll();
                for (int j = yAt(y); j < yAt(std::min(y + dy, worldHeight)); ++j) {
                    const int py = std::clamp(ToDevice(((j - top) * worldHeight / height - oy) / 2), 0, CanvasHeight - 1);
                    for (int i = xAt(x); i < xAt(std::min(x + dx, worldWidth)); ++i) {
                        const int px = std::clamp(ToDevice(((i - left) * worldWidth / width - ox) / 2), 0, CanvasWidth - 1);
                        std::copy_n(&tile[(py * CanvasWidth + px) * 3], 3, &bgr[(j * CanvasWidth + i) * 3]);
                    }
                }
            }
        }
        auto dot = [&](int x, int y, uint8_t red, uint8_t green, uint8_t blue) {
            if (x < 0 || y < 0 || x >= CanvasWidth || y >= CanvasHeight) return;
            auto* p = &bgr[(y * CanvasWidth + x) * 3];
            p[0] = blue; p[1] = green; p[2] = red;
        };
        auto box = [&](int x1, int y1, int x2, int y2, uint8_t value) {
            for (int x = x1; x <= x2; ++x) {
                dot(x, y1, value, value, value); dot(x, y2, value, value, value);
            }
            for (int y = y1; y <= y2; ++y) {
                dot(x1, y, value, value, value); dot(x2, y, value, value, value);
            }
        };
        RetailPanel border(map, width+20, height+20);
        border.frame(false);
        border.blit(bgr, left-10, top-10);
        box(xAt(sx), yAt(sy), xAt(sx + sw), yAt(sy + sh - MapExtent(80, zoom)), 255);
        map.scroller.SetPos(0, 0);
        if (map.RenderPrepare()) throw std::runtime_error("overview position failed");
        for (auto* u : map.units) {
            if (!u || !u->unit || u->hide || u->isDead() || u->coor.x < 0 || u->coor.x >= map.x_size ||
                u->coor.y < 0 || u->coor.y >= map.y_size) continue;
            if (u->is_enemy && !CanTargetVisibleOpponent(false, u->hide, u->is_visible,
                    map.unit_view->view.at(map.ConvXY(u->coor)))) continue;
            const auto [x, y] = map.GetSurfPos(u->coor);
            for (int j = -2; j <= 2; ++j) for (int i = -2; i <= 2; ++i)
                dot(xAt(x + 40) + i, yAt(y + 24) + j, u->is_enemy ? 255 : 60, u->is_enemy ? 60 : 255, 60);
        }
        map.SetHUDstate(hud);
        map.scroller = saved;
        if (map.RenderPrepare()) throw std::runtime_error("overview restore failed");
    }
};
