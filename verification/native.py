"""Compare two fresh ARM64 replays to an explicit, repeatable Wine capture."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile

from . import frames, player, reference as ref
from .trace import check_turn, require

SOURCE = 'e97755288d40e976cbfd3beb3eef41ae4a576e25'


def wine_reports(folder, inputs):
    require(folder.resolve().is_relative_to(ref.PRIVATE.resolve()), 'expected private Wine run directory')
    manifest = json.loads((folder / 'manifest.json').read_text())
    require(manifest['platform'] == 'Wine linux/amd64' and manifest['repeatability'] == 'PASS'
            and manifest['status'] in ('CAPTURE ONLY', 'PASS'), 'incomplete Wine capture')
    fingerprint = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    require(inputs['build']['source'] == SOURCE and inputs == manifest['inputs']
            and fingerprint == manifest['inputsSHA256'], 'Wine inputs differ')
    for label in ('a', 'b'):
        report = folder / label / 'replay.txt'
        require(ref.digest(report) == manifest['runs'][label]['sha256'] == manifest['runs']['a']['sha256'],
                'Wine trace changed')
        require(ref.digest(folder / label / 'cache.sha256') == manifest['evidenceSHA256'][label + '/cache.sha256'],
                'Wine cache inventory changed')
    cache = ref.sums(folder / 'a/cache.sha256')
    require(cache and cache == ref.sums(folder / 'b/cache.sha256'), 'Wine cache inventories differ')
    return folder / 'a/replay.txt', cache, fingerprint


def run(exe, cwd, out, args):
    with (out / 'console.txt').open('wb') as log:
        try:
            return subprocess.run([exe, *args], cwd=cwd, timeout=ref.TIMEOUT,
                                  stdout=log, stderr=subprocess.STDOUT).returncode
        finally:
            report = cwd / 'scratch/replay.txt'
            if report.is_file():
                shutil.copyfile(report, out / 'replay.txt')


def negative(exe, root):
    # All directories exist. Only the save is missing.
    args = ['--tactical-replay', 'missing.scsave', '.', '.', '.', 'scratch', '197', '100', 'original']
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        cwd = Path(tmp)
        require(run(exe, cwd, cwd, args) == 1, 'wrong exit code for missing save')
        report = cwd / 'replay.txt'
        content = report.read_bytes()
        require(b'error=missing save or resource directory' in content and b'result=' not in content,
                'missing save did not fail cleanly')
        require(run(exe, cwd, cwd, args) == 2 and report.read_bytes() == content,
                'pre-existing scratch directory reused')


def compare_native(exe, fixture, wine, out, record, render=False, interactive=False):
    require(fixture.resolve().is_relative_to(ref.PRIVATE.resolve()), 'expected private fixture directory')
    with tempfile.TemporaryFile(dir=out) as bundle:
        inputs = ref.stage(fixture, bundle)
        expected, cache, fingerprint = wine_reports(wine, inputs)
        command = ref.COMMAND[2:]
        if render:
            command[0] = '--render-replay'
        if interactive:
            command[0] = '--player'
        record.update(inputsSHA256=fingerprint, source=SOURCE, wine=str(wine),
                      wineManifestSHA256=ref.digest(wine / 'manifest.json'), wineTraceSHA256=ref.digest(expected),
                      command=command, timeoutSeconds=ref.TIMEOUT)
        record.update(repeatability='FAIL', equivalence='FAIL')
        cases = player.scenarios(fixture, record) if interactive else {'a': None, 'b': None}
        for label, scenario in cases.items():
            folder = out / label
            folder.mkdir()
            with tempfile.TemporaryDirectory(prefix='Česká mise-', dir=folder) as tmp:
                cwd = Path(tmp)
                bundle.seek(0)
                with tarfile.open(fileobj=bundle) as archive:
                    # Only use the exact game inputs staged for Wine, without its executable or DLLs.
                    for entry in archive:
                        if entry.name.startswith(('game_data/', 'data/')) or entry.name == 'czturn001.scsave':
                            target = cwd / entry.name
                            require(entry.isfile() and target.is_relative_to(cwd) and '..' not in Path(entry.name).parts,
                                    'unexpected staged path')
                            target.parent.mkdir(parents=True, exist_ok=True)
                            with archive.extractfile(entry) as src, target.open('xb') as dst:
                                shutil.copyfileobj(src, dst)
                if interactive:
                    rc = player.run(exe, cwd, folder, command, scenario)
                else:
                    rc = run(exe, cwd, folder, command)
                record['runs'][label] = result = {'exit': rc}
                require(rc == 0, f'native replay {label} exited {rc}')
                if render:
                    frames.collect(cwd / 'scratch', folder)
                report = folder / 'replay.txt'
                result['sha256'] = ref.digest(report)
                root = cwd / 'scratch/temp'
                files = {f.relative_to(root).as_posix(): ref.digest(f) for f in root.rglob('*') if f.is_file()}
                rows = sorted(f'{sha}  {name}\n' for name, sha in files.items())
                inventory = folder / 'cache.sha256'
                inventory.write_text(''.join(rows))
                result.update(cacheSHA256=ref.digest(inventory), files=len(files))
                require(files == cache, f'native cache {label} differs from Wine')
        first = out / 'a/replay.txt'
        ref.compare(first, out / 'b/replay.txt', out / 'repeat.diff')
        record['repeatability'] = 'PASS'
        ref.compare(expected, first, out / 'wine.diff')
        record['outcome'] = check_turn(first.read_text().splitlines(), ref.SEED, ref.MODE, ref.TICKS)
        require(ref.digest(exe) == record['executableSHA256'], 'native binary changed during replay')
        record['equivalence'] = 'PASS'
        if render:
            frames.verify(out, record)
        if interactive:
            player.verify(out, record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('wine_run', type=Path, nargs='?', help='private Wine run; omit for negative checks only')
    parser.add_argument('--fixture', type=Path, default=ref.PRIVATE / '50894730597')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--render', action='store_true', help='also verify the Czech opening canvas and tile picks')
    mode.add_argument('--player', action='store_true', help='issue player orders and check visibility and rejections')
    args = parser.parse_args()
    if (args.render or args.player) and not args.wine_run:
        parser.error('render and player checks require a Wine capture directory')
    exe = args.executable.resolve()
    root = ref.PRIVATE / 'runs'
    root.mkdir(parents=True, exist_ok=True)
    if args.wine_run is None:
        negative(exe, root)
        print('PASS: missing save and existing scratch rejected')
        return 0
    out = Path(tempfile.mkdtemp(prefix='native-cz-turn-001-', dir=root))
    record = dict(platform=platform.platform(), runs={}, negative='NOT RUN',
                  repeatability='NOT RUN', equivalence='NOT RUN', gameplayApproval='NOT RUN')
    status = 0
    try:
        record['executableSHA256'] = ref.digest(exe)
        architecture = subprocess.check_output(['lipo', '-archs', exe], text=True, timeout=10).strip()
        require(platform.system() == 'Darwin' and architecture == 'arm64', 'expected thin ARM64 Mach-O')
        record['negative'] = 'FAIL'
        negative(exe, root)
        record['negative'] = 'PASS'
        compare_native(exe, args.fixture, args.wine_run, out, record, args.render, args.player)
    except (ref.Blocked, FileNotFoundError) as error:
        status = 2
        record.update(status='BLOCKED', error=str(error))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, tarfile.TarError) as error:
        status = 1
        record.update(status='FAIL', error=str(error))
    else:
        record['status'] = 'PASS'
    finally:
        record['evidenceSHA256'] = {str(f.relative_to(out)): ref.digest(f) for f in out.rglob('*') if f.is_file()}
        (out / 'manifest.json').write_text(json.dumps(record, indent=2) + '\n')
    success = 'two native opening end-turn traces and caches match Wine'
    if args.player:
        success += f"; player actions repeated on ARM64; Wine checkpoints {record.get('wineCheckpoints')}; seeded Windows attack NOT RUN"
    if args.render:
        success += '; five views repeat and the opening canvas matches Wine'
    print(f"{record['status']}: {record.get('error', success)}; {out / 'manifest.json'}")
    return status


if __name__ == '__main__':
    raise SystemExit(main())
