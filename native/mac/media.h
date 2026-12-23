#pragma once
#include "audio.h"
#include "wave.h"
#include "spell_midi.h"
#include "spell_video.h"
#include "menu_video_names.h"
#include <chrono>
#include <filesystem>
#include <fstream>

// A desktop presentation never advances the simulation. Decode one archive
// member at a time; don't retain an entire MOVIE.FS between scenes.
class DesktopMedia {
    std::filesystem::path root, musicPath;
    spellcross_original_music::Tracks tracks;
    std::string current, context;
    bool paused = false;
    double gain = -1;
    unsigned effects = 0;
    bool haveMusic = false;
    std::map<std::string, MacAudio::Bytes> cached;
    unsigned scene = 0;

    MacAudio::Bytes midi(const std::string& name) const {
        FSarchive music(musicPath.wstring(),FSarchive::Options::DELZ_ALL);
        for (auto* file : music.GetFiles()) {
            if (std::filesystem::path(file->name).stem() != name) continue;
            auto& data = file->data;
            if (data.size() < 12) break;
            if (!std::memcmp(data.data(),"MThd",4)) return data;
            uint8_t* bytes = nullptr;
            uint32_t size = 0;
            if (std::memcmp(data.data(),"FORM",4) || Convert_xmi2midi(data.data(),data.size(),&bytes,&size,0)) break;
            std::unique_ptr<uint8_t,decltype(&std::free)> converted(bytes,std::free);
            return {bytes, bytes+size};
        }
        return {};
    }
public:
    const bool enabled = std::getenv("SC_MEDIA") != nullptr;
    const bool offline = !enabled || std::string_view(std::getenv("SC_MEDIA")) != "play";
    void start(const std::filesystem::path& data) {
        if (!enabled) return;
        root = data;
        const char* configured = std::getenv("SC_MUSIC");
        musicPath = configured ? std::filesystem::path(configured) : root/"MUSIC.FS";
        if (!std::filesystem::is_regular_file(musicPath)) return;
        std::ifstream in("temp/COMMON/MUSIC.DEF");
        tracks = spellcross_original_music::Parse(std::string(std::istreambuf_iterator<char>(in), {}));
    }
    bool effect(SpellData& data, SpellSound* owner, SpellSample* sample, double left = 1, double right = 1) {
        if (!enabled) return false;
        if (!sample) { if (owner) MacAudio::stop(owner); return false; }
        double volume = data.sounds->channels->GetVolume() * std::max(left,right);
        if (!MacAudio::play(Wave(*sample),owner,volume,right-left,false,offline)) return false;
        ++effects;
        return true;
    }
    void music(SpellData& data, std::string alias, bool menu = false) {
        if (!enabled) return;
        if (!menu) context = alias;
        alias = spellcross_original_music::Normalize(alias);
        double volume = data.midi->GetVolume();
        if (alias != current) {
            current = alias;
            MacAudio::stopMusic();
            haveMusic = false;
            auto it = tracks.find(current);
            if (it != tracks.end()) {
                try {
                    const auto& name = it->second.midi;
                    if (!cached.contains(name)) cached.emplace(name,midi(name));
                    haveMusic = MacAudio::music(cached.at(name),volume,offline);
                }
                catch (const std::exception& e) { std::cerr << "Music: " << e.what() << '\n'; }
            }
        }
        if (gain != volume || paused != menu) MacAudio::mix(volume,menu);
        gain = volume;
        paused = menu;
    }
    void resume(SpellData& data) { music(data,context); }
    void report() const {
        if (enabled && offline) std::cout << ",\"effects\":" << effects << ",\"music\":" << jsonString(haveMusic ? current : "");
    }
    // The adapter asks for a new frame at presentation time. Late requests
    // seek by elapsed time instead of slowing the soundtrack or simulation.
    void movie(SpellData& data, std::string name, const std::function<void(std::vector<uint8_t>&)>& present) {
        if (!enabled || name.empty()) return;
        namespace fs = std::filesystem;
        name = spellcross_original_music::Normalize(fs::path(name).filename().string());
        const auto ext = fs::path(name).extension();
        if (ext != ".CAN" && ext != ".DPK" && ext != ".DP2" && ext != ".SMK") return;
        std::unique_ptr<SpellVideo> clip;
        try {
            FSarchive archive((root/(ext == ".DP2" ? "SPEAKER.FS" : "MOVIE.FS")).wstring(), FSarchive::Options::NO_LOAD);
            clip = std::make_unique<SpellVideo>(&archive,name);
        } catch (const std::exception& e) {
            std::cerr << "Movie " << name << ": " << e.what() << '\n';
            return;
        }
        const auto [w,h] = clip->GetResolution();
        auto* sound = clip->GetSound();
        auto wav = Wave(*sound);
        if (w <= 0 || h <= 0 || wav.empty() || !clip->GetFramesCount()) return;
        const double duration = double(sound->samples)/sound->fs;
        const double scale = std::min(double(CanvasWidth)/w,double(CanvasHeight)/h);
        const int dw = int(w*scale), dh = int(h*scale);
        std::vector<uint8_t> bgr(FrameBytes);
        MacAudio::mix(0,true);
        const bool audio = MacAudio::play(wav,nullptr,data.sounds->channels->GetVolume(),0,true,offline);
        using Clock = std::chrono::steady_clock;
        const auto start = Clock::now();
        double time = 0;
        ++scene;
        int last = -1;
        while (time < duration) {
            int frame = clip->GetFrameID(time);
            if (frame != last) {
                const auto* src = clip->GetFrame(frame);
                const auto* pal = clip->GetPalette(frame);
                if (!src || !pal) break;
                for (int y=0; y<dh; ++y) {
                    auto* dest = bgr.data()+3*((y+(CanvasHeight-dh)/2)*CanvasWidth+(CanvasWidth-dw)/2);
                    for (int x=0; x<dw; ++x) {
                        const auto* rgb = pal+3*src[(y*h/dh)*w+x*w/dw];
                        *dest++=rgb[2]; *dest++=rgb[1]; *dest++=rgb[0];
                    }
                }
                present(bgr);
                last = frame;
            }
            std::ostringstream state;
            state << R"({"phase":"movie","clip":)" << jsonString(name) << ",\"scene\":" << scene << ",\"frame\":" << frame
                  << ",\"duration\":" << duration << ",\"audio\":" << std::boolalpha << audio << '}';
            replyToPlayer(state.str(),true);
            std::string input;
            if (!std::getline(std::cin,input)) throw std::runtime_error("movie closed");
            if (input == "dismiss" || input == "accept" || input.starts_with("click ")) break;
            if (offline) { if (input == "video") time += 1; }
            else time = std::chrono::duration<double>(Clock::now()-start).count();
        }
        MacAudio::silence();
        MacAudio::mix(data.midi->GetVolume(),paused);
    }
};
