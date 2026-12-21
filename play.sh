#!/bin/sh
# Run Reloaded under Wine by default. Keep the original DOS editions separate.
set -eu
cd "$(dirname "$0")"

usage() {
    echo 'Usage: sh play.sh [reloaded [play|select]] | {cz|demo-en} {install|play}' >&2
    exit 2
}

if [ "$#" -eq 0 ] || [ "$1" = reloaded ]; then
    [ "$#" -le 2 ] || usage
    case "${2-play}" in
        play) set -- ;;
        select) set -- --select-game-data ;;
        *) usage ;;
    esac
    wine="$PWD/local/Wine Stable.app/Contents/Resources/wine/bin/wine"
    if [ ! -x "$wine" ] || [ ! -f local/reloaded/Spellcross.exe ]; then
        echo 'Missing local Wine or Spellcross Reloaded. Run sh setup-reloaded.sh first.' >&2
        exit 1
    fi
    export WINEPREFIX="$PWD/local/wine-prefix"
    cd local/reloaded
    exec "$wine" ./Spellcross.exe --no-update-check "$@"
fi

# DOSBox Staging 0.83+. Install each edition to C:\SPELL.
[ "$#" -eq 2 ] || usage
case "$1" in
    cz)
        media=local/original/Spellcross.iso
        mount="mount d $media"
        installer=INSTALUJ.EXE ;;
    demo-en)
        media=local/demo-en/cd/DOSINST.BAT
        mount='mount d local/demo-en/cd -t cdrom'
        installer=DOSINST.BAT ;;
    *) usage ;;
esac

drive="local/drive-$1"
case "$2" in
    install) set -- -c 'd:' -c "$installer" ;;
    play)
        if [ ! -f "$drive/SPELL/SPELCROS.EXE" ]; then
            echo "Install first to C:\\SPELL (expected $drive/SPELL/SPELCROS.EXE)." >&2
            exit 1
        fi
        set -- -c 'c:' -c 'cd \SPELL' -c 'SPELCROS.EXE' ;;
    *) usage ;;
esac

[ -f "$media" ] || { echo "Missing $media. See README.md." >&2; exit 1; }
command -v dosbox-staging >/dev/null || { echo 'Install DOSBox Staging: brew install dosbox-staging' >&2; exit 1; }
mkdir -p "$drive"
exec dosbox-staging --noprimaryconf --nolocalconf \
    -c "mount c $drive -freesize 1024" -c "$mount" "$@"
