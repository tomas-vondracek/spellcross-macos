// Diagnostic driver for the production Reloaded loaders. No renderer or user profile.
#include "fs_archive.h"
#include "fsu_archive.h"
#include "level.h"
#include "other.h"

#include <algorithm>
#include <array>
#include <bit>
#include <cstring>
#include <unistd.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace fs = std::filesystem;
static_assert(std::endian::native == std::endian::little);

static void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

static void fixture(const fs::path& path, const char* name, const std::string& payload) {
    std::ofstream out(path, std::ios::binary);
    const uint32_t count = 1, offset = 25, size = payload.size();
    std::array<char, 13> member{};
    check(std::strlen(name) < member.size(), "test name too long");
    std::memcpy(member.data(), name, std::strlen(name));
    out.write(reinterpret_cast<const char*>(&count), 4);
    out.write(member.data(), member.size());
    out.write(reinterpret_cast<const char*>(&offset), 4);
    out.write(reinterpret_cast<const char*>(&size), 4);
    out.write(payload.data(), size);
    check(out.good(), "cannot write synthetic archive");
}

static void synthetic(const fs::path& temp) {
    const auto dir = temp / "Příliš žluťoučký 🐎";
    fs::create_directory(dir);
    const auto wide = char2wstring(dir.string().c_str());
    check(wstring2string(wide) == dir.string(), "non-ASCII path round trip");
    check(wstring2string(std::wstring(L"a\0b", 3)) == std::string("a\0b", 3), "embedded NUL lost");
    bool invalid = false;
    try { char2wstring("\xff"); } catch (const std::range_error&) { invalid = true; }
    check(invalid, "invalid UTF-8 accepted");

    const auto a = dir / "COMMON.FS", b = dir / "aux.FS";
    const std::string bytes("a\0b", 3);
    fixture(a, "FIRST.DEF", bytes);
    fixture(b, "SECOND.DEF", "other");
    FSarchive archive(a.wstring(), FSarchive::Options::NO_LOAD);
    archive.Append(b.wstring(), FSarchive::Options::NO_LOAD);
    check(archive.GetFile("first.Def") == bytes && archive.GetFile("SECOND.DEF") == "other",
          "lazy lookup used wrong archive");
    check(!archive.FreeFileData("first.def") && archive.GetFile("FIRST.DEF") == bytes, "reload");
    check(archive.GetFile("missing", nullptr, nullptr) != 0, "missing file accepted");
    check(!archive.DumpToFolder(dir), "cache creation");
    const auto cache = dir / "COMMON";
    std::ofstream(cache / "FIRST.DEF", std::ios::binary) << "bad";
    std::ofstream(cache / "stale") << "old";
    check(!archive.DumpToFolder(dir, true, true, true), "cache repair");
    std::string repaired(3, ' ');
    std::ifstream(cache / "FIRST.DEF", std::ios::binary).read(repaired.data(), 3);
    check(repaired == bytes && !fs::exists(cache / "stale"), "incorrect cache repair");
    fs::remove(cache / "FIRST.DEF");
    fs::create_symlink(a, cache / "FIRST.DEF");
    check(archive.DumpToFolder(dir, false) != 0, "followed cache symlink");
    fixture(b, "../escape", "bad");
    check(FSarchive(b.wstring()).DumpToFolder(dir) != 0 && !fs::exists(dir / "escape"), "unsafe name");
    fs::resize_file(b, 25);
    bool rejected = false;
    try { archive.Append(b.wstring()); } catch (const std::runtime_error&) { rejected = true; }
    check(rejected && archive.Count() == 2, "truncated archive accepted or partially appended");

    // A one-byte prefix places the little-endian LZ header at an odd address.
    std::array<uint8_t, 6> packed{0, 0, 1, 9, 0x20, 0x80};
    LZWexpand decoder(1);
    check(decoder.Decode(packed.data()+1, packed.data()+6) == std::vector<uint8_t>{'A'}, "LZ literal");
    check(decoder.Decode(packed.data()+1, packed.data()+3).empty(), "short LZ header accepted");
    // Codes A, B, AB, reset, C: the dictionary copy after reset overlaps its source.
    std::array<uint8_t, 9> reset{0, 1, 9, 0x20, 0x90, 0xa0, 0x30, 0x02, 0x18};
    const std::string compressed(reinterpret_cast<const char*>(reset.data()), reset.size());
    fixture(a, "FIRST.LZ", compressed);
    fixture(b, "SECOND.LZ", compressed);
    FSarchive lazy(a.wstring(), FSarchive::Options::NO_LOAD | FSarchive::Options::DELZ_ALL);
    lazy.Append(b.wstring(), FSarchive::Options::NO_LOAD);
    check(lazy.GetFile("FIRST.LZ") == "ABABC" && lazy.GetFile("SECOND.LZ") == compressed,
          "per-member compression settings or dictionary reset lost");

    // Directory fits, but the worker's resource points past EOF.
    auto broken = (dir / "bad.FSU").wstring();
    const std::array<uint8_t, 17> fsu{0,0,0,0, 1,0,0,0, 'T','E','S','T','_', 17,0,0,0};
    std::ofstream(fs::path(broken), std::ios::binary).write(reinterpret_cast<const char*>(fsu.data()), fsu.size());
    rejected = false;
    try { FSUarchive invalidUnits(broken); } catch (const std::runtime_error&) { rejected = true; }
    check(rejected, "invalid FSU resource offset accepted");
}

static void retail(const fs::path& data, const fs::path& aux, const fs::path& cache) {
    // Same common/terrain loading options and auxiliary layers as SpellData.
    FSarchive common((data / "COMMON.FS").wstring(), FSarchive::Options::DELZ_ALL);
    check(common.Count() == 1136 && !common.DumpToFolder(cache, true, true, true), "COMMON export");
    for (const auto* name : {"T11.FS", "PUST.fs", "DEVAST.fs"}) {
        FSarchive terrain((data / fs::path(name).replace_extension(".FS")).wstring());
        terrain.Append((aux / name).wstring());
        check(!terrain.DumpToFolder(cache, true, true, true), "terrain export");
    }
    LevelData level;
    std::string error;
    if (!LevelLoader().LoadLevelDef((cache / "COMMON/LEVEL_01.DEF").string(), level, &error))
        throw std::runtime_error(error);
    check(!level.territories.empty() && iequals(level.territories.front().intro_mission, "M01_01A"),
          "wrong opening mission");
    const auto mission = level.territories.front().intro_mission + ".DEF";
    check(common.GetFile(mission.c_str()).find("MissionMap(M01_01)") != std::string::npos, "mission map");
    check(common.GetFile("M01_01.DTA").size() == 38991, "map payload");
    check(FSarchive((data / "TEXTS.FS").wstring()).Count() == 647, "TEXTS archive");
    check(FSarchive((data / "INFO.FS").wstring()).Count() == 634, "INFO archive");

    auto path = (data / "UNITS.FSU").wstring();
    FSUarchive units(path);
    check(units.GetCount() == 137, "unit resource count");
    auto* sample = units.GetResource("abrms");
    check(sample && !sample->list.empty() && sample->list.size() == sample->tot_sprites, "unit sprite data");
    std::vector<uint8_t> pixels(512 * 512);
    sample->list.front()->Render(pixels.data(), pixels.data() + pixels.size(), 256, 256, 512, nullptr);
    check(std::ranges::any_of(pixels, [](auto pixel) { return pixel != 0; }), "empty sprite render");
    check(!units.LoadAuxData((aux / "units.fsa").wstring()), "unit fire origins");
    const auto context = (cache.parent_path() / "příloha.fsa").wstring();
    check(!units.SaveAuxData(context) && !units.LoadAuxData(context), "auxiliary data round trip");
    fs::resize_file(context, 25);
    check(units.LoadAuxData(context) != 0, "truncated unit context accepted");
    std::cout << "M01_01A: 7 archives loaded, " << units.GetCount() << " unit resources\n";
}

int main(int argc, char** argv) try {
    if (argc == 1) {
        auto pattern = (fs::temp_directory_path() / "spellcross-XXXXXX").string();
        check(mkdtemp(pattern.data()) != nullptr, "cannot create test directory");
        try { synthetic(pattern); }
        catch (...) { fs::remove_all(pattern); throw; }
        fs::remove_all(pattern);
    } else {
        check(argc == 4, "expected retail directory, auxiliary directory and new scratch directory");
        check(fs::create_directory(argv[3]), "scratch directory already exists");
        retail(argv[1], argv[2], fs::path(argv[3]) / "cache");
    }
} catch (const std::exception& e) {
    std::cerr << "Archive check failed: " << e.what() << '\n';
    return 1;
}
