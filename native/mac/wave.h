#pragma once
#include "spell_sound.h"
#include <bit>
#include <cstring>

#include <cstddef>
#include <cstdint>
#include <vector>

namespace wave_detail {
inline void Put16(std::vector<uint8_t>& o, uint16_t v) {
    o.push_back(static_cast<uint8_t>(v));
    o.push_back(static_cast<uint8_t>(v >> 8));
}

inline void Put32(std::vector<uint8_t>& o, uint32_t v) {
    o.push_back(static_cast<uint8_t>(v));
    o.push_back(static_cast<uint8_t>(v >> 8));
    o.push_back(static_cast<uint8_t>(v >> 16));
    o.push_back(static_cast<uint8_t>(v >> 24));
}

inline void PutTag(std::vector<uint8_t>& o, const char* tag) {
    for (int i = 0; i < 4; ++i) o.push_back(static_cast<uint8_t>(tag[i]));
}
}  // namespace wave_detail

inline std::vector<uint8_t> Wave(const SpellSample& s) {
    constexpr std::size_t kMaxPayload = 64u * 1024u * 1024u;
    if (s.fs < 8000 || s.fs > 96000) return {};
    if (s.samples <= 0 || s.data.empty()) return {};
    if (s.channels != 1 && s.channels != 2) return {};

    const std::size_t channels = static_cast<std::size_t>(s.channels);
    const std::size_t frames = static_cast<std::size_t>(s.samples);
    if (frames > s.data.size() / channels) return {};
    const std::size_t sampleCount = frames * channels;
    if (sampleCount > kMaxPayload / sizeof(int16_t)) return {};
    const std::size_t payload = sampleCount * sizeof(int16_t);

    const uint16_t blockAlign =
        static_cast<uint16_t>(channels * sizeof(int16_t));
    const uint32_t rate = static_cast<uint32_t>(s.fs);

    std::vector<uint8_t> out;
    out.reserve(44 + payload);
    wave_detail::PutTag(out, "RIFF");
    wave_detail::Put32(out, static_cast<uint32_t>(36 + payload));
    wave_detail::PutTag(out, "WAVE");
    wave_detail::PutTag(out, "fmt ");
    wave_detail::Put32(out, 16);
    wave_detail::Put16(out, 1);
    wave_detail::Put16(out, static_cast<uint16_t>(channels));
    wave_detail::Put32(out, rate);
    wave_detail::Put32(out, rate * blockAlign);
    wave_detail::Put16(out, blockAlign);
    wave_detail::Put16(out, 16);
    wave_detail::PutTag(out, "data");
    wave_detail::Put32(out, static_cast<uint32_t>(payload));
    static_assert(std::endian::native == std::endian::little);
    out.resize(44 + payload);
    std::memcpy(out.data() + 44, s.data.data(), payload);
    return out;
}
