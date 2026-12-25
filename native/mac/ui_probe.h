#pragma once
// Windowless integration driver. No NSApplication, window, cursor installation,
// event posting, screen readback or modal loop. Send local events to the same
// Battlefield responders and let their actual asynchronous engine replies settle.
// Capture the actual order at the pipe, after coalescing and modal checks.
@interface ProbeEngine : Engine
@property(atomic, copy) NSString *order;
@end
@implementation ProbeEngine
- (NSDictionary *)send:(NSString *)order frame:(void (^)(NSData *))present {
    self.order = order;
    return [super send:order frame:present];
}
@end

@interface ProbeBattlefield : Battlefield
@property NSPoint pointer;
@property(nonatomic, strong) NSDictionary *state, *glyphs;
@property(nonatomic, copy) NSString *cursorName, *failure;
@property(nonatomic, strong) NSMutableArray *responses;
@property BOOL showedWait;
@property NSUInteger simulatedButtons;
@end

@implementation ProbeBattlefield
- (NSUInteger)pressedButtons { return self.simulatedButtons; }
- (NSPoint)wheelLocation:(NSEvent *)event {
    // Synthetic CG events have no associated window.
    return self.pointer;
}
- (BOOL)pointerLocation:(NSPoint *)location {
    *location = self.pointer;
    return YES;
}
- (void)applyCursor:(NSCursor *)cursor {
    if (!cursor || cursor == NSCursor.arrowCursor) self.cursorName = @"arrow";
    else if (cursor == NSCursor.crosshairCursor) self.cursorName = @"crosshair";
    else if (cursor == NSCursor.pointingHandCursor) self.cursorName = @"button";
    else {
        // Identify the actual cursor image rather than echoing the engine's hint.
        if (!self.glyphs) self.glyphs = self.engine.cursorBitmaps;
        NSImageRep *image = cursor.image.representations.firstObject;
        if ([image isKindOfClass:NSBitmapImageRep.class]) {
            NSBitmapImageRep *rep = (NSBitmapImageRep *)image;
            for (NSString *key in self.glyphs) {
                NSBitmapImageRep *glyph = self.glyphs[key];
                if (glyph.pixelsWide == rep.pixelsWide && glyph.pixelsHigh == rep.pixelsHigh &&
                    glyph.bytesPerRow == rep.bytesPerRow && !memcmp(glyph.bitmapData, rep.bitmapData,
                    glyph.bytesPerRow * glyph.pixelsHigh)) {
                    self.cursorName = key;
                    if ([key isEqual:@"wait"]) self.showedWait = YES;
                    return;
                }
            }
        }
        self.failure = @"unrecognized AppKit cursor";
    }
}
- (void)settled:(NSDictionary *)reply {
    if (!reply) { self.failure = @"engine stopped"; return; }
    self.state = reply[@"state"];
    [self.responses addObject:@{@"order":((ProbeEngine *)self.engine).order,
        @"ok":reply[@"ok"], @"ui":reply[@"desktop"] ?: @{}}];
    [super settled:reply];
}
- (BOOL)waitForInput {
    NSDate *deadline = [NSDate dateWithTimeIntervalSinceNow:20];
    while (self.busy && !self.failure && deadline.timeIntervalSinceNow > 0) {
        @autoreleasepool {
            [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.005]];
        }
    }
    if (!self.failure && self.busy) self.failure = @"input did not settle";
    return !self.failure;
}
- (BOOL)dispatchLocal:(NSArray *)event {
    if (![event isKindOfClass:NSArray.class]) return NO;
    NSString *kind = event.firstObject;
    if ([kind isEqual:@"new_fire"] && event.count == 2)
        return retailLaunch([activeRetail[@"edition"] isEqual:@"en"]) && selectNewGameFire(event[1]);
    if ([kind isEqual:@"blur"] && event.count == 1) return [self resignFirstResponder];
    if ([kind isEqual:@"missing_up"] && event.count == 1) {
        self.simulatedButtons = 0;
        return YES;
    }
    if (([kind isEqual:@"hold"] || [kind isEqual:@"hold60"]) && event.count == 1) {
        NSTimeInterval delay = [kind isEqual:@"hold60"] ? 0.06 : 0.5;
        [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:delay]];
        return YES;
    }
    if ([@[@"key", @"keydown", @"keyup", @"repeat", @"shiftkey", @"altkey", @"keypad", @"physical1"] containsObject:kind] && event.count == 2) {
        NSString *key = event[1];
        if (![key isKindOfClass:NSString.class] || key.length != 1 ||
            ![@"12345678acinmoshtkl +-=\r\033\uF700\uF701\uF702\uF703" containsString:key]) return NO;
        for (int up = [kind isEqual:@"keyup"]; up <= 1; ++up) {
            NSEvent *e = [NSEvent keyEventWithType:up ? NSEventTypeKeyUp : NSEventTypeKeyDown location:self.pointer
                modifierFlags:[kind isEqual:@"shiftkey"] ? NSEventModifierFlagShift :
                    [kind isEqual:@"altkey"] ? NSEventModifierFlagOption : [kind isEqual:@"keypad"] ? NSEventModifierFlagNumericPad : 0
                timestamp:0 windowNumber:0 context:nil characters:key charactersIgnoringModifiers:key
                isARepeat:[kind isEqual:@"repeat"] keyCode:[kind isEqual:@"physical1"] ? 0x12 : 0];
            if (up) [self keyUp:e]; else [self keyDown:e];
            if ([kind isEqual:@"keydown"] || [kind isEqual:@"repeat"]) break;
        }
        return YES;
    }
    if (event.count != 3) return NO;
    NSInteger x = [event[1] integerValue], y = [event[2] integerValue];
    if ([kind isEqual:@"wheel"] || [kind isEqual:@"precise"] || [kind isEqual:@"precise_begin"]) {
        // Construct a local scroll event; never post it to the window server.
        if (x < -32 || x > 32 || y < -32 || y > 32) return NO;
        CGScrollEventUnit unit = [kind isEqual:@"wheel"] ? kCGScrollEventUnitLine : kCGScrollEventUnitPixel;
        CGEventRef raw = CGEventCreateScrollWheelEvent2(NULL, unit, 2, (int)y, (int)x, 0);
        if (!raw) return NO;
        if ([kind isEqual:@"precise_begin"])
            CGEventSetIntegerValueField(raw, kCGScrollWheelEventScrollPhase, kCGScrollPhaseBegan);
        NSEvent *scroll = [NSEvent eventWithCGEvent:raw];
        CFRelease(raw);
        if (scroll.type != NSEventTypeScrollWheel) return NO;
        [self scrollWheel:scroll];
        return YES;
    }
    // Camera setup only. Use the existing pan command to align the reference canvas.
    if ([kind isEqual:@"pan"] && x >= -2048 && x <= 2048 && y >= -2048 && y <= 2048) {
        [self send:[NSString stringWithFormat:@"pan %ld %ld", (long)x, (long)y]];
        return YES;
    }
    if ([kind isEqual:@"size"]) {
        if (x < 920 || x > 1920 || y < 530 || y > 1200) return NO;
        [self.superview setFrameSize:NSMakeSize(x, y)];
        [self setFrameSize:NSMakeSize(x, y)];
        self.needsLayout = YES;
        [self.superview layoutSubtreeIfNeeded];
        return YES;
    }
    if (![@[@"move", @"click", @"right", @"shift", @"ctrl", @"alt", @"double", @"shiftright", @"rdown", @"rup",
            @"ldown", @"lup", @"ldrag", @"shift_ldown", @"ctrl_ldown", @"shift_lup", @"ctrl_lup", @"alt_lup",
            @"rdrag", @"shift_rdown", @"shift_rup", @"shift_rdrag"] containsObject:kind]) return NO;
    // Test coordinates are top-left points. AppKit events use a bottom-left
    // origin; convert through the actual flipped view hierarchy in mouseDown:.
    self.pointer = NSMakePoint(x + 0.5, NSHeight(self.superview.bounds) - y - 0.5);
    BOOL right = [kind hasSuffix:@"right"];
    NSEventType type = [kind isEqual:@"move"] ? NSEventTypeMouseMoved :
        [kind hasSuffix:@"lup"] ? NSEventTypeLeftMouseUp : [kind isEqual:@"ldrag"] ? NSEventTypeLeftMouseDragged :
        [kind hasSuffix:@"rup"] ? NSEventTypeRightMouseUp : [kind hasSuffix:@"rdrag"] ? NSEventTypeRightMouseDragged :
        (right || [kind hasSuffix:@"rdown"]) ? NSEventTypeRightMouseDown : NSEventTypeLeftMouseDown;
    for (;;) {
        NSEvent *e = [NSEvent mouseEventWithType:type location:self.pointer
            modifierFlags:[kind hasPrefix:@"shift"] ? NSEventModifierFlagShift :
                [kind hasPrefix:@"ctrl"] ? NSEventModifierFlagControl : [kind hasPrefix:@"alt"] ? NSEventModifierFlagOption : 0
            timestamp:0 windowNumber:0
            context:nil eventNumber:1 clickCount:[kind isEqual:@"double"] ? 2 : 1 pressure:1];
        if (type == NSEventTypeLeftMouseDown) self.simulatedButtons |= 1;
        if (type == NSEventTypeRightMouseDown) self.simulatedButtons |= 2;
        if (type == NSEventTypeLeftMouseUp) self.simulatedButtons &= ~1u;
        if (type == NSEventTypeRightMouseUp) self.simulatedButtons &= ~2u;
        if (type == NSEventTypeMouseMoved) [self mouseMoved:e];
        else if (type == NSEventTypeLeftMouseUp) [self mouseUp:e];
        else if (type == NSEventTypeLeftMouseDragged) [self mouseDragged:e];
        else if (type == NSEventTypeRightMouseUp) [self rightMouseUp:e];
        else if (type == NSEventTypeRightMouseDragged) [self rightMouseDragged:e];
        else if ([self.superview hitTest:self.pointer] != self) return NO;
        else if (type == NSEventTypeRightMouseDown) [self rightMouseDown:e];
        else [self mouseDown:e];
        if (right && type == NSEventTypeRightMouseDown) type = NSEventTypeRightMouseUp;
        else if (type == NSEventTypeLeftMouseDown && ![kind hasSuffix:@"ldown"]) type = NSEventTypeLeftMouseUp;
        else break;
    }
    return YES;
}
- (NSString *)imageAtScale:(NSInteger)scale {
    NSView *root = self.superview;
    [root layoutSubtreeIfNeeded];
    NSBitmapImageRep *rep = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL
        pixelsWide:NSWidth(root.bounds) * scale pixelsHigh:NSHeight(root.bounds) * scale
        bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace
        bytesPerRow:0 bitsPerPixel:0];
    NSGraphicsContext *context = [NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
    if (!context) return nil;
    CGContextScaleCTM(context.CGContext, scale, scale);
    [root displayRectIgnoringOpacity:root.bounds inContext:context];
    NSData *png = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    return [png base64EncodedStringWithOptions:0];
}
- (NSDictionary *)step:(NSDictionary *)request {
    self.showedWait = NO;
    self.responses = [NSMutableArray array];
    NSArray *events = request[@"events"];
    if (![events isKindOfClass:NSArray.class] || events.count > 16) return nil;
    // Multiple events in a single step deliberately run before the next reply.
    for (NSArray *event in events) if (![self dispatchLocal:event]) return nil;
    if (![self waitForInput]) return nil;
    NSMutableDictionary *result = [@{@"state":self.state, @"cursor":self.cursorName ?: @"none",
        @"responses":self.responses, @"wait":@(self.showedWait)} mutableCopy];
    for (NSView *view in self.subviews)
        if ([view isKindOfClass:NSTextField.class]) result[@"status"] = [(NSTextField *)view stringValue];
    NSInteger scale = [request[@"capture"] integerValue];
    if (scale) {
        if (scale != 1 && scale != 2) return nil;
        result[@"png"] = [self imageAtScale:scale];
        if (!result[@"png"]) return nil;
    }
    return result;
}
@end

static int probeView(void) {
    __attribute__((objc_precise_lifetime)) NSView *root = [[NSView alloc]
        initWithFrame:NSMakeRect(0, 0, CanvasWidth, CanvasHeight + Footer)];
    ProbeBattlefield *view = [[ProbeBattlefield alloc] initWithFrame:root.bounds];
    [root addSubview:view];
    view.needsLayout = YES;
    [root layoutSubtreeIfNeeded];
    view.engine = [ProbeEngine new];
    view.pointer = NSMakePoint(-1, -1);
    @try {
        if (![view.engine start]) return 1;
        [view send:@"observe"];
        if (![view waitForInput]) return 1;
        char buffer[8192];
        while (fgets(buffer, sizeof(buffer), stdin)) {
            @autoreleasepool {
                NSData *line = [NSData dataWithBytes:buffer length:strlen(buffer)];
                id step = [NSJSONSerialization JSONObjectWithData:line options:0 error:NULL];
                if (![step isKindOfClass:NSDictionary.class]) return 2;
                NSDictionary *result = [view step:step];
                if (!result) return 1;
                NSData *data = [NSJSONSerialization dataWithJSONObject:result options:0 error:NULL];
                if (!data || fwrite(data.bytes, 1, data.length, stdout) != data.length || puts("") < 0 || fflush(stdout)) return 1;
            }
        }
        return ferror(stdin) ? 1 : 0;
    } @catch (NSException *exception) {
        NSLog(@"Offscreen AppKit failure: %@", exception);
        return 1;
    } @finally {
        if (view.failure) NSLog(@"Offscreen AppKit failure: %@", view.failure);
        [view.engine stop];
    }
}
