#pragma once
// Windowless drawing adapter for Reloaded's original unit information form.
#include "forms/tactical_unit_info.h"
#include "tactical_navigation_rules.h"
#include "canvas.h"

inline std::string unitAddress(const MapUnit& u) {
    return std::to_string(u.coor.x) + ' ' + std::to_string(u.coor.y) + (u.unit->isAir() ? " air" : " land");
}

class Dossier final : private TacticalUnitInfoContent {
    // The pinned 1090-wide Windows canvas has 649 client rows above its
    // status strip. Scale the complete INFO scene once, as in GetView().
    static constexpr int height = 649;
    static constexpr int width = (kW * height + kH / 2) / kH;
    static constexpr int left = ((CanvasWidth + 1) * kH - kW * height) / (2 * kH);
    static_assert(height <= CanvasHeight && width <= CanvasWidth);

    static void paste(wxImage& dest, const wxImage& src, int x, int y) {
        if (!src.IsOk()) return;
        const auto* alpha = src.HasAlpha() ? src.GetAlpha() : nullptr;
        for (int j = 0; j < src.GetHeight(); ++j) for (int i = 0; i < src.GetWidth(); ++i) {
            int at = j * src.GetWidth() + i;
            if ((!alpha || alpha[at]) && x+i >= 0 && x+i < kW && y+j >= 0 && y+j < kH)
                std::copy_n(src.GetData() + 3*at, 3, dest.GetData() + 3*((y+j)*kW + x+i));
        }
    }
    void glyph(wxImage& dest, const char* name, int x, int y, bool offset) const {
        auto* graphic = m_data->gres.GetResource(name);
        if (!graphic) return;
        if (offset) { x += graphic->x_ofs; y += graphic->y_ofs; }
        for (int j = 0; j < graphic->y_size; ++j) for (int i = 0; i < graphic->x_size; ++i) {
            const unsigned ink = graphic->GetPixels(j)[i];
            if (ink && x+i >= 0 && x+i < kW && y+j >= 0 && y+j < kH)
                std::copy_n(m_infoPalette.data()+3*ink, 3, dest.GetData()+3*((y+j)*kW + x+i));
        }
    }
    void text(wxImage& dest, const wxString& line, int x, int y, int w, std::array<uint8_t,3> ink) const {
        if (line.empty()) return;
        auto* font = m_data->font;
        const int h = font->GetHeight() + 4;
        auto encoded = wstring2stringCP895(line.ToStdWstring());
        const int stride = std::max(w, font->GetTextWidth(encoded) + 8);
        std::vector<uint8_t> mask(stride*h);
        font->Render(mask.data(), mask.data()+mask.size(), stride, 1, 1, encoded, 7);
        for (int j = 0; j < h && j+y < kH; ++j) for (int i = 0; i < w; ++i)
            if (mask[j*stride+i] == 7) std::copy_n(ink.data(), 3, dest.GetData()+3*((y+j)*kW+x+i));
    }
public:
    bool open(SpellMap& map, const std::string& address) {
        if (m_data != map.spelldata) {
            m_data = map.spelldata;
            LoadChrome();
        }
        if (!m_background.IsOk() || !m_panel.IsOk() || !m_footer.IsOk())
            throw std::runtime_error("INFO.FS: incomplete unit screen");
        m_units.clear();
        m_showDescription = false;
        m_hoverButton = -1;
        m_index = size_t(-1);
        for (auto* u : map.units) {
            if (!u || !u->unit || u->hide || u->isDead() || u->coor.x < 0 || u->coor.x >= map.x_size ||
                u->coor.y < 0 || u->coor.y >= map.y_size) continue;
            if (u->is_enemy && !spellcross_tactical::CanTargetVisibleOpponent(false, u->hide, u->is_visible,
                map.unit_view->view.at(map.ConvXY(u->coor)))) continue;
            if (unitAddress(*u) == address) m_index = m_units.size();
            m_units.push_back(u);
        }
        if (!Current()) return false;
        Rebuild();
        return true;
    }
    std::string address() const { return unitAddress(*Current()); }
    bool hover(int x, int y) {
        const int old = m_hoverButton;
        m_hoverButton = -1;
        x = ((2*x - CanvasWidth)*kH + kW*height)/(2*height);
        y = y*kH/height;
        for (int i = 0; i < int(std::size(kButtons)); ++i) {
            const auto& b = kButtons[i];
            if (x >= b.x-3 && x < b.x+b.width+3 && y >= b.y-3 && y < b.y+29) {
                // Adjacent hit margins overlap. A disabled button must not
                // activate its neighbour (in particular, Rename and Go To).
                if (enabled(i)) m_hoverButton = i;
                break;
            }
        }
        return old != m_hoverButton;
    }
    bool enabled(int i) const {
        switch (i) {
        case 0: case 1: return m_showDescription && int(m_descriptionLines.size()) > kDescriptionRows;
        case 2: case 3: return m_units.size() > 1;
        case 4: return m_pictures.size() > 1;
        case 5: return false; // no text-entry control on the inspector
        case 6: return !Current()->is_enemy;
        case 7: return !m_descriptionLines.empty();
        default: return true;
        }
    }
    bool hot() const { return m_hoverButton >= 0; }
    std::string act(const std::string& input) {
        int action = input == "click" ? m_hoverButton : input == "previous" ? 2 : input == "next" ? 3 :
            input == "up" ? 0 : input == "down" ? 1 : input == "accept" ? 6 : input == "text" ? 7 : -1;
        if (!enabled(action)) return {};
        switch (action) {
        case 0: case 1:
            if (m_showDescription) m_lineOffset = std::clamp(m_lineOffset + (action ? 1 : -1), 0,
                std::max(0, int(m_descriptionLines.size()) - kDescriptionRows));
            break;
        case 2: case 3:
            m_index = (m_index + m_units.size() + (action == 2 ? -1 : 1)) % m_units.size();
            Rebuild(); break;
        case 4:
            if (m_pictures.size() > 1) { m_pictureIndex = (m_pictureIndex + 1) % m_pictures.size(); LoadPicture(); }
            break;
        case 6: if (!Current()->is_enemy) return "focus " + address(); break;
        case 7: m_showDescription = !m_showDescription; m_lineOffset = 0; break;
        case 8: return "dismiss";
        }
        return {};
    }
    void render(std::vector<uint8_t>& bgr) const {
        wxImage scene = m_background.Copy();
        paste(scene, m_picture, 204, 154);
        paste(scene, m_panel, 194, 144);
        paste(scene, m_footer, 210, 554);
        const auto* unit = Current();
        text(scene, DecodeText(unit->name.empty() ? std::string(unit->unit->name) : unit->name),
             kTextX, kTextY-15, kTextW, {235,66,45});
        for (int i = 0; i < kTextRows && i < int(m_statsLines.size()); ++i)
            text(scene, m_statsLines[i], kTextX, kTextY+i*kTextStep, kTextW, {146,194,140});
        if (m_showDescription) for (int i = 0; i < kDescriptionRows && i+m_lineOffset < int(m_descriptionLines.size()); ++i)
            text(scene, m_descriptionLines[i+m_lineOffset], kDescriptionX, kDescriptionY+i*kDescriptionStep,
                 kDescriptionW, {174,197,164});
        for (int i = 0; i < int(std::size(kButtons)); ++i) {
            const auto& b = kButtons[i];
            glyph(scene, i == m_hoverButton && i != 8 ? "IINFO__A" : b.face, b.x, b.y, false);
            // Retail draws every legend, even when the action is unavailable.
            if (i != 8) glyph(scene, i == 7 && m_showDescription ? "INFOPICT" : b.glyph, b.x, b.y, true);
        }
        auto image = scene.Scale(width, height, spellcross_display::ResizeQuality());
        bgr.assign(FrameBytes, 0);
        for (int y = 0; y < height; ++y) for (int x = 0; x < width; ++x) {
            const auto* src = image.GetData() + 3*(y*width+x);
            auto* dst = bgr.data() + 3*(y*CanvasWidth+left+x);
            dst[0] = src[2]; dst[1] = src[1]; dst[2] = src[0];
        }
    }
};
