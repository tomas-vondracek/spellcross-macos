// Native Apple Silicon window. The engine is a child process so its working
// directory, game clock, archive cache and crash lifetime stay session-local.
#import <Cocoa/Cocoa.h>
#include <signal.h>
#include <unistd.h>
#include "canvas.h"
#import "panels.h"

static BOOL probing;
#import "retail.h"

// A running child owns its rules; a restored child selects them from the
// slot before replaying any orders. Probes never touch user preferences.
static BOOL retailLaunch(BOOL english) {
    return !probing || english || [NSProcessInfo.processInfo.environment[@"SC_RETAIL"] isEqual:@"1"];
}
static NSString *const FirePreference = @"NewGameDefensiveFire";
static _Atomic(BOOL) probeOriginalFire;
static NSString *newGameFire(void) {
    BOOL original = probing ? probeOriginalFire :
        [[NSUserDefaults.standardUserDefaults stringForKey:FirePreference] isEqual:@"original"];
    return original ? @"original" : @"enhanced";
}
static BOOL selectNewGameFire(NSString *mode) {
    if (![@[@"enhanced", @"original"] containsObject:mode]) return NO;
    if (probing) probeOriginalFire = [mode isEqual:@"original"];
    else [NSUserDefaults.standardUserDefaults setObject:mode forKey:FirePreference];
    return YES;
}

@interface Child : NSObject
@property(nonatomic, copy) NSDictionary *retail;
@property(nonatomic, copy) NSString *startStream;
@property(atomic) BOOL stopMarch;
- (BOOL)startAt:(NSString *)root restore:(NSString *)number;
- (void)cancel;
- (NSDictionary *)cursorBitmaps;
- (NSDictionary *)send:(NSString *)order frame:(void (^)(NSData *))present;
- (void)stop;
@end

@implementation Child {
    NSTask *_task;
    NSFileHandle *_input;
    FILE *_output;
    NSString *_temporary;
    dispatch_semaphore_t _exited;
}
- (BOOL)startAt:(NSString *)root restore:(NSString *)number {
    NSBundle *bundle = NSBundle.mainBundle;
    NSString *resources = bundle.resourcePath;
    if (!resources) return NO;
    NSString *folder = self.retail[@"folder"];
    if (!folder) return NO;
    BOOL english = [self.retail[@"edition"] isEqual:@"en"];
    NSString *lesson = [number hasPrefix:@"TUT"] ? number : nil;
    if (lesson) number = nil;
    NSString *path = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
    NSError *error = nil;
    if (![NSFileManager.defaultManager createDirectoryAtPath:path withIntermediateDirectories:NO
            attributes:@{NSFilePosixPermissions: @0700} error:&error]) {
        NSLog(@"Cannot create game session: %@", error);
        return NO;
    }
    _temporary = path;
    NSPipe *input = NSPipe.pipe, *output = NSPipe.pipe;
    _task = [NSTask new];
    _task.executableURL = [bundle.executableURL.URLByDeletingLastPathComponent URLByAppendingPathComponent:@"SpellEngine"];
    _task.currentDirectoryURL = [NSURL fileURLWithPath:path isDirectory:YES];
    BOOL retail = retailLaunch(english);
    _task.arguments = @[@"--desktop", [resources stringByAppendingPathComponent:@"opening.scsave"],
                        folder, folder, [resources stringByAppendingPathComponent:@"data"],
                        @"battle", @"197", @"1000000", retail ? newGameFire() : @"original"];
    NSMutableDictionary *environment = [@{@"SC_SAVE_ROOT":root ?: @"", @"SC_RESTORE":number ?: @"",
                          @"HOME":path, @"TMPDIR":path, @"LANG":@"en_US.UTF-8"} mutableCopy];
    if (![bundle pathForResource:@"opening" ofType:@"scsave"]) environment[@"SC_NO_FIXTURE"] = @"1";
    if (english) environment[@"SC_ENGLISH"] = @"1";
    if (lesson) environment[@"SC_LESSON"] = lesson;
    environment[@"SC_MUSIC"] = self.retail[@"music"] ?: @"";
    if (retail) environment[@"SC_RETAIL"] = @"1";
    if (probing && root && [NSProcessInfo.processInfo.environment[@"SC_FAST_PROBE"] isEqual:@"1"])
        environment[@"SC_FAST_PROBE"] = @"1";
    if (!probing) environment[@"SC_MEDIA"] = @"play";
    else if (root && [NSProcessInfo.processInfo.environment[@"SC_MEDIA_PROBE"] isEqual:@"1"])
        environment[@"SC_MEDIA"] = @"offline";
    environment[@"SC_MARCH"] = @"1";
    environment[@"SC_LIVE"] = @"1";
    if (self.startStream) environment[@"SC_START_STREAM"] = self.startStream;
    if (probing && root && [NSProcessInfo.processInfo.environment[@"SC_TEST_NO_SAMPLES"] isEqual:@"1"])
        environment[@"SC_NO_SAMPLES"] = @"1";
    _task.environment = environment;
    _task.standardInput = input;
    _task.standardOutput = output;
    dispatch_semaphore_t exited = dispatch_semaphore_create(0);
    _task.terminationHandler = ^(NSTask *unused) { (void)unused; dispatch_semaphore_signal(exited); };
    if (![_task launchAndReturnError:&error]) {
        _task = nil;
        NSLog(@"Cannot start SpellEngine: %@", error);
        return NO;
    }
    _exited = exited;
    _input = input.fileHandleForWriting;
    int fd = dup(output.fileHandleForReading.fileDescriptor);
    if (fd < 0) return NO;
    _output = fdopen(fd, "r");
    if (!_output) close(fd);
    return _output != NULL;
}

- (NSDictionary *)cursorBitmaps {
    NSMutableDictionary *result = [NSMutableDictionary dictionary];
    NSString *directory = [_temporary stringByAppendingPathComponent:@"battle"];
    for (NSString *name in @[@"pointer", @"wait", @"move", @"select", @"attack", @"info"]) {
        NSString *file = [directory stringByAppendingPathComponent:[name stringByAppendingString:@".rgba"]];
        NSData *data = [NSData dataWithContentsOfFile:file];
        if (data.length < 2) continue;
        const uint8_t *bytes = data.bytes;
        NSUInteger w = bytes[0], h = bytes[1];
        if (!w || !h || w > 64 || h > 64 || data.length != 2 + w * h * 4) continue;
        NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL
            pixelsWide:w pixelsHigh:h bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO
            colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:w * 4 bitsPerPixel:32];
        if (!rep.bitmapData) continue;
        memcpy(rep.bitmapData, bytes + 2, data.length - 2);
        result[name] = rep;
    }
    return result;
}

// A command can produce several animation frames followed by exactly one
// settled public reply. Never accept another click during an enemy turn.
- (NSDictionary *)send:(NSString *)order frame:(void (^)(NSData *))present {
    NSData *request = [[order stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
    if (![_input writeData:request error:NULL]) return nil;
    char *line = NULL;
    size_t capacity = 0;
    NSMutableDictionary *reply = nil;
    NSDictionary *desktop = nil;
    ssize_t count;
    while ((count = getline(&line, &capacity, _output)) > 0) {
        if (strcmp(line, "MARCH\n") == 0) {
            // Only the command reader writes replies. Escape cannot race a
            // normal order or leave a stray line in the next command.
            NSString *answer = self.stopMarch ? @"stop\n" : @"go\n";
            if (![_input writeData:[answer dataUsingEncoding:NSUTF8StringEncoding] error:NULL]) break;
            continue;
        }
        if (strcmp(line, "RGB\n") != 0) {
            NSData *data = [NSData dataWithBytes:line length:count];
            id value = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
            if (![value isKindOfClass:NSDictionary.class]) break;
            if (!desktop && [value[@"desktop"] isKindOfClass:NSDictionary.class]) {
                desktop = value[@"desktop"];
                continue;
            }
            if ([value[@"state"] isKindOfClass:NSDictionary.class]) {
                reply = [value mutableCopy];
                if (desktop) reply[@"desktop"] = desktop;
            }
            break;
        }
        @autoreleasepool {
            NSMutableData *data = [NSMutableData dataWithLength:FrameBytes];
            if (fread(data.mutableBytes, 1, FrameBytes, _output) != FrameBytes) break;
            present(data);
        }
    }
    free(line);
    return reply;
}
- (void)cancel { if (_task.running) [_task terminate]; }
- (void)stop {
    [self cancel];
    // Never delete a live child's cache or keep the Mac waiting on quit.
    if (_exited && dispatch_semaphore_wait(_exited, dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC))) {
        NSLog(@"SpellEngine still exiting; leaving session at %@", _temporary);
        return;
    }
    if (_temporary) [NSFileManager.defaultManager removeItemAtPath:_temporary error:NULL];
}
- (void)dealloc {
    if (_output) fclose(_output);
}
@end

// Load in a second process. Publish neither its frames nor its state until the
// checkpoint has been validated; a bad slot leaves the old battle playable.
@interface Engine : NSObject
@property(atomic) BOOL stopMarch;
- (BOOL)start;
- (BOOL)startWithRetail:(NSDictionary *)retail;
- (NSDictionary *)cursorBitmaps;
- (NSDictionary *)send:(NSString *)order frame:(void (^)(NSData *))present;
- (void)stop;
@end
@implementation Engine {
    Child *_game, *_candidate;
    NSString *_root;
    NSDictionary *_retail;
    BOOL _closed;
}
- (BOOL)start { return [self startWithRetail:activeRetail]; }
- (BOOL)startWithRetail:(NSDictionary *)retail {
    NSFileManager *files = NSFileManager.defaultManager;
    _retail = retail;
    if (!_retail) return NO;
    NSString *edition = [_retail[@"edition"] uppercaseString];
    if (probing) {
        _root = supportRoot();
    } else {
        NSString *folder = [[supportRoot() stringByAppendingPathComponent:@"Saves"] stringByAppendingPathComponent:edition];
        if (folder && [files createDirectoryAtPath:folder withIntermediateDirectories:YES
                            attributes:@{NSFilePosixPermissions:@0700} error:NULL]) _root = folder;
    }
    _game = [Child new];
    _game.retail = _retail;
    return [_game startAt:_root restore:nil];
}
- (BOOL)stopMarch { @synchronized (self) { return _game.stopMarch; } }
- (void)setStopMarch:(BOOL)stop { @synchronized (self) { _game.stopMarch = stop; } }
- (NSDictionary *)cursorBitmaps { return [_game cursorBitmaps]; }
- (NSDictionary *)send:(NSString *)order frame:(void (^)(NSData *))present {
    if ([order isEqual:@"return_menu"]) {
        Child *retire;
        @synchronized (self) {
            if (_closed) return nil;
            retire = _game;
            _game = [Child new];
            _game.retail = _retail;
            if (![_game startAt:_root restore:nil]) { _game = retire; return nil; }
        }
        [retire stop];
        order = @"observe";
    }
    NSDictionary *reply = [_game send:order frame:present];
    BOOL fresh = [reply[@"desktop"][@"panel"] isEqual:@"new_game"];
    if (!fresh && ![reply[@"desktop"][@"panel"] isEqual:@"restore"]) return reply;
    Child *child = [Child new];
    child.retail = _retail;
    if (fresh) child.startStream = reply[@"desktop"][@"stream"];
    @synchronized (self) {
        if (_closed) return nil;
        if ([child startAt:_root restore:reply[@"desktop"][@"action"]]) _candidate = child;
    }
    __weak Engine *owner = self;
    __weak Child *awaiting = child;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 120 * NSEC_PER_SEC), dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        Engine *engine = owner;
        if (engine) @synchronized (engine) {
            if (!engine->_closed && awaiting == engine->_candidate) [engine->_candidate cancel];
        }
    });
    __block NSData *frame = nil;
    NSDictionary *loaded = _candidate ? [child send:fresh ? @"prepare" : @"observe" frame:^(NSData *data){ frame = data; }] : nil;
    BOOL valid = [loaded[@"ok"] boolValue] && (fresh ?
        [loaded[@"state"][@"phase"] isEqual:@"ready"] :
        (frame && [loaded[@"desktop"][@"panel"] isEqual:@"loaded"]));
    Child *retire = child;
    @synchronized (self) {
        if (_closed) return nil;
        _candidate = nil;
        if (valid) { retire = _game; _game = child; }
    }
    [retire stop];
    if (valid) {
        if (fresh) return [child send:@"begin" frame:present];
        present(frame);
        if (![child send:@"activate" frame:present]) return nil;
        return loaded;
    }
    return @{@"state":reply[@"state"], @"ok":@NO, @"desktop":@{@"panel":@"load_failed",
            @"overlay":reply[@"desktop"][@"overlay"] ?: @""}};
}
- (void)stop {
    @synchronized (self) {
        if (_closed) return;
        _closed = YES;
    }
    [_candidate stop];
    [_game stop];
}
@end

static NSBitmapImageRep *bitmap(NSData *data) {
    NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL
        pixelsWide:CanvasWidth pixelsHigh:CanvasHeight bitsPerSample:8 samplesPerPixel:3
        hasAlpha:NO isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:CanvasWidth * 3 bitsPerPixel:24];
    if (!rep.bitmapData || data.length != FrameBytes) return nil;
    memcpy(rep.bitmapData, data.bytes, FrameBytes);
    return rep;
}

// Exercise the actual bundle paths, child, pipe and AppKit pixel format without
// creating NSApplication, touching the desktop or injecting system events.
static BOOL checkViewport(void);
static int probe(void) {
    if (!checkViewport()) return 1;
    Engine *engine = [Engine new];
    BOOL ok = [engine start];
    __block unsigned frames = 0;
    __block NSData *opening = nil;
    __block BOOL same = NO;
    char command[256];
    while (ok && fgets(command, sizeof(command), stdin)) {
        @autoreleasepool {
            command[strcspn(command, "\r\n")] = 0;
            unsigned before = frames;
            NSDictionary *reply = [engine send:[NSString stringWithUTF8String:command] frame:^(NSData *data) {
                NSBitmapImageRep *image = bitmap(data);
                if (image && image.bytesPerRow == CanvasWidth * 3 && !memcmp(data.bytes, image.bitmapData, FrameBytes)) {
                    if (!opening) opening = data;
                    same = [opening isEqualToData:data];
                    ++frames;
                }
            }];
            if (!reply || !frames) { ok = NO; break; }
            if (!before && engine.cursorBitmaps.count != 6) { ok = NO; break; }
            NSMutableDictionary *record = [reply mutableCopy];
            record[@"frames"] = @(frames - before);
            record[@"openingPixels"] = @(same);
            NSData *json = [NSJSONSerialization dataWithJSONObject:record options:0 error:NULL];
            fwrite(json.bytes, 1, json.length, stdout);
            puts("");
            fflush(stdout);
        }
    }
    [engine stop];
    fprintf(stderr, "Spellcross: %u RGB frames\n", frames);
    return ok && frames ? 0 : 1;
}

static const CGFloat Footer = 44;
static NSRect viewport(NSSize bounds) {
    CGFloat scale = MIN(bounds.width / CanvasWidth, (bounds.height - Footer) / CanvasHeight);
    CGFloat w = CanvasWidth * scale, h = CanvasHeight * scale;
    return NSMakeRect((bounds.width - w) / 2, (bounds.height - Footer - h) / 2, w, h);
}

static NSString *clickAt(NSSize size, NSPoint p) {
    NSRect rect = viewport(size);
    if (p.x < NSMinX(rect) || p.y < NSMinY(rect) || p.x >= NSMaxX(rect) || p.y >= NSMaxY(rect)) return nil;
    int x = (p.x - NSMinX(rect)) * CanvasWidth / rect.size.width;
    int y = (p.y - NSMinY(rect)) * CanvasHeight / rect.size.height;
    return [NSString stringWithFormat:@"click %d %d", x, y];
}

static BOOL checkViewport(void) {
    // Logical points, independent of the display backing scale. Check both
    // letterbox orientations, an original-size window and the footer edge.
    NSSize native = NSMakeSize(CanvasWidth, CanvasHeight + Footer);
    NSSize wide = NSMakeSize(1400, CanvasHeight + Footer);
    NSSize tall = NSMakeSize(2 * CanvasWidth, 2 * CanvasHeight + Footer + 160);
    return [clickAt(native, NSMakePoint(445, 96)) isEqual:@"click 445 96"] &&
           [clickAt(wide, NSMakePoint(600, 96)) isEqual:@"click 445 96"] &&
           [clickAt(tall, NSMakePoint(1675, 1241)) isEqual:@"click 837 580"] &&
           !clickAt(native, NSMakePoint(0, CanvasHeight)) && !clickAt(wide, NSMakePoint(154, 96)) &&
           !clickAt(tall, NSMakePoint(100, 79));
}

enum { RangeRight = 1, RangeMove = 2, RangeAttack = 4 };

static BOOL cameraOrder(NSString *order) {
    return [order hasPrefix:@"wheel "] || [order hasPrefix:@"pan "] || [order hasPrefix:@"zoom_"];
}

@interface Battlefield : NSView
@property(nonatomic, strong) Engine *engine;
- (void)send:(NSString *)order;
@end

@implementation Battlefield {
    NSImage *_frameImage;
    NSTextField *_status;
    NSString *_overlay, *_phase;
    NSUInteger _movieRevision;
    NSNumber *_movieScene, *_skipMovie;
    BOOL _busy, _finished, _hovering, _overview, _inspecting, _panelClick, _smooth;
    NSPoint _rightStart, _leftStart, _leftCurrent;
    BOOL _leftPending, _selecting, _cancelledBox, _groupInput;
    NSInteger _group;
    BOOL _marchInput;
    CGFloat _wheelRemainder;
    BOOL _preciseWheel;
    NSString *_wheelAnchor;
    BOOL _rightPressed, _rightDragged, _rangeInput, _cameraInput;
    unsigned _held, _missingButtonSamples;
    BOOL _checkingButtons;
    NSMutableArray<NSString *> *_pendingInputs; // range, camera and group transitions in delivery order
    NSString *_queuedOrder, *_lastHover, *_normalStatus;
    NSDictionary<NSString *, NSCursor *> *_cursors;
}
- (BOOL)isFlipped { return YES; }
- (BOOL)acceptsFirstResponder { return YES; }
- (instancetype)initWithFrame:(NSRect)rect {
    if (!(self = [super initWithFrame:rect])) return nil;
    _pendingInputs = [NSMutableArray array];
    [self addTrackingArea:[[NSTrackingArea alloc] initWithRect:NSZeroRect
        options:NSTrackingInVisibleRect | NSTrackingMouseEnteredAndExited | NSTrackingMouseMoved |
                NSTrackingCursorUpdate | NSTrackingActiveInKeyWindow owner:self userInfo:nil]];
    _status = [NSTextField labelWithString:@"Loading Spellcross…"];
    _status.textColor = NSColor.whiteColor;
    _status.font = [NSFont monospacedDigitSystemFontOfSize:14 weight:NSFontWeightMedium];
    _status.lineBreakMode = NSLineBreakByTruncatingTail;
    [self addSubview:_status];
    return self;
}
- (void)viewWillMoveToWindow:(NSWindow *)window {
    NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
    [center removeObserver:self name:NSWindowDidResignKeyNotification object:self.window];
    if (window) [center addObserver:self selector:@selector(lostFocus:) name:NSWindowDidResignKeyNotification object:window];
    [super viewWillMoveToWindow:window];
}
- (BOOL)groupPending {
    if (_groupInput) return YES;
    for (NSString *pending in _pendingInputs)
        if ([pending hasPrefix:@"group "] || [pending hasPrefix:@"box "]) return YES;
    return NO;
}
- (void)cancelLeft {
    if (_selecting) self.needsDisplay = YES;
    _leftPending = _selecting = NO;
}
- (NSUInteger)pressedButtons { return NSEvent.pressedMouseButtons; }
- (void)watchButtons {
    // Like Reloaded's missing-up watchdog, poll only during a gesture. A
    // single physical sample can precede AppKit delivery of a normal up.
    if (_checkingButtons || (!_leftPending && !_rightPressed) || _finished) return;
    _checkingButtons = YES;
    __weak Battlefield *view = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 100 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
        [view checkButtons];
    });
}
- (void)checkButtons {
    _checkingButtons = NO;
    if ((!_leftPending && !_rightPressed) || _finished) return;
    NSUInteger buttons = [self pressedButtons];
    BOOL missing = (_leftPending && !(buttons & 1)) || (_rightPressed && !(buttons & 2));
    _missingButtonSamples = missing ? _missingButtonSamples + 1 : 0;
    if (_missingButtonSamples >= 4) { // missing continuously for at least 300 ms
        [self cancelLeft];
        [self cancelRight];
        [self trackPointer];
    } else [self watchButtons];
}
- (void)discardCameraInput {
    [self cancelLeft];
    _wheelAnchor = nil;
    for (NSString *order in [_pendingInputs copy]) {
        if (cameraOrder(order) || [order hasPrefix:@"group"] || [order hasPrefix:@"box "])
            [_pendingInputs removeObject:order];
    }
}
- (void)lostFocus:(NSNotification *)note {
    _queuedOrder = nil;
    [self discardCameraInput];
    [self cancelRanges];
}
- (BOOL)resignFirstResponder {
    [self lostFocus:nil];
    return [super resignFirstResponder];
}
- (void)setFrameSize:(NSSize)size {
    BOOL changed = !NSEqualSizes(size, self.frame.size);
    if (changed) {
        _queuedOrder = nil;
        [self discardCameraInput];
        [self cancelRight];
    }
    [super setFrameSize:size];
    if (changed && _phase) [self trackPointer];
}
- (void)viewDidChangeBackingProperties {
    [super viewDidChangeBackingProperties];
    _lastHover = nil;
    self.needsDisplay = YES;
}
- (void)layout {
    [super layout];
    CGFloat y = NSHeight(self.bounds) - Footer;
    _status.frame = NSMakeRect(16, y + 3, NSWidth(self.bounds) - 32, 20);
}
- (void)drawRect:(NSRect)dirty {
    [NSColor.blackColor setFill];
    NSRectFill(dirty);
    NSGraphicsContext.currentContext.imageInterpolation = _smooth ? NSImageInterpolationHigh : NSImageInterpolationNone;
    [_frameImage drawInRect:viewport(self.bounds.size)];
    if (_selecting) {
        // Reloaded uses a one-point short-dash outline, starting top-right.
        int left = floor(MIN(_leftStart.x, _leftCurrent.x)), top = floor(MIN(_leftStart.y, _leftCurrent.y));
        int w = MAX(1, (int)fabs(floor(_leftCurrent.x) - floor(_leftStart.x)) - 1);
        int h = MAX(1, (int)fabs(floor(_leftCurrent.y) - floor(_leftStart.y)) - 1);
        [[NSColor colorWithSRGBRed:227/255.0 green:233/255.0 blue:24/255.0 alpha:1] setFill];
        for (int i = 0; i < 2*(w+h); ++i) {
            if (i % 4 == 3) continue;
            int dx = i < w ? w-i : i < w+h ? 0 : i < 2*w+h ? i-w-h : w;
            int dy = i < w ? 0 : i < w+h ? i-w : i < 2*w+h ? h : 2*(w+h)-i;
            NSRectFill(NSMakeRect(left+dx, top+dy, 1, 1));
        }
    }
    CGFloat y = NSHeight(self.bounds) - Footer;
    [[NSColor colorWithWhite:0.105 alpha:1] setFill];
    NSRectFill(NSMakeRect(0, y, NSWidth(self.bounds), Footer));
    NSDictionary *style = @{NSFontAttributeName: [NSFont systemFontOfSize:12],
                            NSForegroundColorAttributeName: [NSColor colorWithWhite:0.84 alpha:1]};
    [@"Spellcross Reloaded by Luboš Horák; foundations by Stanislav Mašláň.   Copyright (c) 2026 Luboš Horák   ·   https://github.com/luboshorak/spellcross-reloaded"
        drawAtPoint:NSMakePoint(16, y + 24) withAttributes:style];
}
- (void)displayFrame:(NSData *)pixels {
    NSBitmapImageRep *rep = bitmap(pixels);
    if (!rep) return;
    _frameImage = [[NSImage alloc] initWithSize:NSMakeSize(CanvasWidth, CanvasHeight)];
    [_frameImage addRepresentation:rep];
    self.needsDisplay = YES;
}
- (void)loadCursors {
    NSMutableDictionary *cursors = [NSMutableDictionary dictionary];
    NSDictionary *images = self.engine.cursorBitmaps;
    for (NSString *name in images) {
        NSBitmapImageRep *rep = images[name];
        NSImage *image = [[NSImage alloc] initWithSize:NSMakeSize(rep.pixelsWide * 1.5, rep.pixelsHigh * 1.5)];
        [image addRepresentation:rep];
        cursors[name] = [[NSCursor alloc] initWithImage:image hotSpot:NSZeroPoint];
    }
    cursors[@"button"] = NSCursor.pointingHandCursor;
    _cursors = cursors;
}
// Keep WindowServer effects at this boundary. The offscreen driver supplies
// only local pointer positions and records cursor choices.
- (BOOL)pointerLocation:(NSPoint *)location {
    if (!self.window.isKeyWindow) return NO;
    *location = self.window.mouseLocationOutsideOfEventStream;
    return YES;
}
- (void)applyCursor:(NSCursor *)cursor { [cursor set]; }
- (BOOL)busy { return _busy; }
- (NSString *)currentHit {
    NSPoint location;
    if (![self pointerLocation:&location]) return nil;
    NSPoint point = [self convertPoint:location fromView:nil];
    return clickAt(self.bounds.size, point);
}
- (void)trackPointer {
    if (_finished || _selecting || (_rightPressed && _cancelledBox)) return;
    NSString *hit = [self currentHit];
    if (!hit) [self applyCursor:NSCursor.arrowCursor];
    else if (_overview) { [self applyCursor:NSCursor.crosshairCursor]; return; }
    else if (_busy && !_hovering) { [self applyCursor:_cursors[@"wait"]]; return; }
    if (_overview) return;
    if ([_overlay isEqual:@"movie"] || [_overlay isEqual:@"message"] || [_overlay isEqual:@"slots"] || [_overlay isEqual:@"decision"]) {
        if (hit) [self applyCursor:NSCursor.pointingHandCursor];
        return;
    }
    NSString *hover = hit ? [@"hover" stringByAppendingString:[hit substringFromIndex:5]] : @"hover -1 -1";
    if ([hover isEqual:_lastHover]) return;
    if (_busy) {
        if (hit && _hovering) [self applyCursor:_cursors[_inspecting ? @"info" : @"pointer"]];
        return;
    }
    [self send:hover];
}
- (void)mouseMoved:(NSEvent *)event {
    [self cancelLeft];
    // A non-drag motion after an interrupted gesture is not a right-up: it
    // must not inspect the new tile or satisfy a tutorial release gate.
    [self cancelRight];
    [self trackPointer];
}
- (void)mouseEntered:(NSEvent *)event { [self trackPointer]; }
- (void)cursorUpdate:(NSEvent *)event { _lastHover = nil; [self trackPointer]; }
- (void)mouseExited:(NSEvent *)event { [self applyCursor:NSCursor.arrowCursor]; [self trackPointer]; }
- (void)showHover:(NSDictionary *)ui state:(NSDictionary *)state {
    if (![self currentHit]) {
        [self applyCursor:NSCursor.arrowCursor];
        _status.stringValue = _normalStatus;
        return;
    }
    NSString *cursor = _inspecting ? @"info" : ui[@"cursor"];
    [self applyCursor:_cursors[cursor] ?: NSCursor.arrowCursor];
    if (_overlay.length) { _status.stringValue = _normalStatus; return; }
    NSDictionary *unit = visibleUnit(state, ui[@"unit"]);
    NSDictionary *buttons = @{@"map":@"Map (O)", @"layer":@"Switch ground / air priority", @"roster":@"Company list",
        @"end_turn":@"End turn (Return)", @"bars":@"Toggle unit indicators", @"info":@"Inspect a unit (I)",
        @"settings":@"Battlefield settings (S)", @"leave":@"Leave mission…", @"heal":@"Heal (H)",
        @"next":@"Next unit (N)", @"unused":@"Next unit with AP", @"special":@"Special action"};
    if (_inspecting) _status.stringValue = @"Click a unit to inspect it   ·   Esc cancels";
    else if (unit) _status.stringValue = [NSString stringWithFormat:@"%@   ·   %@ active   ·   %@ wounded   ·   Shift-right-click for info",
                                         unit[@"name"], unit[@"men"], unit[@"wounded"]];
    else _status.stringValue = buttons[ui[@"action"]] ?: _normalStatus;
}
- (void)settled:(NSDictionary *)reply {
    BOOL hover = _hovering, transient = _rangeInput || _cameraInput || _groupInput;
    // A synchronous notification may suspend the order inside map.Tick().
    // Keep its cancellation context until the command really settles.
    BOOL suspended = _marchInput && [reply[@"state"][@"phase"] isEqual:@"message"];
    BOOL lateStop = _marchInput && !suspended && self.engine.stopMarch;
    if (_marchInput && !suspended) self.engine.stopMarch = NO;
    _marchInput = suspended;
    // Only the engine knows the exact HUD silhouette and zoom limits. A
    // pending hit survives only if every camera request was a confirmed no-op.
    if (_cameraInput && !([reply[@"ok"] boolValue] && [reply[@"desktop"][@"panel"] isEqual:@"wheel_idle"])) {
        [self cancelLeft];
        _queuedOrder = nil;
    }
    _busy = _hovering = _rangeInput = _cameraInput = _groupInput = NO;
    NSDictionary *state = reply[@"state"];
    if (![state[@"phase"] isEqual:@"player"] || [reply[@"desktop"][@"overlay"] length]) [self cancelLeft];
    if (!suspended) _group = [state[@"group"] integerValue];
    NSUInteger revision = ++_movieRevision;
    if (transient && ![state[@"phase"] isEqual:@"player"] && ![state[@"phase"] isEqual:@"deployment"]) {
        _rightPressed = NO;
        _held = 0;
        [_pendingInputs removeAllObjects];
        _queuedOrder = nil;
    }
    if ([state[@"phase"] isEqual:@"movie"]) {
        _overlay = @"movie";
        _wheelAnchor = nil;
        _inspecting = NO;
        _queuedOrder = nil;
        _status.stringValue = @"Click or press Esc to skip";
        [self trackPointer];
        _movieScene = state[@"scene"];
        BOOL skip = [_skipMovie isEqual:_movieScene];
        _skipMovie = nil;
        if (skip) [self send:@"dismiss"];
        else if (!probing) dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC/30), dispatch_get_main_queue(), ^{
            if (revision == self->_movieRevision && !self->_busy) [self send:@"video"];
        });
        return;
    }
    _movieScene = _skipMovie = nil;
    if ([state[@"phase"] isEqual:@"message"] || [state[@"phase"] isEqual:@"decision"]) {
        _overlay = state[@"phase"];
        _overview = NO;
        _wheelAnchor = nil;
        _inspecting = NO;
        _status.stringValue = [_overlay isEqual:@"decision"] ? @"Choose Yes (Y) or No (N)" :
            ([state[@"question"] boolValue] ? @"Choose an answer" : @"Click or press Return to continue");
        [self trackPointer];
        return;
    }
    if ([state[@"phase"] isEqual:@"defeat"] || [state[@"phase"] isEqual:@"victory"]) {
        _overlay = nil;
        _overview = _inspecting = NO;
        _queuedOrder = nil;
        [self send:@"return_menu"];
        return;
    }
    _phase = state[@"phase"];
    if (![_phase isEqual:@"player"] && ![_phase isEqual:@"strategy"] && ![_phase isEqual:@"deployment"]) {
        _finished = YES;
        [self applyCursor:NSCursor.arrowCursor];
        _status.stringValue = state ? [NSString stringWithFormat:@"Mission: %@   ·   ⌘R to restart", state[@"phase"]]
                                    : @"Engine stopped. Check the bundle or restart with ⌘R.";
        return;
    }
    if (!_cursors) [self loadCursors];
    NSDictionary *ui = reply[@"desktop"];
    if (ui[@"smooth"] && _smooth != [ui[@"smooth"] boolValue]) {
        _smooth = [ui[@"smooth"] boolValue];
        self.needsDisplay = YES;
    }
    // Escape after the last poll still exits the group on the settled map.
    if (lateStop && _group && [_phase isEqual:@"player"] && ![ui[@"overlay"] length] && ![ui[@"panel"] length]) {
        [self send:@"group 0"];
        return;
    }
    if (hover || transient) {
        while (_pendingInputs.count) {
            NSString *next = _pendingInputs.firstObject;
            [_pendingInputs removeObjectAtIndex:0];
            if (!_group && ([next isEqual:@"group_all"] || [next isEqual:@"group 0"])) continue;
            [self send:next];
            return;
        }
        NSString *order = _queuedOrder;
        _queuedOrder = nil;
        if (order) { [self send:order]; return; }
    }
    if (hover) {
        // Sample again instead of replaying motion events from an old viewport.
        [self trackPointer];
        if (!_busy) [self showHover:ui state:state];
        return;
    }
    NSString *panel = ui[@"panel"];
    if ([panel isEqual:@"map"]) _overview = YES;
    if ([panel isEqual:@"back"]) _overview = NO;
    NSString *detail = @"Select a unit";
    for (NSDictionary *unit in state[@"units"]) {
        if ([unit[@"selected"] boolValue]) {
            detail = [NSString stringWithFormat:@"%@   ·   %@ AP   ·   %@ shots", unit[@"name"], unit[@"ap"], unit[@"shots"]];
            break;
        }
    }
    if (_group) {
        int count = 0;
        for (NSDictionary *unit in state[@"units"]) if ([unit[@"member"] boolValue]) ++count;
        NSString *name = _group < 0 ? @"Box selection" : [NSString stringWithFormat:@"Group %ld", (long)_group];
        detail = [NSString stringWithFormat:@"%@   ·   %d units   ·   ⌥A add all   ·   Esc leave", name, count];
    }
    _normalStatus = [NSString stringWithFormat:@"Turn %@   ·   %@%@", state[@"turn"], detail,
                     [reply[@"ok"] boolValue] ? @"" : @"   ·   Unavailable"];
    if ([_phase isEqual:@"strategy"]) {
        _normalStatus = [NSString stringWithFormat:@"Chapter %@   ·   Turn %@   ·   %@ credits   ·   Select a territory and companies to attack%@",
                         state[@"chapter"], state[@"turn"], state[@"money"], [reply[@"ok"] boolValue] ? @"" : @"   ·   Unavailable"];
    } else if ([_phase isEqual:@"deployment"]) {
        NSArray *actions = state[@"actions"];
        NSString *hint = [actions containsObject:@"finish"] ? @"Return to begin" :
            ([actions containsObject:@"auto"] ? @"Return for automatic placement" : @"Place remaining companies");
        _normalStatus = [@"Click a START cross   ·   N cycles companies   ·   " stringByAppendingString:hint];
    }
    if ([panel isEqual:@"saved"]) _normalStatus = [@"Saved   ·   " stringByAppendingString:_normalStatus];
    if ([panel isEqual:@"loaded"]) _normalStatus = [@"Loaded   ·   " stringByAppendingString:_normalStatus];
    if ([panel isEqual:@"load_failed"]) _normalStatus = @"Cannot load this slot. Your game is unchanged.";
    if ([panel isEqual:@"save_failed"]) _normalStatus = @"Cannot save. Check available disk space and permissions.";
    _status.stringValue = _overview ? @"Map   ·   Click to travel   ·   Esc or O to return" : _normalStatus;
    if (_overview) { _wheelAnchor = nil; [self trackPointer]; return; }
    if ([panel isEqual:@"close"]) { [self.window performClose:nil]; return; }
    if ([panel isEqual:@"info"]) _inspecting = !_inspecting;
    _overlay = ui[@"overlay"];
    if (_overlay.length) {
        _inspecting = NO;
        _wheelAnchor = nil;
        NSString *title = visibleUnit(state, ui[@"unit"])[@"name"] ?:
            @{@"menu":@"Spellcross", @"settings":@"Settings and objectives", @"roster":@"Company list", @"leave":@"Leave mission?", @"slots":@"Select a slot"}[_overlay];
        if ([_overlay isEqual:@"menu"]) {
            if (![panel isEqual:@"load_failed"]) _normalStatus = @"Spellcross";
        } else _normalStatus = [NSString stringWithFormat:@"%@   ·   Esc or right-click to return", title ?: @"Spellcross"];
        _status.stringValue = _normalStatus;
    }
    [self trackPointer];
}
- (void)send:(NSString *)order {
    if (_finished) return;
    if (_overview && ![order isEqual:@"map"] && ![order isEqual:@"dismiss"] && ![order isEqual:@"map_right"] && ![order hasPrefix:@"click "]) return;
    if ([_overlay isEqual:@"movie"] && ![order isEqual:@"video"]) {
        if (![order isEqual:@"dismiss"] && ![order isEqual:@"accept"] && ![order hasPrefix:@"click "]) return;
        if (_busy) { _skipMovie = _movieScene; return; }
    }
    BOOL range = [order hasPrefix:@"held "] || [order hasPrefix:@"cancel_right "] ||
                 [order isEqual:@"cancel_ranges"] || [order isEqual:@"range"];
    BOOL hover = [order hasPrefix:@"hover "];
    BOOL camera = cameraOrder(order);
    BOOL group = [order hasPrefix:@"group "] || [order isEqual:@"group_all"] || [order hasPrefix:@"box "];
    if (_group && [order isEqual:@"group 0"] &&
        ([_queuedOrder hasPrefix:@"click "] || [_queuedOrder hasPrefix:@"group_reserve "])) {
        _queuedOrder = order; // Cancel even if a pending wheel is a no-op.
        return;
    }
    // Never replay a hit against a camera different from the one clicked,
    // including a wheel notch still queued behind a hover or range change.
    if (!range && !camera && !hover) {
        BOOL moving = _cameraInput;
        for (NSString *pending in _pendingInputs) if (cameraOrder(pending)) moving = YES;
        if (moving) {
            if (!_queuedOrder && !_held && !_rightPressed && [order hasPrefix:@"click "]) _queuedOrder = order;
            return;
        }
    }
    // A rapid release must survive both its own down reply and a preceding
    // hover. Keep the existing single-click limit; never replay gameplay orders.
    if (!range && !hover && !camera && (_held || _rightPressed)) [self cancelRanges];
    if (_busy) {
        if (_marchInput && [order isEqual:@"group 0"]) {
            self.engine.stopMarch = YES;
        } else if (group && (_groupInput || _hovering || _rangeInput) && !_queuedOrder && _pendingInputs.count < 24) {
            [_pendingInputs addObject:order];
        } else if (_hovering || _rangeInput || _cameraInput) {
            if (range) [_pendingInputs addObject:order];
            else if (camera) {
                if (!_queuedOrder && _pendingInputs.count < 24) [_pendingInputs addObject:order];
            } else if (!_queuedOrder && !hover) _queuedOrder = order;
        }
        return;
    }
    _busy = YES;
    if (![_overlay isEqual:@"message"]) {
        _marchInput = _group && [_phase isEqual:@"player"] && !_overlay.length && !_overview &&
            ([order hasPrefix:@"click "] || [order hasPrefix:@"group_reserve "]);
    }
    _cameraInput = camera;
    _groupInput = group;
    _rangeInput = range;
    _hovering = hover;
    _lastHover = _hovering ? order : nil;
    if (!_hovering && ![order isEqual:@"video"]) {
        if ([self currentHit]) [self applyCursor:_cursors[@"wait"]];
    }
    if ([order isEqual:@"end_turn"]) _status.stringValue = @"Enemy turn…";
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        @autoreleasepool {
            NSDictionary *reply = [self.engine send:order frame:^(NSData *data) {
                // Bound pending frames even while the user is resizing the window.
                dispatch_sync(dispatch_get_main_queue(), ^{ [self displayFrame:data]; });
            }];
            dispatch_async(dispatch_get_main_queue(), ^{ [self settled:reply]; });
        }
    });
}
- (void)mouseDown:(NSEvent *)event {
    [self cancelLeft];
    // Neither opening nor dismissing a panel can pass a double-click through.
    if (event.clickCount > 1 && (_panelClick || _overview || _overlay.length)) return;
    _panelClick = _overview || _overlay.length || [_phase isEqual:@"strategy"] || [_phase isEqual:@"deployment"];
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    NSString *order = clickAt(self.bounds.size, p);
    if (!order) return;
    if (!_overview && !_overlay.length && [_phase isEqual:@"player"] && !_inspecting) {
        if (_queuedOrder || [self groupPending] || (_busy && !_hovering && !_rangeInput && !_cameraInput)) return;
        _leftStart = _leftCurrent = p;
        _leftPending = YES;
        _missingButtonSamples = 0;
        [self watchButtons];
        return;
    }
    if (!_overview && !_overlay.length && (_inspecting || ([_phase isEqual:@"strategy"] &&
        (event.modifierFlags & (NSEventModifierFlagShift | NSEventModifierFlagControl)))))
        order = [@"inspect" stringByAppendingString:[order substringFromIndex:5]];
    [self send:order];
}
- (void)mouseDragged:(NSEvent *)event {
    if (!_leftPending) return;
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    if (!clickAt(self.bounds.size, p)) { [self cancelLeft]; return; }
    _leftCurrent = p;
    if (fabs(p.x-_leftStart.x) >= 6 || fabs(p.y-_leftStart.y) >= 6) _selecting = YES;
    if (_selecting) {
        [self applyCursor:_cursors[@"pointer"]];
        self.needsDisplay = YES;
    }
}
- (void)mouseUp:(NSEvent *)event {
    if (!_leftPending) return;
    [self mouseDragged:event]; // test the release even if AppKit coalesced the drag
    if (!_leftPending) return;
    NSString *order = clickAt(self.bounds.size, _leftStart);
    if (_selecting) {
        NSString *end = clickAt(self.bounds.size, _leftCurrent);
        order = [NSString stringWithFormat:@"box%@%@", [order substringFromIndex:5], [end substringFromIndex:5]];
    } else if (_group && (event.modifierFlags & (NSEventModifierFlagShift | NSEventModifierFlagOption))) {
        NSString *verb = event.modifierFlags & NSEventModifierFlagShift ? @"group_air" : @"group_reserve";
        order = [verb stringByAppendingString:[order substringFromIndex:5]];
    }
    [self cancelLeft];
    [self send:order];
}
- (BOOL)canPreview {
    // Limit new presses, never remove an existing transition: cancel and
    // release have different tutorial semantics. At most three ups remain.
    return [_phase isEqual:@"player"] && !_overview && !_overlay.length && !_queuedOrder && ![self groupPending] &&
        _pendingInputs.count < 24 && (!_busy || _hovering || _rangeInput || _cameraInput);
}
- (void)cancelRight {
    _rightPressed = NO;
    if (!(_held & RangeRight)) return;
    _held &= ~RangeRight;
    [self send:_held ? [NSString stringWithFormat:@"cancel_right %d%d", !!(_held & RangeMove), !!(_held & RangeAttack)]
                     : @"cancel_ranges"];
}
- (void)cancelRanges {
    _rightPressed = NO;
    if (!_held) return;
    _held = 0;
    [self send:@"cancel_ranges"];
}
- (void)setRangeInput:(unsigned)bit down:(BOOL)down {
    unsigned next = down ? _held | bit : _held & ~bit;
    if (_held == next) return;
    _held = next;
    [self send:[NSString stringWithFormat:@"held %d%d%d", !!(next & RangeRight), !!(next & RangeMove), !!(next & RangeAttack)]];
}
- (void)rightMouseDown:(NSEvent *)event {
    // The marker stays on the press tile until RMB moves or releases.
    _cancelledBox = _selecting;
    [self cancelLeft];
    if (_overview || _overlay.length) { [self send:_overview ? @"map_right" : @"dismiss"]; return; }
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    NSString *hit = clickAt(self.bounds.size, p);
    if (!hit) return;
    if ([_phase isEqual:@"strategy"]) { [self send:[@"secondary" stringByAppendingString:[hit substringFromIndex:5]]]; return; }
    if (![self canPreview]) return;
    [self cancelRight];
    _rightStart = p;
    _rightPressed = YES;
    _rightDragged = NO;
    _missingButtonSamples = 0;
    [self watchButtons];
    [self setRangeInput:RangeRight down:!_group && !_inspecting && !(event.modifierFlags & NSEventModifierFlagShift)];
}
- (void)rightMouseDragged:(NSEvent *)event {
    if (!_rightPressed) return;
    _cancelledBox = NO;
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    // Reloaded latches a drag only for a press that did not start a range
    // preview. Shift added during a preview still inspects the release tile.
    if (!(_held & RangeRight) && (fabs(p.x - _rightStart.x) >= 6 || fabs(p.y - _rightStart.y) >= 6))
        _rightDragged = YES;
    [self trackPointer];
}
- (void)rightMouseUp:(NSEvent *)event {
    [self cancelLeft];
    if (!_rightPressed) return;
    _rightPressed = NO;
    [self setRangeInput:RangeRight down:NO];
    if (!(event.modifierFlags & NSEventModifierFlagShift) || _rightDragged || ![self canPreview]) return;
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    NSString *hit = clickAt(self.bounds.size, p);
    if (hit) [self send:[@"inspect" stringByAppendingString:[hit substringFromIndex:5]]];
}
- (NSPoint)wheelLocation:(NSEvent *)event {
    return event.locationInWindow;
}
- (void)scrollWheel:(NSEvent *)event {
    [self cancelLeft];
    if (_overview) return;
    if (!_overlay.length && [_phase isEqual:@"strategy"]) {
        NSString *hit = [self currentHit];
        if (hit && event.scrollingDeltaY) [self send:[(event.scrollingDeltaY < 0 ? @"down" : @"up") stringByAppendingString:[hit substringFromIndex:5]]];
        return;
    }
    if (_overlay.length) {
        if ([_overlay isEqual:@"message"] || [_overlay isEqual:@"slots"]) return;
        if (event.scrollingDeltaY) [self send:event.scrollingDeltaY < 0 ? @"down" : @"up"];
        return;
    }
    if (![_phase isEqual:@"player"] && ![_phase isEqual:@"deployment"]) return;
    NSPoint point = [self convertPoint:[self wheelLocation:event] fromView:nil];
    NSString *hit = clickAt(self.bounds.size, point);
    // Reset even for zero-delta gesture boundaries. AppKit reports points on
    // precise devices and lines on ordinary wheels; never mix the two units.
    if (![hit isEqual:_wheelAnchor] || _preciseWheel != event.hasPreciseScrollingDeltas ||
        (event.phase & (NSEventPhaseBegan | NSEventPhaseEnded | NSEventPhaseCancelled))) _wheelRemainder = 0;
    _wheelAnchor = hit;
    _preciseWheel = event.hasPreciseScrollingDeltas;
    if (!hit || event.momentumPhase || !event.scrollingDeltaY ||
        fabs(event.scrollingDeltaX) > fabs(event.scrollingDeltaY)) return;
    _wheelRemainder += event.scrollingDeltaY / (_preciseWheel ? 32.0 : 1.0);
    int steps = (int)fmax(-8, fmin(8, trunc(_wheelRemainder)));
    _wheelRemainder = fmod(_wheelRemainder, 1.0);
    if (steps) [self send:[NSString stringWithFormat:@"wheel%@ %d", [hit substringFromIndex:5], steps]];
}
- (void)keyUp:(NSEvent *)event {
    NSString *key = event.charactersIgnoringModifiers.lowercaseString;
    if ([key isEqual:@"m"]) [self setRangeInput:RangeMove down:NO];
    else if ([key isEqual:@"a"]) [self setRangeInput:RangeAttack down:NO];
    else [super keyUp:event];
}
- (void)keyDown:(NSEvent *)event {
    if (!event.charactersIgnoringModifiers.length) return;
    unichar key = [event.charactersIgnoringModifiers.lowercaseString characterAtIndex:0];
    if (_overlay.length) {
        if (event.isARepeat && key < NSUpArrowFunctionKey) return;
        if (_marchInput && _busy && [_overlay isEqual:@"message"] && key == 27) {
            // The previous acknowledgement is already on the pipe. A stop
            // is only consumed if the engine resumes the march and polls.
            self.engine.stopMarch = YES;
            return;
        }
        if ([_overlay isEqual:@"movie"]) {
            if (probing && key == ' ') [self send:@"video"];
            else if (key == 27 || key == '\r' || key == ' ') [self send:@"dismiss"];
            return;
        }
        if ([_overlay isEqual:@"decision"]) {
            if (key == 'y' || key == 'n') [self send:key == 'y' ? @"yes" : @"no"];
            return;
        }
        if (([_overlay isEqual:@"message"] || [_overlay isEqual:@"slots"]) && key != 27 && key != '\r') return;
        switch (key) {
            case 27: [self send:@"dismiss"]; break;
            case '\r': [self send:@"accept"]; break;
            case NSLeftArrowFunctionKey: [self send:@"previous"]; break;
            case NSRightArrowFunctionKey: [self send:@"next"]; break;
            case NSUpArrowFunctionKey: [self send:@"up"]; break;
            case NSDownArrowFunctionKey: [self send:@"down"]; break;
            case 'i': [self send:@"text"]; break;
            case 's': if ([_overlay isEqual:@"settings"]) [self send:@"dismiss"]; break;
        }
        return;
    }
    if (_leftPending) {
        [self cancelLeft];
        if (key == 27) return;
    }
    BOOL groupPending = [self groupPending];
    if ([_phase isEqual:@"player"] && !_overview && !(event.modifierFlags & NSEventModifierFlagCommand)) {
        // Physical top row on Czech layouts, plus logical and keypad digits.
        static const unsigned short top[] = {0x12,0x13,0x14,0x15,0x17,0x16,0x1a,0x1c};
        int slot = key >= '1' && key <= '8' ? key - '0' : 0;
        for (int i = 0; !slot && i < 8; ++i) if (event.keyCode == top[i]) slot = i+1;
        if (slot) {
            if (!event.isARepeat) [self send:[NSString stringWithFormat:@"group %d", slot]];
            return;
        }
        if ((_group || groupPending) && key == 'a' && (event.modifierFlags & NSEventModifierFlagOption)) {
            if (!event.isARepeat) [self send:@"group_all"];
            return;
        }
        if ((_group || groupPending) && (key == 'm' || key == 'a' || key == ' ' || key == 'n' || key == 'h')) return;
    }
    if ([_phase isEqual:@"strategy"] && key != 27 && key != 'l' && key != 'k' && key != '\r') return;
    switch (key) {
        case NSLeftArrowFunctionKey: [self send:@"pan -96 0"]; break;
        case NSRightArrowFunctionKey: [self send:@"pan 96 0"]; break;
        case NSUpArrowFunctionKey: [self send:@"pan 0 -72"]; break;
        case NSDownArrowFunctionKey: [self send:@"pan 0 72"]; break;
        case '=': case '+': [self send:@"zoom_in"]; break;
        case '-': [self send:@"zoom_out"]; break;
        case 27:
            if (_overview) [self send:@"dismiss"];
            else if (!_inspecting && !event.isARepeat) [self send:(_group || groupPending) ? @"group 0" : @"menu"];
            else { _inspecting = NO; _lastHover = nil; [self trackPointer]; }
            break;
        case 'm': case 'a':
            if (!event.isARepeat && [self canPreview]) [self setRangeInput:key == 'm' ? RangeMove : RangeAttack down:YES];
            break;
        case 'o': if (!event.isARepeat) [self send:@"map"]; break;
        case 's': if (!event.isARepeat) [self send:@"settings"]; break;
        case 'i': if (!event.isARepeat) [self send:@"info"]; break;
        case 'c': [self send:@"center"]; break;
        case 'n': [self send:@"next"]; break;
        case 't': if (!event.isARepeat) [self send:@"report"]; break;
        case 'k': if (!event.isARepeat) [self send:@"save_menu"]; break;
        case 'l': if (!event.isARepeat) [self send:@"load_menu"]; break;
        case ' ':
            if (!event.isARepeat && [self canPreview] && !_inspecting &&
                !(event.modifierFlags & (NSEventModifierFlagShift | NSEventModifierFlagControl |
                                         NSEventModifierFlagOption | NSEventModifierFlagCommand))) [self send:@"range"];
            break;
        case 'h': if (!event.isARepeat) [self send:@"heal"]; break;
        case '\r': if (!event.isARepeat) [self send:@"end_turn"]; break;
        default: [super keyDown:event];
    }
}
@end

#import "ui_probe.h"

@interface Game : NSObject <NSApplicationDelegate>
@end
@implementation Game {
    NSWindow *_window;
    Battlefield *_battle;
    dispatch_group_t _closing;
    Engine *_switching;
    BOOL _quitting;
}
- (void)closeBattle {
    Engine *engine = _battle.engine;
    if (engine) dispatch_group_async(_closing, dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{ [engine stop]; });
}
- (void)newBattle { [self installEngine:nil]; }
- (void)installEngine:(Engine *)prepared {
    [self closeBattle];
    _battle = [[Battlefield alloc] initWithFrame:_window.contentView.bounds];
    _window.contentView = _battle;
    _window.title = [activeRetail[@"edition"] isEqual:@"en"] ? @"Spellcross — English" : @"Spellcross — Čeština";
    [_window makeFirstResponder:_battle];
    _battle.engine = prepared ?: [Engine new];
    if (prepared || [_battle.engine start]) [_battle send:@"observe"];
    else [_battle settled:nil];
}
- (void)restart:(id)sender {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Return to the main menu?";
    alert.informativeText = @"Unsaved progress will be lost. Manual saves are kept.";
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Restart"];
    if (alert.runModal == NSAlertSecondButtonReturn) [self newBattle];
}
- (NSString *)chooseData {
    NSOpenPanel *panel = NSOpenPanel.openPanel;
    panel.canChooseDirectories = YES;
    panel.canChooseFiles = YES;
    panel.allowsMultipleSelection = NO;
    panel.message = @"Choose your original Czech or English Spellcross ISO or extracted archive folder. Game data will be copied into Application Support.";
    while (panel.runModal == NSModalResponseOK) {
        NSString *folder = importRetail(panel.URL.path);
        if (folder) return folder;
        NSAlert *error = [NSAlert new];
        error.messageText = @"Cannot import this copy of Spellcross.";
        error.informativeText = @"Select a supported, complete retail edition. Check free disk space and any existing copy in Application Support/Spellcross Mac/Retail.";
        [error runModal];
    }
    return nil;
}
- (void)selectData:(NSMenuItem *)item {
    if (_switching || _quitting) return;
    NSString *edition = item.representedObject;
    NSString *path = edition ? installed(edition) : [self chooseData];
    NSDictionary *next = retailSet(path);
    if (!next && edition) next = retailSet(bundled(edition));
    if (!next && edition) next = retailSet([self chooseData]);
    if (!next || [next isEqual:activeRetail]) return;
    Engine *candidate = [Engine new];
    if (![candidate startWithRetail:next]) { [candidate stop]; NSBeep(); return; }
    _switching = candidate;
    dispatch_group_enter(_closing);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSDictionary *reply = [candidate send:@"prepare" frame:^(NSData *unused) { (void)unused; }];
        dispatch_async(dispatch_get_main_queue(), ^{
            BOOL valid = [reply[@"ok"] boolValue] && [reply[@"state"][@"phase"] isEqual:@"ready"];
            NSAlert *confirm = [NSAlert new];
            confirm.messageText = valid ? @"Switch retail data and return to the main menu?" : @"Could not start this retail edition.";
            confirm.informativeText = valid ? @"Unsaved progress will be lost. Czech and English saves are kept separately." : @"The current game is unchanged.";
            [confirm addButtonWithTitle:valid ? @"Cancel" : @"OK"];
            if (valid) [confirm addButtonWithTitle:@"Switch"];
            if (!self->_quitting && confirm.runModal == NSAlertSecondButtonReturn && valid) {
                activeRetail = next;
                [NSUserDefaults.standardUserDefaults setObject:next[@"edition"] forKey:@"Edition"];
                [self installEngine:candidate];
            } else [candidate stop];
            self->_switching = nil;
            dispatch_group_leave(self->_closing);
        });
    });
}
- (void)selectFire:(NSMenuItem *)item {
    if (!selectNewGameFire(item.representedObject)) return;
    for (NSMenuItem *choice in item.menu.itemArray)
        choice.state = choice == item ? NSControlStateValueOn : NSControlStateValueOff;
}
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    _closing = dispatch_group_create();
    NSMenu *bar = [NSMenu new];
    NSMenu *menu = [[NSMenu alloc] initWithTitle:@"Spellcross"];
    [bar addItemWithTitle:@"" action:nil keyEquivalent:@""].submenu = menu;
    [menu addItemWithTitle:@"Return to Main Menu…" action:@selector(restart:) keyEquivalent:@"r"].target = self;
    NSMenu *fire = [[NSMenu alloc] initWithTitle:@"Defensive Fire for New Games"];
    [menu addItemWithTitle:fire.title action:nil keyEquivalent:@""].submenu = fire;
    for (NSString *mode in @[@"enhanced", @"original"]) {
        NSString *title = [mode isEqual:@"enhanced"] ? @"Enhanced — First Legal Shot per Unit" : @"Original — First Contact Only";
        NSMenuItem *item = [fire addItemWithTitle:title action:@selector(selectFire:) keyEquivalent:@""];
        item.target = self;
        item.representedObject = mode;
        item.state = [mode isEqual:newGameFire()] ? NSControlStateValueOn : NSControlStateValueOff;
    }
    [menu addItemWithTitle:@"Import Retail Data…" action:@selector(selectData:) keyEquivalent:@"o"].target = self;
    for (NSString *edition in @[@"cz", @"en"]) {
        NSMenuItem *item = [menu addItemWithTitle:[edition isEqual:@"cz"] ? @"Use Czech Data" : @"Use English Data"
                                             action:@selector(selectData:) keyEquivalent:@""];
        item.target = self;
        item.representedObject = edition;
    }
    [menu addItemWithTitle:@"Close" action:@selector(performClose:) keyEquivalent:@"w"];
    [menu addItemWithTitle:@"Quit Spellcross" action:@selector(terminate:) keyEquivalent:@"q"];
    NSMenu *view = [[NSMenu alloc] initWithTitle:@"View"];
    [bar addItemWithTitle:@"View" action:nil keyEquivalent:@""].submenu = view;
    [view addItemWithTitle:@"Enter Full Screen" action:@selector(toggleFullScreen:) keyEquivalent:@"f"].keyEquivalentModifierMask =
        NSEventModifierFlagCommand | NSEventModifierFlagControl;
    NSApp.mainMenu = bar;
    NSString *preferred = [NSUserDefaults.standardUserDefaults stringForKey:@"Edition"];
    for (NSString *edition in @[[preferred isEqual:@"en"] ? @"en" : @"cz", @"cz", @"en"]) {
        activeRetail = retailSet(installed(edition)) ?: retailSet(bundled(edition));
        if (activeRetail) break;
    }
    if (!activeRetail) activeRetail = retailSet([self chooseData]);
    if (!activeRetail) { [NSApp terminate:nil]; return; }
    [NSUserDefaults.standardUserDefaults setObject:activeRetail[@"edition"] forKey:@"Edition"];
    _window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, CanvasWidth, CanvasHeight + Footer)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    [_window setFrameAutosaveName:@"SpellcrossGame"];
    _window.releasedWhenClosed = NO;
    _window.acceptsMouseMovedEvents = YES;
    _window.collectionBehavior = NSWindowCollectionBehaviorFullScreenPrimary;
    _window.contentMinSize = NSMakeSize(920, 530);
    if (![_window setFrameUsingName:@"SpellcrossGame"]) [_window center];
    [self newBattle];
    [_window makeKeyAndOrderFront:nil];
}
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if (!_closing) return NSTerminateNow;
    _quitting = YES;
    [_switching stop];
    [self closeBattle];
    dispatch_group_notify(_closing, dispatch_get_main_queue(), ^{ [sender replyToApplicationShouldTerminate:YES]; });
    return NSTerminateLater;
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        signal(SIGPIPE, SIG_IGN);
        for (int i = 1; i < argc; ++i) {
            probing = YES;
            if (!strcmp(argv[i], "--probe") || !strcmp(argv[i], "--ui-probe")) {
                if (argc != 2) return 2;
                NSDictionary *env = NSProcessInfo.processInfo.environment;
                NSString *edition = [env[@"SC_TEST_EDITION"] isEqual:@"en"] ? @"en" : @"cz";
                NSString *path = env[@"SC_TEST_IMPORT"] ? importRetail(env[@"SC_TEST_IMPORT"]) : bundled(edition);
                activeRetail = retailSet(path);
                if (![activeRetail[@"edition"] isEqual:edition]) return 2;
                return !strcmp(argv[i], "--probe") ? probe() : probeView();
            }
        }
        probing = NO;
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Game *game = [Game new];
        app.delegate = game;
        [app run];
        return 0;
    }
}
