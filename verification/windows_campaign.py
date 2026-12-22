"""Compare a verified ARM64 campaign with the patched MSVC console under offline Wine."""

import argparse
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

from . import campaign, reference as ref
from .trace import require

# Exact CI branch revision and regression inputs, separate from the unmodified
# upstream tactical reference. Do not silently accept a different binary.
WORKFLOW = 'adee03df9ded6eaf6910ca7390a769c7b0edab7a'
PACKAGE = 'b848c138488589dbd025bb3ad25816d770d4bebeac5d404ec0d9045fe03643f6'
ORDER_HASHES = {
    'economy': '79059e25b098291e1f2346ef9814a6ec1a2c27aa37a2a5e20725c8eaccf24474',
    'army': '7dbc02f3e5afcac6f13c91a2cb8827d4a20bb09511965eb2a51760d627b55bf4',
}


def unique_fields(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), 'duplicate checkpoint field')
    return value


def compare_saves(mac, win):
    require(len(mac) == len(win) > 0, 'different or missing checkpoint counts')
    for i, (left, right) in enumerate(zip(mac, win, strict=True)):
        require(all(isinstance(s.get('timestamp'), str) and isinstance(s.get('level_def'), str)
                    for s in (left, right)), f'invalid timestamp or level_def at checkpoint {i}')
        a, b = campaign.canonical(left), campaign.canonical(right)
        b['level_def'] = b['level_def'].replace('\\', '/')
        if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
            keys = sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or
                          json.dumps(a[k], sort_keys=True) != json.dumps(b[k], sort_keys=True))
            raise ValueError(f'checkpoint {i} differs: {keys}')


def unpack(folder):
    # Only read the expected managed outputs. Do not extract container paths.
    saves = {}
    with tarfile.open(folder / 'strategy.tar') as archive:
        for entry in archive:
            if entry.isdir() and entry.name == 'scratch/strategy':
                continue
            require(entry.isfile(), 'unexpected evidence entry')
            with archive.extractfile(entry) as source:
                if entry.name == 'scratch/contacts.jsonl':
                    with (folder / 'contacts.jsonl').open('xb') as target:
                        target.write(source.read())
                else:
                    index = int(Path(entry.name).stem)
                    require(entry.name == f'scratch/strategy/{index}.json' and index not in saves,
                            'unexpected checkpoint name')
                    saves[index] = json.load(source, object_pairs_hook=unique_fields)
    require((folder / 'contacts.jsonl').is_file() and sorted(saves) == list(range(len(saves))),
            'missing contacts or nonsequential checkpoints')
    return [saves[i] for i in range(len(saves))]


def check_inputs(inputs, native_inputs):
    require(inputs['build']['workflow'] == WORKFLOW and
            inputs['build']['source'] == 'e97755288d40e976cbfd3beb3eef41ae4a576e25' and
            inputs['files']['czturn001.scsave'] == campaign.SAVE, 'wrong diagnostic revision or save')
    staged = {('save' if name == 'czturn001.scsave' else name.removeprefix('game_data/cz/')): digest
              for name, digest in inputs['files'].items()
              if name.startswith(('game_data/cz/', 'data/')) or name == 'czturn001.scsave'}
    expected = {name: digest for name, digest in native_inputs.items()
                if name not in ('commands.txt', 'replay.txt', 'responses.jsonl')}
    require(staged == expected, 'campaign fixture or auxiliary inventory mismatch')


def native_evidence(folder, inputs, army):
    require(folder.resolve().is_relative_to((ref.ROOT / 'local').resolve()), 'expected private campaign run')
    manifest = json.loads((folder / 'manifest.json').read_bytes())
    key = 'army' if army else 'manualPlacement'
    require(manifest['status'] == manifest['repeatability'] == manifest[key] == 'PASS' and
            manifest['runs']['a'] == manifest['runs']['b'], 'expected verified paired native campaign')
    check_inputs(inputs, manifest['inputs'])
    base = folder / ('army-a' if army else 'a')
    hashes = manifest['runs']['a']
    if army:
        hashes = hashes['army']
    for name in ('commands.txt', 'responses.jsonl', 'strategy.jsonl', 'scratch/contacts.jsonl', 'scratch/replay.txt'):
        require(ref.digest(base / name) == hashes[Path(name).name], f'native evidence changed: {name}')
    saves = []
    for line in (base / 'strategy.jsonl').read_bytes().splitlines():
        # The verified native JSONL has already had its clock removed. Require
        # the original raw file to match the verified canonical record.
        save = json.loads((base / f'scratch/strategy/{len(saves)}.json').read_bytes(), object_pairs_hook=unique_fields)
        require(json.dumps(campaign.canonical(save), sort_keys=True).encode() == line, 'changed native save')
        saves.append(save)
    return base, saves, hashes


def verify(build, native, army, out, record):
    require(build.resolve().is_relative_to(ref.PRIVATE.resolve()), 'expected private Windows package')
    require(ref.digest(build / 'SHA256SUMS') == PACKAGE, 'expected Windows campaign artifact 51084632901')
    with tempfile.TemporaryFile(dir=out) as bundle:
        inputs = ref.stage(ref.PRIVATE / '50894730597', bundle, campaign_build=build)
        base, mac, hashes = native_evidence(native, inputs, army)
        orders = (base / 'commands.txt').read_bytes()
        scenario = 'army' if army else 'economy'
        require(hashes['commands.txt'] == ORDER_HASHES[scenario], 'wrong campaign orders')
        docker = ref.docker_client()
        image = subprocess.check_output([*docker, 'image', 'inspect', '--format', '{{.Id}}', ref.IMAGE],
                                        text=True, timeout=15).strip()
        record.update(inputs=inputs, image=image, nativeSHA256=hashes, nativeManifest=ref.digest(native / 'manifest.json'),
                      scenario=scenario, runs={})
        for label in ('a', 'b'):
            folder = out / label
            ref.replay(docker, image, bundle, folder, campaign=(inputs, orders))
            win = unpack(folder)
            outputs = {'replay.txt': base / 'scratch/replay.txt', 'responses.jsonl': base / 'responses.jsonl',
                       'contacts.jsonl': base / 'scratch/contacts.jsonl'}
            record['runs'][label] = {name: ref.digest(folder / name) for name in (*outputs, 'strategy.tar')}
            record['windowsWineEquivalence'] = 'FAIL'
            for name, expected in outputs.items():
                ref.compare(expected, folder / name, folder / (name + '.diff'))
            compare_saves(mac, win)
            record['runs'][label]['checkpoints'] = len(win)
        record.update(status='PASS', windowsWineEquivalence='PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('native', type=Path)
    parser.add_argument('--army', action='store_true', help='compare the post-conquest army/counterattack scenario')
    args = parser.parse_args()
    root = ref.PRIVATE / 'runs'
    root.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='campaign-wine-', dir=root))
    print(out, flush=True)
    record = dict(status='FAIL', windowsWineEquivalence='NOT RUN', gameplayApproval='NOT RUN')
    try:
        verify(args.build, args.native, args.army, out, record)
    except (ref.Blocked, FileNotFoundError) as error:
        record.update(status='BLOCKED', error=str(error))
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, subprocess.SubprocessError) as error:
        record.update(error=str(error))
    finally:
        (out / 'manifest.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
    print(record['status'], record.get('error', 'paired campaign comparison'))
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2}[record['status']]


if __name__ == '__main__':
    raise SystemExit(main())
