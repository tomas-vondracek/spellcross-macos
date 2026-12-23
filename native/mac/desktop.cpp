// Player-controlled viewport for the private Cocoa app. Screen input is
// converted to ordinary orders *before* PlayBattle checks their legality.
#include "canvas.h"
#include "../player.h"
#include "map.h"
#include "cursors.h"
#include "overview.h"
#include <array>
#include <clocale>
#include "overlays.h"
#include "slots.h"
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
    bool slotPanel = false, writing = false, switchedLayer = false;
    bool fastCheck = std::getenv("SC_FAST_PROBE") != nullptr;
    int confirm = -1;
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
    bool message(SpellMap& map, const std::wstring& text, bool question = false) const {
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
            if (input == "dismiss") return false;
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
        if (pixels.empty() || focusNext) center(map);
        focusNext = false;
        if (preview.empty()) map.scroller.Move(-1, -1);
        std::this_thread::sleep_until(next);
        next = Clock::now() + std::chrono::milliseconds(32);
        if (overview.active) overview.render(map, pixels, zoom.Percent());
        else if (map.Render(pixels, CanvasWidth, CanvasHeight, zoom.Percent(), Current().scale_percent))
            throw std::runtime_error("cannot render battlefield");
        if (pixels.size() != FrameBytes) throw std::runtime_error("wrong frame size");
        if (!overlays.panel.empty()) overlays.render(map, pixels);
        sendFrame(pixels);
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
        if (allowed("object " + pos)) return {"object " + pos, "attack", {}};
        const auto move = "move " + pos;
        return allowed(move) ? Hit{move, "move", {}} : Hit{};
    }

    // Separate presentation metadata from the canonical simulation reply.
    void ui(const std::string& panel, const Hit& hit = {}) const {
        const auto& settings = Current();
        std::cout << "{\"desktop\":{\"panel\":" << jsonString(panel) << ",\"cursor\":" << jsonString(hit.cursor)
                  << ",\"overlay\":" << jsonString(slotPanel ? "slots" : overlays.panel)
                  << ",\"unit\":" << jsonString(overlays.panel == "inspect" ? overlays.inspected() : hit.unit)
                  << ",\"action\":" << jsonString(hit.action)
                  << ",\"gamma\":" << int(settings.gamma * 10 + 0.5) << ",\"shadows\":" << int(settings.original_shadows)
                  << ",\"smooth\":" << int(settings.smooth_scaling) << "}}\n";
    }

    std::string translate(SpellMap& map, const ReplayAdvance& advance, std::string input, const CanOrder& allowed) {
        if (slots.replaying && input != "layer") return input;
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
            if (result.starts_with("focus ") && !allowed("select " + result.substr(6))) {
                ui(overlays.panel);
                return refresh();
            }
            const bool choice = overlays.panel == "choice";
            overlays.panel.clear();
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
                return "select " + result.substr(6);
            }
            input = result;
            verb = "display";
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
            if (verb == "click" && (hit.action.starts_with("move ") || hit.action.starts_with("object ") ||
                                    hit.action.starts_with("attack ") || hit.action.starts_with("select "))) {
                const auto tile = hit.unit.empty() ? hit.action.substr(hit.action.find(' ')+1) :
                                                    hit.unit.substr(0,hit.unit.rfind(' '));
                if (overlays.choose(map, allowed, tile, x, y)) {
                    preview.clear();
                    ui("choice");
                    return refresh();
                }
            }
            input = verb == "inspect" ? (hit.unit.empty() ? "" : "inspect") : hit.action;
        }
        const bool hadPreview = !preview.empty();
        preview.clear();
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
        else if (input == "layer") { map.OnHUDswitchAirLand(); switchedLayer = true; }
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
    if (slots.replaying) {
        std::string first;
        if (!std::getline(std::cin,first) || first != "observe") return 2;
    }
    const auto aux = fs::absolute(args[3]);
    return RunTacticalReplay(args, [&](SpellMap& map, unsigned) {
        view.render(map);
    }, [&](SpellMap& map, const ReplayAdvance& advance) {
        fs::create_directory("data");
        for (auto file : {"C_NAMES.DEF", "units.json"}) fs::copy_file(aux/file,fs::path("data")/file);
        fs::create_directory("locales");
        for (auto file : {"cs.lang", "en.lang"}) fs::copy_file(aux.parent_path()/"locales"/file,fs::path("locales")/file);
        map.SetMessageInterface([&](SpellTextRec* text, bool question, std::function<void(bool)> done) {
            if (slots.replaying && question) throw std::runtime_error("unexpected saved prompt");
            const bool answer = !slots.replaying && text && view.message(map, text->text, question);
            if (done) done(answer);
        }, [] { return false; });
        DesktopChannel driver;
        bool stable = false;
        driver.input = [&](std::string& line) {
            while (slots.input(line)) {
                if (slots.replaying || !stable || !view.overlays.panel.empty() || view.overview.active || !view.storage(map,line)) return true;
                slots.pending.clear();
                replyToPlayer(slots.state,true);
            }
            return false;
        };
        driver.output = [&](const std::string& state, bool ok) {
            if (state.starts_with(R"({"phase":"message")")) { stable=false; return true; }
            const bool loading = slots.replaying;
            if (!slots.settled(state,ok)) return false;
            const bool tactical = state.starts_with(R"({"phase":"player")");
            stable = tactical || state.starts_with(R"({"phase":"strategy")");
            if (loading) {
                if (tactical) { view.pixels.clear(); view.render(map); }
                else { ExportCursors(map.spelldata->gres); view.sendFrame(view.pixels); }
                view.ui("loaded");
            }
            return true;
        };
        driver.tactical = [&](const std::string& line, const CanOrder& allowed) {
            view.switchedLayer = false;
            auto order = view.translate(map,advance,line,allowed);
            slots.pending = view.switchedLayer ? "layer" : order;
            return order;
        };
        driver.checkpoint = [&](bool ready) { slots.strategy(ready); };
        driver.strategy = [&](const wxImage& image) { view.strategic(image); view.focusNext = true; };
        desktopChannel = &driver;
        struct Reset { ~Reset(){ desktopChannel=nullptr; } } reset;
        PlayCampaign(map,advance,campaign,false);
    }, &campaign.progress);
}
