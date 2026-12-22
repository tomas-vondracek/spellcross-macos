// Command-line entry point only. RunTacticalReplay owns loading, simulation and reporting.
#include "player.h"
#include "campaign_save.h"
#include <clocale>
#include <filesystem>
#include <iostream>

void RenderReplayFrames(SpellMap&, unsigned tick);
void RenderLiveFrame(SpellMap&, unsigned tick);

int main(int argc, char** argv) try {
    const std::string_view mode = argc == 10 ? argv[1] : "";
    const bool campaign = mode == "--campaign" || mode == "--resume-campaign";
    if (mode != "--player" && !campaign && mode != "--spectate" && mode != "--render-replay" && mode != "--tactical-replay") {
        std::cerr << "usage: tactical_replay --player|--campaign|--resume-campaign|--spectate|--tactical-replay|--render-replay SAVE DATA CD AUX NEW_SCRATCH SEED MAX_TICKS original|enhanced\n";
        return 2;
    }
    std::vector<std::wstring> args;
    for (int i = 2; i < argc; ++i)
        args.push_back(std::filesystem::path(argv[i]).wstring());
    if (mode == "--spectate") return RunTacticalReplay(args, RenderLiveFrame, PlaySession);
    if (mode == "--player") return RunTacticalReplay(args, {}, PlaySession);
    if (campaign) {
        namespace fs = std::filesystem;
        // wxString::Format uses the C character locale for wide Czech prompts.
        // Leave numeric parsing and the replay's decimal format unchanged.
        if (!std::setlocale(LC_CTYPE, "en_US.UTF-8")) throw std::runtime_error("UTF-8 character locale unavailable");
        CampaignSave slot;
        slot.seed = args[5];
        slot.mode = args[7];
        if (mode == "--resume-campaign") slot.load(args[0]);
        const auto aux = fs::absolute(args[3]);
        return RunTacticalReplay(args, {}, [&](SpellMap& map, const ReplayAdvance& advance) {
            // Legacy strategy readers expect a data directory beside the game.
            fs::create_directory("data");
            for (const auto* name : {"C_NAMES.DEF", "units.json"})
                fs::copy_file(aux / name, fs::path("data") / name);
            PlayCampaign(map, advance, slot);
        }, &slot.progress);
    }
    return RunTacticalReplay(args, mode == "--render-replay" ? RenderReplayFrames : nullptr);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
