# Spellcross setup and research notes

[Project direction](README.md) · [Porting decisions](PORTING.md) · [Verification plan](VERIFICATION.md) · [Agent controls](AGENTS.md)

## Build from public source

Use a native Terminal on an Apple Silicon Mac. Install the Xcode Command Line Tools with `xcode-select --install` if missing, then install [Homebrew](https://brew.sh). From a fresh checkout or an extracted source archive containing `build-mac.sh`:

```sh
brew install cmake libpng wxwidgets@3.2 python
./build-mac.sh
```

Open `local/mac-build/Spellcross.app` from Finder, or copy it to Applications. At first launch choose your own Czech or English ISO or extracted retail directory. The app is ad-hoc signed for personal use. No Homebrew libraries, Python, Wine or Docker are required at runtime. Tested on macOS 27.3; compatibility with older systems is unverified.

- The first build fetches the [pinned engine](#reloaded-source-baseline) directly from GitHub and applies `native/reloaded-macos.patch` in a separate cache. It never uses the development checkout or embeds private retail media or saves. The checks run before installation. It leaves the private and portable development bundles alone.
- Build requirements: CMake 3.27+, Python 3.11+, AppleClang with C++23, ARM64 Homebrew libpng and wxWidgets 3.2. If necessary set `PYTHON` to your interpreter and `WX_CONFIG` to your `wx-config-3.2` executable. Set `CMAKE_BUILD_PARALLEL_LEVEL=2` on a memory-constrained Mac. Pillow is only required by the additional rendering checks.
- Rerun `./build-mac.sh` to rebuild from the cached sources. A patch or baseline change selects a new cache. If the script reports a changed checkout, move the indicated cached directory aside and rerun. If killed mid-build, make sure no build is active before removing an empty `local/mac-build/.building` lock directory. Previous apps are kept under `local/previous-app-*`.
- The script runs the media-free component suite, verifies the signed ARM64 bundle and library paths, and checks that the packaged engine rejects a missing save and the windowless launcher rejects an incomplete import. It does not claim gameplay verification. The [development build](#native-mac-preview) below also requires private data and test fixtures.

## Native Mac preview

Double-click **`local/Spellcross.app`** in Finder. This private Apple Silicon build defaults to Czech and remembers the last edition. Use **Spellcross → Use English Data** or **Use Czech Data** to switch. Confirming a switch discards unsaved progress. **Nová hra** starts `M01_01A` from its mission definition. As on Windows, moving over different menu buttons can change starting experience and combat rolls. **Pokračovat** resumes a paused game or loads the newest slot at startup. **Načíst hru** opens the slot picker. It contains the game data it needs. It can be moved as a bundle; no Wine, Rosetta, browser, Python or Terminal is needed to play. **Do not distribute it.** It includes personal retail resources and a save. The ad-hoc signature is for local use only.

**First run without embedded data:** open `local/portable/Spellcross.app` and select your original Czech or English ISO or the folder containing the extracted retail archives. **⌘O** imports another edition. Both builds copy verified imports into `~/Library/Application Support/Spellcross Mac/Retail/{cz,en}`. Existing installations are never overwritten. Only the exact archive sets recorded in `native/mac/retail.json` are supported; modified copies and the demo are rejected. The portable build is also a local preview; do not distribute it.

- Hover over a unit to see its original HUD panel. **Shift–right-click** to inspect a visible unit on release without attacking. If you start with Shift held, dragging six points cancels inspection. If you start a range preview first, adding Shift before release inspects the unit under the pointer even after dragging. Alternatively use **I** or the Info button, then click a unit. In the retail dossier, **←/→** cycles visible units, **I** switches to available descriptions, **↑/↓** scrolls and **Return** goes to an eligible friendly. Rename is unavailable. **Esc** or right-click closes a panel.
- Left-click selects, attacks or moves on release using the press location. **Shift-left** and **Control-left** can issue ordinary orders outside group mode. To box-select friendly units, drag at least six points on either axis. **Esc** or right-click cancels the drag.
- Press **1–8** (number row or keypad) to enter a numbered group. Click a friendly to toggle membership, **Shift-click** to pick the air layer, or **⌥A** to add all. Click a destination, including one in fog, to move the formation, or **⌥-click** to reserve one shot per unit. **Esc** stops an active march and leaves group mode. After movement, pressing the active number again also exits. A box selection is temporary and leaves numbered groups intact. Individual range shortcuts are inactive while grouped.
- **O** or the Map button opens the battlefield overview. Click inside it to reposition the camera. **O**, **Esc** or right-click returns without moving. **S** or Settings opens `MAP_OPT` with objectives, movement speeds, gamma, unit shadows and smoothing. Click **Použít** or press Return to apply. **T** shows objectives as a mission message.
- Hold the **right mouse button** or **M** for movement range, or hold **A** for attack range. Releasing restores the other held preview or the persistent setting. **Space** cycles movement range, attack range and normal view, even during a preview. **N** selects the next company, **H** heals when available, **Return** ends the turn. The middle HUD button triggers the selected unit’s advertised special ability. The right HUD panel also has ground/air priority, company list and unit indicators. The exit arrow asks before closing the opening mission or retreating in a campaign battle. Retreat loses units outside the START squares.
- Scroll vertically over the battlefield to zoom around the pointer (50–300%). The diamond marks the hovered tile on visible terrain. Horizontal scrolling and scrolling over the HUD leave the camera still. Use arrow keys to pan, **+ / −** to zoom around the center and **C** to center on the selected unit. Use **⌃⌘F** or the green window button for fullscreen. Turn off smoothing in Settings for sharp 2× pixels. **Esc** from the battlefield pauses at the main menu. **⌘R** discards the session with confirmation. **⌘Q** quits.
- **Spellcross → Defensive Fire for New Games** sets the preference for the next game. **Enhanced** (default) checks each defending unit when it first has a legal shot. **Original** checks only when the moving enemy first comes into your side’s sight. Neither guarantees a shot: initiative and available AP still matter. Changing the preference leaves your current campaign and saved games alone.
- **K** saves and **L** loads. Settings also has Save and Load. Pick a numbered row; click again to confirm overwriting an existing save. **Esc** cancels. Slot 0 auto-saves after a tactical end turn. Four manual slots are available during settled player and strategic phases. Saves live in `~/Library/Application Support/Spellcross Mac/Saves/CZ/` and `Saves/EN/`, outside the app. Both builds share retail slots. Slot labels show the saved rules. Enhanced games write `SC-MAC-4`; Original retail games continue to write `SC-MAC-3`. Older builds cannot load Enhanced slots. Existing `SC-MAC-2` games keep their seeded rules across saves. `SC-MAC-1` fixture saves need the private bundle’s `opening.scsave`. Use only your own slots with this build and data. A tactical load replays validated actions from the start of the battle without animation, so longer battles take longer to load. Camera and display options reset.
- Chapter 2 opens the original strategic map. Use the right toolbar to manage formations, units, purchases, research, information, resources, statistics and settings. Click a territory for its briefing, select available companies and press **Útok**. In deployment click the blue START crosses; **N** changes the selected company. Press **Return** or the third top HUD button before placement to deploy automatically, or after placing everyone to start. Strategic questions require a click on an explicit answer; Escape never surrenders a sector.
- **Credits** and **Intro** play the original films. Click, Space, Return or Escape skips one cinematic. The game uses `MUSIC.DEF` to select the original General MIDI track for each scene. The Czech opening mission has no music assignment. Adjust music and sound in strategic Options. The English disc has no `MUSIC.FS`; English play uses the matching General MIDI archive if you also supplied Czech data. Speaker output remains unverified.
- The English **Tutorial** opens four separate training maps. Follow the Basic messages, press **M** and press and release the right button on the battlefield. Lessons do not save over the campaign.

For the full development and regression builds (not needed to [build from public source](#build-from-public-source)), first configure the [native replay](#native-tactical-replay) in `local/replay-release`. You'll need the patched checkout in `local/spellcross-reloaded`, Xcode Command Line Tools, Python 3.11+ with Pillow for the rendering checks, the eleven Czech game archives (including `MUSIC.FS`, `SAMPLES.FS`, `MOVIE.FS` and `SPEAKER.FS`) under `local/reloaded/game_data/cz` and the [opening fixture](#replay-the-czech-opening-turn) `local/reference/50894730597/czturn001.scsave`. To embed English too, put the ten listed English archives in `local/retail-en/`. Building the portable preview also runs real first-run imports with `local/original/Spellcross.iso` and `local/original/Spellcross_EN.iso`.

```sh
cmake --build local/replay-release --target tactical_replay -j 6
python3 -B native/mac/package.py
python3 -B native/mac/package.py --portable
# Repeat just the checks on an existing private bundle:
bash native/mac/check_bundle.sh local/Spellcross.app
python3 -B native/mac/check_input.py local/Spellcross.app
python3 -B native/mac/check_ui.py local/Spellcross.app
python3 -B native/mac/check_saves.py local/Spellcross.app
python3 -B native/mac/check_menu.py local/Spellcross.app
python3 -B native/mac/check_media.py local/Spellcross.app
python3 -B native/mac/check_editions.py local/Spellcross.app
python3 -B native/mac/check_editions.py local/portable/Spellcross.app --portable
python3 -B native/mac/check_campaign.py local/Spellcross.app --retail
python3 -B native/mac/check_campaign.py local/Spellcross.app --english
# Separate fixture test including AppKit strategic clicks and deployment.
# Requires the accepted private opening orders:
python3 -B native/mac/check_campaign.py local/Spellcross.app local/mission-oq2tr2pi
```

Packaging stages a fresh bundle, copies and relinks its dependencies, signs it and runs the bundle, engine, view, save, retail menu, media and available edition checks before replacing the previous build. For `--portable` it then removes the fixture and retail archives from staging, signs again and checks both ISO imports before installation. Prior bundles stay under `local/previous-app-*`. The Cocoa process starts a fresh `SpellEngine` at each restart. Only the child changes directories, decodes the archives and advances the game. Temporary session files are removed on normal exit.

Use `check_ui.py` for autonomous [AppKit verification](VERIFICATION.md#mac-bundle-checks). It runs the packaged `--ui-probe` in the background without opening a window. Add event sequences to `STEPS`: coordinates are logical points from the top left of the view, including letterboxing and footer. Events within one step arrive before the first reply. Steps wait for the engine and automatic hover refresh to settle. `capture=1` or `2` draws the view into memory at that scale. Append `--evidence` to the `check_ui.py` command to retain rendered images under `local/app-ui-*`. Never launch an older app with a new probe flag; older versions can open a window on unknown arguments.

## Play Reloaded under Wine (default prototype)

Run the fresh setup below first, then double-click **`Play Spellcross.command`** in Finder or run `sh play.sh` in Terminal from this folder. Bring your own retail image. The test installation used 12 Czech retail archives in `local/reloaded/game_data/cz/`. No DOS installer, patch or mounted disc is needed. The game starts windowed with CPU rendering and update checks off. Wine runs the Windows x64 build via Rosetta on Apple Silicon. [Native tactical replay](#native-tactical-replay) runs separately without a window or Rosetta.

**Verified:** Wine 11 ran `Spellcross.exe` v0.9.9.3. The local `Spellcross-startup.log` recorded `COMPLETE: Data loading finished.` and `debug.log` recorded menu track 02. The test ran in a macOS `Background` session; Wine reported `nodrv_CreateWindow` and the test timed out. Use a graphical login session for the next check: confirm the visible menu, start the first mission, check mouse input and sound, end a turn, save and reload.

- **Fresh setup only:** `sh setup-reloaded.sh` downloads and verifies the SHA-256 hashes of [Wine Stable 11.0_1](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.0_1) and the [Reloaded portable ZIP](https://github.com/luboshorak/spellcross-reloaded/releases/tag/v0.9.9.3). Existing installations are left alone. Rosetta is required on Apple Silicon. On a clean launch, choose **Select an ISO image file** and open `local/original/Spellcross.iso` via Wine's `Z:` drive (the Mac filesystem). Reloaded imports the data itself.
- **Change retail data:** `sh play.sh reloaded select` reopens the source wizard. Back up `local/reloaded/save/` first. The English demo is for DOSBox only.
- **Local state:** Wine uses `local/wine-prefix/` rather than `~/.wine`. This separates settings, not filesystem access. Reloaded stores settings in `local/reloaded/config.ini` and saves beside the game. Keep `local/` private. If Wine reports a missing VC runtime, see [the release notes](https://github.com/luboshorak/spellcross-reloaded/releases/tag/v0.9.9.3); the current setup reached data loading without a separate runtime installation.

## Watch an agent play live

Double-click **`Watch Spellcross.command`** in Finder, or run `./agent.sh watch` from a Mac Terminal. The viewer joins an existing agent session or waits for the next one. If it says **Waiting**, leave it open and ask the agent to start an interactive session. A black screen during Wine startup is normal. Unlike `Play Spellcross.command`, this does not launch a second game.

The viewer shows the virtual screen and pointer, without sound or input control. Press **F** for fullscreen, **Q** to close the viewer, or **Ctrl+C** to cancel while waiting. Closing the viewer leaves the game running. It uses local `ffplay` and Docker Desktop, with no network listener, recording, or Mac screen capture.

## Agent testing without Mac desktop access

`./agent.sh` runs the Windows game in a disposable Linux Wine container with a 1280×800 virtual display (Xvfb). The image contains only test tools. At startup the script copies the executable, DLLs, supporting files and `local/reloaded/game_data/cz/` into a fresh container. There are no host mounts, network access or personal saves. Use a local Docker engine; do not send the game to a remote Docker context.

```sh
./agent.sh build     # once, using Docker Desktop with linux/amd64 support
./agent.sh smoke     # check the Czech main menu → first mission, then clean up
```

For interactive tests, run `./agent.sh start`, inspect `local/agent/frame.png`, then use commands like `./agent.sh click 640 410`. Each action produces a new frame. `./agent.sh stop` discards the session. See [AGENTS.md](AGENTS.md) for all commands and verification limits. This tests game behavior separately from the macOS Wine build. Audio output is unavailable in the container.

## Tactical parity audit

The catalog covers temporary and persistent ranges, pointer-anchored zoom, terrain hover, group shortcuts, box selection, cancellation, modified left-click moves, inspection and focus recovery on the opening Czech turn. Use the private fixture bundle, Python with Pillow and the [pinned Windows reference](#replay-the-czech-opening-turn). The paired run also needs the Docker image from `./agent.sh build`, both `local/reloaded/locales/*.lang` files and the Czech retail archives. Leave the disposable desktop free; do not start a viewer or send other inputs while testing.

```sh
python3 -B -m verification.parity.audit local/Spellcross.app --wine
python3 -B -m verification.parity.audit local/Spellcross.app  # Mac only; also runs during packaging
python3 -B -m verification.parity.audit local/Spellcross.app --english --wine
python3 -B -m verification.parity.audit local/Spellcross.app --english  # Mac only, when English is bundled
python3 -B -m verification.parity.contact local/Spellcross.app --wine  # omit --wine for packaging checks
python3 -B -m verification.parity.volley local/Spellcross.app --wine   # Original and Enhanced, two menu histories
```

`--english` selects two three-company New Game cases instead of the Czech cases. Use `local/retail-en/` and an English-enabled private app. `./agent.sh reference-en` stages the ten English runtime archives checked against `native/mac/retail.json`, without Czech archives, saves or music. Each case starts a separate battle. With box selection enabled, `ldown` followed by `lup late-alt` samples Alt at release without triggering the Openbox window-drag shortcut. The Mac probe sends Option on the same release. The report separates `experience` from movement and AP; the paired check requires both to match. During private and portable packaging the Mac formation gate runs before stripping any embedded English archives.

The paired run uses `./agent.sh reference` to start the checked Windows executable offline. It recognizes the Czech menu, film border, briefing and battlefield from virtual frames before continuing. Wine sometimes adds three rows to the client and rescales dossiers. Before tactical inputs, the verifier checks the status-bar border, retains that taller start in a `-tall` directory and retries startup once. It never retries a failed comparison. `ldown` and `lup` accept matching optional `shift` or `ctrl` arguments. `rdown shift` and `rup shift` hold Shift across the gesture; `rup late-shift` adds Shift just before release. `minimize` and `restore` target only the Wine opening mission window. These events, `rdown`, `rup`, `keydown`, `keyup`, `wheel up|down|left|right` and `tap` preserve other held inputs; `key` clears modifiers and can release held buttons. Each step reads a new frame. The runner labels each session and checks that label before sending input or stopping its container, including cleanup after a startup timeout. Exit codes: 0 all catalog cases passed, 1 observed differences, 2 blocked. Inspect `local/parity-*/report.json`, `windows/` and `mac/` at the printed path. Only the paired run can report `MATCH`. See [evidence limits](VERIFICATION.md#tactical-interaction-parity).

### Isolate startup randomness and combat

Run these separately from the interaction catalog. Both use fresh offline Windows processes and private output directories:

```sh
python3 -B -m verification.parity.experience local/Spellcross.app
python3 -B -m verification.parity.combat local/Spellcross.app/Contents/MacOS/SpellEngine local/mission-oq2tr2pi
```

- `experience` requires the English private bundle and interactive reference. It compares seven English menu paths against four **diagnostic** seeds and real launcher starts, checks the Czech opening pair of dossiers and compares English first attacks with and without samples. `--mac-only` skips Wine and the Czech pair. `./agent.sh reference-en-no-samples` removes the disposable container copy of `SAMPLES.FS` from the game's search path and sets `samples_fs_skip`. Host files are unchanged. Compare menu highlights and four dossiers per start in `local/menu-draws-*/`. A pass covers [these specific inputs](VERIFICATION.md#randomness-and-combat). It does not establish general live combat parity.
- `combat` requires the Czech opening save, verified Scout victory folder (substitute yours) and Windows campaign console in `local/reference/51084632901/windows`. It replays the first 70 commands twice per platform, including the initial observation. Review `local/combat-parity-*/report.json`, traces and response files. No live menu, strategic checkpoint or independent DOS approval is involved.

`parity.contact` uses five independent English New Games and disposable slots under `local/contact-parity-*/`. Inspect `report.json`, each `rows.json` and `fire/reaction.txt`. With `--wine`, compare the aim, press and settled view for ordinary and reserve fog orders and a first-contact stop. The reinforcement message and defensive-fire continuation are Mac-only. Never run another Wine probe at the same time.

`parity.volley` separately checks the fixed-camera `(14,53)` route with explicit HUD hovers. Without `--wine` it binds both Mac traces to AppKit autosaves, changes the preference mid-battle, then checks Continue and re-saving under the opposite preference. With `--wine`, `reference-en-original` overrides the Windows default in the disposable config only; `reference-en` leaves Enhanced enabled. The harness saves `z.scsave` via Ctrl+Shift+S in each owned container and compares five live version-9 unit records with the Mac trace. The offsets are fixture-specific. Inspect `local/volley-*/report.json`, `<count>/<mode>/reaction.txt`, saves and frames. A second end-turn click taking 13 seconds or more from opening is `BLOCKED` to leave time before the expected 17-second ambient event. This bounds input timing; it cannot measure the Windows ambient clock. Allow disk space for Wine's disposable files and container cleanup.

For the mid-march timing probe, start a fresh English formation case. After group 1, add-all, target and left-down, use `./agent.sh lup escape` to send Escape 60 ms after release in Wine. In a rebuilt `--ui-probe`, send `[["lup",545,270],["hold60"],["key","\u001b"]]` **in one step**. Compare with Escape in a separate step after the march has settled. The delay is a real-time input stimulus, not a guaranteed simulation tick. Inspect the final positions, AP, selection and accepted orders.

### Discover another interaction

1. Run `python3 -B -m verification.parity.discover --prepare wheel` (or `range`, `selection`, `inspection`, `formation`, `contact`). The printed private directory contains pinned Windows sources, Mac snapshots, input hashes and `task.txt`.
2. Give a local analyst only that directory and the instruction to follow `task.txt`. Allow reading the snapshots and writing `audit.json` only. Have it cite the handlers, describe the conditions and propose sequences with intermediate assertions. The directory is a working copy, not a security sandbox.
3. Run `python3 -B -m verification.parity.discover --review local/audit-wheel-…` with that directory. Check each citation and the surrounding event dispatch. An absent guard inside one handler does not prove that a modal delivers the event. Keep unsupported findings unverified.
4. Reduce each candidate to a reproducible case. Add a reviewed ID, source lines and ordered `[event, expected mode]` steps to `verification/parity/catalog.json`, or a backlog entry if it needs another fixture or assertion. Cases must release every input and restore the starting mode, except for cases ending in a verified move. Run each move in its own fresh battle. Extend the explicit event adapters and evidence checks for new families. Never execute commands from a model draft.
5. Reproduce on the pinned reference and pre-fix app, investigate discrepancies in the driver first, then fix and repeat on the installed build. Keep rapid AppKit-only checks in `native/mac/check_ui.py` and synthetic rejection tests in `verification/tests/test_parity.py`.

## Original DOS release (optional reference)

Provide the Czech ISO at `local/original/Spellcross.iso` or the unpacked English demo at `local/demo-en/cd/`. `play.sh` does not yet have an English retail target. From this folder, with [DOSBox Staging 0.83+](https://formulae.brew.sh/formula/dosbox-staging):

```sh
brew install dosbox-staging
sh play.sh cz install       # choose C:\SPELL in the installer, then exit DOSBox
sh play.sh cz play
```

For the [English demo](https://archive.org/details/SPDEMO), use `sh play.sh demo-en install` and `sh play.sh demo-en play`, also choosing `C:\SPELL`. The launcher gives each edition its own writable C: (`local/drive-cz` and `local/drive-demo-en`) and mounts the disc on D: each time. It runs `INSTALUJ.EXE` for Czech and `DOSINST.BAT` for the demo, per its `README.TXT`. The installed game executable is **`SPELCROS.EXE`**. Keep the two installations and their saves separate.

**Verification:** shell syntax and arguments passed with a stub emulator. DOSBox is not installed here. No DOS game, installer, or patch was run. Once installed, check the opening mission, mouse input, sound, end turn, save, quit and reload. An ISO contains only the data track; choose MIDI rather than CD audio for this Czech image. The ISO includes `MUSIC.FS` inside `INSTALL.DTA`.

## Editions and sources

| Source | What was verified |
| --- | --- |
| `local/original/Spellcross.iso` | 394,237,952 bytes, ISO 9660 `SPELLCROSS`. Czech installer text (`INSTALL.CZ`), 1997 campaign, speech, music and video archives. `spelv106.exe` is a separate Windows self-extracting patch. The CD was **not** patched. The native converter scan found 32,643 assets and zero warnings; see `local/inventory/cz-retail-scan.txt`. |
| `local/demo-en/SPDEMO.zip` | [Internet Archive download](https://archive.org/download/SPDEMO/SPDEMO.zip), 22,340,343 bytes, SHA-1 `6eff6140b331ed4b33894c644d0700668f0caaca` matches [archive metadata](https://archive.org/metadata/SPDEMO). Unpacked to `local/demo-en/cd`. English installer and in-game text, despite a German `INFO.TXT`. Not a retail data set. |
| `local/original/Spellcross_EN.iso` | English retail image inspected locally for format research. 595,439,616 bytes; SHA-256 `d1e3a19292e0f1351751198c231fcb312920783e9b2dddce3afcd301584b3abc`. Its declared ISO data volume is smaller than the physical file and `bsdtar` lists no entries, but the converter's bounded reader found 33,291 assets, 51 installer files and zero warnings. The trailing content is not yet identified. See `local/inventory/en-retail-scan.txt`. |

Retail images are excluded. Use media you have rights to use. [GOG](https://www.gog.com/dreamlist/game/spellcross-the-last-battle) lists a request, not a purchase. The English retail disc to look for is the [1998 UK SCi release](https://www.mobygames.com/game/3450/spellcross/releases/). [VisionGame](https://visiongame.cz/hra/spellcross-posledni-bitva) catalogs the Czech edition and patches. Reloaded documents an [EN retail executable fingerprint](https://github.com/luboshorak/spellcross-reloaded/blob/main/docs/reverse-engineering-addresses.md) for identifying an installed copy.

### Repeating the local inspection

macOS `bsdtar` handled this RAR v4 file directly. To repeat in a **fresh** output folder:

```sh
bsdtar -tf spellcross.rar
mkdir -p local/original/cd
bsdtar -xkf spellcross.rar -C local/original Spellcross.iso Spelv106.txt spelv106.exe
bsdtar -tvf local/original/Spellcross.iso
bsdtar -xkf local/original/Spellcross.iso -C local/original/cd DATA/INSTALL.DTA DATA/INSTALL.FS
```

The `cd` subfolder here is only for inspection. Use the complete ISO for DOSBox. ISO SHA-256: `45af2aa160a12ed246da5df695f7e617f2a88cc31b9953911fe262ba764c67ff`.

`local/inventory/` contains read-only directory listings made with `hexdump`. Columns: padded filename, offset, byte length, and (for `cz-install.txt`) directory ID. Offsets are **relative to the containing archive**. In this Czech `INSTALL.DTA`, `COMMON.FS` starts at byte 44,475. Add that to `cz-common.txt` offsets. The demo has a loose `DATA/COMMON.FS`.

- Czech: 51 installer entries. `COMMON.FS` has 1,136 entries including 10 `LEVEL_XX.DEF` files, 104 `Mxx_yy.DTA` maps and 136 `Mxx_yyA.DEF`-style mission definitions. The first mission points to `M01_01.DTA` (100×84, T11 terrain) and `M01_01A.DEF`.
- English demo: 944 common entries, one `LEVEL_02.DEF`, six `M02_XX.DTA` maps and four tutorial map files. These counts describe files, not necessarily playable missions.
- `M02_01.DTA` and `M02_02.DTA` each have matching SHA-256 across the two data sets. `M02_03.DTA` differs: Czech 60×90 vs demo 40×60. Use these as positive and negative checks for a native importer. Include the edition in the cache key; filenames alone are insufficient.

## Native feasibility

**Built:** the [Spellcross Asset Converter](https://github.com/luboshorak/spellcross-asset-converter) core at `25f6861b` compiled on this Mac with AppleClang, CMake and the GUI disabled. `local/build-converter/converter_tests` is Mach-O arm64. FFmpeg 9.1 rejected `-vsync 0`; [ffmpeg9.patch](ffmpeg9.patch) switches the verification command and its test to `-fps_mode passthrough`. Applied in `local/spellcross-asset-converter`. All three tests registered in this headless configuration passed again during this investigation: inventory, native PAK reader, FFV1/FLAC round trip. These are synthetic checks. Neither the converter GUI nor a complete retail conversion was tested. Both retail ISOs were successfully inventory-scanned with zero warnings, and their first-mission `M01_01.DTA` payloads are byte-identical (SHA-256 `a62b6dd1f7b7c29a9e22140a9add3ed3b2404168006ed894dffbdf37f5d9f173`); their mission DEF files differ.

```sh
# In a fresh checkout of the converter at the revision above, apply the patch once:
# git -C local/spellcross-asset-converter apply ../../ffmpeg9.patch
cmake -S local/spellcross-asset-converter -B local/build-converter \
  -DSC_CONVERTER_GUI=OFF -DSC_BUNDLE_FFMPEG=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build local/build-converter -j 4
ctest --test-dir local/build-converter --output-on-failure
```

## Reloaded source baseline

**Windows reference and native ARM64 replay built and compared:** [Reloaded](https://github.com/luboshorak/spellcross-reloaded) at `e97755288d40e976cbfd3beb3eef41ae4a576e25`, including tests, auxiliary data and locales. The pinned submodules are `external/asset-converter` at `8a1464d` and `external/map-editor` at `77f19db`. The separate converter experiment above is not a port dependency. The installed Wine release (`v0.9.9.3`) predates this baseline.

`port/macos` is local to the ignored engine checkout. The reproducible engine changes are in [native/reloaded-macos.patch](native/reloaded-macos.patch). Refresh that patch from the pinned base before sharing further engine changes. To check for updates without changing the port:

```sh
git -C local/spellcross-reloaded fetch origin main
git -C local/spellcross-reloaded log --oneline port/macos..origin/main
```

Follow the [update policy](PORTING.md) before adopting a revision. Use the submodule commits recorded by the candidate, not the latest submodule branches.

### Windows reference build

Run [Windows reference](../../actions/workflows/windows-reference.yml) manually on `main`. The [workflow](.github/workflows/windows-reference.yml) builds the pinned public engine and checks that replay rejects a missing save. The artifact includes the executable, DLLs, corresponding source, notices, build details and checksums. No retail data or saves go to CI. A successful build still requires a separate local Wine replay.

Keep the extracted artifact under `local/reference/`, separate from `local/reloaded/`. Inside the artifact directory run `tr -d '\r' < SHA256SUMS | shasum -a 256 -c -` to handle Windows line endings. Check `build.json` against the pinned source before use.

### Replay the Czech opening turn

Python 3.11+, local Docker and `./agent.sh build` are required for replay. From the project root:

```sh
python3 -m unittest discover -s verification/tests -v  # synthetic, no Docker or game files
python3 -m verification.reference capture              # repeatability only
python3 -m verification.reference verify               # requires independent approval
```

Both modes accept an optional fixture directory under `local/reference/`. The default is `local/reference/50894730597/` from [this build](https://github.com/tomas-vondracek/spellcross-macos/actions/runs/50894730597). The fixture is private and is **not** included in a fresh clone. It contains:

- `windows/` — extracted artifact; `czturn001.scsave` — an idle first-turn save created before moving Alexander or ending the turn.
- `czturn001.json` — `scenario` = `cz-turn-001`, `mission` = `M01_01A`, `edition` = `Czech retail, unpatched`, `source` = engine commit, `fixtureSHA256` and `executableSHA256` = lowercase file hashes.
- `retail.sha256` and `aux.sha256` — trusted `shasum -a 256` lists for `game_data/cz/` under `local/reloaded/` and `data/` under the pinned `spellcross-remaster-main/`, respectively. Paths are relative to those roots. Only seven retail archives are needed for silent replay.

Each capture ends the turn twice in fresh offline containers (original mode, seed 197). See `local/reference/runs/<run>/manifest.json`, console logs, traces and per-run `cache.sha256` lists. Both traces and both cache inventories must agree. The manifest’s `cache.sha256` field is the SHA-256 of the sorted inventory (`LC_ALL=C sort a/cache.sha256 | shasum -a 256`). For verification, a reviewer must separately supply `expected.txt` (exact trace bytes) and `review.json` with `reviewer`, `rationale`, `inputsSHA256` and `traceSHA256`. Review the gameplay expectations, including fractional damage, before approving a trace. Exit codes: 0 = requested check completed, 1 = failure, 2 = blocked. Capture never grants approval.

### Native component checks

Use AppleClang with C++23, CMake 3.20+ and the macOS SDK. For a **new checkout only**, from the workspace root:

```sh
git clone https://github.com/luboshorak/spellcross-reloaded.git local/spellcross-reloaded
git -C local/spellcross-reloaded switch -c port/macos e97755288d40e976cbfd3beb3eef41ae4a576e25
git -C local/spellcross-reloaded apply --check "$PWD/native/reloaded-macos.patch"
git -C local/spellcross-reloaded apply "$PWD/native/reloaded-macos.patch"
```

The default suite needs no Wine, game media, submodules or wxWidgets. It builds eight upstream checks plus a synthetic FS/FSU, decompression, cache and Unicode path test. Set `-DRELOADED=/path/to/patched/checkout` to use another source tree.

```sh
cmake -S native -B local/build-native -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Debug
cmake --build local/build-native -j 4
ctest --test-dir local/build-native --output-on-failure
```

### Czech archive comparison

With Python 3.11+ and unpatched Czech retail files, enable the tenth check and instrument the archive target with AddressSanitizer and UndefinedBehaviorSanitizer:

```sh
cmake -S native -B local/build-archives -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_BUILD_TYPE=Debug -DARCHIVE_SANITIZERS=ON -DSPELLCROSS_CZ="$PWD/local/reloaded/game_data/cz"
cmake --build local/build-archives -j 4
ctest --test-dir local/build-archives -V
```

`native/check_cz.py` checks the seven archive and four auxiliary input hashes against the Wine fixture. The ARM64 driver uses Reloaded's FS, FSU, LZW and level loaders in a disposable directory under `local/`. It resolves `LEVEL_01.DEF` → `M01_01A` → `M01_01.DTA` and compares all 7,377 names and payload hashes exported by `COMMON`, `T11`, `PUST` and `DEVAST` with the unmodified Windows build under Wine. The expected digest is embedded; running this comparison needs neither Docker nor a private save.

`TEXTS.FS` and `INFO.FS` have count checks. `UNITS.FSU` decodes 137 resources, with an in-memory sprite render and an auxiliary file round trip. These three archives are not in the Wine cache comparison. This archive driver is separate from the full replay below.

### Native tactical replay

Start with the patched checkout above. Use CMake 3.27+, Python 3.11+, AppleClang, libpng 1.6 and ARM64 wxWidgets 3.2 (`brew install libpng wxwidgets@3.2` if needed). The build uses the `core` and `base` libraries, without starting a GUI. Set `WX` to your own `wx-config` if necessary. This workspace has a private copy at `$PWD/local/wx/bin/wx-config-3.2`.

```sh
WX="$(brew --prefix wxwidgets@3.2)/bin/wx-config-3.2"
cmake -S native -B local/replay-release -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_BUILD_TYPE=Release -DSPELLCROSS_REPLAY=ON -DwxWidgets_CONFIG_EXECUTABLE="$WX"
cmake --build local/replay-release -j 8
ctest --test-dir local/replay-release --output-on-failure
```

Without retail files this includes the Windows CRT sequence test and missing-save / existing-scratch rejection. To compare gameplay, first [capture the Wine turn](#replay-the-czech-opening-turn). Keep its complete run directory and the original private fixture, including the Windows artifact. Supply the **run directory** containing `manifest.json`, not an individual `a/` or `b/` folder:

```sh
WINE_RUN="$PWD/local/reference/runs/cz-turn-001-REPLACE_ME"
python3 -B -m verification.native local/replay-release/tactical_replay "$WINE_RUN"
# Include the archive, replay and player checks (14 tests, 15 with rendering):
cmake -S native -B local/replay-release -DSPELLCROSS_CZ="$PWD/local/reloaded/game_data/cz" \
  -DSPELLCROSS_WINE_RUN="$WINE_RUN"
ctest --test-dir local/replay-release --output-on-failure
```

The native comparison needs no running Docker or Wine. It reuses the Wine input validation, checks the ARM64 executable, stages only the save, retail and auxiliary data in two fresh private directories, and runs upstream `RunTacticalReplay` in separate processes. `--fixture PATH` selects a non-default private fixture. Reports, checksums, any first failing comparison diff and the run manifest stay under `local/reference/runs/native-cz-turn-001-*/`. Extracted caches are disposable. `PASS` here means cross-platform agreement; it never creates `expected.txt` or `review.json`.

The first matched scenario is Czech `M01_01A`, seed 197, original reaction mode: 473 ticks, four reactions, Alexander's AP restored to 71, damage remainder 120 and player control restored. The native runner resolves the Windows save's map basename inside its own `temp/COMMON`, reads packed DTA fields without alignment assumptions, and uses the MSVC legacy random sequence separately from the seeded reaction generator. The trace writer emits the same CRLF bytes as Windows. No filtering of ticks or values is applied.

CMake selects production sources from `spellcross_map_editor.vcxproj`, including the strategic controller and deployment code, without starting the GUI application. The executable is a silent command-line diagnostic for trusted local fixtures. It does not initialize the game window, play audio, write personal saves or verify the full campaign.

### Native map rendering

Use the same native binary and private `WINE_RUN` as above. The optional image checks require Pillow in the selected Python environment. No display server, Wine or desktop access is needed for the native run.

```sh
python3 -B -m verification.native local/replay-release/tactical_replay "$WINE_RUN" --render
# Or add render_cz to the configured replay suite:
cmake -S native -B local/replay-release -DSPELLCROSS_RENDER_CHECK=ON \
  -DPython3_EXECUTABLE="$(python3 -c 'import sys; print(sys.executable)')" \
  -DSPELLCROSS_WINE_RUN="$WINE_RUN"
ctest --test-dir local/replay-release -R render_cz --output-on-failure
```

Open `a/before.png` beside the resulting private manifest for the centered map. `--render-replay` calls `SpellMap::Render` before end turn and after control returns. The legacy software renderer writes packed BGR, then composites idle HUD buttons with the GUI’s separate bitmap palette and scaling. It keeps fog enabled, rejects reveal mode and requires a complete visibility buffer. `frames.tsv` records camera position, zoom, device coordinates and the tile returned by the engine. All five views pick Alexander at `(5,39)`.

- `pan.png` reproduces the pinned Wine opening camera `(400,1100)`. Compare the SHA-256 of all decoded RGB pixels against the Windows/Wine reference in `verification/frames.py`. The reference is `turn1.png` from the virtual 1280×800 desktop, cropped to `(95,95,1185,747)` with exclusive right/bottom edges: 1090×652, 125% smooth display scaling, 100% tactical zoom, gamma 1.3. Only window chrome is excluded. No resize or tolerance.
- `before.png`, `zoom.png` (150%), `no-shadows.png` and `after.png` (tick 473) are native repeatability checks. Suppressing original shadows must change the battlefield and leave the bottom HUD strip unchanged. These views have no independent Windows pixel expectation.
- Both processes must still match the full Wine trace and cache. The manifest separates frame repeatability, opening canvas agreement and gameplay approval. A failing renderer or tile pick fails the run even if an image was produced.

### Native player API

Use the native replay build with the trusted Czech opening fixture. This starts one persistent ARM64 process, paused until you send a line. No GUI or Wine process is needed. The scratch path must **not exist**; use a new directory per session.

```sh
run=$(mktemp -d "$PWD/local/player-XXXXXX")
cz="$PWD/local/reloaded/game_data/cz"
local/replay-release/tactical_replay --player \
  local/reference/50894730597/czturn001.scsave "$cz" "$cz" \
  local/spellcross-reloaded/spellcross-remaster-main/data "$run/scratch" 197 100000 original
```

Send `observe` first. Each command returns one flushed UTF-8 JSON line with `ok` and `state`. Copy exact strings from `state.actions`; these examples apply to the pinned opening:

```text
observe
select 5 39 land
attack 4 33 land
move 5 37
end_turn
```

- Coordinates are zero-based map tiles. `select` and `attack` specify `land` or `air`. `move` and `heal` use the selected unit. The engine advertises `heal` only when the HUD permits it. Treatment spends the full AP pool and increases vulnerability until AP refill. Infantry restore wounded troops; a single-member unit can recover up to 30% of its maximum health per treatment. The engine rechecks cursor choices on dispatch. Movement candidates are limited to currently visible destinations. There is no group mode, object targeting, deployment or dialogue input in this version.
- `state` gives mission, turn, phase, objective progress and next label, units, sparse tiles and orders. A tile is `[x,y,sight,elevation,terrain]`: 1 means explored, 2 in sight. Omitted tiles are unknown. `markers` contains `[x,y]` for the red goal crosses shown on the tactical map and minimap even in unexplored areas. They disclose no terrain, units or trigger data and do not authorize a move. Contact visibility follows the game’s retained-contact rule. `healthBar` uses the HUD’s 112-pixel scale. Only friendly units expose `ap`, `shots` and `selected`.
- Commands run until control returns or the mission ends. `observe` and invalid lines consume no ticks. Rejections return `ok:false`, `error:"illegal_action"` and the previous view. A pending result gives phase `victory` or `defeat` and no orders. EOF (Ctrl-D) closes the session; the tick limit is cumulative. A timeout, unsupported interactive prompt or fatal engine failure is a failed session, not a rejected order.
- Give the player only stdin/stdout pipes. The supervising process owns stderr and `$run/scratch/replay.txt`, which contains **all** units. The API filters observations; it does not sandbox a client with filesystem access. Do not mix player output and verifier evidence.

Run the regression from the project root:

```sh
python3 -B -m verification.native local/replay-release/tactical_replay "$WINE_RUN" --player
# Or: ctest --test-dir local/replay-release -R player_cz --output-on-failure
```

`verification/player.py` sends invalid orders before ending the turn and requires the original 473-tick Wine trace. A second script attacks, moves, rejects stale choices and ends the turn. Two fresh ARM64 runs must agree on every response and trace byte. It checks the public view against private engine snapshots. Logs, command histories, responses and manifests stay under `local/reference/runs/`.

Optional `player-wine/` inside the private fixture contains `attack.scsave`, `move.scsave`, `attack.txt`, `attack-repeat.txt`, `move.txt` and `move-repeat.txt`. The pinned Windows executable ran offline in Docker/Wine. From a new Czech game, attack `(4,33)`, save when idle, move to `(5,37)` and save again. For each save, run the standard seeded Windows end-turn replay twice into fresh scratch directories. The verifier pins these particular captures by hash; a new unseeded UI run can yield different damage. Missing directory means `wineCheckpoints: NOT RUN`; partial or changed evidence cannot pass. From the attack checkpoint the native move must reproduce all recorded post-move state fields. Both seeded end turns must match their Windows traces exactly (371 and 305 ticks respectively). The original attack roll has no seeded Windows reference.

### Native spectator

From the project root, with the native replay build and Czech opening fixture above:

```sh
python3 -B -m mission.play             # open the printed loopback URL and click Start mission
python3 -B -m mission.play --headless  # separate fast attempt, no server or frames
python3 -B -m mission.play --campaign  # original one-sortie regression pilot
python3 -B -m mission.play --operations 2  # autonomous conquest and defence, with Start gate
```

The viewer waits up to one hour for Start. Closing the tab does not stop the game. It serves the final frame for ten minutes; Ctrl-C in the launching terminal stops it early. The browser receives the latest tactical (1090×652) or strategic (640×480) frame and a short public status, with no arbitrary commands or file browsing. `--spectate` uses the `--player` protocol, sampling the native renderer every fourth tick and at decision points. It follows a friendly unit and atomically replaces `scratch/live.png`.

`--spectate-campaign` and `--spectate-resume` are the watched versions of the campaign engine modes below. Keep the engine’s `locales/{cs,en}.lang` beside the supplied `data/` directory. The spectator follows the latest order to the map, research, resources, shop, hierarchy or units screen. It renders a separate controller from a settled checkpoint and switches back to tactical rendering after deployment. An unresolved prompt or manual placement keeps the previous complete frame. The default campaign pilot uses automatic placement and stops at the result of its first sortie. A final `victory` in this viewer reports the sortie outcome, not completion of all ten chapters.

`mission/play.py` owns the native process. The fixed Czech scout runs in a separate Python process with stdin/stdout pipes, an empty environment and a macOS `sandbox-exec` profile. The profile requires a compatible Python installation and system `dyld-support.sb`; there is no unrestricted fallback. This diagnostic uses a deprecated system tool, separate from the planned app. The scout scores only advertised orders. It prioritizes wounded and nearby enemies, moves infantry ahead of Alexander and budgets AP for reaction fire. It heals when no shot is available and no visible opponent is within six grid-distance units. Both Alexander and escorts favor higher ground and forest cover. Elevation extends sight and ranged reach against lower targets; trees can block sight in either direction. The scout asks escorts to move farther ahead if they block a crossing. Its Czech-specific route uses lanes learned from earlier player-visible attempts, the southern river crossing and the public goal markers. It is not a general campaign policy. `--limit N` caps orders (default 450). Only the engine’s `victory` phase means success.

Each attempt creates `local/mission-*/` with `commands.txt`, `responses.jsonl`, `engine.log` and the private `scratch/replay.txt`. Keep these out of version control. Reproduce the orders by redirecting `commands.txt` into the native player command above with fresh scratch space. Compare responses and traces exactly; a matching loss is still a loss.

For a claimed victory, check the public action history against the private terminal state. Supply multiple fresh run folders to also require byte-identical commands, replies and traces:

```sh
python3 -B -m verification.mission local/mission-<run-a> local/mission-<run-b>
```

### Native campaign checks

Use the Czech opening save, native replay build and a completed default terrain scout run from `mission.play --headless`. Do not substitute a blind attempt: the opening order digest pins the input. All evidence stays in `local/`.

```sh
opening="$PWD/local/mission-<run>"
python3 -B -m verification.campaign local/replay-release/tactical_replay "$opening"
python3 -B -m verification.campaign local/replay-release/tactical_replay "$opening" --conquest
# Add --render to --conquest for the spectator checks (requires Pillow).
# Optional persistent integration tests in the configured native build:
cmake -S native -B local/replay-release -DSPELLCROSS_OPENING_RUN="$opening"
ctest --test-dir local/replay-release -R 'campaign_cz|conquest_cz' --output-on-failure
```

Use `--campaign` instead of `--player` with the same arguments. The victory order returns the first `strategy` state directly. Query `observe` or submit a listed action, one per line. `research N` uses a one-based row of the current available projects; `allocate N` sets desired research points per turn at three strategic points each. `end_turn` is withheld when it would discard allocated research without an active project. The process uses the supplied auxiliary files `C_NAMES.DEF` and `units.json`. Strategic saves under `scratch/strategy/` are private verification snapshots, never player input. Interactive decisions without a handler stop the run.

`company N` toggles a ready roster row (one-based). `launch N` uses a visible territory number and automatic START placement. Alternatively, `deploy N` opens manual placement. `pick N` selects an original roster row, `place X Y` puts it on a free legal START tile or repositions it, and `swap X Y` exchanges two compatible placed companies. `finish` appears only when all companies are placed. Neither tactical time nor mission scripts advance during placement.

`launch` and `finish` return the first tactical state. Each friendly company reports `retreatLoss`; `confirm_retreat` abandons every company off the START crosses. The final tactical command returns the strategic state with `lastBattle`, a pending `decision`, or a terminal `victory` or `defeat` with no further actions. The private trace uses `boundary=<tick>` at deployment and confirmed retreat without advancing time. `scratch/contacts.jsonl` records private visibility inputs only for post-opening tactical decisions. Generated battles use the original DTA deployment posts and the campaign’s actual enemy force. A won final territory advances only after its last mission. The session replaces the old chapter and formation view after the result handler returns, then processes the new chapter’s intro events. Answer any intro defence prompt before expecting the first settled strategic reply.

At a settled strategic decision in chapters 2–10, `save` atomically replaces `scratch/campaign.scstrategy`. To continue in a fresh process, use `--resume-campaign` instead of `--campaign`, the slot instead of the opening `.scsave`, the same data, seed and reaction mode, and a new scratch path. Send `observe` for the first reply. The tick budget is cumulative. Only the supervisor chooses paths. Use trusted slots from the same build and game data: the slot contains the engine JSON, both random streams, clock, selection, messages and identity counters. It is not a Windows save. Tactical, placement and modal saves are unavailable.

The `shop` and `officers` arrays supply one-based rows for `buy N` and `hire N`. `commanders` lists hired officers. Company `options` show costs (negative means a refund), durations, targets and order strings. Use only orders also present in `actions`: `recruit N Q` uses rookie, veteran or elite quality (1–3); `upgrade N M` installs a researched module; `confirm_rearm N M` changes type, removes modules and reduces XP; `confirm_disband N` sells a company. `cancel N` refunds work ordered this turn. Newly purchased companies wait two turns. A `decision` response pauses the current handler at the displayed question. Only `observe`, `yes` and `no` are accepted there. Closing the channel gives no answer.

`post N B` places company N in the first free slot of battalion B. If B has a commander, the engine also moves that officer to N; the required order is `post_host N B`. `withdraw N` removes membership. `appoint C battalion B` assigns hired officer C; higher ranks can use `regiment` or `brigade`. `host C N` chooses a company in that officer’s formation. `unhost C` detaches the officer from the company; `relieve C` removes the appointment. `formation C` adds the ready members to the launch selection. In `formations`, `active` describes the whole roster, `ready` checks the same bonus with companies on cooldown excluded. Zero means no commander or host. In battle, only friendly companies expose `formation` and `equipment` modifiers.

`python3 -B -m mission.play --campaign` runs one sortie (default limit 1,200). Add `--headless` to skip the viewer and pacing delays. After the opening, a fresh sandbox runs `mission/patrol.py`, banks four turns of income, sends all ready companies to the first advertised territory and searches the fog. This is a regression policy for the Czech opening and first conquest, not a general campaign player. The conquest check runs the same two isolated pilots twice and pins their combined order digest. It requires `sandbox-exec` and the Python runtime described above.

`--operations N` (1–5) instead runs a separate sandboxed `mission/operations.py` staff pilot. It sees strategic, decision and deployment states. Fresh tactical sandboxes handle the opening, patrol, defence or subsequent offensive. The supervisor saves each settled sortie, stops on a loss, and never gives the pilots fixtures, prior commands or private diagnostics. The final save can use one extra command at `--limit`. An unfamiliar decision, unresolved placement or six strategic waits without launching stops with `decision required`; a partial turn cannot be saved. `--nemo` and `--campaign` cannot be combined with `--operations`. Add `--headless` for fast play.

The Czech seed-197 regression covers two autonomous victories, then rebuilding and the first order of `M02_03A`. A longer experimental run lost that battle. The sector-four and chapter-finale victories below use separate scripted strategic fixtures.

`--conquest` also branches from the private `resume-attack` slots for manual placement, a played recapture and a separate successful defence. `verification/counterattack.py` supplies fixed strategic and placement orders. A fresh sandbox runs `mission/patrol.py` for the battalion conquest or `mission/guard.py` to hold position and shoot in the generated battles. The verifier replays each result and reloads the generated victories before the next income tick. The defence slot also starts the seven-company territory 4 probe. Larger patrols allow more room between companies and reserve less AP for slow units when there are no contacts. See `generated-yes/`, `generated-no/`, `recapture/`, `battalion/`, `defence/`, `sector/` and their replay and restore folders under the campaign run. These branches do not extend the default live pilot.

`verification/finish.py` continues from `sector-replay/scratch/campaign.scstrategy` with 27 strategic orders and a fresh `mission/sweep.py` sandbox. The pilot remembers blocked search targets and pauses after firing. It receives no prior route or enemy list. `finale/` records the pilot, `finale-replay/` repeats the orders and saves at chapter 3, and `finale-restored/` repeats the continuation from that slot. Use `finale-replay/scratch/campaign.scstrategy` with `--resume-campaign` to start at chapter 3 turn 1. The manifest reports `chapterTwoVictory` and `chapterThreeDeployment` separately from the transfer probes. The full `conquest_cz` timeout is 480 seconds; allow several GiB for private evidence.

The same check starts `hold-1/` and `hold-2/` from that earned chapter, defending territory 3 twice with fixed strategic and placement orders and a fresh guard per battle. `hold-2-replay/` plays both without a reload. The equipment branch declines a third attack, spends the last research points and queues the reserve M113’s engine and armour. `vehicle/`, `vehicle-restored/` and `vehicle-slot-{1,2}/` check refunds, timers, deployment and each module’s effect. The saved branch is disposable; the earlier chapter 3 slot remains available.

#### Chapter transfer diagnostics

`conquest_cz` also runs `verification/chapters.py`. Its private `--check-chapters` mode takes the same arguments as `--resume-campaign`, starting with a trusted chapter 2 slot. It exercises the transfer routine directly, with `yes` on stdin for chapter 5’s defence prompt. It writes observations, saves and native slots under `scratch/chapters/`. Separate throwaway controllers receive synthetic successful mission results for the final mission chains. Only those controllers receive synthetic rewards. The probe is outside the player order protocol; keep its evidence separate from gameplay runs.

A separate throwaway hierarchy in `--check-chapters` constructs 12 companies and seven same-name officers at battalion, regiment and brigade ranks. `chapters/brigade.jsonl` captures five cases. `brigadeComponent` checks assignment, shared hosts, readiness, selection and battle modifiers. These ranks were supplied to the fixture, not earned by promotion.

The verifier compares two probes, reloads each chapter 3–10 slot with `--resume-campaign`, then deploys a battalion and temporary infantry in `M03_02A` from the chapter 3 fixture. `chapterTransfers` reports the component checks. `campaignCompletion` remains `NOT RUN` until a full campaign is won through ordinary orders.

### Windows campaign comparison

Use the separate [campaign build](https://github.com/tomas-vondracek/spellcross-macos/actions/runs/51084632901) from `ci/windows-campaign`. It uses the pinned engine and the native patch at the time of the Windows build, before the later chapter changes. MSVC links the headless console; Windows-only guards fail on calls to unused graphical functions. This is a different executable from the unmodified tactical reference. No retail data goes to CI.

```sh
# Extract the verified campaign artifact into a new private directory.
run=51084632901
win=local/reference/$run/windows
gh run download "$run" -n spellcross-windows-campaign-adee03df9ded6eaf6910ca7390a769c7b0edab7a -D "$win"
(cd "$win" && tr -d '\r' < SHA256SUMS | shasum -a 256 -c -)

# Pass the parent directories printed by the two verification.campaign runs.
python3 -B -m verification.windows_campaign "$win" "$economy_run"
python3 -B -m verification.windows_campaign "$win" "$conquest_run" --army
```

The verifier pins the workflow revision, package checksum list, fixture and command hashes. It requires the private opening fixture and a passing, paired ARM64 manifest for the selected scenario. Each comparison starts two fresh offline Wine containers using `spellcross-agent:local`, sends the verified orders, then compares responses, contacts, traces and private strategic saves. Reports stay in `local/reference/runs/campaign-wine-*/`. Run the two checks sequentially. For a new artifact, dispatch `gh workflow run windows-reference.yml --ref ci/windows-campaign -f campaign=true`, verify its provenance and reviewed source changes, and update the package pins. Actions artifacts expire after seven days; retain the verified package locally.

### Blind play with NemoChonk

Use the same build and Czech fixture. Requires Pi on `PATH` with the `sushi` provider configured for `nemochonk-flash-422b-a24b`. If present, `~/.pi/agent/extensions/local-openai-discovery.ts` is explicitly loaded; it must be trusted. Check the provider points to your intended model server before sending game observations. Pi's `--offline` disables automatic updates, not model requests.

```sh
python3 -B -m mission.play --nemo             # viewer with Start button
python3 -B -m mission.play --nemo --headless  # separate attempt without viewer
```

`mission/commander.py` gives a fresh tool-free Pi invocation the [general skill](.agents/skills/spellcross-player/SKILL.md) and a briefing derived from this run's public states: objective, goal crosses, contacts, friendly units, legal reach by compass sector, recent progress and previous plan. No project context, saved session, tools or MCP. Pi and the provider run as trusted software outside the Python sandbox. Model decisions may take a minute; the game waits. A missing provider, timeout or malformed plan stops play.

NemoChonk chooses heading, pace, target priority and permission to heal every four turns or earlier after two stationary turns. The sandbox receives `mission/tactics.py` plus `mission/blind.py` instead of `mission/pilot.py`. It chooses individual orders, checked against the engine's current action list. No route or earlier run is supplied. The skill is general; the mission launcher and commander selection still target the Czech opening.

Review `plans.jsonl` alongside `commands.txt` and `responses.jsonl` in the private run folder. Distinguish plan choices from controller behavior and combat outcomes. Record transferable lessons in `SKILL.md` after review; keep map coordinates, routes and run-specific notes out of it. Replay the recorded orders to check engine repeatability. New model decisions need not be identical.

Replace the two example paths with the printed session folders. The check is specific to the Czech opening, seed 197, original rules. It requires attacks from Alexander and infantry, an engine-confirmed mission win, the objective completed and Alexander alive on a public goal. For each `heal`, it checks AP expenditure, recovery, conservation of surviving personnel and agreement with the engine’s healing status. Arrival may interrupt movement before the requested destination.

## Alternatives considered

- **CrossOver:** another Wine-based option if the local Wine build fails in a graphical session. Use the same portable Windows ZIP and original ISO.
- **Static translation:** [M-HT/SR](https://github.com/M-HT/SR) targets macOS arm64 for selected DOS titles, but has no Spellcross target. The supplied executable uses DOS/4GW and LE. Translating x86 instructions would still leave DOS services, graphics, input, timing and audio. Consider this if exact original behavior outweighs development cost.
- **Fresh engine:** [Mašláň's editor](https://github.com/smaslan/spellcross-map-edit) and [ziman's unpackers](https://github.com/ziman/spellcross) document important formats. A rewrite would still need campaign rules, mission events, AI and persistence. [CZ Hard](https://github.com/smaslan/Spellcross-Mod-CZ-Hard) adapts Czech content to the English DOS engine, changes balance and expects the English game. It is useful for comparing formats, not a baseline for original behavior.
