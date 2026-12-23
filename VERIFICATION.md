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

[Offscreen rendering](WORKSPACE.md#native-map-rendering) checks one exact Windows/Wine canvas and compares five native views across fresh processes. Rendering must preserve the tactical trace. Pixel agreement covers presentation only. The [native spectator](WORKSPACE.md#native-spectator) also compares tactical snapshots before and after each frame. The opening attack, move and enemy turn produced identical traces with and without live frames. The user confirmed the initial Cocoa preview opens and supports play on a Mac. The later cursor, retail panels and toolbar changes have windowless integration coverage.

## Tactical interaction parity

The [interaction audit](WORKSPACE.md#tactical-parity-audit) compares the unmodified Windows Reloaded executable from run `50894730597` (source `e9775528`) in offline Wine with the packaged Mac responders. Windows starts a Czech New Game. The Mac probe starts from the idle first-turn save and pans to the same camera. These are matched presentation conditions before any combat, not identical RNG histories. No test drives the host desktop.

- A source finding starts **UNVERIFIED**. Review input routing and helper policies as well as a handler. The range catalog uses `application/main_tactical_input.cpp`, `tactical_range_input.h::RequestedRangeMode` and `map.cpp::SetUnitRangeViewMode`. The model cannot approve findings or change expected hashes.
- Each paired step must produce the expected range, zoom and hover image on Windows and the same exact RGB field on Mac. Compare 1090×526 pixels starting at `(95,95)` in the Wine desktop and `(0,0)` in the AppKit view, including the range caption and shaded tiles. Exclude the bottom HUD from cross-platform equality. Check the selection/AP region within each run for stability. The Mac also requires unchanged public state, accepted responses and the correct non-hover pipe orders, including transitions that leave the image unchanged.
- Eight cases cover 36 checkpoints: held RMB, timed hold, drag and release; M and A; priority RMB → A → M; release of a lower priority key; unmodified versus Shift-Space; cycling during a temporary override; and restoring a persistent view. The pre-fix launcher with the expanded probe failed all eight. Both staged and installed fixed applications matched all 36 Windows checkpoints.
- Five wheel cases add 21 checkpoints: two different anchors at 125%, steps through 150% and back, zoom out to 75%, horizontal input, held RMB and the HUD. The old launcher panned in all five cases. At 75% the `(545,45)` anchor keeps the animated selection arrow above the field. A lower anchor exposed a timing-dependent 136-pixel difference in that arrow. No pixels are masked inside the comparison region.
- The 15-step terrain case moves to `(150,100)`, zooms from 100% to 300%, attempts another notch at the limit, reverses and moves away. The original diamond must match at each level. The Mac must also repick `move 6 43` with the move cursor and expected zoom, without issuing the move. Before the hover fix the correct action was advertised but the diamond was missing. The installed build matched all 72 paired checkpoints across 14 cases.
- Mac-only probes additionally cover the 50% minimum, partial trackpad input (32 points per step), changing input devices, queued clicks, resize, blur and deployment. They use local synthetic scroll events. Physical trackpad feel, OS event delivery, remembered terrain and later mission overlays remain outside the paired evidence.
- **MAC PASS** means a new Mac run agreed with the pinned image and input expectations. **MATCH** requires fresh paired captures. An unexpected reference blocks comparison. Unverified backlog items do not count as passes. These results cover the specified gestures only, not Windows input on physical hardware, other tactical states, battlefield correctness or DOS fidelity.

## Mac bundle checks

The [native preview](WORKSPACE.md#native-mac-preview) checks the ad-hoc signature, thin arm64 executables and bundled library paths. `check_input.py` runs the packaged launcher in `--probe` mode from an unrelated directory. It uses the real engine pipe and AppKit bitmap representation, checks letterbox coordinates, rejects an off-canvas click, verifies that camera and range controls change pixels without changing public state, then attacks, moves and ends the turn through canvas coordinates. Expect Alexander’s AP to go 71 → 54 → 44 → 71 and the targeted orcs to drop from 100 to 74 active soldiers after the attack.

The control probe also decodes six retail cursors, checks hover and inspection against public unit positions, rejects fog inspection, exercises map navigation, settings and the HUD buttons, then compares the attack, move and enemy turn with a clean session. Switching air/ground twice must keep Alexander selected; the loaded tile chain can contain a second entry outside the live roster.

`check_ui.py` runs a second, windowless AppKit check on every package build. Its separate gesture stress pass exercises rapid press/release, Shift-drag cancellation, camera movement, interrupted gestures, simulated responder loss and queued clicks. `--ui-probe` attaches the real `Battlefield` to an offscreen view, passes local `NSEvent` objects to its responders and runs the normal asynchronous engine pipeline. It supplies pointer positions and records cursor images instead of installing them. Panel actions use the game's own hit testing. It never posts system events or reads the desktop.

The tactical steps check hover and inspection (including a click queued behind a hover), Escape, settings, roster selection, mission messages, map travel and double-click suppression, zoom, resized combat and input during the enemy turn. Rendered images check sprite and HUD orientation, original dossier art and research restrictions, footer text, map exit, settings restoration, letterboxing and 2× drawing. The opening lacks special-capable vehicles and a reachable destructible bridge; landing and ambiguous-target choices require separate fixtures. The centered wide view must match all 710,680 original canvas pixels. At 2× with smoothing disabled, every source pixel must become exactly four equal pixels. A 1512×982-point viewport drawn at 2× checks fullscreen-size letterboxes and hit testing without switching a physical display. State and exact order checks catch unintended actions even when the last frame looks right.

`check_menu.py` exercises retail startup, correct hover-sprite placement, opening sight message, combat, pause, cancellation, New Game confirmation, and cold Continue. `check_campaign.py --retail` starts from the actual DEF, holds position after three opening shots, then runs the sandboxed Scout on public observations. This earned chapter 2 after 350 orders. The earlier saved Windows fixture and the DEF start have different random histories: an immediate advance lost on turn 2 in the fresh game. The defeat result was also acknowledged through AppKit and the returned menu matched the initial pixels with the pointer outside the buttons.

`check_saves.py` uses disposable directories exclusively. It checks AppKit save/load clicks, overwrite and cancellation, manual and automatic recovery in new processes, and continued play after truncated or modified slots. `check_campaign.py` uses the 353 accepted legal orders after the initial observation, skips intermediate animation waits, acknowledges information messages and checks earned chapter 2, strategic save/load before and after allocating research, and re-entry into a deployed battle. These are native same-build slots, not Windows save interchange. The saved strategic checkpoint plus battle journal must reproduce the entire public observation and both random streams before the launcher swaps engines.

`check_campaign.py` also runs `check_strategy.py` using a copy of the just-earned chapter-2 save. Its 61 offscreen AppKit steps cover all nine pages, research allocation and advancement, explicit decisions, three notifications, hiring and posting Kalinin, secondary-click removal, both deployment modes, tactical reload and retreat from `M02_04A`. Automated strategy play and manual UI coverage are separate claims. Re-run the UI portion alone with `python3 -B native/mac/check_strategy.py local/Spellcross.app local/app-campaign-<id>`.

`native/mac/check_media.py` exercises the signed app with an isolated slot directory and `SC_MEDIA_PROBE=1`. Only probes may select the offline clock. The test requires nonzero samples from the built-in DLS synth in manual rendering mode, decodable WAV data for effects and film sound, moving CAN frames, a timed natural ending, Credits and Intro skip, and the DP2 speech sequence following an actual turn-two defeat. It never starts playback on a system audio output. `check_campaign.py --retail` also checks the four ordered opening and chapter-transition clips. Speaker output, real-time synchronization and physical skip latency remain unverified.

`check_editions.py` checks the English opening SMK soundtrack, objective, unit names, attack, cold Continue and rejection of an English slot in a Czech session. It opens all four training maps and advances the shared Basic guide through M-down and right-button release to command 7, checking that a held movement preview clears across the guide message. Full tutorial completion remains unverified. `--portable` requires the final bundle to omit the retail folders and Windows fixture and imports both private ISOs into disposable storage. Incomplete inputs must fail before gameplay.

`check_campaign.py --english` earned chapter 2 in 529 orders, including four English films. Replaying Czech orders in English first failed on turn 2 because `attack 4 39 land` was unavailable. The English run instead chose from its own advertised actions. These are separate opening victories, not full-campaign or original-DOS correctness checks.

**Outside this check:** physical event delivery, the system's visible cursor, modal window presentation, focus and fullscreen transitions, a real Retina display, and restart/quit during animation. These are separate integration checks; routine gameplay and view regressions do not require a graphical login or manual approval.

## First checks

1. **End a turn.** From an idle Czech save, verify the round advances and control returns to the player. A timeout fails. Check remaining randomness, clocks and worker ordering before claiming determinism.
2. **Attack and move.** The player API rejected hidden targets, invalid layers, occupied destinations and malformed orders. On the Czech opening it spent 17 AP attacking, then 10 AP moving to `(5,37)`. Executing the move from a Windows post-attack save matched the Windows UI’s post-move snapshot. Seeded end turns from both checkpoints matched Wine. The UI attack was unseeded; matching attack damage across platforms remains unverified.
3. **Finish the mission.** The [Czech scout](WORKSPACE.md#native-spectator) reached the base at `(94,24)` on turn 57. `verification.mission` checked 42 Alexander attacks, 13 infantry attacks, eight healing actions and the engine’s completed objective and success flags. Three fresh native runs agreed byte-for-byte on the orders, responses and 6,982-tick traces. This checks one fixture and seed. Full-mission Windows parity, mid-battle resume and independent review remain open.

The first [blind attempt](WORKSPACE.md#blind-play-with-nemochonk) used eight NemoChonk plans and a route-free Python controller. It ended in defeat during turn 25. Reconstructing the briefings from public responses and supplying the recorded plans reproduced all 119 orders. Replaying those orders in a fresh native process reproduced the responses and 4,861-tick trace exactly. This checks execution of the recorded decisions; it does not establish repeatability of model inference.

## Strategic checks

[Campaign verification](WORKSPACE.md#native-campaign-checks) starts from verified orders in two fresh ARM64 processes. Require the exact opening tactical trace and pre-victory public responses, then check the first chapter handoff, casualties, permanent roster identities, fog, events, resource conversion, research completion and rejection without mutation. Compare every public response and every field of the engine’s private JSON saves except wall-clock `timestamp`. Checkpoint keys are strategic decision numbers. The verifier retains the original saves and a manifest.

- `campaign_cz`: deploy specific companies, reject hidden territories and cooldown orders, retreat, retry the B variant, run an enemy turn, then manually place, reposition and swap two identical infantry companies. Verify rejection of incomplete placement, occupied and unmarked tiles, exact initial positions and AP, and loss of only the off-START company.
- `conquest_cz`: two sandboxed pilots play the opening and conquer territory 2. Require mission success, the correct surviving identities and company XP, wounded recovery, the loss ledger, EndOK rewards, ownership, new visibility and income. Compare every post-launch public contact to the private unit and tile visibility at the same decision in both checks.

The conquest check also replays the winning orders in two more fresh processes. Require the same victory, then verify hiring, purchase cost and cooldown, recruitment, same-turn cancellation, disbanding and delayed re-arm. Accept the scripted attack, decline skipping defence, retreat and attempt recapture. Require the same seven-company occupying force through both generated battles, one territory loss, and no duplicate conquest reward.

- `verification.generated` manually deploys the two surviving infantry companies for defence and recapture. Both generated battles offer 50 land squares, with a different layout from the ordinary mission. Check the full set, swap positions, match deployed identities and confirm retreat without spending a tick.
- `verification.counterattack` plays two branches. After surrender, a reinforced force retakes territory 2 on tactical turn 12. The officer and four companies die; 74 active and eight wounded infantry recover to 82 health. In the other branch a battalion wins the first conquest with four survivors, then holds the sector on tactical turn 14. Two companies survive and their officer earns his eighth battle. Check the different occupation records, casualties and rewards, replay each battle and reload both results before the next income of 30.

- `verification.sector` continues the successful defence. Rebuild the force, deploy seven companies to territory 4 and require all six objectives, the 70 money and 30 XP reward, five survivors and visibility of the final territory. This branch uses scripted strategic orders and a sandboxed tactical patrol.

`verification.resume` interrupts the campaign during research, before launching the first conquest and while defending with two recruitment orders pending. A fresh process must reproduce the uninterrupted public responses, private saves, visibility evidence and exact tactical trace, including absolute tick numbers. Further branches check saving again after losing income, resource exhaustion, surrender and EOF at a decision.

- `verification.hierarchy` deploys a three-company battalion, checks its +1 attack and defence, then leaves its commander behind to check that no bonus or officer experience is granted. A separate retreat loses only the officer’s host and the officer.
- `verification.equipment` unlocks infantry armour through two research prerequisites, checks cancellation and refunds, resumes two pending installations and requires +1 defence on both equipped infantry companies and no bonus on the Rangers.

[Windows campaign comparison](WORKSPACE.md#windows-campaign-comparison): [MSVC x64 build 51084632901](https://github.com/tomas-vondracek/spellcross-macos/actions/runs/51084632901) ran each of the two main scenarios twice in fresh offline Wine containers. The economy/manual deployment scenario matched ARM64 for 399 responses, 7,012 ticks and 25 strategic checkpoints. The conquest/army/counterattack scenario matched for 909 responses, 17,857 ticks and 33 checkpoints. Responses, contact records and tactical traces must match byte-for-byte. Compare parsed checkpoint objects without wall-clock `timestamp`, allowing only path separator differences in `level_def`; preserve array order and reject duplicate fields.

This checks the patched controllers across platforms. The additional resume, hierarchy, equipment, surrender, generated placement, defence and recapture victories, and chapter checks have native coverage only. Windows desktop play and independent DOS gameplay approval remain unverified.

### Autonomous strategic orders

`verification.operations` starts with the opening save and no strategic orders. Require two victories, including a manual defence, and match the tactical traces and contacts of the separately verified battalion and defence runs. The staff posts companies in a different order; check its slot assignments separately. Resume at turn 6, recruit, buy four companies, complete two projects and issue the first tactical order in `M02_03A`. Run fresh pilots uninterrupted and require identical orders, public replies, private strategic saves, contacts and tactical timing across the split. `autonomousSorties` and `autonomousRebuild` do not imply a third victory.

### Campaign spectator

`verification.campaign --conquest --render` checks 21 orders across two resumed sessions, including an ordinary attack and a generated defence. Compare two watched runs to an unwatched one for every reply, strategic save, contact record and tactical trace. Compare decoded RGB between the watched runs. Check toolbar selection, roster changes, research and resource views, both hierarchy pages, recruitment quality, tactical selection and the change in ownership after a failed defence. A modal decision must retain the previous complete frame. These are native pixel regressions; strategic Windows pixel parity is unverified.

### Chapter progression

`verification.finish` starts from the earned territory 4 victory. The nine-company force won `M02_05A` on turn 275, earning 250 money and 150 XP. Check all 3,495 tactical orders against public actions, the visibility of every contact, the final objective, the seven returning companies, Wrill’s death and Kalinin’s surviving battalion. Require three new temporary companies, fresh resources and chapter losses reset while cumulative losses persist. Replay from the same slot, save at the chapter change and compare uninterrupted and reloaded play through the first income and `M03_02A` deployment. This checks entry into chapter 3.

`verification.vehicles` continues from that slot through two played defences of territory 3. Check the actual occupying forces, income, casualties, Kalinin’s experience and an uninterrupted replay. The third attack is declined. The remaining income completes armour research. Verify the M113’s engine (+1 movement) and armour (−1 movement, +1 defence) separately and together after a two-turn installation, including refund, cancellation deadline and reload. These are native Czech checks; chapter 3 completion remains unverified.

`verification.brigade` checks an isolated hierarchy with seven officers sharing a name. Test rank restrictions, three officers on one company, selection with a company on cooldown, and independent detachment versus physical withdrawal. Require the highest active bonus without stacking. This is a controller check, separate from earned officer experience.

[Chapter component checks](WORKSPACE.md#chapter-transfer-diagnostics) exercise all eight transfers from chapter 2 through 10. Verify the starting sectors, research and resource allocation, permanent roster and formations, replacement of temporary companies, Czech names, scripted events and chapter 5’s immediate attack. Reload every destination in a new process and compare the engine state and native slot metadata, including random streams and identity counters. Launch and retreat from `M03_02A` on a restored fixture and verify the next turn.

Separate controller fixtures supply synthetic successful mission results. Check the exact rewards and successor for each final territory, including the two-stage endings in chapters 7 and 10. These checks do not establish that the patrol can win those battles or complete the campaign.

Keep Czech and English scenarios separate. Replay fixed actions for comparisons; record exploratory agent decisions for later replay. Preserve a private run report before cleanup: revision, edition, patch, input hashes, settings, seed, tick limit, actions, logs and evidence hashes. Trace unit IDs, positions, action points, health, visibility, turn, phase, attacks, objectives and result.

**PASS** — reviewed expectations met. **FAIL** — mismatch or timeout. **BLOCKED** — missing prerequisite or expectation. **NOT RUN** — no attempt.
