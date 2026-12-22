"""Compare a fresh native archive cache with the pinned Czech Wine replay."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

# SHA-256 of C-locale sorted sha256sum lines (hash, two spaces, relative name, LF).
# Obtained from the unmodified e977552 Windows build, run 50894730597, under Wine.
INPUTS_SHA256 = 'fa4a6f5fbc179a280e53fb7274d4d0149519e471bc38fc20a4f5e38272634bbb'
CACHE_SHA256 = '80bfae3ce064d63512bed317e8ce9c73e6fb6d0d68eb9ad0e90edf430c7d88fa'
MAP_SHA256 = 'a62b6dd1f7b7c29a9e22140a9add3ed3b2404168006ed894dffbdf37f5d9f173'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def manifest(files):
    rows = (f'{digest(path)}  {name}\n'.encode() for name, path in files.items())
    return hashlib.sha256(b''.join(sorted(rows))).hexdigest()


def main(executable, retail, aux):
    inputs = {f'game_data/cz/{name}': Path(retail) / name for name in
              ('COMMON.FS', 'T11.FS', 'PUST.FS', 'DEVAST.FS', 'UNITS.FSU', 'TEXTS.FS', 'INFO.FS')}
    inputs.update({f'data/{name}': Path(aux) / name for name in
                   ('T11.FS', 'PUST.fs', 'DEVAST.fs', 'units.fsa')})
    if manifest(inputs) != INPUTS_SHA256:
        raise SystemExit('Inputs differ from unpatched Czech retail or pinned Reloaded auxiliary files')
    private = Path(__file__).resolve().parents[1] / 'local'
    private.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='spellcross-cz-', dir=private) as tmp:
        scratch = Path(tmp) / 'Česká mise'
        subprocess.run([executable, retail, aux, scratch], check=True, timeout=100)
        cache = scratch / 'cache'
        if digest(cache / 'COMMON/M01_01.DTA') != MAP_SHA256:
            raise SystemExit('M01_01.DTA differs from the original map')
        rows = {f.relative_to(cache).as_posix(): f for f in cache.rglob('*') if f.is_file()}
        actual = manifest(rows)
        if actual != CACHE_SHA256:
            raise SystemExit(f'Wine cache mismatch: {len(rows)} files, SHA-256 {actual}')
        print(f'{len(rows)} cache files match Wine, SHA-256 {actual}')


if __name__ == '__main__':
    main(*sys.argv[1:])
