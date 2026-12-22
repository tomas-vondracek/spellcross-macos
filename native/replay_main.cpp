// Command-line entry point only. RunTacticalReplay owns loading, simulation and reporting.
#include "player.h"
#include "campaign_save.h"
#include <clocale>
#include <filesystem>
#include <iostream>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#ifdef __APPLE__
int RunDesktop(const std::vector<std::wstring>& args);
#endif
void RenderReplayFrames(SpellMap&, unsigned tick);
void RenderLiveFrame(SpellMap&, unsigned tick);

int main(int argc, char** argv) try {
#ifdef _WIN32
    // Keep the JSON protocol byte-identical to the ARM64 process.
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) return 1;
#endif
    const std::string_view mode = argc == 10 ? argv[1] : "";
    const bool watch = mode == "--spectate-campaign" || mode == "--spectate-resume";
    const bool campaign = mode == "--campaign" || mode == "--resume-campaign" || mode == "--check-chapters" || watch;
    std::vector<std::wstring> args;
    for (int i = 2; i < argc; ++i)
        args.push_back(std::filesystem::path(argv[i]).wstring());
#ifdef __APPLE__
    if (mode == "--desktop") return RunDesktop(args);
#endif
    if (mode != "--player" && !campaign && mode != "--spectate" && mode != "--render-replay" && mode != "--tactical-replay") {
        std::cerr << "usage: tactical_replay --player|--campaign|--resume-campaign|--check-chapters|--spectate|--spectate-campaign|--spectate-resume|--tactical-replay|--render-replay SAVE DATA CD AUX NEW_SCRATCH SEED MAX_TICKS original|enhanced\n";
        return 2;
    }
    if (mode == "--spectate") return RunTacticalReplay(args, RenderLiveFrame, PlaySession);
    if (mode == "--player") return RunTacticalReplay(args, {}, PlaySession);
    if (campaign) {
        namespace fs = std::filesystem;
        // wxString::Format uses the C character locale for wide Czech prompts.
        // Leave numeric parsing and the replay's decimal format unchanged.
#ifdef _WIN32
        constexpr auto utf8 = ".UTF8";
#else
        constexpr auto utf8 = "en_US.UTF-8";
#endif
        if (!std::setlocale(LC_CTYPE, utf8)) throw std::runtime_error("UTF-8 character locale unavailable");
        CampaignSave slot;
        slot.seed = args[5];
        slot.mode = args[7];
        if (mode == "--resume-campaign" || mode == "--spectate-resume" || mode == "--check-chapters") slot.load(args[0]);
        const auto aux = fs::absolute(args[3]);
        return RunTacticalReplay(args, watch ? RenderLiveFrame : nullptr, [&](SpellMap& map, const ReplayAdvance& advance) {
            // Legacy strategy readers expect a data directory beside the game.
            fs::create_directory("data");
            for (const auto* name : {"C_NAMES.DEF", "units.json"})
                fs::copy_file(aux / name, fs::path("data") / name);
            if (watch) {
                fs::create_directory("locales");
                for (const auto* name : {"en.lang", "cs.lang"})
                    fs::copy_file(aux.parent_path() / "locales" / name, fs::path("locales") / name);
            }
            if (mode == "--check-chapters") CheckChapterTransfers(map, advance, slot);
            else PlayCampaign(map, advance, slot, watch);
        }, &slot.progress);
    }
    return RunTacticalReplay(args, mode == "--render-replay" ? RenderReplayFrames : nullptr);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
