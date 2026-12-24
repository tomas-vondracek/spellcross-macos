#pragma once
#include "tactical_replay.h"

std::string jsonString(const std::string& text);
void replyToPlayer(const std::string& state, bool ok);
bool readPlayerOrder(std::string& line);
using CanOrder = std::function<bool(const std::string&)>;
using TranslateOrder = std::function<std::string(const std::string&, const CanOrder&)>;
// Return true at a campaign boundary, leaving its one response to the caller.
bool PlayBattle(SpellMap& map, const ReplayAdvance& advance, bool campaign,
                const std::function<void()>& retreat = {},
                const TranslateOrder& translate = {});
void PlaySession(SpellMap& map, const ReplayAdvance& advance);
struct CampaignSave;
class wxImage;
class StrategicLevelFrame;
void PublishStrategicFrame(const wxImage& image);
void PlayCampaign(SpellMap& map, const ReplayAdvance& advance, CampaignSave& slot, bool spectate);
void CheckChapterTransfers(SpellMap& map, const ReplayAdvance& advance, CampaignSave& slot);

// Only installed for the lifetime of a single native desktop session. Normal
// replay, spectator and pilot channels retain their line protocol unchanged.
struct DesktopChannel {
    std::function<bool(std::string&)> input;
    std::function<bool(const std::string&,bool)> output;
    TranslateOrder tactical;
    // Only the desktop can resolve a pointer or a saved march into fog.
    bool resolvedMarch = false;
    bool selectionChanged = false; // group controls change the available actions without changing the selected unit
    std::function<void(bool)> checkpoint;
    std::function<void(StrategicLevelFrame&)> strategy;
    std::function<bool(const std::wstring&,bool)> dialog;
    std::function<void(SpellMap&,bool)> deployment;
    TranslateOrder place;
    std::function<void(SpellMap&, bool)> mission;
    std::function<void(const std::string&)> movie;
    std::function<void(const std::string&)> music;
    std::function<void(bool)> ending;
    std::function<void()> training;
};
inline thread_local DesktopChannel* desktopChannel = nullptr;
