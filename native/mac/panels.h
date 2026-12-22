#pragma once
#import <Cocoa/Cocoa.h>

// Only the public observation may populate these panels. In particular, do
// not read an enemy's hidden unit record or display an unresearched dossier.
static NSString *unitKey(NSDictionary *unit) {
    return [NSString stringWithFormat:@"%@ %@ %@", unit[@"x"], unit[@"y"], unit[@"layer"]];
}

static NSDictionary *visibleUnit(NSDictionary *state, NSString *key) {
    if (key.length) for (NSDictionary *unit in state[@"units"])
        if ([unitKey(unit) isEqual:key]) return unit;
    return nil;
}

typedef NSModalResponse (^PresentAlert)(NSAlert *);

static void inspectUnit(NSDictionary *unit, PresentAlert present) {
    if (!unit) return;
    NSAlert *alert = [NSAlert new];
    alert.messageText = unit[@"name"];
    NSString *side = [unit[@"side"] isEqual:@"enemy"] ? @"Enemy" : @"Alliance";
    NSString *layer = [unit[@"layer"] isEqual:@"air"] ? @"Air" : @"Ground";
    NSMutableString *text = [NSMutableString stringWithFormat:
        @"%@  ·  %@  ·  (%@, %@)\n\nActive: %@     Wounded: %@\nStrength: %.0f%%",
        side, layer, unit[@"x"], unit[@"y"], unit[@"men"], unit[@"wounded"],
        100.0 * [unit[@"healthBar"] doubleValue] / 112.0];
    if (unit[@"ap"]) [text appendFormat:@"\nAction points: %@     Shots: %@", unit[@"ap"], unit[@"shots"]];
    alert.informativeText = text;
    [alert addButtonWithTitle:@"Close"];
    present(alert);
}

static NSString *chooseCompany(NSDictionary *state, PresentAlert present) {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Select a company";
    id objective = state[@"objectives"][@"next"];
    alert.informativeText = [objective isKindOfClass:NSString.class] ? objective : @"Alliance";
    NSPopUpButton *list = [[NSPopUpButton alloc] initWithFrame:NSMakeRect(0, 0, 320, 28) pullsDown:NO];
    NSMutableArray *keys = [NSMutableArray array];
    for (NSDictionary *unit in state[@"units"]) {
        NSString *key = unitKey(unit);
        if (![unit[@"side"] isEqual:@"friendly"] ||
            ![state[@"actions"] containsObject:[@"select " stringByAppendingString:key]]) continue;
        [keys addObject:key];
        [list addItemWithTitle:[NSString stringWithFormat:@"%@   ·   %@ AP   ·   %@", unit[@"name"], unit[@"ap"], key]];
        if ([unit[@"selected"] boolValue]) [list selectItemAtIndex:keys.count - 1];
    }
    if (!keys.count) return nil;
    alert.accessoryView = list;
    [alert addButtonWithTitle:@"Select"];
    [alert addButtonWithTitle:@"Cancel"];
    if (present(alert) != NSAlertFirstButtonReturn || list.indexOfSelectedItem < 0) return nil;
    return [@"focus " stringByAppendingString:keys[list.indexOfSelectedItem]];
}

static NSString *displayOptions(NSDictionary *settings, PresentAlert present) {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Battlefield settings";
    alert.informativeText = @"Gamma (0.7 – 2.0)\nChanges apply to this mission.";
    NSView *controls = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, 280, 100)];
    NSSlider *gamma = [NSSlider sliderWithValue:[settings[@"gamma"] intValue] minValue:7 maxValue:20 target:nil action:NULL];
    gamma.numberOfTickMarks = 14;
    gamma.allowsTickMarkValuesOnly = YES;
    gamma.frame = NSMakeRect(0, 66, 280, 30);
    NSButton *shadows = [NSButton checkboxWithTitle:@"Original unit shadows" target:nil action:NULL];
    shadows.frame = NSMakeRect(0, 32, 280, 24);
    shadows.state = [settings[@"shadows"] intValue];
    NSButton *smooth = [NSButton checkboxWithTitle:@"Smooth scaling" target:nil action:NULL];
    smooth.frame = NSMakeRect(0, 4, 280, 24);
    smooth.state = [settings[@"smooth"] intValue];
    [controls addSubview:gamma];
    [controls addSubview:shadows];
    [controls addSubview:smooth];
    alert.accessoryView = controls;
    [alert addButtonWithTitle:@"Apply"];
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Defaults"];
    switch (present(alert)) {
        case NSAlertFirstButtonReturn:
            return [NSString stringWithFormat:@"display %d %d %d", gamma.intValue, (int)shadows.state, (int)smooth.state];
        case NSAlertThirdButtonReturn: return @"display 13 1 1";
        default: return nil;
    }
}

static void confirmLeave(NSWindow *window, PresentAlert present) {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Leave the opening mission?";
    alert.informativeText = @"Closing the preview discards this battle. No strategic retreat will be recorded.";
    [alert addButtonWithTitle:@"Cancel"];
    [alert addButtonWithTitle:@"Close Mission"];
    if (present(alert) == NSAlertSecondButtonReturn) [window performClose:nil];
}
