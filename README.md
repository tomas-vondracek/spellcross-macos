# Spellcross on Apple Silicon

An independent project to bring Spellcross to Apple Silicon. The [native ARM64 preview](WORKSPACE.md#native-mac-preview) runs Czech and English campaigns with native save and load, strategic controls and deployment. The Mac app runs without Wine or Rosetta. Wine remains available as a reference. **Bring your own Czech or English retail data.** No original game media or saves are included.

**Today:** [Play natively](WORKSPACE.md#native-mac-preview) · [Play through Wine](WORKSPACE.md#play-reloaded-under-wine-default-prototype) · [Watch the native scout](WORKSPACE.md#native-spectator) · [Blind play with NemoChonk](WORKSPACE.md#blind-play-with-nemochonk) · [Watch Wine](WORKSPACE.md#watch-an-agent-play-live) · [Setup and research notes](WORKSPACE.md)

## Build on an Apple Silicon Mac

With Xcode Command Line Tools (`xcode-select --install`) and [Homebrew](https://brew.sh) installed, run these commands in the repository or extracted source folder:

```sh
brew install cmake libpng wxwidgets@3.2 python
./build-mac.sh
```

Open **`local/mac-build/Spellcross.app`** in Finder and select your original Czech or English ISO or extracted game folder. The first build fetches pinned Reloaded sources from GitHub. No game files, Windows saves, Wine or Docker are needed to compile. Tested on macOS 27.3. See [build details](WORKSPACE.md#build-from-public-source) for prerequisites, checks and rebuilds.

## What we know

- The [native replay](WORKSPACE.md#native-tactical-replay) loaded a Windows save and played the Czech opening enemy turn. Its complete 473-tick trace matched the [Windows build under Wine](WORKSPACE.md#replay-the-czech-opening-turn) byte-for-byte across two fresh runs on each platform.
- The [native scout](WORKSPACE.md#native-spectator) won the Czech opening mission on turn 57 using the [player API](WORKSPACE.md#native-player-api). Alexander arrived at full health with two surviving infantry companies. Three seed-197 attempts matched across 353 orders, all player responses and 6,982 simulation ticks.
- The [native opening frame](WORKSPACE.md#native-map-rendering) matched every pixel of the Windows/Wine game canvas, including the HUD. Panning and zooming still picked Alexander’s tile.
- [Watch the autonomous campaign pilot](WORKSPACE.md#native-spectator) conquer and defend territory 2. It also rebuilt the army after reload. A separate [Czech campaign check](VERIFICATION.md#chapter-progression) with scripted strategic orders won chapter 2 and defended territory 3 twice in chapter 3. Full campaign completion remains unverified.
- From the retail New Game menu, independent [windowless app runs](VERIFICATION.md#mac-bundle-checks) won the opening mission with Enhanced defensive fire in 279 Czech and 490 English orders and resumed a chapter-2 battle. The editions share the map, but their scripts and encounters differ.
- All 7,377 [common and terrain cache files](WORKSPACE.md#czech-archive-comparison) matched. The initial native window was playable on Apple Silicon. Independent gameplay review and full-mission Windows parity remain open.

## Where we're going

| Milestone | What we'll demonstrate |
| --- | --- |
| **Tactical interface** | The preview draws unit information, company cards, settings, objectives and messages with the original game resources. |
| **Windows interaction parity** | [137 Czech interaction checks and 24 English formation checks](VERIFICATION.md#tactical-interaction-parity) match Reloaded under Wine, including three-company positions and remaining AP. [Seeded combat matches through turn 14](VERIFICATION.md#randomness-and-combat). Retail games share the Windows random stream across sound choices, XP, combat and reaction initiative. Escape stops an active formation march, including reserve-shot orders. |
| **Movement under contact** | Formations can march into fog. Nine paired field and selected-unit HUD checks cover ordinary, reserve and first-contact stops. A Mac defensive shot reproduces after loading. [Four controlled second-turn comparisons](VERIFICATION.md#randomness-and-combat) match when both engines use the same defensive-fire rules. Both default to Enhanced. Choose **Spellcross → Defensive Fire for New Games** to switch to Original. Saves keep their rules. |
| **Native campaign** | The original menu starts either edition with effects and skippable cinematics. General MIDI uses the Czech music archive when supplied. Victory leads to chapter 2 with all nine strategic pages, army management, deployment and retreat. Later chapters still need full playthroughs. |
| **Mac packaging** | The portable preview imports verified player-owned retail discs or folders. The private development bundle embeds local data. Both are ad-hoc signed for local testing. |
| **Release validation** | Finish both campaigns, verify device audio, fullscreen and Retina on hardware, and complete licensing and distribution review. |

[Verification](VERIFICATION.md) uses player-visible state to guide the agent and a separate engine record to check outcomes. [Porting decisions](PORTING.md) cover the native scope and how we adopt upstream changes.

## Credits

[Spellcross Reloaded](https://github.com/luboshorak/spellcross-reloaded) by Luboš Horák; foundations by Stanislav Mašláň. Copyright (c) 2026 Luboš Horák. See [notices and source terms](NOTICES.md).
