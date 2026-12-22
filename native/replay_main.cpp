// Command-line entry point only. RunTacticalReplay owns loading, simulation and reporting.
#include "tactical_replay.h"
#include <filesystem>
#include <iostream>

int main(int argc, char** argv) try {
    if (argc != 10 || std::string_view(argv[1]) != "--tactical-replay") {
        std::cerr << "usage: tactical_replay --tactical-replay SAVE DATA CD AUX NEW_SCRATCH SEED MAX_TICKS original|enhanced\n";
        return 2;
    }
    std::vector<std::wstring> args;
    for (int i = 2; i < argc; ++i)
        args.push_back(std::filesystem::path(argv[i]).wstring());
    return RunTacticalReplay(args);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
