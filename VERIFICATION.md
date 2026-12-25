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

The [interaction audit](WORKSPACE.md#tactical-parity-audit) compares the unmodified Windows Reloaded executable from run `50894730597` (source `e9775528`) in offline Wine with the packaged Mac responders. For Czech cases Windows starts a New Game and the Mac probe starts from the idle first-turn save. For English formation cases both start a fresh New Game. The Mac probe pans to the Windows camera. These are matched presentation conditions before any combat, not identical RNG histories. No test drives the host desktop.

- A source finding starts **UNVERIFIED**. Review input routing and helper policies as well as a handler. The range catalog uses `application/main_tactical_input.cpp`, `tactical_range_input.h::RequestedRangeMode` and `map.cpp::SetUnitRangeViewMode`. The model cannot approve findings or change expected hashes.
- Require the reviewed Windows image and exact Mac RGB equality over the 1090×526 field starting at `(95,95)` in Wine and `(0,0)` in AppKit, with only the bounded arrow exceptions below. The English XP crop is checked separately and must also match. Check the selection/AP region within each run separately from the field. Mac responses must be accepted and non-hover pipe orders must match even when the image stays still. Require unchanged public state except for explicitly expected group changes or moves.
- Eight cases cover 36 checkpoints: held RMB, timed hold, drag and release; M and A; priority RMB → A → M; release of a lower priority key; unmodified versus Shift-Space; cycling during a temporary override; and restoring a persistent view. The pre-fix launcher with the expanded probe failed all eight. Both staged and installed fixed applications matched all 36 Windows checkpoints.
- Five wheel cases add 21 checkpoints: two different anchors at 125%, steps through 150% and back, zoom out to 75%, horizontal input, held RMB and the HUD. The old launcher panned in all five cases. At 75% the `(545,45)` anchor keeps the animated selection arrow above the field. A lower anchor exposed a timing-dependent 136-pixel difference in that arrow. All wheel comparisons include every field pixel.
- The 15-step terrain case moves to `(150,100)`, zooms from 100% to 300%, attempts another notch at the limit, reverses and moves away. The original diamond must match at each level. The Mac must also repick `move 6 43` with the move cursor and expected zoom, without issuing the move. Before the hover fix the correct action was advertised but the diamond was missing. These first 14 cases cover 72 checkpoints.
- Five more cases add 33 checkpoints. Check group slots 1 and 2, Alt+A, keypad recall, suppressed individual ranges, Escape, the dragged outline at 75%, box membership and right-button cancellation. Require the exact Mac membership and legal command set. Shift-left and Control-left each start a fresh battle: no order on press, then Alexander moves from `(5,39)` at 71 AP to `(6,43)` at 47 AP on release. Check the Windows post-move HUD hash and the Mac selected unit, turn and cursor. Only these two final images exclude the animated selection arrow rectangle `(140,50)–(160,79)` (right and bottom exclusive). These five cases bring the total to 105 checkpoints.
- Five inspection and focus cases add 32 checkpoints. Shift-RMB opens on release after five points of movement and cancels at six, including a return to the press tile. Adding Shift after a range drag inspects the release target. Check the original friendly and visible enemy cards, arrow-key navigation, dismissal, the hovered HUD and unchanged player state. Pre-fix failures included the wrong card scale, missing enemy statistics and lost inspection after range dragging. Enemy statistics are rendered for visible units only; the player protocol still omits enemy AP and shots. The description research gate is separate.
- To lose focus, minimize the Wine mission with A held, verify an empty virtual desktop before and after releasing A, then restore and check normal view, RMB and M. If Wine reclaims the status bar on restore, the same exact selection/AP crop must match 20 rows lower. On Mac the probe resigns first responder; actual OS focus delivery and capture loss are unverified. Separate synthetic checks simulate missing mouse-up without motion, retaining any held range key and rejecting late releases.
- The installed build matched **137/137** paired Czech checkpoints across 24 cases. Both post-move raw differences were confined to the animated arrow. Dossier comparisons use the same 1090×526 field, excluding the Windows HUD buttons that sometimes remain below the card.
- Mac-only group checks cover all eight slots, rapid shortcuts, reversed button cancellation, roster focus, and restoring a box selection after panning and zooming. In `M02_04A`, `check_strategy.py` compares ordinary and Option-click formation moves from the same five-company save, including exact destinations and AP, at least one shot remaining per company for Option-click, recall and reload. Disabled box selection and stacked air/ground picks remain unverified.
- Mac-only probes additionally cover the 50% minimum, partial trackpad input (32 points per step), changing input devices, queued clicks, resize, blur and deployment. They use local synthetic scroll events. Physical trackpad feel, OS event delivery, remembered terrain and later mission overlays remain outside the paired evidence.
- **MAC PASS** means a new Mac run agreed with the pinned image and input expectations. **MATCH** requires fresh paired captures. An unexpected reference blocks comparison. Unverified backlog items do not count as passes. These results cover the specified gestures only, not Windows input on physical hardware, other tactical states, battlefield correctness or DOS fidelity.

### English formation orders

**24/24 movement and AP checkpoints matched** in two separate English `M01_01A` battles. Select group 1, add all three companies, aim at `(10,47)`, press without moving, then release normally or add Alt/Option at release. Inspect the company at `(9,46)`, cycle through all four visible dossiers and dismiss. Check the selection HUD on each platform, exact Mac commands, group membership, legal actions, turn and unchanged state during inspection. Windows positions are verified visually and AP through the cards. Shots are read directly only on Mac.

| Company | Ordinary `(x,y)` / AP | Reserve `(x,y)` / AP | Mac shots ordinary → reserve |
|---|---|---|---|
| Alexander | `(9,48)` / 4 | `(9,43)` / 23 | 0 → 1 |
| Rangers | `(9,46)` / 29 | `(9,47)` / 32 | 1 → 1 |
| Light Infantry | `(10,47)` / 25 | `(9,46)` / 32 | 0 → 1 |

After moving, exclude only the animated arrow at `(486,191)–(510,220)` for ordinary movement or `(436,50)–(460,79)` for reserve. On dossier frames, compare XP at `(735,286)–(782,296)` separately from the rest of the field. Both must match. Before the fix the Mac seed-197 start gave Alexander 16608, Rangers 38, Light Infantry 67 and Orcs 1. The Windows direct-click path gave 17039, 42, 63 and 25 respectively, even before moving. The installed Mac build matched all eight post-march XP crops.

**Formation orders into fog.** With the English opening camera aligned, select group 1, add all and click `(940,110)` on the Mac canvas (`1035,205` in Wine). Windows moved all three companies and opened a Light Infantry notification. The original Mac adapter acknowledged the click but left the squad at its starting positions and AP. `HandleCanvasLeftClick` accepts a group command point independently of sight; the adapter had required a visible destination from the public action list. Keep hidden terrain, occupants and paths out of that list.

`verification.parity.contact --wine` compares aim, left-down and the settled view after moving the pointer away, for **nine paired checkpoints**. Compare the 1090×526 field and independently pinned selected-company HUD on each client. The only excluded pixels are the animated arrow: ordinary `(536,172,560,201)`, reserve `(386,141,410,171)`, northern aim `(92,202,106,220)` and stop `(92,142,106,161)`. The Mac probe separately checks all companies’ AP and shots, membership, exact public terrain and actions, no target information on blind hover and the resolved journal order.

| Command point | Alexander x,y / AP | Rangers x,y / AP | Light Infantry x,y / AP |
|---|---|---|---|
| Ordinary `(13,54)` | 10,47 / 3 | 11,51 / 0 | 11,50 / 4 |
| Reserve `(13,54)` | 8,46 / 20 | 9,47 / 32 | 10,46 / 28 |
| North `(6,27)` | 5,35 / 51 | 6,43 / 70 | 8,42 / 56 |

North uses two zoom-outs at `(150,450)` then a click at `(135,58)`. Sight of Orcs at `(2,30)` stops Alexander. Both waiting companies stay put and group 1 stays selected. The other two cases in this suite are Mac-only: acknowledge the Light Infantry reinforcement while marching toward `(14,41)`, and reserve a shot before an enemy turn. All five require a fresh process to load the manual slot, produce the same next turn and write an identical autosave. The message artwork is not part of the paired comparison.

**Mid-march Escape.** Before the fix Mac completed the march and retained group 1. Both platforms now stop the active mover and discard pending moves via `SetActiveGroup(0)`. In an English march toward `(10,47)`, Escape 60 ms after release left Light Infantry with 25 or 32 AP on Windows and 32 or 42 AP on Mac across runs. The other companies stayed at their starts. After the march settled, Escape exited group mode with all three moves intact. This checks cancellation semantics; the same wall-clock delay can stop on different tiles.

`check_interrupt.py` exercises immediate and in-motion Escape, including reserve movement, then requires fresh-process restoration and an identical subsequent march. `check_strategy.py` checks a deployed chapter-2 interruption across restore. The launcher answers `MARCH` polls during an active formation, without accepting other gameplay input. An `interrupted N` prefix records completed simulation ticks relative to the order. Replaying uses that count without polling or pacing, and rejects an unreached stop.

### Randomness and combat

[Diagnostic commands](WORKSPACE.md#isolate-startup-randomness-and-combat) answer two different questions:

1. **What changes starting XP?** The Windows menu plays `1-PIP1` on entry to a different button and on activation. `SpellSound::Play` draws from `std::rand()` in `MODE_RAND` even for a single sample, after acquiring a channel. `MapUnit::InitExperience` consumes the same legacy stream. The opening movie also selects a single sample before loading the mission. The Mac launcher now passes the actual menu stream to the new child, which accounts for that movie before loading the DEF. Fixed-seed diagnostics retain independent sound selection.
2. **Does combat agree with identical inputs?** A separate Czech **saved battle** comparison used seed 197, original rules and the patched MSVC campaign console (run `51084632901`), not the interactive Windows build. Two runs on each platform produced byte-identical response files and tactical traces through turn 14: 70 replies, 24 attacks, 13 enemy turns, two reaction starts during enemy turn 13 and 3,113 ticks. This verifies that prefix only. The command digest is pinned; the comparison does not promote either output to an independent gameplay reference.

English New Game controls compared four complete 1090×526 dossier fields per start, including the XP digits. Predictions use the MSVC default state 1 advanced by the indicated draws **before** native startup. Each predicted offset must change every unit's XP digits and no other field pixels.

| Windows input before New Game | With samples | Without `SAMPLES.FS` |
| --- | ---: | ---: |
| Direct click | 3 | Not run |
| Two moves outside buttons | 3 | 0 |
| Two moves within Load | 4 | 0 |
| Enter Load, then Tutorial | 5 | 0 |

All 28 English fields matched both the direct engine predictions and actual launcher paths. Two Czech dossiers also matched. The offsets are inferred from outcomes, not a call-by-call trace. Park the Wine pointer outside the buttons before launch: Xvfb's default position is over the menu and an unsolicited entry can add one draw.

**Live first shot.** With the English camera aligned, zoom out twice and attack `(4,33)`. Alexander’s AP fell from 71 to 54 and the entire Orc dossier matched on both paths: 12 active and zero wounded with samples, 63 active and 21 wounded without. The previous Mac result with samples was 63/17. Correcting XP alone gave 63/18. Camera-dependent loop starts, initial ambience scheduling, reporting, narration and shot selection all matter.

**Defensive fire after loading (Mac only).** March to `(10,47)`, end turn, center, then Option-click `(1000,490)` for `(14,55)`. Alexander stops at `(13,54)` with 17 AP; Wolves appear at `(17,57)`. Replay the saved slot in a separate engine process. Require its next autosave to match AppKit byte-for-byte before using its private trace. During enemy turn 2 the queue contains Alexander → Orcs at tick 49, the reaction starts at 50, AP falls to zero at 54, and the Orcs fall to 74 active and 16 wounded at 119. Control returns on turn 3 at tick 256. This is friendly defensive fire during enemy movement. Escape during a volley remains unverified.

**Original versus Enhanced defensive fire.** The Windows GUI reads `[STATE] reaction_fire_mode` with default `1` (Enhanced) in `application/main_startup.cpp`. The Mac launcher previously always passed `original`; it now defaults to Enhanced for new retail games. In `tactical/map_reaction_fire.cpp`, Original tests a defending side's new contact once. Enhanced gives each shooter one initiative contest at its own first legal shot. A lost contest can still consume two random draws. Compare like rules before investigating the combat formula.

For the fixed-camera English route below, hover Load (one entry), or Load then Tutorial (two), before New Game. Move onto End Turn before each click on **both** platforms. `verification.parity.volley` ran the installed Mac engine against fresh Windows GUI saves with `reaction_fire_mode=0` and with the setting omitted. Both engine runs reproduced their windowless AppKit autosaves byte-for-byte. The probe exercises the default and both choices through the same preference setter using process-local storage. Checkmarks, menu presentation and preferences surviving application relaunch still require physical Mac checks. All four paired runs matched the five units' final positions, AP, active/wounded counts and fractional damage. Independent repeats produced identical Windows save bytes and identical Mac traces for each case. Windows XP is checked separately. Windows does not expose a per-tick queue here.

| Menu entries | Rules | Orcs active/wounded | Alexander damage remainder (thousandths) | Mac reactions / ticks |
|---|---|---|---|---|
| 1 | Original | 83/14 | 516 | 1 / 229 |
| 1 | Enhanced | 66/28 | 529 | 2 / 313 |
| 2 | Original | 23/7 | 350 | 1 / 229 |
| 2 | Enhanced | 23/7 | 160 | 1 / 229 |

With one menu entry the Mac snapshots agree through Alexander's hit at tick 125. Enhanced then queues Light Infantry at 162, spends its 28 AP by 168 and hits at 215. Windows Light Infantry gained 10 XP only in Enhanced (31 → 41). With two entries the Orc dossier alone would miss the difference in damage to Alexander. These checks cover one route, not arbitrary real-time play or independent DOS correctness.

**Remaining elapsed-time and input differences.** In another English run, march to `(10,47)`, click the end-turn HUD at `(837,580)`, keep the camera fixed, Option-click `(950,455)` for `(14,53)`, then click end turn again. Shift-right at `(999,375)` opens the Orc dossier. The formation agreed before the second enemy turn, but the sampled Windows run showed 69 active / 11 wounded versus 50 / 10 on Mac. Without samples it was 23 / 1 versus 63 / 15. Windows elapsed about 18 seconds before the second end-turn click; the windowless Mac probe suppresses elapsed ambient draws. These are observations, not fixed expectations or proof of a cause. Do not mask casualties or adjust the random stream to fit this run.

Two faster controls hovered Load, or Load then Tutorial, before New Game. The Mac initial ambient delay was 17 seconds and the second Windows end-turn click arrived about 9 seconds after the opening. The Orc dossiers still differed (Windows 50/10 and 66/28; Mac 83/14 and 23/7). These Windows controls used direct HUD clicks rather than separate move and click events. The earlier Mac controls included explicit HUD moves and used Original. A Windows tactical save taken **before** the second enemy turn showed that with one menu entry, direct click gave the newly placed Orcs/Wolves 910/925 XP; moving to the button first gave 731/1112, matching the explicit-hover Mac trace. Those XP rolls happen during the reserve march, before the volley. Do not treat different input histories as a matched pair. The exact Windows draw sequence, channel availability and longer elapsed ambient scheduling remain unverified.

New games use the MSVC stream for reaction initiative. `replay_rng` checks the shared draw sequence, round-trip restoration and isolation of the seeded `mt19937`. The first strategic window seeds from wall time, as in Reloaded. The desktop services elapsed ambient sound at input boundaries; offline probes do not advance that wall clock. Longer live combat, audio channel exhaustion, exact event timing and live reaction sequences remain unverified.

### Diagnosing live-only failures

| Symptom observed | Check before changing gameplay |
| --- | --- |
| Seeded combat matched, but a fresh game gave different casualties. | Compare XP **before** moving. Vary menu hover history and sample availability separately, then repeat the same attack with the same camera. A one-sample sound can consume a draw even without audible output. Matching XP alone still left the first shot wrong. |
| A restored battle looked identical, but the next attack differed. | Compare the next legal attack in the original and a fresh process. Restoring the viewport had counted already-audible loops as new starts **after** the saved streams passed validation. Test through activation, not just load acceptance. |
| The battlefield matched but every dossier differed, including artwork. | Check the Wine status-bar border. Three extra client rows changed the scale of the whole panel. If only XP differs, check the initial pointer and menu history instead. Never mask the XP region or retry a failed comparison. |
| A runner reported success while its command failed. | Check the inner command’s exit code and the report for the intended build. A wrapper exited 0 after a comparison exited 1. A completed pilot run can also end in defeat; require the expected mission outcome. |

## Mac bundle checks

The [native preview](WORKSPACE.md#native-mac-preview) checks the ad-hoc signature, thin arm64 executables and bundled library paths. `check_input.py` runs the packaged launcher in `--probe` mode from an unrelated directory. It uses the real engine pipe and AppKit bitmap representation, checks letterbox coordinates, rejects an off-canvas click, verifies that camera and range controls change pixels without changing public state, then attacks, moves and ends the turn through canvas coordinates. Expect Alexander’s AP to go 71 → 54 → 44 → 71 and the targeted orcs to drop from 100 to 74 active soldiers after the attack.

The control probe also decodes six retail cursors, checks hover and inspection against public unit positions, rejects fog inspection, exercises map navigation, settings and the HUD buttons, then compares the attack, move and enemy turn with a clean session. Switching air/ground twice must keep Alexander selected; the loaded tile chain can contain a second entry outside the live roster.

`check_ui.py` runs a second, windowless AppKit check on every package build. Its separate gesture stress pass exercises rapid press/release, Shift-drag cancellation, camera movement, interrupted gestures, simulated responder loss and queued clicks. `--ui-probe` attaches the real `Battlefield` to an offscreen view, passes local `NSEvent` objects to its responders and runs the normal asynchronous engine pipeline. It supplies pointer positions and records cursor images instead of installing them. Panel actions use the game's own hit testing. It never posts system events or reads the desktop.

The tactical steps check hover and inspection (including a click queued behind a hover), Escape, settings, roster selection, mission messages, map travel and double-click suppression, zoom, resized combat and input during the enemy turn. Rendered images check sprite and HUD orientation, original dossier art and research restrictions, footer text, map exit, settings restoration, letterboxing and 2× drawing. The opening lacks special-capable vehicles and a reachable destructible bridge; landing and ambiguous-target choices require separate fixtures. The centered wide view must match all 710,680 original canvas pixels. At 2× with smoothing disabled, every source pixel must become exactly four equal pixels. A 1512×982-point viewport drawn at 2× checks fullscreen-size letterboxes and hit testing without switching a physical display. State and exact order checks catch unintended actions even when the last frame looks right.

`check_menu.py` exercises retail startup, correct hover-sprite placement, opening sight message, combat, pause, cancellation, New Game confirmation, and cold Continue. `check_campaign.py --retail` and `--english` start from the actual DEF, hold position after three Czech or two English opening shots, then run the sandboxed Scout on public observations. Enhanced earned chapter 2 in 279 and 490 orders respectively; earlier Original runs took 358 and 509. Each test saves the earned handoff, reloads, deploys to `M02_02A` and checks the same subsequent turn after another fresh load. With Original selected, the verifier also restores both Enhanced slots and checks the saved policy and state. Separate checks using disposable copies of pre-update Czech and English v3 saves confirmed Original strategic and deployed continuations under the new default.

`check_saves.py` uses disposable directories exclusively. It checks AppKit save/load clicks, overwrite and cancellation, manual and automatic recovery in new processes, and continued play after truncated or modified slots. `check_campaign.py` uses the 353 accepted legal orders after the initial observation, skips intermediate animation waits, acknowledges information messages and checks earned chapter 2, strategic save/load before and after allocating research, and re-entry into a deployed battle. These are native same-build slots, not Windows save interchange. The saved strategic checkpoint plus battle journal must reproduce the entire public observation and both random streams before the launcher swaps engines.

`check_campaign.py` also runs `check_strategy.py` using a copy of the just-earned chapter-2 save. Its 86 offscreen AppKit steps cover all nine pages, research allocation and advancement, explicit decisions, three notifications, hiring and posting Kalinin, secondary-click removal, both deployment modes, tactical reload and retreat from `M02_04A`. Automated strategy play and manual UI coverage are separate claims. Re-run the UI portion alone with `python3 -B native/mac/check_strategy.py local/Spellcross.app local/app-campaign-<id>`.

`native/mac/check_media.py` exercises the signed app with an isolated slot directory and `SC_MEDIA_PROBE=1`. Only probes may select the offline clock. The test requires nonzero samples from the built-in DLS synth in manual rendering mode, decodable WAV data for effects and film sound, moving CAN frames, a timed natural ending, Credits and Intro skip, and the DP2 speech sequence following an actual defeat. It never starts playback on a system audio output. `check_campaign.py --retail` also checks the four ordered opening and chapter-transition clips. Speaker output, real-time synchronization and physical skip latency remain unverified.

`check_editions.py` checks the English opening SMK soundtrack, objective, unit names, attack, cold Continue and rejection of an English slot in a Czech session. It opens all four training maps and advances the shared Basic guide through M-down and right-button release to command 7, checking that a held movement preview clears across the guide message. Full tutorial completion remains unverified. `--portable` requires the final bundle to omit the retail folders and Windows fixture and imports both private ISOs into disposable storage. Incomplete inputs must fail before gameplay.

The earlier seed-197 English DEF run earned chapter 2 in 529 orders, including four English films. Replaying Czech orders in English first failed on turn 2 because `attack 4 39 land` was unavailable. The English run instead chose from its own advertised actions. These are separate opening victories, not full-campaign or original-DOS correctness checks.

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
