# Verifying gameplay

**The agent plays through game actions. A separate observer checks what happened.** The UI smoke test checks mission startup. The [native replay harness](WORKSPACE.md#native-tactical-replay) compares an entire enemy turn against a repeated Wine capture, including movement, reaction fire, damage and return of control. The [native player interface](WORKSPACE.md#native-player-api) accepts commands while the simulation is paused at a player decision.

```mermaid
flowchart LR
    G[Game engine] -->|Player-visible state| A[Player agent]
    A -->|Move, attack, end turn| G
    G -->|Full state and events| V[Verifier]
    E[Reviewed expectations] --> V
    G -->|Rendered game| S[Live spectator]
```

The agent gets objectives, friendly units, known terrain, visible enemies and actions available to a human. The engine applies normal rules and reports completion or rejection. Hidden state and test expectations stay out of the agent’s view. Screenshots support visual checks and debugging; gameplay checks use engine state.

## Which question are we answering?

| Question | Reference |
| --- | --- |
| Did the port change Reloaded? | Windows and Mac builds of the same revision with identical scenario inputs. Record Wine runs separately. |
| Does Reloaded match the original? | Independently reviewed behavior of an identified DOS edition and patch. |
| Does the Mac app work? | Real Mac checks for rendering, Retina, input, sound, saving and packaged launch. |

Matching runs on one build show repeatability; matching runs across platforms show agreement. For the unpatched Czech opening turn, both native traces matched both Wine traces, including ticks and damage. The first implementation diverged at tick 43 when using macOS `rand()`. The diagnostic now reproduces the Windows CRT sequence and emits format-1 CRLF directly. The verifier compares raw bytes and separately checks the exported caches. Gameplay approval still requires independent expectations.

[Offscreen rendering](WORKSPACE.md#native-map-rendering) checks one exact Windows/Wine canvas and compares five native views across fresh processes. Rendering must preserve the tactical trace. Pixel agreement covers presentation only; actual Mac window input and live spectating remain unverified.

## First checks

1. **End a turn.** From an idle Czech save, verify the round advances and control returns to the player. A timeout fails. Check remaining randomness, clocks and worker ordering before claiming determinism.
2. **Attack and move.** The player API rejected hidden targets, invalid layers, occupied destinations and malformed orders. On the Czech opening it spent 17 AP attacking, then 10 AP moving to `(5,37)`. Executing the move from a Windows post-attack save matched the Windows UI’s post-move snapshot. Seeded end turns from both checkpoints matched Wine. The UI attack was unseeded; matching attack damage across platforms remains unverified.
3. **Finish the mission.** Check combat outcomes, save/resume and objective completion. Suppressing a required move, attack or objective must fail its test. Check cross-platform saves if supported.

Keep Czech and English scenarios separate. Replay fixed actions for comparisons; record exploratory agent decisions for later replay. Preserve a private run report before cleanup: revision, edition, patch, input hashes, settings, seed, tick limit, actions, logs and evidence hashes. Trace unit IDs, positions, action points, health, visibility, turn, phase, attacks, objectives and result.

**PASS** — reviewed expectations met. **FAIL** — mismatch or timeout. **BLOCKED** — missing prerequisite or expectation. **NOT RUN** — no attempt.
