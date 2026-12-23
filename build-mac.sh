#!/bin/bash
# Build from public sources only. Keep the development checkout and bundles intact.
set -euo pipefail
cd "$(dirname "$0")"
root=$(pwd -P)
work="$root/local/mac-build"
revision=e97755288d40e976cbfd3beb3eef41ae4a576e25
patch="$root/native/reloaded-macos.patch"

fail() { echo "Build stopped: $*" >&2; exit 1; }
[[ $# == 0 ]] || fail 'Usage: ./build-mac.sh'
[[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] || fail 'Use an Apple Silicon Mac and a native Terminal.'
xcrun --find clang++ >/dev/null 2>&1 || fail 'Install the Command Line Tools: xcode-select --install'
deps='Install build dependencies: brew install cmake libpng wxwidgets@3.2 python'
for tool in git cmake ctest; do command -v "$tool" >/dev/null || fail "$deps"; done
python=${PYTHON:-python3}
"$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || fail "Python 3.11+ required. $deps"
python=$("$python" -c 'import sys; print(sys.executable)')
cmake --version | awk 'NR==1 { split($3,v,"."); exit !(v[1]>3 || (v[1]==3 && v[2]>=27)) }' ||
    fail "CMake 3.27+ required. $deps"
wx=${WX_CONFIG:-$(command -v wx-config-3.2 || true)}
if [[ -z $wx ]] && command -v brew >/dev/null; then
    wx="$(brew --prefix wxwidgets@3.2)/bin/wx-config-3.2"
fi
[[ -x $wx && $("$wx" --version) == 3.2.* ]] || fail "wxWidgets 3.2 required. $deps"

# A new port patch gets a fresh source directory. Never reset a user's tree.
mkdir -p "$work"
lock="$work/.building"
mkdir "$lock" 2>/dev/null || fail "Build already running? If interrupted, remove the empty lock directory: $lock"
trap 'rmdir "$lock"' EXIT
key=$(shasum -a 256 "$patch" | cut -c1-16)
source_dir="$work/reloaded-${revision:0:12}-$key"
if [[ ! -e $source_dir ]]; then
    tmp=$(mktemp -d "$work/fetch.XXXXXX")
    trap 'rm -rf "$tmp"; rmdir "$lock"' EXIT
    git init -q "$tmp"
    git -C "$tmp" config core.autocrlf false
    git -C "$tmp" fetch --depth=1 --no-tags https://github.com/luboshorak/spellcross-reloaded.git "$revision"
    git -C "$tmp" checkout --quiet --detach "$revision"
    git -C "$tmp" apply --index "$patch"
    git -C "$tmp" write-tree > "$tmp/.git/patched-tree"
    mv "$tmp" "$source_dir"
    trap 'rmdir "$lock"' EXIT
fi
# Include ignored files: the app copies the upstream resource directories.
[[ -f "$source_dir/.git/patched-tree" && $(git -C "$source_dir" rev-parse HEAD) == "$revision" ]] &&
    git -C "$source_dir" diff --quiet "$(<"$source_dir/.git/patched-tree")" -- &&
    [[ -z $(git -C "$source_dir" ls-files --others) ]] ||
    fail "Modified engine cache. Move it aside and retry: $source_dir"

cmake -S native -B "$work/build" -G 'Unix Makefiles' \
    -DRELOADED="$source_dir" -DSPELLCROSS_REPLAY=ON -DCMAKE_BUILD_TYPE=Release \
    -DSPELLCROSS_CZ= -DSPELLCROSS_WINE_RUN= -DSPELLCROSS_OPENING_RUN= -DSPELLCROSS_RENDER_CHECK=OFF \
    -DCMAKE_OSX_ARCHITECTURES=arm64 -DwxWidgets_CONFIG_EXECUTABLE="$wx" -DPython3_EXECUTABLE="$python"
cmake --build "$work/build" --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
ctest --test-dir "$work/build" --output-on-failure --no-tests=error
"$python" -B native/mac/package.py --from-source "$source_dir"
