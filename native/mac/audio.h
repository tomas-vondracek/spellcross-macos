#pragma once
#include <cstdint>
#include <vector>

// One backend per engine process. No audio device is opened by a probe.
namespace MacAudio {
using Bytes = std::vector<uint8_t>;
bool music(const Bytes& midi, double volume, bool offline);
void mix(double volume, bool pauseEffects);
void stopMusic();
bool play(const Bytes& wav, const void* owner, double volume, double pan, bool movie, bool offline);
void pan(const void* owner, double volume, double balance);
void stop(const void* owner);
void silence();
}
