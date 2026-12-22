#!/usr/bin/env bash
set -euo pipefail
[ "$#" -eq 1 ] || { echo "usage: $0 Spellcross.app" >&2; exit 2; }
app=${1%/}
info="$app/Contents/Info.plist"; mac="$app/Contents/MacOS"; fw="$app/Contents/Frameworks"
fail() { echo "FAIL: $*" >&2; exit 1; }
codesign --verify --deep --strict "$app"
plutil -lint "$info" >/dev/null
[ "$(plutil -extract CFBundleExecutable raw "$info")" = Spellcross ] || fail 'wrong executable'
[ "$(plutil -extract CFBundlePackageType raw "$info")" = APPL ] || fail 'wrong package type'
shopt -s nullglob
dylibs=("$fw"/*.dylib)
[ "${#dylibs[@]}" -gt 0 ] || fail 'no bundled dylibs'
[ -x "$mac/Spellcross" ] && [ -x "$mac/SpellEngine" ] || fail 'missing executable'
for f in "$mac/Spellcross" "$mac/SpellEngine" "${dylibs[@]}"; do
    [ -f "$f" ] && [ ! -L "$f" ] || fail "not a regular file: $f"
    [ "$(lipo -archs "$f")" = arm64 ] || fail "not arm64-only: $f"
    # Check install IDs too: packaged libraries must name their local copy.
    deps=$(otool -L "$f" | tail -n +2 | cut -f2- | awk '{sub(/ \(compatibility version .*/, ""); print}')
    while IFS= read -r dep; do
        base=${dep##*/}
        case "$dep" in
            /System/Library/*|/usr/lib/*) continue ;;
            "@executable_path/../Frameworks/$base") ;;
            "@loader_path/$base") [ "${f%/*}" = "$fw" ] || fail "wrong loader: $dep" ;;
            *) fail "$f: external dependency $dep" ;;
        esac
        [ -f "$fw/$base" ] && [ ! -L "$fw/$base" ] || fail "$f: missing $dep"
    done <<< "$deps"
done
echo "Signed arm64 bundle and local dependencies verified: $app"
