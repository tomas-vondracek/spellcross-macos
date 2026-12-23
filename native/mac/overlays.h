#pragma once
#include "dossier.h"
#include "frame.h"
#include "tactical_movement_presentation.h"

// A panel owns input until explicitly dismissed. All coordinates here are
// relative to the engine canvas, before AppKit's letterbox transform.
class Overlays {
    Dossier dossier;
    struct Choice { std::string order; SpellGraphicItem* icon; std::wstring name; };
    std::vector<Choice> choices;
    int choiceX = 0, choiceY = 0, activeChoice = -1;
    int choiceAt(int x, int y) const {
        x -= choiceX; y -= choiceY;
        if (x < 0 || y < 0 || x >= 120 || y >= 90*int((choices.size()+1)/2)) return -1;
        int index = (y/90)*2 + (x >= 60);
        return index < int(choices.size()) && y%90 < 60 ? index : -1;
    }
    std::vector<MapUnit*> roster; // only during a paused, modal selection
    int page = 0, columns = 0, perPage = 0;
    int gamma = 13;
    bool shadows = true, smooth = true, retreat = false;
    int speeds[2]{};
    static constexpr int settingsX = 218, settingsY = 79;
    static constexpr int cols = 6;
    static constexpr int boxX = 320, boxY = 260;
    void drawOptions(SpellMap& map, std::vector<uint8_t>& image) const {
        using namespace spellcross_tactical::movement;
        auto* frame = map.spelldata->gres.wm_map_opt_frame;
        RetailPanel p(map, frame->x_size, frame->y_size);
        frame->Render(p.data.data(), p.data.data()+p.data.size(), frame->x_size, 0, 0);
        const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
        auto label = [&](int x, int y, int w, std::wstring text, int color = 232) {
            p.label(x, y, w, 16, text, color);
        };
        label(60, 16, 87, cz ? L"POHYB" : L"MOVEMENT", 229);
        const wchar_t* names[] = {cz ? L"Normální" : L"Normal", cz ? L"Rychlý" : L"Fast", cz ? L"Skok" : L"Jump"};
        for (int side : {0, 1}) {
            int x = OptionColumnX(side);
            label(x, 36, OptionWidth, side ? (cz ? L"Nepřítel" : L"Enemy") : (cz ? L"Aliance" : L"Alliance"), 229);
            for (int i = 0; i < 3; ++i) label(x, OptionRowY(i), OptionWidth, names[i], speeds[side] == i ? 253 : 232);
        }
        label(32, 113, 132, L"GAMMA (" + std::to_wstring(gamma/10) + L"." + std::to_wstring(gamma%10) + L")");
        for (int i = 0; i < 14; ++i) label(30+i*10, 133, 10, i+7 == gamma ? L"#" : L"-", i+7 == gamma ? 253 : 232);
        label(28, 162, 140, cz ? L"Původní stíny" : L"Original shadows");
        label(28, 181, 140, shadows ? (cz ? L"< Ano >" : L"< Yes >") : (cz ? L"< Ne >" : L"< No >"), 253);
        label(28, 212, 140, cz ? L"Vyhlazování" : L"Smoothing");
        label(28, 231, 140, smooth ? (cz ? L"< Ano >" : L"< Yes >") : (cz ? L"< Ne >" : L"< No >"), 253);
        label(195, 66, 215, cz ? L"CÍLE MISE" : L"MISSION OBJECTIVES", 229);
        int y = 90;
        if (map.events) for (auto* e : map.events->GetEvents()) {
            if (!e || !e->is_objective || y > 235) continue;
            const bool done = e->is_done && !e->HasPendingActions();
            label(200, y, 204, e->label + (done ? L" {" : L" |"), done ? 232 : 253);
            y += 20;
        }
        label(32, 262, 51, cz ? L"Uložit" : L"Save");
        label(118, 262, 51, cz ? L"Nahrát" : L"Load");
        auto* button = map.spelldata->gres.wm_map_opt_btn_idle;
        if (button) { p.sprite(button,34,284); p.sprite(button,121,284); }
        label(244, 240, 110, cz ? L"[ Výchozí ]" : L"[ Defaults ]");
        label(194, 262, 100, cz ? L"[ Použít ]" : L"[ Apply ]", 253);
        label(300, 262, 105, cz ? L"[ Zrušit ]" : L"[ Cancel ]");
        p.blit(image, settingsX, settingsY, 1.5);
    }
    void drawRoster(SpellMap& map, std::vector<uint8_t>& image) const {
        auto* tile = map.spelldata->gres.wm_map_units_list;
        const int rows = (std::min(perPage, int(roster.size())-page) + columns-1)/columns;
        const int w = columns*tile->x_size + 30, h = rows*tile->y_size + 66;
        RetailPanel base(map, w, h);
        base.frame();
        base.label(12, h-43, w-24, 26, roster.size() > size_t(perPage) ? L"<                 [ Esc ]                 >" : L"[ Esc ]");
        base.blit(image, (CanvasWidth-w)/2, (CanvasHeight-h)/2);
        for (int i = page; i < int(roster.size()) && i < page+perPage; ++i) {
            RetailPanel card(map, tile->x_size, tile->y_size);
            roster[i]->RenderPreview(card.data.data(), card.data.data()+card.data.size(), tile->x_size);
            card.blit(image, (CanvasWidth-w)/2+15+(i-page)%columns*tile->x_size,
                             (CanvasHeight-h)/2+15+(i-page)/columns*tile->y_size);
        }
    }
public:
    std::string panel;
    std::string inspected() const { return panel == "inspect" ? dossier.address() : ""; }
    bool choose(SpellMap& map, const CanOrder& allowed, std::string tile, int x, int y) {
        auto& g = map.spelldata->gres;
        choices.clear();
        activeChoice = -1;
        const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
        for (auto layer : {" air", " land"}) {
            for (auto verb : {"attack ", "select "}) {
                auto order = verb + tile + layer;
                if (allowed(order)) choices.push_back({order, layer[1]=='a' ? g.wm_sel_upper : g.wm_sel_lower,
                    layer[1]=='a' ? (cz ? L"Vzduch" : L"Air") : (cz ? L"Země" : L"Ground")});
            }
        }
        if (allowed("object "+tile)) choices.push_back({"object "+tile, g.wm_sel_attack, cz ? L"Útok" : L"Attack"});
        if (allowed("move "+tile)) choices.push_back({"move "+tile, g.wm_sel_move, cz ? L"Pohyb" : L"Move"});
        if (choices.size() < 2) return false;
        if (!g.wm_sel_tab || std::any_of(choices.begin(),choices.end(),[](auto& c){ return !c.icon; }))
            throw std::runtime_error("missing unit action controls");
        if (choices.size() == 2 && choices.back().order.starts_with("move ")) {
            auto& first = choices.front();
            if (first.order.starts_with("select ")) { first.icon = g.wm_sel_select; first.name = cz ? L"Výběr" : L"Select"; }
            else { first.icon = g.wm_sel_attack; first.name = cz ? L"Útok" : L"Attack"; }
        }
        choiceX = std::clamp(x, 0, CanvasWidth-120);
        choiceY = std::clamp(y, 0, CanvasHeight-90*int((choices.size()+1)/2));
        panel = "choice";
        return true;
    }
    bool open(SpellMap& map, const std::string& kind, const std::string& target, const CanOrder& allowed) {
        if (kind == "leave") retreat = allowed("confirm_retreat");
        if (kind == "inspect" && !dossier.open(map, target)) return false;
        if (kind == "settings") {
            auto* frame = map.spelldata->gres.wm_map_opt_frame;
            if (!frame || frame->x_size != 436 || frame->y_size < 304) return false;
            gamma = int(map.GetGamma()*10 + 0.5);
            shadows = spellcross_display::Current().original_shadows;
            smooth = spellcross_display::Current().smooth_scaling;
            for (int i : {0,1}) speeds[i] = int(spellcross_tactical::movement::Current(i));
        }
        if (kind == "roster") {
            auto* card = map.spelldata->gres.wm_map_units_list;
            if (!card || card->x_size != 145 || card->y_size < 1 || card->y_size > 240) return false;
            roster.clear();
            page = 0;
            for (auto* u : map.units) if (u && u->unit && !u->is_enemy && !u->hide && !u->isDead() &&
                allowed((map.IsGroupMode() ? "focus " : "select ") + unitAddress(*u))) roster.push_back(u);
            if (roster.empty()) return false;
            columns = std::min(cols, int(roster.size()));
            perPage = columns * ((CanvasHeight-66)/map.spelldata->gres.wm_map_units_list->y_size);
        }
        panel = kind;
        return true;
    }
    void render(SpellMap& map, std::vector<uint8_t>& image) const {
        if (panel == "inspect") { dossier.render(image); return; }
        if (panel == "choice") {
            auto& g = map.spelldata->gres;
            for (int i = 0; i < int(choices.size()); i += 2) {
                RetailPanel p(map,60,45);
                p.sprite(g.wm_sel_tab,0,0);
                p.sprite(choices[i].icon,6,4);
                if (i+1 < int(choices.size())) p.sprite(choices[i+1].icon,34,4);
                if (activeChoice >= i && activeChoice < i+2) p.label(3,29,54,13,choices[activeChoice].name);
                p.blit(image,choiceX,choiceY+i*45,2);
            }
            return;
        }
        for (auto& b : image) b /= 2;
        if (panel == "settings") drawOptions(map, image);
        else if (panel == "roster") drawRoster(map, image);
        else if (panel == "leave") {
            const bool cz = map.spelldata->GetTextLanguage() == SpellLang::CZE;
            RetailPanel p(map,450,132);
            p.frame();
            if (retreat) {
                p.label(15, 20, 420, 22, cz ? L"Ustoupit z boje?" : L"Retreat from battle?");
                p.label(15, 46, 420, 22, cz ? L"Jednotky mimo startovní pole budou ztraceny." : L"Units outside START squares will be lost.");
            } else {
                p.label(15, 20, 420, 22, cz ? L"Ukončit misi?" : L"Leave mission?");
                p.label(15, 46, 420, 22, cz ? L"Neuložený postup bude ztracen." : L"Unsaved progress will be lost.");
            }
            p.label(25, 82, 190, 24, cz ? L"[ Ne ]" : L"[ No ]", 232);
            p.label(235, 82, 190, 24, cz ? L"[ Ano ]" : L"[ Yes ]", 253);
            p.blit(image, boxX, boxY);
        }
    }
    std::string action(SpellMap& map, const std::string& verb, int x, int y) {
        if (verb == "dismiss") return "dismiss";
        if (panel == "choice" && verb == "click") {
            const int i = choiceAt(x,y);
            return i < 0 ? "dismiss" : choices[i].order;
        }
        if (panel == "inspect") {
            if (verb == "click") dossier.hover(x, y);
            return dossier.act(verb);
        }
        if (panel == "leave" && verb == "click" && y >= boxY+82 && y < boxY+106) {
            if (x >= boxX+235 && x < boxX+425) return "close";
            if (x >= boxX+25 && x < boxX+215) return "dismiss";
        }
        if (panel == "roster") {
            auto* tile = map.spelldata->gres.wm_map_units_list;
            int rows = (std::min(perPage, int(roster.size())-page) + columns-1)/columns;
            x -= (CanvasWidth-columns*tile->x_size-30)/2+15;
            y -= (CanvasHeight-rows*tile->y_size-66)/2+15;
            if (verb == "click" && x >= 0 && x < columns*tile->x_size && y >= 0 && y < rows*tile->y_size) {
                int i = page + (y/tile->y_size)*columns + x/tile->x_size;
                if (i < int(roster.size())) return "focus " + unitAddress(*roster[i]);
            }
            const bool footer = verb == "click" && y >= rows*tile->y_size+8 && y < rows*tile->y_size+34;
            const int dx = x - columns*tile->x_size/2;
            if (footer && std::abs(dx) < 32) return "dismiss";
            if ((verb == "next" || (footer && dx >= 32)) && page+perPage < int(roster.size())) page += perPage;
            if ((verb == "previous" || (footer && dx <= -32)) && page > 0) page -= perPage;
        }
        if (panel == "settings") {
            using namespace spellcross_tactical::movement;
            x = (x-settingsX)*2/3;
            y = (y-settingsY)*2/3;
            const bool buttons = y >= 258 && y < 281;
            if (verb == "click") {
                const auto hit = OptionAt(x,y);
                if (hit.valid) speeds[hit.enemy] = int(hit.mode);
                if (x >= 28 && x < 170) {
                    if (y >= 130 && y < 150) gamma = std::clamp(7+(x-30)/10, 7, 20);
                    if (y >= 162 && y < 198) shadows = !shadows;
                    if (y >= 212 && y < 248) smooth = !smooth;
                    if (y >= 258 && y < 313 && x < 85) return "save_menu";
                    if (y >= 258 && y < 313 && x >= 115) return "load_menu";
                }
                if (y >= 237 && y < 258 && x >= 244 && x < 354) { gamma = 13; shadows = smooth = true; speeds[0] = speeds[1] = 2; }
                if (buttons && x >= 300 && x < 405) return "dismiss";
            }
            if (verb == "accept" || (verb == "click" && buttons && x >= 194 && x < 294)) {
                for (int i : {0,1}) Set(i, FromConfig(speeds[i]));
                return "display " + std::to_string(gamma) + ' ' + std::to_string(shadows) + ' ' + std::to_string(smooth);
            }
        }
        return {};
    }
    bool hover(int x, int y) {
        if (panel == "choice") {
            const int old = activeChoice;
            activeChoice = choiceAt(x,y);
            return old != activeChoice;
        }
        return panel == "inspect" && dossier.hover(x, y);
    }
    bool hot() const { return panel == "choice" ? activeChoice >= 0 : panel == "inspect" && dossier.hot(); }
};
