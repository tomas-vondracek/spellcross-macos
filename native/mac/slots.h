#pragma once
#include "../campaign_save.h"
#include "tactical_rng.h"
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <unistd.h>

// A trusted same-build checkpoint. The legacy tactical serializer omits parts
// of a live campaign (including the current round). Keep a full strategic
// snapshot and only the validated orders since deployment. Replaying a battle
// runs the real simulation without presentation, never a sequence of clicks.
class GameSlots {
    using Path = std::filesystem::path;
    static constexpr size_t limit = 16*1024*1024;
    static constexpr std::string_view fixture = "SC-MAC-1 CZ 197 original";
    const bool allowFixture = std::getenv("SC_NO_FIXTURE") == nullptr;
    const bool english = std::getenv("SC_ENGLISH") != nullptr;
    const std::string_view campaignHeader = english ? "SC-MAC-2 EN 197 original DEF" : "SC-MAC-2 CZ 197 original DEF";
    const std::string_view liveHeader = english ? "SC-MAC-3 EN original DEF" : "SC-MAC-3 CZ original DEF";
    const std::string_view enhancedHeader = english ? "SC-MAC-4 EN enhanced DEF" : "SC-MAC-4 CZ enhanced DEF";
    Path directory;
    std::vector<std::string> moves;
    size_t cursor = 0;
    int stopAfter = -1;
    std::string base, expected, streams;
    static void require(bool ok) {
        if (!ok) throw std::runtime_error("invalid or incompatible Mac checkpoint");
    }
    Path path(int number) const {
        require(number >= 0 && number <= 4 && directory.is_absolute());
        return directory / ("slot-" + std::to_string(number) + ".scmac");
    }
    static std::string read(const Path& file) {
        require(std::filesystem::is_regular_file(std::filesystem::symlink_status(file)));
        auto n = std::filesystem::file_size(file);
        require(n && n <= limit);
        std::string data(n,'\0');
        std::ifstream in(file, std::ios::binary);
        require(in.read(data.data(), n) && in.peek() == EOF);
        return data;
    }
    // Detect incomplete copies and accidental damage before parsing an engine
    // checkpoint. Slots are local game state, not an untrusted import format.
    static uint64_t checksum(std::string_view data, uint64_t value = 14695981039346656037ULL) {
        for (unsigned char c : data) value = (value ^ c) * 1099511628211ULL;
        return value;
    }
    // A pre-contact battle can reconstruct identically under either rule.
    // Bind the new header to its body; keep v1–v3 checksums byte-compatible.
    uint64_t slotChecksum(std::string_view body) const {
        return enhanced ? checksum(body, checksum(enhancedHeader)) : checksum(body);
    }
    static bool validLength(const std::string& command) {
        return !command.empty() && command.size() < (command.starts_with("members ") ? 4096u : 128u);
    }
    void unpack(const Path& file) {
        const auto bytes = read(file);
        std::istringstream input(bytes);
        std::string header;
        uint64_t check;
        require(std::getline(input, header) && ((allowFixture && !english && header == fixture) ||
                header == campaignHeader || header == liveHeader || header == enhancedHeader) &&
                (input >> check) && input.get() == '\n');
        enhanced = header == enhancedHeader;
        live = enhanced || header == liveHeader;
        retail = live || header == campaignHeader;
        require(slotChecksum(std::string_view(bytes).substr(size_t(input.tellg()))) == check);
        if (live) require((input >> initial >> samples >> ambientMs >> std::quoted(hudButton)) &&
                          input.get() == '\n' && ambientMs >= 0 && ambientMs <= 19000 && hudButton.size() < 32);
        size_t count, baseSize, publicSize;
        require((input >> count >> baseSize >> publicSize >> std::quoted(streams)) && input.get() == '\n' &&
            count <= 100000 && baseSize <= limit && publicSize && publicSize <= limit);
        moves.resize(count);
        for (auto& command : moves)
            require(std::getline(input,command) && validLength(command));
        base.resize(baseSize);
        expected.resize(publicSize);
        require(input.read(base.data(), baseSize) && input.read(expected.data(),publicSize) && input.peek() == EOF);
        require(!base.empty() || !moves.empty() || expected.starts_with(R"({"phase":"player")"));
    }
public:
    bool replaying = false, writable = true, retail = std::getenv("SC_RETAIL") != nullptr;
    // Only the launcher starts live games. Direct engine runs remain
    // seed-controlled. An existing slot always selects its original policy.
    bool live = retail && std::getenv("SC_LIVE");
    bool enhanced = false;
    uint32_t initial = 1;
    bool samples = !std::getenv("SC_NO_SAMPLES");
    int ambientMs = 0;
    std::string hudButton;
    std::string pending, state;
    int restore = -1;
    void start(CampaignSave& campaign) {
        if (const char* root = std::getenv("SC_SAVE_ROOT")) directory = root;
        const char* number = std::getenv("SC_RESTORE");
        if (!number || !*number) {
            enhanced = campaign.mode == L"enhanced";
            const char* start = std::getenv("SC_START_STREAM");
            if (live && start) {
                std::istringstream input(start);
                require((input >> initial) && std::to_string(initial) == start);
            }
            return;
        }
        require(std::strlen(number) == 1 && *number >= '0' && *number <= '4');
        restore = *number-'0';
        unpack(path(restore));
        // CampaignSave validates the embedded mode during load, before any
        // tactical journal is executed or the active child is replaced.
        campaign.mode = enhanced ? L"enhanced" : L"original";
        if (!base.empty()) {
            // Before RunTacticalReplay changes cwd: the child owns this fresh
            // private directory, not the directory containing the user's slot.
            std::ofstream out("resume.scstrategy",std::ios::binary);
            out << base;
            out.close();
            require(bool(out));
            campaign.load("resume.scstrategy");
        }
        replaying = true;
    }
    bool available(int number) const {
        std::error_code ec;
        return !directory.empty() && std::filesystem::is_regular_file(std::filesystem::symlink_status(path(number),ec));
    }
    bool needsFixture(int number) const {
        if (allowFixture) return false;
        char header[64]{};
        std::ifstream file(path(number),std::ios::binary);
        return file.getline(header,sizeof header) && fixture == header;
    }
    int latest() const {
        std::filesystem::file_time_type newest = std::filesystem::file_time_type::min();
        int found = -1;
        for (int i=0; i<=4; ++i) if (available(i) && !needsFixture(i)) {
            std::error_code ec;
            const auto time = std::filesystem::last_write_time(path(i), ec);
            if (!ec && time > newest) { newest = time; found = i; }
        }
        return found;
    }
    std::wstring description(int number) const {
        try {
            if (needsFixture(number)) return L"SC-MAC-1 (opening.scsave)";
            GameSlots copy;
            copy.unpack(path(number));
            auto at = copy.expected.find("\"turn\":");
            if (at == std::string::npos) return L"?";
            auto turn = std::to_wstring(std::stoi(copy.expected.substr(at+7)));
            if (copy.enhanced) turn += english ? L"  /  Enhanced" : L"  /  Rozšířená";
            else turn += english ? L"  /  Original" : L"  /  Původní";
            auto mission = copy.expected.find("\"mission\":\"");
            if (mission == std::string::npos) return (english ? L"Strategy  /  " : L"Strategie  /  ") + turn;
            auto name = copy.expected.substr(mission+11,7);
            return std::wstring(name.begin(),name.end()) + L"  /  " + turn;
        } catch (const std::exception&) { return L"!"; }
    }
    bool save(int number) const {
        // Legacy diagnostic formats cannot encode Enhanced rules, including
        // after a strategic checkpoint has refreshed the writable flag.
        if ((enhanced && !live) || directory.empty() || replaying || !writable || state.empty()) return false;
        try {
            std::ostringstream data;
            if (live) data << initial << ' ' << samples << ' ' << ambientMs << ' ' << std::quoted(hudButton) << '\n';
            data << moves.size() << ' ' << base.size() << ' ' << state.size() << ' '
                 << std::quoted(spellcross_tactical::rng::CaptureStreams()) << '\n';
            for (const auto& order : moves) {
                require(validLength(order));
                data << order << '\n';
            }
            data << base << state;
            const auto body = data.str();
            require(body.size()+128 <= limit && moves.size() <= 100000);
            const auto dest = path(number);
            const auto tmp = dest.string()+".tmp."+std::to_string(getpid());
            struct Cleanup { Path file; ~Cleanup(){ std::error_code ec; std::filesystem::remove(file, ec); } } cleanup{tmp};
            std::ofstream out(tmp, std::ios::binary | std::ios::noreplace);
            const auto header = enhanced ? enhancedHeader : live ? liveHeader : retail ? campaignHeader : fixture;
            out << header << '\n' << slotChecksum(body) << '\n' << body;
            out.close();
            if (!out) return false;
            std::filesystem::rename(tmp, dest);
            return true;
        } catch (const std::exception&) { return false; }
    }
    // Draws outside simulation (e.g. visiting a paused menu) depend on
    // presentation, which isn't replayed. Keep their order relative to orders.
    void recordSample() {
        require(live && !replaying);
        moves.emplace_back("sample");
    }
    int presentationDraw() {
        recordSample();
        return spellcross_tactical::rng::LegacyDraw();
    }
    bool input(std::string& line) {
        if (replaying) {
            while (live && cursor < moves.size() && moves[cursor] == "sample") {
                spellcross_tactical::rng::LegacyDraw();
                ++cursor;
            }
            line = cursor == moves.size() ? "observe" : moves[cursor++];
            if (line.starts_with("interrupted ")) {
                std::istringstream saved(line.substr(12));
                require((saved >> stopAfter) && stopAfter >= 0 && saved.get() == ' ' &&
                        std::getline(saved,line) && (line.starts_with("group_move ") || line.starts_with("reserve_move ")));
            }
        } else if (!std::getline(std::cin,line)) return false;
        if (line.ends_with('\r')) line.pop_back();
        pending = line;
        return true;
    }
    bool stopMarch(unsigned elapsed) {
        if (replaying) {
            if (stopAfter < 0 || elapsed != static_cast<unsigned>(stopAfter)) return false;
            stopAfter = -1;
            return true;
        }
        if (!std::getenv("SC_MARCH")) return false;
        // Exactly one answer from the launcher per poll. Never consume a
        // subsequent gameplay command or allow a late stop into another move.
        std::cout << "MARCH\n" << std::flush;
        std::string answer;
        if (!std::getline(std::cin,answer) || (answer != "go" && answer != "stop"))
            throw std::runtime_error("formation input closed");
        if (answer == "go") return false;
        require(pending.starts_with("group_move ") || pending.starts_with("reserve_move "));
        pending = "interrupted " + std::to_string(elapsed) + ' ' + pending;
        return true;
    }
    void strategy(bool success) {
        if (replaying && cursor < moves.size()) return;
        writable = success;
        base.clear();
        if (success) {
            try { base = read("campaign.scstrategy"); }
            catch (const std::exception&) { writable = false; }
        }
        moves.clear();
        pending.clear();
    }
    // Finish loading only if public state AND both random streams agree. A
    // failed candidate process never replaces the currently playable session.
    bool settled(const std::string& response, bool ok) {
        const bool tactic = response.starts_with(R"({"phase":"player")");
        const bool strategic = response.starts_with(R"({"phase":"strategy")");
        if (replaying) {
            require(ok && stopAfter < 0);
            if (cursor < moves.size()) return false;
            require((tactic || strategic) && response == expected && streams == spellcross_tactical::rng::CaptureStreams());
            replaying = false;
            pending.clear();
        }
        if (ok && !pending.empty() && pending != "observe" && !strategic) moves.push_back(pending);
        const bool autoSave = writable && ok && pending == "end_turn" && tactic;
        pending.clear();
        if (tactic || strategic) state = response;
        if (autoSave && !directory.empty() && !save(0)) std::cerr << "Cannot publish autosave\n";
        return true;
    }
};
