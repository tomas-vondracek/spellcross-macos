#pragma once
#include <fstream>
// Windowless counterpart to Reloaded's FormMainMenu. Original retail palette,
// index-zero transparency, row centres and hover sprites, in 640x480 space.
class MainMenu {
    using Bytes = std::vector<uint8_t>;
    Bytes background, palette, lessons;
    std::vector<Bytes> hover, highlights;
    int top;

    void overlay(Bytes& pixels, const Bytes& layer, int y, int x = 172, int width = 255) const {
        for (size_t i = 0; i < layer.size(); ++i)
            if (layer[i]) pixels[(y + i / width) * 640 + x + i % width] = layer[i];
    }
public:
    bool tutorial = false;
    MainMenu() {
        // SpellData closes COMMON.FS after extracting the decoded members.
        auto fetch = [](const std::string& name, int size, int alternate = -1) {
            std::ifstream in("temp/COMMON/" + name, std::ios::binary | std::ios::ate);
            const auto n = in.tellg();
            if (n <= 0 || (n != size && n != alternate))
                throw std::runtime_error("invalid menu resource: " + name);
            Bytes bytes(static_cast<size_t>(n));
            if (!in.seekg(0).read(reinterpret_cast<char*>(bytes.data()), n))
                throw std::runtime_error("cannot read menu resource: " + name);
            return bytes;
        };
        background = fetch("MAINMENU.LZ", 640*480);
        palette = fetch("MAINMENU.PAL", 768);
        if (*std::max_element(palette.begin(), palette.end()) <= 63)
            for (auto& channel : palette) channel *= 4;
        const auto panel = fetch("MAINM_BG.LZ", 255*237, 255*272);
        const bool seven = panel.size() == 255*272;
        if (seven) {
            lessons = fetch("TUTMNU.LZ",250*214);
            for (int i=1; i<=4; ++i) highlights.push_back(fetch("T0"+std::to_string(i)+".LZ",200*31));
        }
        top = seven ? 165 : 200;
        overlay(background, panel, top);
        for (int i = 0; i < (seven ? 7 : 6); ++i)
            hover.push_back(fetch("MAINM_" + std::to_string(i) + ".LZ", 255*62));
    }
    int hit(int x, int y) const {
        if (tutorial) {
            constexpr int centers[] = {84,116,148,179};
            if (x >= 255 && x < 415) for (int i=0; i<4; ++i)
                if (y >= 133+centers[i]-14 && y < 133+centers[i]+14) return i;
            return -1;
        }
        constexpr int centers[] = {30,66,100,136,170,206,242};
        if (x >= 217 && x < 427)
            for (size_t i = 0; i < hover.size(); ++i)
                if (y >= top + centers[i] - 13 && y < top + centers[i] + 13) return int(i);
        return -1;
    }
    wxImage draw(int row) const {
        auto pixels = background;
        if (tutorial) {
            overlay(pixels,lessons,133,195,250);
            if (row >= 0) overlay(pixels, highlights.at(row), 202+31*row,214,200);
        } else if (row >= 0) overlay(pixels, hover.at(row), top + row*35);
        wxImage result(640, 480);
        auto* dst = result.GetData();
        for (auto color : pixels) dst = std::copy_n(palette.data() + color*3, 3, dst);
        return result;
    }
};
