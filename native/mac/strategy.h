#pragma once
#include "forms/form_level.h"
#include "forms/strategic/level_original_ui_internal.h"
#include "spell_ui_locale.h"
#include "tactical_rng.h"

// The desktop uses the live strategic controller. Unlike the spectator, its
// selected row, text scroll offsets and formation edits must survive redraws.
class NativeStrategy {
    using Frame = StrategicLevelFrame;
    using Screen = Frame::OriginalStrategicScreen;
    Frame* frame = nullptr;
    std::vector<std::wstring> shown;
public:
    static constexpr int width = 640*CanvasHeight/480, left = (CanvasWidth-width)/2;
    void attach(Frame& next, const GameSlots& slots) {
        frame = &next;
        frame->nativeSlotLabel = [&slots](int row) {
            int n = row == 5 ? 0 : row;
            return slots.available(n) ? wxString((n ? std::to_wstring(n) : L"Auto") + L"   " + slots.description(n)) : wxString();
        };
        frame->m_originalStrategicUi = true;
        spellcross_ui_locale::SetLanguageFromEdition(spellcross_level_detail::strategic_english(frame->m_spellData));
        frame->m_originalStrategicDrawRect = wxRect(left,0,width,CanvasHeight);
    }
    void detach() { frame = nullptr; shown.clear(); }
    std::vector<std::wstring> notifications() {
        std::vector<std::wstring> messages;
        for (const auto& text : frame->m_pendingStrategicEventTexts) messages.push_back(text.ToStdWstring());
        if (shown == messages) return {};
        shown = messages;
        return messages;
    }
    bool active() const { return frame != nullptr; }
    bool hot() const {
        return frame->m_originalToolbarHoverSlot >= 0 || frame->m_originalActionHover >= 0 ||
            frame->m_originalEndTurnHover || frame->m_hoverTerritory > 0;
    }
    int page() const { return int(frame->m_originalStrategicScreen); }
    const std::string& music() const { return frame->m_level.level_music; }
    wxImage draw() {
        const auto rng = spellcross_tactical::rng::CaptureStreams();
        wxImage image;
        frame->RefreshOriginalStrategicView(&image);
        if (rng != spellcross_tactical::rng::CaptureStreams())
            throw std::runtime_error("strategic drawing changed randomness");
        frame->m_originalStrategicDirty = false;
        return image;
    }
    // Launch and end turn return to the existing campaign dispatcher. Other
    // clicks use the original handlers, including their controller checks.
    std::string input(const std::string& line) {
        using namespace spellcross_original_ui_detail;
        std::istringstream parser(line);
        std::string verb, extra;
        int x, y;
        if (!(parser >> verb >> x >> y) || (parser >> extra)) return line;
        wxMouseEvent event;
        event.SetPosition(wxPoint(x,y));
        if (verb == "hover") {
            frame->OnOriginalStrategicMouseMove(event);
            return frame->m_originalStrategicDirty ? "redraw" : "observe";
        }
        if (verb == "inspect") return "observe";
        if (verb != "click" && verb != "secondary" && verb != "up" && verb != "down") return line;
        if (!frame->m_originalStrategicDrawRect.Contains(x,y)) return "observe";
        if (verb == "up" || verb == "down") {
            event.m_wheelDelta = 120;
            event.m_wheelRotation = verb == "up" ? 120 : -120;
            frame->OnOriginalStrategicMouseWheel(event);
            return "redraw";
        }
        if (verb == "secondary") frame->OnOriginalStrategicRightDown(event);
        else {
            const int lx = (x-left)*640/width, ly = y*480/CanvasHeight;
            if (lx >= 578 && ly >= 420) return "end_turn";
            if (frame->m_originalStrategicScreen == Screen::Map &&
                wxRect(kOriginalAttackX,kOriginalAttackY,kOriginalButtonW,kOriginalButtonH).Contains(lx,ly))
                return "deploy " + std::to_string(frame->m_selectedTerritory);
            if (frame->m_originalStrategicScreen == Screen::Options) {
                const auto hit = [&](const OriginalUiRect& r) { return wxRect(r.x,r.y,r.w,r.h).Contains(lx,ly); };
                if (hit(kOptSaveColumn) || hit(kOptLoadColumn)) {
                    const int row = 1 + (ly-kOptLoadColumn.y)/kOptSaveRowPitch;
                    if (row > 5 || (ly-kOptLoadColumn.y)%kOptSaveRowPitch >= kOptSaveButtonH) return "observe";
                    if (hit(kOptSaveColumn)) return row < 5 ? "write_slot " + std::to_string(row) : "observe";
                    return "restore " + std::to_string(row == 5 ? 0 : row);
                }
                if (hit(kOptExit)) return "menu";
            }
            frame->OnOriginalStrategicLeftDown(event);
        }
        if (frame->m_originalStrategicScreen != Screen::Hierarchy) frame->ClearOriginalHierarchyPoolSelection();
        std::erase_if(frame->m_selectedUnitsForMission, [&](auto uid) {
            return frame->FindUnitIndexByUid(uid) < 0 || frame->IsRosterUidOnCooldown(uid);
        });
        std::erase_if(frame->m_selectedCommandersForMission, [&](auto uid) {
            const auto group = frame->GetUnitsUnderCommander(uid);
            return group.empty() || std::any_of(group.begin(),group.end(),[&](auto member) {
                return !frame->IsRosterUidOnCooldown(member) && !frame->m_selectedUnitsForMission.contains(member);
            });
        });
        return "screen_changed";
    }
};
