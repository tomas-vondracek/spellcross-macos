#pragma once
// Fixed-size RGB frames on the private engine pipe. AppKit letterboxes these
// in points; the engine owns display scaling, zoom and terrain picking.
enum { CanvasWidth = 1090, CanvasHeight = 652, FrameBytes = CanvasWidth * CanvasHeight * 3 };
