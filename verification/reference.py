"""Replay the private Czech opening turn twice in disposable Wine desktops."""

import argparse
import difflib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

from .trace import check_turn, require

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'local/reference'
ENGINE = ROOT / 'local/spellcross-reloaded/spellcross-remaster-main'
IMAGE = 'spellcross-agent:local'
SEED, MODE, TICKS, TIMEOUT = 197, 'original', 100000, 100
RETAIL = ('COMMON.FS', 'T11.FS', 'PUST.FS', 'DEVAST.FS', 'UNITS.FSU', 'TEXTS.FS', 'INFO.FS')
EN_RETAIL = RETAIL + ('MOVIE.FS', 'SPEAKER.FS', 'SAMPLES.FS')
COMMAND = ['wine', 'Spellcross.exe', '--tactical-replay', 'czturn001.scsave', 'game_data/cz',
           'game_data/cz', 'data', 'scratch', str(SEED), str(TICKS), MODE]


class Blocked(Exception):
    """An input or independently reviewed expectation is unavailable."""


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sums(path):
    # Windows Actions manifests have CRLF. Only use the names for lookup.
    entries = {}
    for line in path.read_text().splitlines():
        sha, name = line.split('  ', 1)
        # The first capture recorded paths relative to its temporary UI install.
        name = name.removeprefix('session/local/reloaded/')
        require(name not in entries, f'duplicate checksum: {name}')
        entries[name] = sha
    return entries


def stage(base, bundle, *, campaign_build=None, interactive=False, edition='cz'):
    require(edition == 'cz' or (edition == 'en' and interactive and not campaign_build), 'unsupported edition')
    spec = json.loads((base / 'czturn001.json').read_text())
    require(isinstance(spec, dict), 'invalid fixture metadata')
    win = campaign_build or base / 'windows'
    build = json.loads((win / 'build.json').read_text())
    require(spec['scenario'] == 'cz-turn-001' and spec['mission'] == 'M01_01A', 'wrong scenario')
    require(build['source'] == spec['source'], 'wrong engine revision')
    require(spec['edition'] == 'Czech retail, unpatched', 'wrong edition')
    binaries = sums(win / 'SHA256SUMS')
    require(digest(win / 'build.json') == binaries['build.json'], 'build metadata changed')
    if campaign_build is None:
        require(binaries['Spellcross.exe'] == spec['executableSHA256'], 'wrong executable')
    else:
        require(build.get('campaign') is True and 'Spellcross.exe' in binaries, 'wrong diagnostic build')
    hashes = {}
    with tarfile.open(fileobj=bundle, mode='w') as archive:
        def add(source, name, expected):
            if not source.is_file():
                raise Blocked(f'missing {name}')
            require(not source.is_symlink() and source.resolve().is_relative_to(ROOT / 'local'),
                    f'unsafe input: {name}')
            # Hash the exact bytes that are sent to both containers.
            data = source.read_bytes()
            require(hashlib.sha256(data).hexdigest() == expected, f'input hash mismatch: {name}')
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
            hashes[name] = expected

        if not interactive:
            add(base / 'czturn001.scsave', 'czturn001.scsave', spec['fixtureSHA256'])
        require(any(name.lower().endswith('.dll') for name in binaries), 'missing runtime DLL list')
        for name, sha in binaries.items():
            if name == 'Spellcross.exe' or name.lower().endswith('.dll'):
                require(Path(name).name == name, 'invalid binary name')
                add(win / name, name, sha)
        extra = ('RESEARCH.FS',) if campaign_build else ()
        if interactive:
            extra = ('RESEARCH.FS', 'MOVIE.FS', 'SPEAKER.FS', 'MUSIC.FS', 'SAMPLES.FS')
            for lang in ('cs.lang', 'en.lang'):
                name = 'locales/' + lang
                source = ROOT / 'local/reloaded' / name
                add(source, name, digest(source))
        if edition == 'en':
            catalog = json.loads((ROOT / 'native/mac/retail.json').read_text())['en']
            for file in EN_RETAIL:
                add(ROOT / 'local/retail-en' / file, 'game_data/en/' + file, catalog[file]['sha256'])
        else:
            retail = sums(base / 'retail.sha256')
            for file in RETAIL + extra:
                name = 'game_data/cz/' + file
                add(ROOT / 'local/reloaded' / name, name, retail[name])
        aux = sums(base / 'aux.sha256')
        require(bool(aux), 'empty auxiliary manifest')
        for name, sha in aux.items():
            require(name.startswith('data/') and '..' not in Path(name).parts and str(Path(name)) == name,
                    'invalid auxiliary path')
            add(ENGINE / name, name, sha)
    inputs = dict(scenario=spec['scenario'], mission=spec['mission'], edition=spec['edition'],
                  build=build, files=hashes, command=COMMAND, timeoutSeconds=TIMEOUT)
    if interactive:
        inputs.update(scenario=edition + '-interactive', edition=edition,
                      command=['wine', 'Spellcross.exe', '--no-update-check'])
    if campaign_build:
        inputs.update(scenario='cz-campaign', command=[*COMMAND[:2], '--campaign', *COMMAND[3:]], timeoutSeconds=360)
    return inputs


def docker_client():
    endpoint = os.environ.get('DOCKER_HOST') or subprocess.check_output(
        ['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'],
        text=True, timeout=10).strip()
    if not endpoint.startswith('unix:///'):
        raise Blocked('a local Docker Unix socket is required')
    return ['docker', '--host', endpoint]


def replay(docker, image, bundle, folder, *, campaign=None, collect_strategy=True):
    folder.mkdir()
    log = folder / 'console.txt'
    report = folder / 'replay.txt'
    with log.open('wb') as console:
        def run(*args, timeout=30, **kwargs):
            return subprocess.run([*docker, *args], timeout=timeout, check=True,
                                  stderr=console, **kwargs)

        cid = run('create', '--init', '--platform', 'linux/amd64', '--pull', 'never',
                  '--network', 'none', image, stdout=subprocess.PIPE).stdout.decode().strip()
        try:
            run('start', cid, stdout=console)
            bundle.seek(0)
            run('exec', '-i', cid, 'tar', '-xf', '-', stdin=bundle, stdout=console)
            run('exec', cid, 'timeout', '15', 'sh', '-c',
                'until xdpyinfo >/dev/null 2>&1; do sleep 0.2; done', stdout=console)
            try:
                if campaign is None:
                    run('exec', cid, 'timeout', str(TIMEOUT), *COMMAND,
                        timeout=TIMEOUT + 10, stdout=console)
                else:
                    inputs, orders = campaign
                    limit = inputs['timeoutSeconds']
                    with (folder / 'responses.jsonl').open('wb') as replies:
                        run('exec', '-i', cid, 'timeout', str(limit), *inputs['command'],
                            input=orders, timeout=limit + 10, stdout=replies)
                    # A tactical prefix ends before the first strategic checkpoint.
                    if collect_strategy:
                        with (folder / 'strategy.tar').open('wb') as state:
                            run('exec', cid, 'tar', '-cf', '-', 'scratch/strategy', 'scratch/contacts.jsonl', stdout=state)
            finally:
                # Preserve even a partial report on timeout or engine error.
                with report.open('wb') as output:
                    copy = subprocess.run([*docker, 'exec', cid, 'cat', 'scratch/replay.txt'],
                                          stdout=output, stderr=console, timeout=10)
            copy.check_returncode()
            # Hash the real SpellData export, including decoded .LZ members, before cleanup.
            with (folder / 'cache.sha256').open('wb') as cache:
                run('exec', '-w', '/home/player/game/scratch/temp', cid, 'find',
                    'COMMON', 'T11', 'PUST', 'DEVAST', '-type', 'f', '-exec',
                    'sha256sum', '{}', '+', stdout=cache)
        finally:
            run('rm', '-f', cid, stdout=console)
    return report


def approval(base, input_hash):
    if not (base / 'review.json').is_file() or not (base / 'expected.txt').is_file():
        raise Blocked('independent review.json and expected.txt required')
    review = json.loads((base / 'review.json').read_text())
    if not isinstance(review, dict) or not all(isinstance(review.get(k), str) and review[k].strip()
                                               for k in ('reviewer', 'rationale')):
        raise Blocked('reviewer and rationale required')
    require(review['inputsSHA256'] == input_hash, 'review was for different inputs')
    require(review['traceSHA256'] == digest(base / 'expected.txt'), 'reviewed trace changed')
    return review


def compare(expected, actual, output):
    before, after = expected.read_bytes(), actual.read_bytes()
    if before != after:
        diff = difflib.diff_bytes(difflib.unified_diff, before.splitlines(True), after.splitlines(True),
                                  fromfile=b'expected', tofile=b'actual')
        output.write_bytes(b''.join(diff))
        raise ValueError(f'trace mismatch: {output.name}')


def execute(mode, base, out, record):
    require(base.resolve().is_relative_to(PRIVATE.resolve()), 'fixtures must stay under local/reference')
    with tempfile.TemporaryFile(dir=out) as bundle:
        inputs = stage(base, bundle)
        fingerprint = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
        record.update(inputs=inputs, inputsSHA256=fingerprint)
        if mode == 'verify':
            record['review'] = approval(base, fingerprint)
        docker = docker_client()
        try:
            image = subprocess.check_output([*docker, 'image', 'inspect', '--format', '{{.Id}}', IMAGE],
                                            text=True, timeout=15).strip()
        except subprocess.CalledProcessError as error:
            raise Blocked('start local Docker and run ./agent.sh build') from error
        record['image'] = image
        record['repeatability'] = 'FAIL'  # Until both processes complete and agree.
        for label in ('a', 'b'):
            report = replay(docker, image, bundle, out / label)
            record['runs'][label] = {'sha256': digest(report)}
            record['runs'][label]['outcome'] = check_turn(report.read_text().splitlines(), SEED, MODE, TICKS)
        first = out / 'a/replay.txt'
        compare(first, out / 'b/replay.txt', out / 'repeat.diff')
        cache = sums(out / 'a/cache.sha256')
        require(bool(cache) and cache == sums(out / 'b/cache.sha256'), 'archive cache mismatch')
        rows = sorted(f'{sha}  {name}\n'.encode() for name, sha in cache.items())
        record['cache'] = {'files': len(rows), 'sha256': hashlib.sha256(b''.join(rows)).hexdigest()}
        record['repeatability'] = 'PASS'
        if mode == 'verify':
            record['reference'] = 'FAIL'
            compare(base / 'expected.txt', first, out / 'review.diff')
            require(record['review']['traceSHA256'] == digest(first), 'reviewed trace mismatch')
            record['reference'] = 'PASS'
        else:
            record['reference'] = 'NOT RUN'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('capture', 'verify'))
    parser.add_argument('fixture', type=Path, nargs='?', default=PRIVATE / '50894730597')
    args = parser.parse_args()
    runs = PRIVATE / 'runs'
    runs.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='cz-turn-001-', dir=runs))
    record = dict(mode=args.mode, platform='Wine linux/amd64', runs={}, repeatability='NOT RUN',
                  reference='NOT RUN')
    status = 0
    try:
        execute(args.mode, args.fixture, out, record)
    except (Blocked, FileNotFoundError) as error:
        status = 2
        record.update(error=str(error), status='BLOCKED')
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, subprocess.SubprocessError) as error:
        status = 1
        record.update(error=str(error), status='FAIL')
    else:
        record['status'] = 'PASS' if args.mode == 'verify' else 'CAPTURE ONLY'
    finally:
        record['evidenceSHA256'] = {str(f.relative_to(out)): digest(f) for f in out.rglob('*') if f.is_file()}
        (out / 'manifest.json').write_text(json.dumps(record, indent=2) + '\n')
    print(f"{record['status']}: {record.get('error', 'two identical rounds')}; {out / 'manifest.json'}")
    return status


if __name__ == '__main__':
    raise SystemExit(main())
