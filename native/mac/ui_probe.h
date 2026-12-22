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
@property(nonatomic, strong) NSDictionary *state, *dialog, *answer, *glyphs;
@property(nonatomic, copy) NSString *cursorName, *failure;
@property(nonatomic, strong) NSMutableArray *responses;
@property BOOL showedWait, disabledHit;
@end

@implementation ProbeBattlefield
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
- (NSModalResponse)present:(NSAlert *)alert {
    if (self.dialog) self.failure = @"unexpected second alert";
    NSMutableArray *choices = [NSMutableArray array];
    for (NSButton *button in alert.buttons) [choices addObject:button.title];
    self.dialog = @{@"title":alert.messageText, @"text":alert.informativeText, @"buttons":choices};
    for (NSView *control in alert.accessoryView.subviews) {
        if ([control isKindOfClass:NSSlider.class] && self.answer[@"gamma"])
            [(NSSlider *)control setIntValue:[self.answer[@"gamma"] intValue]];
        if ([control isKindOfClass:NSButton.class]) {
            NSButton *box = (NSButton *)control;
            if (self.answer[box.title]) box.state = [self.answer[box.title] boolValue];
        }
    }
    NSString *choice = self.answer[@"button"] ?: (choices.count == 1 ? choices.firstObject : @"Cancel");
    NSUInteger index = [choices indexOfObject:choice];
    if (index == NSNotFound || [choice isEqual:@"Close Mission"]) {
        self.failure = @"invalid test dialog choice";
        return NSModalResponseCancel;
    }
    return NSAlertFirstButtonReturn + index;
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
    if ([kind isEqual:@"key"] && event.count == 2) {
        NSString *key = event[1];
        if (![key isKindOfClass:NSString.class] || key.length != 1 ||
            ![@"cinmsh +-=\r\033\uF700\uF701\uF702\uF703" containsString:key]) return NO;
        [self keyDown:[NSEvent keyEventWithType:NSEventTypeKeyDown location:self.pointer modifierFlags:0
            timestamp:0 windowNumber:0 context:nil characters:key charactersIgnoringModifiers:key isARepeat:NO keyCode:0]];
        return YES;
    }
    if (event.count != 3) return NO;
    NSInteger x = [event[1] integerValue], y = [event[2] integerValue];
    if ([kind isEqual:@"size"]) {
        if (x < 920 || x > 1920 || y < 580 || y > 1200) return NO;
        [self.superview setFrameSize:NSMakeSize(x, y)];
        [self setFrameSize:NSMakeSize(x, y)];
        self.needsLayout = YES;
        [self.superview layoutSubtreeIfNeeded];
        [self trackPointer];
        return YES;
    }
    if (![@[@"move", @"click", @"right", @"shift", @"double"] containsObject:kind]) return NO;
    // Test coordinates are top-left points. AppKit events use a bottom-left
    // origin; convert through the actual flipped view hierarchy in mouseDown:.
    self.pointer = NSMakePoint(x + 0.5, NSHeight(self.superview.bounds) - y - 0.5);
    NSEventType type = [kind isEqual:@"move"] ? NSEventTypeMouseMoved :
        [kind isEqual:@"right"] ? NSEventTypeRightMouseDown : NSEventTypeLeftMouseDown;
    NSEvent *e = [NSEvent mouseEventWithType:type location:self.pointer
        modifierFlags:[kind isEqual:@"shift"] ? NSEventModifierFlagShift : 0 timestamp:0 windowNumber:0
        context:nil eventNumber:1 clickCount:[kind isEqual:@"double"] ? 2 : 1 pressure:1];
    NSView *hit = [self.superview hitTest:self.pointer];
    if (type == NSEventTypeMouseMoved) [self mouseMoved:e];
    else if (hit == self && type == NSEventTypeRightMouseDown) [self rightMouseDown:e];
    else if (hit == self) [self mouseDown:e];
    else if (type == NSEventTypeLeftMouseDown && [hit isKindOfClass:NSButton.class]) {
        NSButton *button = (NSButton *)hit;
        if (button.enabled) [button performClick:nil];
        else self.disabledHit = YES;
    } else return NO;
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
    self.showedWait = self.disabledHit = NO;
    self.dialog = nil;
    self.answer = request[@"answer"];
    self.responses = [NSMutableArray array];
    NSArray *events = request[@"events"];
    if (![events isKindOfClass:NSArray.class] || events.count > 16) return nil;
    // Multiple events in a single step deliberately run before the next reply.
    for (NSArray *event in events) if (![self dispatchLocal:event]) return nil;
    if (![self waitForInput]) return nil;
    NSMutableDictionary *result = [@{@"state":self.state, @"cursor":self.cursorName ?: @"none",
        @"responses":self.responses, @"dialog":self.dialog ?: NSNull.null,
        @"wait":@(self.showedWait), @"disabledHit":@(self.disabledHit)} mutableCopy];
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
