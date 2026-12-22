#pragma once
#include "tactical_replay.h"

std::string jsonString(const std::string& text);
// Return true at a campaign boundary, leaving its one response to the caller.
bool PlayBattle(SpellMap& map, const ReplayAdvance& advance, bool campaign,
                const std::function<void()>& retreat = {});
void PlaySession(SpellMap& map, const ReplayAdvance& advance);
void PlayCampaign(SpellMap& map, const ReplayAdvance& advance);
