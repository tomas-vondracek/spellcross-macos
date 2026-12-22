#pragma once
#include "tactical_replay.h"
#include <cstdint>
#include <filesystem>

// Native-only, trusted diagnostic slot. Keep the engine JSON untouched and
// carry session-only state alongside it in a single atomically published file.
struct CampaignSave {
    ReplayProgress progress;
    std::wstring seed, mode;
    unsigned chapter = 0;
    bool lastWon = false;
    uint32_t nextUnit = 0, nextOfficer = 0;
    std::vector<uint32_t> selection;
    std::vector<std::string> messages;
    std::string streams, json;

    void load(const std::filesystem::path& path);
    void publish(const std::filesystem::path& checkpoint) const;
};
