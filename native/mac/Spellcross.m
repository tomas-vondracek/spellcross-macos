// Native Apple Silicon window. The engine is a child process so its working
// directory, game clock, archive cache and crash lifetime stay session-local.
#import <Cocoa/Cocoa.h>
#include <signal.h>
#include <unistd.h>
#include "canvas.h"
#import "panels.h"

@interface Engine : NSObject
- (BOOL)start;
- (NSDictionary *)cursorBitmaps;
- (NSDictionary *)send:(NSString *)order frame:(void (^)(NSData *))present;
- (void)stop;
@end

@implementation Engine {
    NSTask *_task;
    NSFileHandle *_input;
    FILE *_output;
    NSString *_temporary;
    dispatch_semaphore_t _exited;
}
- (BOOL)start {
    NSBundle *bundle = NSBundle.mainBundle;
    NSString *resources = bundle.resourcePath;
    if (!resources) return NO;
    NSString *cz = [resources stringByAppendingPathComponent:@"cz"];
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
    _task.arguments = @[@"--desktop", [resources stringByAppendingPathComponent:@"opening.scsave"],
                        cz, cz, [resources stringByAppendingPathComponent:@"data"],
                        @"battle", @"197", @"1000000", @"original"];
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
- (void)stop {
    if (_task.running) [_task terminate];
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

static const CGFloat Footer = 94;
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

@interface Battlefield : NSView
@property(nonatomic, strong) Engine *engine;
- (void)send:(NSString *)order;
@end

@implementation Battlefield {
    NSImage *_frameImage;
    NSTextField *_status;
    NSArray<NSButton *> *_buttons;
    NSArray<NSString *> *_orders;
    BOOL _busy, _finished, _hovering, _overview, _inspecting, _modal, _mapClick;
    NSPoint _pendingPan;
    NSString *_queuedOrder, *_lastHover, *_normalStatus;
    NSDictionary<NSString *, NSCursor *> *_cursors;
}
- (BOOL)isFlipped { return YES; }
- (BOOL)acceptsFirstResponder { return YES; }
- (instancetype)initWithFrame:(NSRect)rect {
    if (!(self = [super initWithFrame:rect])) return nil;
    [self addTrackingArea:[[NSTrackingArea alloc] initWithRect:NSZeroRect
        options:NSTrackingInVisibleRect | NSTrackingMouseEnteredAndExited | NSTrackingMouseMoved |
                NSTrackingCursorUpdate | NSTrackingActiveInKeyWindow owner:self userInfo:nil]];
    _status = [NSTextField labelWithString:@"Loading Czech campaign…"];
    _status.textColor = NSColor.whiteColor;
    _status.font = [NSFont monospacedDigitSystemFontOfSize:14 weight:NSFontWeightMedium];
    _status.lineBreakMode = NSLineBreakByTruncatingTail;
    [self addSubview:_status];
    _orders = @[@"next", @"center", @"zoom_out", @"zoom_in", @"heal", @"end_turn"];
    NSMutableArray *buttons = [NSMutableArray array];
    for (NSString *label in @[@"Next", @"Center", @"−", @"+", @"Heal", @"End Turn"]) {
        NSButton *button = [NSButton buttonWithTitle:label target:self action:@selector(action:)];
        button.tag = buttons.count;
        [buttons addObject:button];
        [self addSubview:button];
    }
    _buttons = buttons;
    return self;
}
- (void)layout {
    [super layout];
    CGFloat y = NSHeight(self.bounds) - Footer;
    CGFloat left = NSWidth(self.bounds) - 394;
    _status.frame = NSMakeRect(16, y + 10, left - 22, 21);
    const CGFloat widths[] = {64, 76, 43, 43, 64, 91};
    for (NSButton *button in _buttons) {
        CGFloat width = widths[button.tag];
        button.frame = NSMakeRect(left, y + 5, width, 30);
        left += width;
    }
}
- (void)drawRect:(NSRect)dirty {
    [NSColor.blackColor setFill];
    NSRectFill(dirty);
    NSGraphicsContext.currentContext.imageInterpolation = NSImageInterpolationHigh;
    [_frameImage drawInRect:viewport(self.bounds.size)];
    CGFloat y = NSHeight(self.bounds) - Footer;
    [[NSColor colorWithWhite:0.105 alpha:1] setFill];
    NSRectFill(NSMakeRect(0, y, NSWidth(self.bounds), Footer));
    NSDictionary *style = @{NSFontAttributeName: [NSFont systemFontOfSize:12],
                            NSForegroundColorAttributeName: [NSColor colorWithWhite:0.84 alpha:1]};
    [@"Click to move, select or attack   ·   Right-click to inspect   ·   M map   ·   S settings   ·   Space ranges   ·   Scroll to pan   ·   + / − zoom   ·   Return ends turn"
        drawAtPoint:NSMakePoint(16, y + 37) withAttributes:style];
    [@"Spellcross Reloaded by Luboš Horák; foundations by Stanislav Mašláň.   Copyright (c) 2026 Luboš Horák   ·   https://github.com/luboshorak/spellcross-reloaded"
        drawAtPoint:NSMakePoint(16, y + 63) withAttributes:style];
}
- (void)action:(NSButton *)sender {
    [self.window makeFirstResponder:self];
    [self send:_orders[sender.tag]];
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
// only local pointer positions, records cursor choices and answers alerts.
- (BOOL)pointerLocation:(NSPoint *)location {
    if (!self.window.isKeyWindow) return NO;
    *location = self.window.mouseLocationOutsideOfEventStream;
    return YES;
}
- (void)applyCursor:(NSCursor *)cursor { [cursor set]; }
- (NSModalResponse)present:(NSAlert *)alert { return alert.runModal; }
- (BOOL)busy { return _busy; }
- (NSString *)currentHit {
    NSPoint location;
    if (![self pointerLocation:&location]) return nil;
    NSPoint point = [self convertPoint:location fromView:nil];
    return clickAt(self.bounds.size, point);
}
- (void)trackPointer {
    if (_finished || _modal) return;
    NSString *hit = [self currentHit];
    if (!hit) [self applyCursor:NSCursor.arrowCursor];
    else if (_overview) { [self applyCursor:NSCursor.crosshairCursor]; return; }
    else if (_busy && !_hovering) { [self applyCursor:_cursors[@"wait"]]; return; }
    if (_overview) return;
    NSString *hover = hit ? [@"hover" stringByAppendingString:[hit substringFromIndex:5]] : @"hover -1 -1";
    if ([hover isEqual:_lastHover]) return;
    if (_busy) {
        if (hit && _hovering) [self applyCursor:_cursors[_inspecting ? @"info" : @"pointer"]];
        return;
    }
    [self send:hover];
}
- (void)mouseMoved:(NSEvent *)event { [self trackPointer]; }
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
    NSDictionary *unit = visibleUnit(state, ui[@"unit"]);
    NSDictionary *buttons = @{@"map":@"Map (M)", @"layer":@"Switch ground / air priority", @"roster":@"Company list",
        @"end_turn":@"End turn (Return)", @"bars":@"Toggle unit indicators", @"info":@"Inspect a unit (I)",
        @"settings":@"Battlefield settings (S)", @"leave":@"Leave mission…", @"heal":@"Heal (H)",
        @"next":@"Next unit (N)", @"unused":@"Next unit with AP"};
    if (_inspecting) _status.stringValue = @"Click a unit to inspect it   ·   Esc cancels";
    else if (unit) _status.stringValue = [NSString stringWithFormat:@"%@   ·   %@ active   ·   %@ wounded   ·   Right-click for info",
                                         unit[@"name"], unit[@"men"], unit[@"wounded"]];
    else _status.stringValue = buttons[ui[@"action"]] ?: _normalStatus;
}
- (void)settled:(NSDictionary *)reply {
    BOOL hover = _hovering;
    _busy = _hovering = NO;
    NSDictionary *state = reply[@"state"];
    if (![state[@"phase"] isEqual:@"player"]) {
        _finished = YES;
        [self applyCursor:NSCursor.arrowCursor];
        _status.stringValue = state ? [NSString stringWithFormat:@"Mission: %@   ·   ⌘R to restart", state[@"phase"]]
                                    : @"Engine stopped. Check the bundle or restart with ⌘R.";
        return;
    }
    if (!_cursors) [self loadCursors];
    NSDictionary *ui = reply[@"desktop"];
    if (hover) {
        NSString *order = _queuedOrder;
        _queuedOrder = nil;
        if (order) { [self send:order]; return; }
        [self flushPan];
        if (_busy) return;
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
    _normalStatus = [NSString stringWithFormat:@"Turn %@   ·   %@%@", state[@"turn"], detail,
                     [reply[@"ok"] boolValue] ? @"" : @"   ·   Unavailable"];
    _status.stringValue = _overview ? @"Map   ·   Click to travel   ·   Esc or M to return" : _normalStatus;
    for (NSButton *button in _buttons)
        button.enabled = !_overview && (button.tag < 4 || [state[@"actions"] containsObject:_orders[button.tag]]);
    if (_overview) { _pendingPan = NSZeroPoint; [self trackPointer]; return; }
    NSString *follow = nil;
    _modal = YES;
    [self applyCursor:NSCursor.arrowCursor];
    PresentAlert present = ^NSModalResponse(NSAlert *alert) { return [self present:alert]; };
    if ([panel isEqual:@"info"]) _inspecting = !_inspecting;
    else if ([panel isEqual:@"inspect"]) {
        _inspecting = NO; // only a confirmed inspection consumes info mode
        inspectUnit(visibleUnit(state, ui[@"unit"]), present);
    }
    else if ([panel isEqual:@"settings"]) follow = displayOptions(ui, present);
    else if ([panel isEqual:@"roster"]) follow = chooseCompany(state, present);
    else if ([panel isEqual:@"leave"]) { confirmLeave(self.window, present); if (self.window && !self.window.isVisible) return; }
    _modal = NO;
    if (follow) { [self send:follow]; return; }
    [self flushPan];
    [self trackPointer];
}
- (void)send:(NSString *)order {
    if (_finished || _modal) return;
    if (_overview && ![order isEqual:@"map"] && ![order isEqual:@"dismiss"] && ![order hasPrefix:@"click "]) return;
    if (_busy) {
        // Coalesce pointer motion, but never lose a click behind its own hover.
        if (_hovering && !_queuedOrder) _queuedOrder = order;
        return;
    }
    _busy = YES;
    _hovering = [order hasPrefix:@"hover "];
    _lastHover = _hovering ? order : nil;
    if (!_hovering) {
        for (NSButton *button in _buttons) button.enabled = NO;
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
    // Do not turn the second half of a map double-click into a battlefield order.
    if (event.clickCount > 1 && (_mapClick || _overview)) return;
    _mapClick = _overview;
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    NSString *order = clickAt(self.bounds.size, p);
    if (!order) return;
    if (!_overview && (_inspecting || (event.modifierFlags & (NSEventModifierFlagShift | NSEventModifierFlagControl)))) {
        order = [@"inspect" stringByAppendingString:[order substringFromIndex:5]];
    }
    [self send:order];
}
- (void)rightMouseDown:(NSEvent *)event {
    if (_overview) { [self send:@"dismiss"]; return; }
    NSPoint p = [self convertPoint:event.locationInWindow fromView:nil];
    NSString *hit = clickAt(self.bounds.size, p);
    if (hit) [self send:[@"inspect" stringByAppendingString:[hit substringFromIndex:5]]];
}
- (void)flushPan {
    if (_busy || _finished) return;
    int dx = (int)round(_pendingPan.x), dy = (int)round(_pendingPan.y);
    if (!dx && !dy) return;
    _pendingPan = NSZeroPoint;
    [self send:[NSString stringWithFormat:@"pan %d %d", MAX(-2048, MIN(2048, dx)), MAX(-2048, MIN(2048, dy))]];
}
- (void)scrollWheel:(NSEvent *)event {
    if (_overview) return;
    CGFloat gain = event.hasPreciseScrollingDeltas ? 1 : 32;
    _pendingPan.x -= gain * event.scrollingDeltaX;
    _pendingPan.y -= gain * event.scrollingDeltaY;
    [self flushPan];
}
- (void)keyDown:(NSEvent *)event {
    if (!event.charactersIgnoringModifiers.length) return;
    switch ([event.charactersIgnoringModifiers.lowercaseString characterAtIndex:0]) {
        case NSLeftArrowFunctionKey: [self send:@"pan -96 0"]; break;
        case NSRightArrowFunctionKey: [self send:@"pan 96 0"]; break;
        case NSUpArrowFunctionKey: [self send:@"pan 0 -72"]; break;
        case NSDownArrowFunctionKey: [self send:@"pan 0 72"]; break;
        case '=': case '+': [self send:@"zoom_in"]; break;
        case '-': [self send:@"zoom_out"]; break;
        case 27:
            if (_overview) [self send:@"dismiss"];
            else { _inspecting = NO; _lastHover = nil; [self trackPointer]; }
            break;
        case 'm': if (!event.isARepeat) [self send:@"map"]; break;
        case 's': if (!event.isARepeat) [self send:@"settings"]; break;
        case 'i': if (!event.isARepeat) [self send:@"info"]; break;
        case 'c': [self send:@"center"]; break;
        case 'n': [self send:@"next"]; break;
        case ' ': if (!event.isARepeat) [self send:@"range"]; break;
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
}
- (void)closeBattle {
    Engine *engine = _battle.engine;
    if (engine) dispatch_group_async(_closing, dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{ [engine stop]; });
}
- (void)newBattle {
    [self closeBattle];
    _battle = [[Battlefield alloc] initWithFrame:_window.contentView.bounds];
    _window.contentView = _battle;
    [_window makeFirstResponder:_battle];
    _battle.engine = [Engine new];
    if ([_battle.engine start]) [_battle send:@"observe"];
    else [_battle settled:nil];
}
- (void)restart:(id)sender {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Restart the opening mission?";
    alert.informativeText = @"This preview does not save tactical progress.";
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Restart"];
    if (alert.runModal == NSAlertSecondButtonReturn) [self newBattle];
}
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    _closing = dispatch_group_create();
    NSMenu *bar = [NSMenu new];
    NSMenu *menu = [[NSMenu alloc] initWithTitle:@"Spellcross"];
    [bar addItemWithTitle:@"" action:nil keyEquivalent:@""].submenu = menu;
    [menu addItemWithTitle:@"Restart Mission…" action:@selector(restart:) keyEquivalent:@"r"].target = self;
    [menu addItemWithTitle:@"Close" action:@selector(performClose:) keyEquivalent:@"w"];
    [menu addItemWithTitle:@"Quit Spellcross" action:@selector(terminate:) keyEquivalent:@"q"];
    NSApp.mainMenu = bar;
    _window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, CanvasWidth, CanvasHeight + Footer)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    _window.title = @"Spellcross  —  M01_01A";
    _window.releasedWhenClosed = NO;
    _window.acceptsMouseMovedEvents = YES;
    _window.collectionBehavior = NSWindowCollectionBehaviorFullScreenPrimary;
    _window.contentMinSize = NSMakeSize(920, 580);
    [_window center];
    [self newBattle];
    [_window makeKeyAndOrderFront:nil];
}
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if (!_closing) return NSTerminateNow;
    [self closeBattle];
    dispatch_group_notify(_closing, dispatch_get_main_queue(), ^{ [sender replyToApplicationShouldTerminate:YES]; });
    return NSTerminateLater;
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        signal(SIGPIPE, SIG_IGN);
        for (int i = 1; i < argc; ++i) {
            if (!strcmp(argv[i], "--probe")) return argc == 2 ? probe() : 2;
            if (!strcmp(argv[i], "--ui-probe")) return argc == 2 ? probeView() : 2;
        }
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Game *game = [Game new];
        app.delegate = game;
        [app run];
        return 0;
    }
}
