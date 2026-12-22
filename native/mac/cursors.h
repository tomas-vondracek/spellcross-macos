#pragma once
// Private scratch only. Keep the retail top-left hotspot and palette. As in
// Reloaded, combine the arrow-free portions of the two targeting glyphs.
#include <cstdint>
#include <fstream>
#include <string>
#include <vector>

inline void ExportCursors(SpellGraphics& graphics) {
    struct Entry { const char* src; const char* out; };
    const Entry entries[] = {
        {"SIPKA.CUR", "pointer.rgba"}, {"DOJAZD.CUR", "move.rgba"},
        {"SELECT.CUR", "select.rgba"}, {"WAIT.CUR", "wait.rgba"},
        {"UNT_INF.CUR", "info.rgba"}, {"TARGT_D.CUR", "attack.rgba"},
    };
    auto valid = [](const SpellGraphicItem* g) {
        return g && g->pal && g->x_size >= 1 && g->x_size <= 64 &&
               g->y_size >= 1 && g->y_size <= 64 &&
               g->pixels.size() == size_t(g->x_size) * size_t(g->y_size);
    };
    for (const auto& e : entries) {
        const auto* g = graphics.GetResource(e.src);
        if (!valid(g)) continue;
        int w = g->x_size, h = g->y_size;
        std::vector<uint8_t> rows;
        auto put = [&](const SpellGraphicItem* s, int y0, int y1) {
            for (int y = y0; y < y1; ++y)
                for (int x = 0; x < s->x_size; ++x) {
                    uint8_t i = s->pixels[size_t(y) * s->x_size + x];
                    if (i == 0) rows.insert(rows.end(), {0, 0, 0, 0});
                    else rows.insert(rows.end(), {s->pal[i][0], s->pal[i][1], s->pal[i][2], 255});
                }
        };
        const SpellGraphicItem* up = nullptr;
        if (std::string(e.out) == "attack.rgba" && w == 20 && h == 24) {
            up = graphics.GetResource("TARGT_U.CUR");
            if (valid(up) && up->x_size == 20 && up->y_size == 21) h = 21;
            else up = nullptr;
        }
        if (up) { put(g, 0, 18); put(up, 18, 21); }
        else put(g, 0, h);
        std::ofstream f(e.out, std::ios::binary);
        if (!f) continue;
        f.put(char(w)); f.put(char(h));
        f.write(reinterpret_cast<const char*>(rows.data()), std::streamsize(rows.size()));
    }
}
