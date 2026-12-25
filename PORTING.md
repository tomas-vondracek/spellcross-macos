# Native port decisions

## Follow Reloaded without moving the baseline

`local/spellcross-reloaded/` is a separate Git checkout. Our engine changes belong on `port/macos`. `origin/main` follows upstream; fetching it leaves the port unchanged. The workspace holds the [engine patch](native/reloaded-macos.patch), build targets and verification tools.

For each update, merge a specific upstream revision on a temporary branch based on `port/macos`. Review upstream behavior changes separately from Mac differences. Rebuild both platforms from the candidate and rerun the [same scenarios](VERIFICATION.md). Advance the port and [record the new baseline](WORKSPACE.md#reloaded-source-baseline) only after review. Keep the previous results for comparison.

## Port the engine first

- Load extracted retail data through Reloaded’s `SpellData` and `SpellMap`. Silent replay and offscreen `SpellMap::Render` share the game’s simulation, visibility rules and software renderer. The converter is an optional diagnostic.
- Share gameplay code across platforms. Check Mac build inputs against the upstream game project in CI and document platform exclusions. Record compiler, flags, SDK, wxWidgets version and resource hashes with each reference build.
- Keep Windows services outside the gameplay path. The diagnostic remains silent. Desktop playback uses retail sample events, the game's XMI conversion and Apple's built-in MIDI synth. `SpellVideo` decodes films; a presentation clock drives frames independently of simulation ticks. Probes can synthesize offline without playing to a device. No Windows updater, D3D, crash service or editor is needed.
- Preserve Czech and English text and safe file replacement. The diagnostic reads specific Windows fixtures; general cross-platform save compatibility is optional. Audit Windows path assumptions, text encodings and binary reads on ARM64. Keep writable state outside the app bundle.

## Retail data and saves

`native/mac/retail.json` pins archive lengths, byte positions and SHA-256 digests for the two verified discs. The launcher reads only those extents or the corresponding named files in a folder. Validate the entire set before publishing a private directory. No installer is executed. This deliberately excludes unknown editions and modified data. The English disc has no `MUSIC.FS`; only a separately supplied, verified Czech archive can provide the matching GM tracks. Do not mix other archives.

Keep live and diagnostic randomness separate. A new retail child starts from the menu's MSVC stream and accounts for the opening movie before loading the mission. `SC-MAC-3` records that initial state, sample availability, remaining ambient delay and HUD hover, plus the strategic snapshot, action journal and final streams. Journal presentation-only draws between orders. Re-execute simulation sounds and reaction rolls during silent reconstruction; do not draw again when reattaching audio. Older slots and command-line fixtures retain the seeded policy.

Treat defensive fire as campaign state. `NewGameDefensiveFire` in macOS preferences defaults to Enhanced, like Windows Reloaded. It only supplies the initial choice. Restore v1–v3 as Original and v4 as Enhanced **before** loading the strategic base and passing the mode to `RunTacticalReplay`. v4 uses the same live body as v3 but includes the header bytes (without the newline) in the checksum before the body. This catches accidental mode changes even before the first reaction. Keep v1–v3 byte-compatible. Non-live diagnostic slots cannot represent Enhanced.

Use separate `CZ` and `EN` save roots and edition-specific headers. Prepare a second engine before changing edition or restoring a slot. Candidate loads validate the saved observation and random streams before replacing the running game. Never write into a signed bundle. A portable build omits the diagnostic Windows save and the retail archives; it still needs upstream auxiliary files, attribution and a distribution review.

## Formation destinations and fog

A group click gives Reloaded a command point, not a promise that a member can reach it. The Mac desktop previously looked up every click in the player’s visible action list. That rejected blind marches before `SpellMap::MoveUnit` could plan them.

Keep `Observation::actions` limited to visible formation destinations. `Viewport::pick` checks group eligibility without consulting occupants on unseen tiles. Blind hover returns a move cursor with no action, unit or live HUD highlight. For a committed desktop click or slot replay only, `PlayBattle` can resolve one canonical, in-bounds `group_move` or `reserve_move` outside current sight. Raw pipe orders still require exact advertised membership. Save the resolved map point so camera changes cannot affect restoration.

`StartNextGroupMove` owns ordering, terrain costs, blockers and replanning. `InterruptPlayerMovementOnContact` can stop a march without any shot. Verify defensive fire separately from the contact stop using the private queue and reaction counter.

## Interrupting an active order

`Battlefield` normally waits for `SpellEngine` to finish one order before sending another. That made Escape ineffective during a formation march: dropping it lost the input, while queueing it would let every company finish first.

Keep one writer on the command pipe. Escape sets a flag. Before each active formation tick the engine sends `MARCH`; the launcher’s existing reply reader answers `go` or `stop`. On `stop`, the engine calls Reloaded’s `SetActiveGroup(0)` so the original movement code decides which steps cost AP and which moves remain pending. A queued march can instead be cancelled before dispatch. After the last poll, Escape exits group mode without undoing completed movement.

Save the elapsed tick count relative to the order. Replaying a wall-clock delay would make the restored position depend on rendering speed. [Interruption checks](VERIFICATION.md#tactical-interaction-parity) cover both timing and restoration.

## In-game interface

AppKit owns the Mac window, menu bar, fullscreen, input and system services. Spellcross owns the interface within the game canvas, including unit inspection, the company list, mission messages, settings, save/load and strategy. A native Mac application can draw all of these using the original game resources. Keep Mac-only controls such as a retail data folder picker outside the game screens.

The tactical preview draws dialogs in `SpellEngine` and composites them onto the battlefield. For each additional screen, start by checking Reloaded's `source/forms/` for the relevant renderer and controller. Some forms already draw retail graphics; others use ordinary wxWidgets controls. Check the original game where fidelity is uncertain.

For example, `forms/tactical_unit_info.h` reads the 1024×768 unit screen from `INFO.FS`, and shares decoding, layout and stats with `native/mac/dossier.h` without requiring a `wxPanel`, second window or event loop. Render into an offscreen surface, preserve its aspect ratio, and use the same transform for drawing and hit testing. Preserve research restrictions and visible-unit filtering. While a panel is open, route input to it and consume the dismissal event before returning control to the battlefield.

Preserve [upstream licensing and attribution](https://github.com/luboshorak/spellcross-reloaded/blob/e97755288d40e976cbfd3beb3eef41ae4a576e25/docs/legal/LICENSING.md). Retail assets and saves stay private.
