# Native port decisions

## Follow Reloaded without moving the baseline

`local/spellcross-reloaded/` is a separate Git checkout. Our engine changes belong on `port/macos`. `origin/main` follows upstream; fetching it leaves the port unchanged. The workspace holds the [engine patch](native/reloaded-macos.patch), build targets and verification tools.

For each update, merge a specific upstream revision on a temporary branch based on `port/macos`. Review upstream behavior changes separately from Mac differences. Rebuild both platforms from the candidate and rerun the [same scenarios](VERIFICATION.md). Advance the port and [record the new baseline](WORKSPACE.md#reloaded-source-baseline) only after review. Keep the previous results for comparison.

## Port the engine first

- Load extracted retail data through Reloaded’s `SpellData` and `SpellMap`. Silent replay and offscreen `SpellMap::Render` share the game’s simulation, visibility rules and software renderer. The converter is an optional diagnostic.
- Share gameplay code across platforms. Check Mac build inputs against the upstream game project in CI and document platform exclusions. Record compiler, flags, SDK, wxWidgets version and resource hashes with each reference build.
- Keep Windows services outside the gameplay path. The native diagnostic uses a null MIDI adapter and silent audio. Defer the ISO importer, updater, crash dumps, D3D, editor, audio playback and cinematics.
- Preserve Czech text and safe file replacement. The diagnostic reads specific Windows fixtures; general cross-platform save compatibility is optional. Audit Windows path assumptions, text encodings and binary reads on ARM64. Keep writable state outside the app bundle.

## In-game interface

AppKit owns the Mac window, menu bar, fullscreen, input and system services. Spellcross owns the interface within the game canvas, including unit inspection, the company list, mission messages, settings, save/load and strategy. A native Mac application can draw all of these using the original game resources. Keep Mac-only controls such as a retail data folder picker outside the game screens.

The preview uses `NSAlert` in `native/mac/panels.h` for quick access to actions. Replace these temporary dialogs screen by screen. Start by checking Reloaded's `source/forms/` for the relevant renderer and controller. Some forms already draw retail graphics; others use ordinary wxWidgets controls. Check the original game where fidelity is uncertain.

For example, `forms/tactical_unit_info.h` reads the 1024×768 unit screen from `INFO.FS`, but its drawing and input are coupled to a `wxPanel`. Reuse the drawing and layout without requiring a second window or event loop. Render into an offscreen surface, preserve its aspect ratio, and use the same transform for drawing and hit testing. Preserve research restrictions and visible-unit filtering. While a panel is open, route input to it and consume the dismissal event before returning control to the battlefield.

Preserve [upstream licensing and attribution](https://github.com/luboshorak/spellcross-reloaded/blob/e97755288d40e976cbfd3beb3eef41ae4a576e25/docs/legal/LICENSING.md). Retail assets and saves stay private.
