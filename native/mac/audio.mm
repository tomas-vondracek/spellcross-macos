#import <AVFAudio/AVFAudio.h>
#import <AudioToolbox/AudioToolbox.h>
#include "audio.h"
#include <cmath>

namespace MacAudio {
namespace {
AVAudioEngine *engine;
AVAudioSequencer *sequence;
AVAudioPlayer *film;
NSMutableDictionary<NSValue *, AVAudioPlayer *> *loops;
NSMutableArray<AVAudioPlayer *> *shots;
NSData *data(const Bytes& bytes) { return [NSData dataWithBytes:bytes.data() length:bytes.size()]; }
}

void stopMusic() {
    [sequence stop];
    [engine stop];
    sequence = nil;
    engine = nil;
}

// Apple's built-in General MIDI instrument, never an external MIDI endpoint.
// Connect all tracks to one multitimbral synth and loop on a common downbeat.
bool music(const Bytes& midi, double volume, bool offline) {
    stopMusic();
    if (midi.empty()) return false;
    @autoreleasepool {
        AVAudioEngine *graph = [AVAudioEngine new];
        AVAudioFormat *format = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:44100 channels:2];
        NSError *error = nil;
        if (offline && ![graph enableManualRenderingMode:AVAudioEngineManualRenderingModeOffline
                           format:format maximumFrameCount:4096 error:&error]) return false;
        AudioComponentDescription desc = {kAudioUnitType_MusicDevice, kAudioUnitSubType_DLSSynth,
                                          kAudioUnitManufacturer_Apple, 0, 0};
        AVAudioUnitMIDIInstrument *synth = [[AVAudioUnitMIDIInstrument alloc] initWithAudioComponentDescription:desc];
        if (!synth) return false;
        [graph attachNode:synth];
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 270000
        if (@available(macOS 27, *)) {
            if (![graph connect:synth to:graph.mainMixerNode format:format error:&error]) return false;
        } else
#endif
        { [graph connect:synth to:graph.mainMixerNode format:format]; }
        graph.mainMixerNode.outputVolume = volume;
        AVAudioSequencer *song = [[AVAudioSequencer alloc] initWithAudioEngine:graph];
        if (![song loadFromData:data(midi) options:AVMusicSequenceLoadSMF_PreserveTracks error:&error]) return false;
        double length = 0;
        for (AVMusicTrack *track in song.tracks) length = MAX(length, track.lengthInBeats);
        if (!(length > 0)) return false;
        for (AVMusicTrack *track in song.tracks) {
            track.destinationAudioUnit = synth;
            track.loopRange = AVMakeBeatRange(0, length);
            track.numberOfLoops = AVMusicTrackLoopCountForever;
            track.loopingEnabled = YES;
        }
        if (![graph startAndReturnError:&error]) return false;
        [song prepareToPlay];
        if (![song startAndReturnError:&error]) { [graph stop]; return false; }
        if (offline) {
            AVAudioPCMBuffer *buffer = [[AVAudioPCMBuffer alloc] initWithPCMFormat:format frameCapacity:4096];
            bool signal = false;
            for (int n = 0; buffer && !signal && n < 128; ++n) {
                if ([graph renderOffline:4096 toBuffer:buffer error:&error] != AVAudioEngineManualRenderingStatusSuccess) break;
                for (unsigned i = 0; i < buffer.frameLength; ++i)
                    if (std::abs(buffer.floatChannelData[0][i]) > 0.0001f) { signal = true; break; }
            }
            [song stop];
            [graph stop];
            return signal;
        }
        engine = graph;
        sequence = song;
        return true;
    }
}

void mix(double volume, bool pauseEffects) {
    @autoreleasepool {
        engine.mainMixerNode.outputVolume = volume;
        for (AVAudioPlayer *player in loops.allValues) {
            if (pauseEffects) [player pause];
            else if (!player.playing) [player play];
        }
        if (pauseEffects) {
            for (AVAudioPlayer *player in shots) [player stop];
            [shots removeAllObjects];
        }
    }
}

void pan(const void* owner, double volume, double balance) {
    @autoreleasepool {
        AVAudioPlayer *player = loops[[NSValue valueWithPointer:owner]];
        player.volume = volume;
        player.pan = balance;
    }
}

void stop(const void* owner) {
    @autoreleasepool {
        NSValue *key = [NSValue valueWithPointer:owner];
        [loops[key] stop];
        [loops removeObjectForKey:key];
    }
}

bool play(const Bytes& wav, const void* owner, double volume, double pan, bool movie, bool offline) {
    if (wav.empty()) return false;
    @autoreleasepool {
        AVAudioPlayer *player = [[AVAudioPlayer alloc] initWithData:data(wav) error:nullptr];
        if (!player || player.duration <= 0) return false;
        if (offline) return true;
        player.volume = volume;
        player.pan = pan;
        if (owner) player.numberOfLoops = -1;
        if (![player play]) return false;
        if (movie) film = player;
        else if (owner) {
            if (!loops) loops = [NSMutableDictionary dictionary];
            stop(owner);
            loops[[NSValue valueWithPointer:owner]] = player;
        } else {
            if (!shots) shots = [NSMutableArray array];
            for (AVAudioPlayer *old in shots.copy) if (!old.playing) [shots removeObject:old];
            if (shots.count >= 16) { [shots.firstObject stop]; [shots removeObjectAtIndex:0]; }
            [shots addObject:player];
        }
        return true;
    }
}
void silence() { [film stop]; film = nil; }
}
