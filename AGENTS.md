# Spellcross on Apple Silicon

## Goal and priorities

Ship a standalone ARM64 Mac application that plays the full Spellcross campaign with the player's Czech or English retail data, without Wine or Rosetta. Preserve the original gameplay, artwork, language, sound and cinematics. Prioritize a playable native application and reliable native saves over modernization, Windows save interchange or further autonomous campaign experiments.

- Port Reloaded's C++ engine. Reuse its simulation, controllers and renderers. Never change game rules or enemy AI to help the player agent win.
- **Original UI inside the game; AppKit around it.** Prefer the retail screens, fonts, palettes, cursors and interactions for menus, popups, reports, settings and save slots. Use AppKit for the window, input, fullscreen and system tasks such as choosing a data folder. The preview's native alerts and footer controls are temporary. See [UI boundaries](PORTING.md#in-game-interface).
- Keep gameplay in `SpellEngine`. Translate input into normal legal actions. Respect visibility, research and selection rules. Inspecting a unit, navigating a map or dismissing a dialog must never accidentally issue an order.

## Working agreements

- Keep `local/` private. Never publish retail data, saves, traces, images or the bundled app. Use disposable fixtures, leave personal saves untouched and keep writable state outside the app bundle. Preserve [licenses and attribution](NOTICES.md).
- The engine checkout is separate. Follow [PORTING.md](PORTING.md) for the pinned baseline, update the engine change log and regenerate `native/reloaded-macos.patch` from that baseline after engine edits. Verify the patch reproduces the checkout. Do not push without authorization.
- Keep the roadmap in [README.md](README.md), procedures in [WORKSPACE.md](WORKSPACE.md) and evidence standards in [VERIFICATION.md](VERIFICATION.md). Keep this file focused on lasting decisions.

## Autonomous verification

- Never control or capture the host desktop, launch the regular GUI for automated checks or request Accessibility or Screen Recording permissions.
- Run `python3 -B native/mac/check_ui.py local/Spellcross.app` for windowless AppKit checks. Extend the scenarios with each new interaction. Check rendered output, actions and settled state, including cancellation and click-through. `native/mac/package.py` runs the bundle, engine input and view checks before replacing a build.
- Give pilots only player-visible observations and legal actions. Keep diagnostic traces and private saves on the verifier side. Distinguish component tests from earned wins, repeatability from correctness, and Windows/Wine parity from original DOS behavior. Report what remains unverified.

## Windows reference

Use `./agent.sh` to test UI interactions in a disposable, offline Linux Wine desktop. `./play.sh` is for the user's interactive macOS session.

- Prerequisites: local Docker Desktop with linux/amd64 support, `bsdtar`, and this workspace's `local/reloaded/Spellcross.exe`, DLLs, `data/`, `locales/` and Czech `game_data/cz/` archives. Run `./agent.sh build` once or after Dockerfile changes. The image contains tools only.
- Regression: `./agent.sh smoke` starts a fresh game, clicks **nová hra** and checks that mission `M01_01A` opens, then removes the container. Inspect `local/agent/smoke-menu.png` and `local/agent/smoke-mission.png`. The mission might still have a video overlay. A passing smoke test is not a gameplay check.
- Live viewing: the user can open `Watch Spellcross.command` in Finder or `./agent.sh watch` in their graphical Terminal before or during a session. It waits for the next container when idle. Use interactive `start` rather than `smoke` for a demonstration, and give the user time to see the menu. Don't run the viewer from the agent's background session.
- Exploration: `./agent.sh start`, then read `local/agent/frame.png` with the image reader. After **each** action read the updated frame before deciding the next step. Coordinates are absolute in the 1280×800 image, origin top left. Use `./agent.sh shot` to refresh after transitions. `./agent.sh logs` tails the loader, game and Wine logs.
- Controls: `./agent.sh move X Y`, `./agent.sh click X Y`, `./agent.sh right X Y`, `./agent.sh key Escape` or `./agent.sh key i` (tactical report). In the v0.9.9.3 Czech menu, `click 640 410` starts a campaign. Click the center of the video/briefing to dismiss it when visible. Confirm movement by comparing unit position and action points, not just command exit status.
- End with `./agent.sh stop` even after a failed interaction. This discards the test prefix, cache and saves. Copy any evidence you need from `frame.png` before overwriting it. One session at a time; don't stop another agent's session.

This setup cannot verify macOS-specific rendering, audio or Rosetta. The virtual machine has no audio device; MIDI and sound errors are expected.
