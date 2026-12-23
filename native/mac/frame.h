#pragma once
#include "map.h"
#include "canvas.h"

// Tactical windows use indexed retail art and the battlefield's gamma palette.
class RetailPanel {
    SpellMap& map;
    int w, h;
public:
    std::vector<uint8_t> data;
    RetailPanel(SpellMap& map, int w, int h): map(map), w(w), h(h) {
        if (w <= 0 || w > CanvasWidth || h <= 0 || h > CanvasHeight)
            throw std::runtime_error("invalid tactical panel size");
        data.resize(w*h);
    }
    void sprite(SpellGraphicItem* item, int x, int y) {
        for (int j = 0; j < item->y_size && j+y < h; ++j) {
            auto* row = item->GetPixels(j);
            for (int i = 0; i < item->x_size && i+x < w; ++i)
                if (i+x >= 0 && j+y >= 0 && row[i]) data[(j+y)*w+i+x] = row[i];
        }
    }
    void frame(bool fill = true) {
        auto& g = map.spelldata->gres;
        auto* c = g.wm_frame_corner;
        auto* hor = g.wm_frame_horz;
        auto* vert = g.wm_frame_vert;
        if (!c || !hor || !vert || hor->x_size <= 0 || vert->y_size <= 0)
            throw std::runtime_error("missing RAM2 graphics");
        if (fill) std::fill(data.begin(), data.end(), 254);
        for (int x = 0; x < w; x += hor->x_size) { sprite(hor, x, 0); sprite(hor, x, h-hor->y_size); }
        for (int y = 0; y < h; y += vert->y_size) { sprite(vert, 0, y); sprite(vert, w-vert->x_size, y); }
        for (int x : {0, w-c->x_size}) for (int y : {0, h-c->y_size}) sprite(c, x, y);
    }
    void label(int x, int y, int width, int height, const std::wstring& text, int color = 255) {
        auto* font = map.spelldata->font;
        auto bytes = wstring2stringCP895(text);
        if (bytes.empty()) return;
        int length = font->GetTextWidth(bytes), rows = font->GetHeight();
        int stride = length + 8;
        std::vector<uint8_t> mask(stride*(rows+4));
        font->Render(mask.data(), mask.data()+mask.size(), stride, 1, 1, bytes, color);
        x += std::max(0,(width-length)/2);
        y += std::max(0,(height-rows)/2);
        for (int j = 0; j < std::min(height,rows+2) && j+y < h; ++j)
            for (int i = 0; i < std::min(width,length+2) && i+x < w; ++i)
                if (x+i >= 0 && y+j >= 0 && mask[(j+1)*stride+i+1]) data[(j+y)*w+i+x] = color;
    }
    void blit(std::vector<uint8_t>& bgr, int left, int top, double scale = 1) const {
        if (bgr.size() != FrameBytes || !(scale > 0)) throw std::runtime_error("invalid tactical surface");
        auto* palette = map.IsLoaded() ? map.pal : map.spelldata->gres.wm_hud->pal;
        if (!palette) throw std::runtime_error("missing game palette");
        for (int y = std::max(0,top); y < std::min<int>(CanvasHeight, top+int(h*scale)); ++y) {
            for (int x = std::max(0,left); x < std::min<int>(CanvasWidth, left+int(w*scale)); ++x) {
                int index = data[int((y-top)/scale)*w + int((x-left)/scale)];
                if (!index) continue;
                auto* dst = bgr.data()+3*(y*CanvasWidth+x);
                auto* rgb = palette[index];
                dst[0] = rgb[2]; dst[1] = rgb[1]; dst[2] = rgb[0];
            }
        }
    }
};
