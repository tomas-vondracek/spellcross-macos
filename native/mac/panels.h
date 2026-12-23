#pragma once
#import <Cocoa/Cocoa.h>

// Only the public observation may populate the window's status line.
static NSDictionary *visibleUnit(NSDictionary *state, NSString *key) {
    if (key.length) for (NSDictionary *unit in state[@"units"]) {
        NSString *address = [NSString stringWithFormat:@"%@ %@ %@", unit[@"x"], unit[@"y"], unit[@"layer"]];
        if ([address isEqual:key]) return unit;
    }
    return nil;
}
