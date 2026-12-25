#!/bin/bash
# A disposable Wine desktop. No host window server, game saves, or network.
set -euo pipefail
cd "$(dirname "$0")"
image=spellcross-agent:local
name=spellcross-agent
out="$PWD/local/agent"

usage() {
    echo 'Usage: ./agent.sh build | smoke | start | reference | reference-en | reference-en-original | reference-en-no-samples | watch | shot | move X Y | click X Y | right X Y | ldown [shift|ctrl] | lup [shift|ctrl|late-alt|escape] | rdown [shift] | rup [shift|late-shift] | minimize | restore | wheel up|down|left|right | key KEYSYM | tap KEYSYM | keydown KEYSYM | keyup KEYSYM | logs | stop' >&2
    exit 2
}

run() { docker exec "$id" "$@"; }

shot() {
    mkdir -p "$out"
    run scrot -o /tmp/frame.png
    docker cp "$id:/tmp/frame.png" "$out/frame.png"
    echo "$out/frame.png"
}

logs() {
    run sh -c 'tail -n 12 /tmp/wine.log debug/Spellcross-startup.log debug/debug.log 2>/dev/null || true'
}

watch_game() {
    run timeout 15 sh -c 'until xdpyinfo >/dev/null 2>&1; do sleep 0.2; done'
    echo 'Watching Spellcross. F: fullscreen. Q: close viewer without stopping the game.'
    # One capture per exec: closing the player cannot leave a recorder in Docker.
    # A closed player breaks the pipe normally, so use the player’s exit status.
    set +o pipefail
    while run scrot -z -p --format jpg -q 88 -F -; do
        sleep 0.08
    done | ffplay -loglevel error -an -autoexit -window_title 'Spellcross — Agent View' \
        -f mjpeg -framerate 12 -probesize 32 -analyzeduration 1 -i pipe:0
}

start() {
    local edition=cz
    if [[ ${1:-} == reference-en* ]]; then edition=en; fi
    if [[ $edition == cz && ( ! -f local/reloaded/game_data/cz/COMMON.FS || ( ${1:-} != reference && ! -f local/reloaded/Spellcross.exe ) ) ]]; then
        echo 'Missing Reloaded or Czech archives. See README.md.' >&2
        exit 1
    fi
    id=$(docker run --detach --rm --init --platform linux/amd64 --network none --pull never \
        --name "$name" --label spellcross.workspace="$PWD" --label spellcross.session="${SC_AGENT_SESSION:-manual}" "$image")
    trap 'docker stop -t 2 "$id" >/dev/null || true' EXIT
    # Copy only the program and retail assets, never a host drive or user profile.
    if [[ ${1:-} == reference || $edition == en ]]; then
        python3 -B -m verification.parity.windows "$edition" | docker exec -i "$id" tar -xf -
    else
        (cd local/reloaded && COPYFILE_DISABLE=1 bsdtar --format=ustar -cf - Spellcross.exe ./*.dll data locales game_data/cz) |
            docker exec -i "$id" tar -xf -
    fi
    if [[ $edition == en ]]; then
        # English retail has no MUSIC.FS. Do not mix the two editions.
        # The GUI defaults to Enhanced. Only the explicit Original control
        # overrides it, in the disposable reference configuration.
        { awk -v mode="$1" '{sub(/cz$/, "en"); print}
            $0 == "[STATE]" && mode == "reference-en-original" {print "reaction_fire_mode = 0"}' agent/config.ini
          printf '\n[FILES]\nmusic_fs_skip = true\n'; } |
            docker exec -i "$id" tee config.ini >/dev/null
        # The legacy game_data scan re-enables any optional archives it finds.
        # Move only the verified container copy for this explicit control.
        if [[ ${1:-} == reference-en-no-samples ]]; then
            docker exec "$id" sh -ec 'mv game_data/en/SAMPLES.FS /tmp/SAMPLES.FS; echo "samples_fs_skip = true" >>config.ini'
        fi
    else
        docker exec -i "$id" tee config.ini < agent/config.ini >/dev/null
    fi
    run timeout 15 sh -c 'until xdpyinfo >/dev/null 2>&1; do sleep 0.2; done'
    docker exec -d "$id" openbox
    run timeout 15 sh -c 'until xprop -root _NET_SUPPORTING_WM_CHECK | grep -q "window id"; do sleep 0.2; done'
    # Xvfb starts over a live menu row. An unsolicited enter event during
    # startup would consume a random draw before the first scripted input.
    if [[ ${1:-} == reference* ]]; then run xdotool mousemove 10 10; fi
    docker exec -d "$id" sh -c 'wine Spellcross.exe --no-update-check >/tmp/wine.log 2>&1 || echo "Wine failed: $?" >>/tmp/wine.log'
    if ! run timeout 90 sh -c 'until grep -q "COMPLETE: Data loading finished" debug/Spellcross-startup.log 2>/dev/null &&
        { test "$1" = en || grep -q "MUSIC: menu:" debug/debug.log; } &&
        xdotool getactivewindow getwindowname | grep -qx Spellcross; do
        grep -q "Wine failed:" /tmp/wine.log 2>/dev/null && exit 1
        sleep 1
    done' sh "$edition"; then
        echo 'Loading failed or timed out. Inspect the frame and logs below.' >&2
        logs
        shot
        exit 1
    fi
    sleep 2
    shot
}

smoke() {
    start
    cp "$out/frame.png" "$out/smoke-menu.png"
    # New Game in the Czech v0.9.9.3 menu at 1280x800. Do not retry clicks blindly.
    run xdotool mousemove 640 410 click 1
    if ! run timeout 35 sh -c 'until grep -q "battle:M01_01:" debug/debug.log &&
        xdotool getactivewindow getwindowname 2>/dev/null | grep -q "M01_01A"; do sleep 1; done'; then
        echo 'Did not reach mission M01_01A.' >&2
        logs
        shot
        exit 1
    fi
    shot
    cp "$out/frame.png" "$out/smoke-mission.png"
    echo 'PASS: New Game opened the M01_01A window.'
}

# Bind every operation to the checked socket, even if DOCKER_CONTEXT would
# otherwise take precedence over DOCKER_HOST when streaming private inputs.
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ "$endpoint" == unix:///* ]] || { echo 'A local Docker socket is required.' >&2; exit 1; }
unset DOCKER_CONTEXT
export DOCKER_HOST="$endpoint"

case "${1:-}" in
    build) exec docker build --platform linux/amd64 -t "$image" agent ;;
    smoke) smoke; exit ;;
    start|reference|reference-en|reference-en-original|reference-en-no-samples) start "$1"; trap - EXIT; exit ;;
    watch)
        command -v ffplay >/dev/null || { echo 'Missing ffplay. Install FFmpeg first.' >&2; exit 1; }
        echo 'Waiting for the agent game. Ctrl+C cancels.'
        while true; do
            current=$(docker ps -q --filter "name=^/$name$")
            [[ -z "$current" ]] || break
            sleep 1
        done ;;
    shot|move|click|right|ldown|lup|rdown|rup|minimize|restore|wheel|key|tap|keydown|keyup|logs|stop|volley-save) ;;
    *) usage ;;
esac

identity=$(docker inspect --type container -f '{{.Id}} {{index .Config.Labels "spellcross.workspace"}}' "$name")
id=${identity%% *}
[[ "${identity#* }" == "$PWD" ]] || { echo 'Container belongs to another workspace.' >&2; exit 1; }
if [[ -n ${SC_AGENT_SESSION:-} ]]; then
    session=$(docker inspect --type container -f '{{index .Config.Labels "spellcross.session"}}' "$id")
    [[ $session == "$SC_AGENT_SESSION" ]] || { echo 'Different agent session.' >&2; exit 1; }
fi
case "$1" in
    stop)
        docker stop -t 2 "$id"
        # --rm releases the fixed name asynchronously. Wait for this exact
        # container before a subsequent parity case starts another session.
        for ((i=0; i<40; ++i)); do
            docker inspect --type container "$id" >/dev/null 2>&1 || exit 0
            sleep 0.1
        done
        echo 'Stopped container was not removed in time.' >&2; exit 1 ;;
    # Private verifier only. Never read a user's interactive session or
    # accept caller-supplied paths. The container starts without any saves.
    volley-save)
        [[ $# == 1 && ${SC_AGENT_SESSION:-} =~ ^[0-9a-f]{32}$ ]] || usage
        docker exec "$id" sh -ec 'test -f temp/z.scsave && test ! -L temp/z.scsave && head -c 16777217 temp/z.scsave'
        exit ;;
    watch) watch_game; exit ;;
    logs) logs; exit ;;
    shot) shot; exit ;;
    move|click|right)
        [[ $# == 3 && $2 =~ ^[0-9]{1,4}$ && $3 =~ ^[0-9]{1,3}$ ]] || usage
        (( 10#$2 < 1280 && 10#$3 < 800 )) || usage
        run xdotool mousemove "$2" "$3"
        case "$1" in
            click) run xdotool click 1 ;;
            right) run xdotool click 3 ;;
        esac ;;
    ldown|lup|rdown|rup)
        (( $# <= 2 )) || usage
        # Escape during a march must arrive before the normal 400 ms capture
        # delay. Send the pair on one X connection in the virtual desktop.
        if [[ $1 == lup && ${2:-} == escape ]]; then
            run xdotool mouseup 1 sleep 0.06 key Escape
            sleep 0.4
            shot
            exit
        fi
        case "$1:${2:-}" in
            *:shift|rup:late-shift) mod=Shift_L ;;
            l*:ctrl) mod=Control_L ;;
            lup:late-alt) mod=Alt_L ;;
            *:) mod='' ;;
            *) usage ;;
        esac
        button=1
        if [[ $1 == r* ]]; then button=3; fi
        if [[ $1 == *down ]]; then
            [[ -z $mod ]] || run xdotool keydown "$mod"
            run xdotool mousedown "$button"
        else
            # Openbox owns Alt+mouse-down. Reloaded samples Alt on release.
            if [[ ${2:-} == late-* ]]; then run xdotool keydown "$mod"; fi
            run xdotool mouseup "$button"
            [[ -z $mod ]] || run xdotool keyup "$mod"
        fi ;;
    minimize|restore)
        # Only the tactical reference window inside this disposable X server.
        win=$(run xdotool search --name '^Spellcross .*M01_01A$')
        [[ $win =~ ^[0-9]+$ ]] || exit 1
        if [[ $1 == minimize ]]; then
            [[ $(run xdotool getactivewindow) == "$win" ]]
            run timeout 5 xdotool windowminimize --sync "$win"
            run xprop -id "$win" WM_STATE | grep -q 'window state: Iconic'
        else
            run xprop -id "$win" WM_STATE | grep -q 'window state: Iconic'
            run timeout 5 xdotool windowactivate --sync "$win"
            [[ $(run xdotool getactivewindow) == "$win" ]]
        fi ;;
    wheel)
        case "${2:-}" in
            up) run xdotool click 4 ;;
            down) run xdotool click 5 ;;
            left) run xdotool click 6 ;;
            right) run xdotool click 7 ;;
            *) usage ;;
        esac ;;
    key|tap|keydown|keyup)
        [[ $# == 2 && $2 =~ ^[a-zA-Z0-9_+]+$ ]] || usage
        case "$1" in
            key) run xdotool key --clearmodifiers "$2" ;;
            # Preserve held buttons during a chord. --clearmodifiers releases them.
            tap) run xdotool key "$2" ;;
            *) run xdotool "$1" "$2" ;;
        esac ;;
esac
sleep 0.4
shot
