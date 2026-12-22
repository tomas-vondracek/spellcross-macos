// The MSVC linker resolves references from unused GUI handlers in shared
// controller objects before /OPT:REF. No GUI is linked into this console.
// A call into any of these paths must fail rather than simulate a decision.
#if !defined(_WIN32) || !defined(SPELLCROSS_SILENT_REPLAY)
#error Diagnostic Windows console only
#endif
#include "main.h"
#include "forms/form_about.h"
#include "forms/form_level.h"
#include <stdexcept>

namespace {
[[noreturn]] void unexpected(const char* method) {
    throw std::logic_error(std::string("unexpected graphical controller call: ") + method);
}
}

bool MainFrame::ShowUnifiedSaveGameDialog(wxWindow*) { unexpected(__func__); }
bool MainFrame::ShowUnifiedLoadGameDialog(wxWindow*) { unexpected(__func__); }
bool MainFrame::OpenStrategicSaveGame(const std::filesystem::path&) { unexpected(__func__); }
bool MainFrame::HasPendingStrategicCutscenes() const { unexpected(__func__); }
void MainFrame::RequestApplicationExit(const char*) { unexpected(__func__); }
void MainFrame::SetReactionFireMode(spellcross_tactical::ReactionFireMode) { unexpected(__func__); }
wxSize MainFrame::TacticalMapSize(const wxSize&) const { unexpected(__func__); }
StrategicLevelFrame::StrategicLevelFrame(MainFrame*, const LevelData&, bool) { unexpected(__func__); }
FormAbout::FormAbout(wxWindow*, wxWindowID, const wxString&, const wxPoint&, const wxSize&, long) {
    unexpected(__func__);
}
