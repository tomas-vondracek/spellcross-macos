// Command-line entry point only. RunTacticalReplay owns loading, simulation and reporting.
#include "player.h"
#include <filesystem>
#include <iostream>

void RenderReplayFrames(SpellMap&, unsigned tick);
void RenderLiveFrame(SpellMap&, unsigned tick);

int main(int argc, char** argv) try {
    const std::string_view mode = argc == 10 ? argv[1] : "";
    if (mode != "--player" && mode != "--campaign" && mode != "--spectate" && mode != "--render-replay" && mode != "--tactical-replay") {
        std::cerr << "usage: tactical_replay --player|--campaign|--spectate|--tactical-replay|--render-replay SAVE DATA CD AUX NEW_SCRATCH SEED MAX_TICKS original|enhanced\n";
        return 2;
    }
    std::vector<std::wstring> args;
    for (int i = 2; i < argc; ++i)
        args.push_back(std::filesystem::path(argv[i]).wstring());
    if (mode == "--spectate") return RunTacticalReplay(args, RenderLiveFrame, PlaySession);
    if (mode == "--player") return RunTacticalReplay(args, {}, PlaySession);
    if (mode == "--campaign") {
        namespace fs = std::filesystem;
        const auto aux = fs::absolute(args[3]);
        return RunTacticalReplay(args, {}, [&](SpellMap& map, const ReplayAdvance& advance) {
            // Legacy strategy readers expect a data directory beside the game.
            fs::create_directory("data");
            for (const auto* name : {"C_NAMES.DEF", "units.json"})
                fs::copy_file(aux / name, fs::path("data") / name);
            PlayCampaign(map, advance);
        });
    }
    return RunTacticalReplay(args, mode == "--render-replay" ? RenderReplayFrames : nullptr);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
