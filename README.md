# Spellcross on Apple Silicon

An independent project to bring Spellcross to Apple Silicon. A [native Mac preview](WORKSPACE.md#native-mac-preview) plays the Czech opening mission with native save and load. Chapter 2 and its strategic controls are playable. Wine remains available as a reference. **Bring your own Czech or English retail data.** No original game media or saves are included.

**Today:** [Play through Wine](WORKSPACE.md#play-reloaded-under-wine-default-prototype) · [Watch the native scout](WORKSPACE.md#native-spectator) · [Blind play with NemoChonk](WORKSPACE.md#blind-play-with-nemochonk) · [Watch Wine](WORKSPACE.md#watch-an-agent-play-live) · [Setup and research notes](WORKSPACE.md)

## What we know

- The [native replay](WORKSPACE.md#native-tactical-replay) loaded a Windows save and played the Czech opening enemy turn. Its complete 473-tick trace matched the [Windows build under Wine](WORKSPACE.md#replay-the-czech-opening-turn) byte-for-byte across two fresh runs on each platform.
- The [native scout](WORKSPACE.md#native-spectator) won the Czech opening mission on turn 57 using the [player API](WORKSPACE.md#native-player-api). Alexander arrived at full health with two surviving infantry companies. Three seed-197 attempts matched across 353 orders, all player responses and 6,982 simulation ticks.
- The [native opening frame](WORKSPACE.md#native-map-rendering) matched every pixel of the Windows/Wine game canvas, including the HUD. Panning and zooming still picked Alexander’s tile.
- [Watch the autonomous campaign pilot](WORKSPACE.md#native-spectator) conquer and defend territory 2. It also rebuilt the army after reload. A separate [Czech campaign check](VERIFICATION.md#chapter-progression) with scripted strategic orders won chapter 2 and defended territory 3 twice in chapter 3. Full campaign completion remains unverified.
- Native tools on Apple Silicon read both retail editions. They share the first map, but their mission scripts differ. A matching map alone cannot prove matching gameplay.
- All 7,377 [common and terrain cache files](WORKSPACE.md#czech-archive-comparison) matched. The initial native window was playable on Apple Silicon. Independent gameplay review and full-mission Windows parity remain open.

## Where we're going

| Milestone | What we'll demonstrate |
| --- | --- |
| **Tactical interface** | The preview draws unit information, company cards, settings, objectives and messages with the original game resources. |
| **Native campaign** | The original menu starts a fresh Czech campaign with effects, General MIDI music and skippable cinematics. Victory leads to chapter 2 with all nine strategic pages, army management, deployment and retreat. Later chapters still need full playthroughs. |
| **Standalone release** | Play both retail editions with sound, cinematics and fullscreen support on Apple Silicon. |

[Verification](VERIFICATION.md) uses player-visible state to guide the agent and a separate engine record to check outcomes. [Porting decisions](PORTING.md) cover the native scope and how we adopt upstream changes.

## Credits

[Spellcross Reloaded](https://github.com/luboshorak/spellcross-reloaded) by Luboš Horák; foundations by Stanislav Mašláň. Copyright (c) 2026 Luboš Horák. See [notices and source terms](NOTICES.md).
