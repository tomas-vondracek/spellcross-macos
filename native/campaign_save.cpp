#include "campaign_save.h"
#include "tactical_rng.h"
#include <fstream>
#include <iomanip>
#include <stdexcept>

namespace fs = std::filesystem;
namespace {
constexpr auto magic = "SC-NATIVE-STRATEGY-1";
constexpr auto maxSize = 8 * 1024 * 1024;

void require(bool ok) {
    if (!ok) throw std::runtime_error("invalid native campaign slot");
}
}

void CampaignSave::load(const fs::path& path) {
    require(fs::is_regular_file(path) && fs::file_size(path) <= maxSize);
    std::ifstream in(path, std::ios::binary);
    in.imbue(std::locale::classic());
    std::string version, storedSeed, storedMode;
    in >> version >> storedSeed >> storedMode >> chapter >> progress.tick >> progress.messages
       >> progress.reactions >> lastWon >> nextUnit >> nextOfficer;
    require(in && version == magic && storedSeed == fs::path(seed).string() && storedMode == fs::path(mode).string()
            && chapter >= 2 && chapter <= 10 && nextUnit && nextOfficer);
    size_t count = 0;
    require((in >> count) && count <= 1024);
    selection.resize(count);
    for (auto& uid : selection) require((in >> uid) && uid != 0);
    require((in >> count) && count <= 1024);
    messages.resize(count);
    for (auto& message : messages) in >> std::quoted(message);
    size_t bytes = 0;
    require((in >> std::quoted(streams) >> bytes) && bytes && bytes <= maxSize && in.get() == '\n');
    json.resize(bytes);
    require(in.read(json.data(), bytes) && in.peek() == std::char_traits<char>::eof());
    progress.resume = true;
}

void CampaignSave::publish(const fs::path& checkpoint) const {
    const auto bytes = fs::file_size(checkpoint);
    require(bytes && bytes <= maxSize);
    std::ifstream source(checkpoint, std::ios::binary);
    const auto tmp = fs::path("campaign.tmp");
    std::ofstream out(tmp, std::ios::binary);
    out.imbue(std::locale::classic());
    out << magic << ' ' << fs::path(seed).string() << ' ' << fs::path(mode).string() << ' ' << chapter << ' '
        << progress.tick << ' ' << progress.messages << ' ' << progress.reactions << ' ' << lastWon << ' '
        << nextUnit << ' ' << nextOfficer << '\n' << selection.size();
    for (auto uid : selection) out << ' ' << uid;
    out << '\n' << messages.size();
    for (const auto& message : messages) out << ' ' << std::quoted(message);
    out << '\n' << std::quoted(spellcross_tactical::rng::CaptureStreams()) << '\n' << bytes << '\n';
    const auto start = out.tellp();
    out << source.rdbuf();
    require(out && out.tellp() - start == static_cast<std::streamoff>(bytes));
    out.close();
    if (!out || fs::file_size(tmp) > maxSize) throw std::runtime_error("cannot write native campaign slot");
    fs::rename(tmp, "campaign.scstrategy");
}
