# Spellcross on Apple Silicon

An independent project to bring Spellcross to Apple Silicon. Today we have a Wine prototype and verification tools. The native port is in development. **Bring your own Czech or English retail data.** No original game media or saves are included.

**Today:** [Play through Wine](WORKSPACE.md#play-reloaded-under-wine-default-prototype) · [Watch an agent play](WORKSPACE.md#watch-an-agent-play-live) · [Setup and research notes](WORKSPACE.md)

## What we know

- An agent played the first Czech mission under Wine in an isolated Linux desktop. We observed movement, combat and turn changes. Mission completion and graphical play on macOS remain unverified.
- Native tools on Apple Silicon read both retail editions. They share the first map, but their mission scripts differ. A matching map alone cannot prove matching gameplay.
- Spellcross Reloaded already implements combat, enemy AI and the campaign. We'll port that engine and preserve the original artwork. The game itself has yet to run natively.

## Where we're going

| Milestone | What we'll demonstrate |
| --- | --- |
| **Windows reference** | Replay one turn from a Czech tactical save and review the outcome. |
| **Native engine** | Run that turn on Apple Silicon without a game window and compare game state with the same revision on Windows. |
| **Native map** | Display the first mission through Reloaded’s renderer and verify tile selection. |
| **Playable mission** | An agent moves Alexander to the base through normal game actions while a person watches. |
| **Campaign and release** | Save, resume and progress in both editions, with sound and cinematics in a standalone Mac app. |

[Verification](VERIFICATION.md) will use player-visible state to guide the agent and a separate engine record to check outcomes. [Porting decisions](PORTING.md) cover the native scope and how we adopt upstream changes.

## Credits

[Spellcross Reloaded](https://github.com/luboshorak/spellcross-reloaded) by Luboš Horák; foundations by Stanislav Mašláň. Copyright (c) 2026 Luboš Horák. See [notices and source terms](NOTICES.md).
