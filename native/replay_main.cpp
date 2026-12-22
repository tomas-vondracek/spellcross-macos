// Command-line entry point only. RunTacticalReplay owns loading, simulation and reporting.
#include "tactical_replay.h"
#include <filesystem>
#include <iostream>

void RenderReplayFrames(SpellMap&, unsigned tick);
void RenderLiveFrame(SpellMap&, unsigned tick);
void PlaySession(SpellMap&, const ReplayAdvance&);

int main(int argc, char** argv) try {
    const std::string_view mode = argc == 10 ? argv[1] : "";
    if (mode != "--player" && mode != "--spectate" && mode != "--render-replay" && mode != "--tactical-replay") {
        std::cerr << "usage: tactical_replay --player|--spectate|--tactical-replay|--render-replay SAVE DATA CD AUX NEW_SCRATCH SEED MAX_TICKS original|enhanced\n";
        return 2;
    }
    std::vector<std::wstring> args;
    for (int i = 2; i < argc; ++i)
        args.push_back(std::filesystem::path(argv[i]).wstring());
    if (mode == "--spectate") return RunTacticalReplay(args, RenderLiveFrame, PlaySession);
    if (mode == "--player") return RunTacticalReplay(args, {}, PlaySession);
    return RunTacticalReplay(args, mode == "--render-replay" ? RenderReplayFrames : nullptr);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
