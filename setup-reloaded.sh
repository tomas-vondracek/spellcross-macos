#!/bin/sh
# Portable Wine + Reloaded. Do not overwrite an existing game, prefix or saves.
set -eu
cd "$(dirname "$0")"
mkdir -p local/downloads

stage=$(mktemp -d local/setup.XXXXXXXX)
trap 'rm -rf "$stage"' EXIT
trap 'exit 1' HUP INT TERM

unpack() {
    url=$1
    archive="local/downloads/${url##*/}"
    if [ ! -f "$archive" ]; then
        curl --proto '=https' -fLSs --retry 2 -o "$stage/download" "$url"
        mv "$stage/download" "$archive"
    fi
    printf '%s  %s\n' "$2" "$archive" | shasum -a 256 -c -
    mkdir "$stage/files"
    bsdtar -xf "$archive" -C "$stage/files"
}

if [ ! -d 'local/Wine Stable.app' ]; then
    unpack 'https://github.com/Gcenx/macOS_Wine_builds/releases/download/11.0_1/wine-stable-11.0_1-macos-x64.tar.xz' \
        b50dc50ec7f41d58b115a6b685d4d1315ba3c797bd3aa0f49213f2703cb82388
    mv "$stage/files/Wine Stable.app" local/
    rmdir "$stage/files"
fi
if [ ! -d local/reloaded ]; then
    unpack 'https://github.com/luboshorak/spellcross-reloaded/releases/download/v0.9.9.3/Spellcross_Reloaded_v0.9.9.3.zip' \
        24785db21d07e3b8a9eee5d940c760fb86708ac5269a7a9055cbe7381a2f0dfa
    mv "$stage/files" local/reloaded
fi
if [ ! -x 'local/Wine Stable.app/Contents/Resources/wine/bin/wine' ] || [ ! -f local/reloaded/Spellcross.exe ]; then
    echo 'Incomplete local installation. Check local/Wine Stable.app and local/reloaded.' >&2
    exit 1
fi

# The migration flag keeps Reloaded from turning D3D11 back on at first launch.
if [ ! -f local/reloaded/config.ini ]; then
    printf '%s\r\n' '[STATE]' 'fullscreen = false' 'win_maximize = false' \
        'win_x_size = 1100' 'win_y_size = 740' 'gpu_acceleration_default_v2 = true' \
        'gpu_acceleration = false' 'advanced_rendering = false' > local/reloaded/config.ini
fi
printf '%s\n' 'Ready: sh play.sh' 'If asked for game data, select your original ISO in Reloaded.'
