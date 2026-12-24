"""Prepare a source-only audit packet, or validate a local analyst's draft."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from .. import reference as ref
from ..trace import require
from .windows import SOURCE

# Focus on one interaction family. Never include player archives, saves, expected
# captures or game traces in the analyst's context.
FAMILIES = {
    'range': ['tactical_range_input.h'],
    'wheel': ['tactical_zoom.h'],
    'selection': ['tactical_box_selection.h', 'tactical/map_selection.cpp'],
    'formation': ['tactical/map_selection.cpp', 'map.cpp'],
    'contact': ['tactical/map_selection.cpp', 'tactical/map_tick.cpp', 'tactical/map_reaction_fire.cpp',
                'tactical_reaction_fire_rules.h', 'map.cpp'],
    'inspection': ['tactical_box_selection.h', 'main.cpp', 'application/main_mission_flow.cpp',
                   'forms/tactical_unit_info.h'],
}
FIELDS = {'id', 'windows_handler', 'windows_line', 'mac_handler', 'expected', 'suspected_difference'}


def prepare(family):
    folder = Path(tempfile.mkdtemp(dir=ref.ROOT / 'local', prefix=f'audit-{family}-'))
    files = {}
    for name in ['application/main_tactical_input.cpp', *FAMILIES[family]]:
        data = subprocess.check_output(['git', '-C', ref.ENGINE, 'show',
                                        f'{SOURCE}:spellcross-remaster-main/source/{name}'])
        files['windows-' + Path(name).name] = data
    extra = ('dossier.h', 'overlays.h') if family == 'inspection' else ()
    for name in ('Spellcross.m', 'desktop.cpp', 'ui_probe.h', *extra):
        files['mac-' + name] = (ref.ROOT / 'native/mac' / name).read_bytes()
    if family in ('formation', 'contact'):
        files['mac-player.cpp'] = (ref.ROOT / 'native/player.cpp').read_bytes()
    if family == 'contact':
        files['mac-slots.h'] = (ref.ROOT / 'native/mac/slots.h').read_bytes()
        files['mac-tactical_replay.cpp'] = (ref.ENGINE / 'source/tactical_replay.cpp').read_bytes()
    for name, data in files.items():
        (folder / name).write_bytes(data)
    record = dict(family=family, windows=SOURCE, files={name: ref.digest(folder/name) for name in files})
    (folder / 'inputs.json').write_text(json.dumps(record, indent=2) + '\n')
    (folder / 'task.txt').write_text(
        f'Audit {family} interactions only. Read these sources in this directory: {", ".join(files)}. '
        'Compare Windows handlers and policies to the Mac application. Look for modifiers, priority, '
        'holds, releases, cancellations, blocked contexts and unintended orders. Use only source '
        'evidence. Do not execute code or claim runtime results. Write only audit.json, a JSON array '
        'of at most 12 findings. Each has nonempty string fields id (lowercase slug), windows_handler, '
        'windows_line (filename and lines), mac_handler, expected, suspected_difference, and sequence '
        '(array of strings: setup, actions, intermediate assertions and final invariants). Stop.\n')
    return folder


def validate(rows):
    require(isinstance(rows, list) and len(rows) <= 12, 'expected up to 12 findings')
    seen = set()
    for row in rows:
        require(isinstance(row, dict) and set(row) == FIELDS | {'sequence'}, 'wrong finding fields')
        steps = row['sequence']
        require(isinstance(steps, list) and 1 <= len(steps) <= 32, 'missing or excessive steps')
        require(all(isinstance(x, str) and x.strip() and len(x) <= 2048 for x in
                    [*(row[k] for k in FIELDS), *steps]), 'invalid text')
        name = row['id']
        require(re.fullmatch('[a-z0-9-]{1,80}', name) and name not in seen, 'invalid or duplicate ID')
        seen.add(name)


def review(folder):
    require(folder.resolve().is_relative_to((ref.ROOT / 'local').resolve()), 'use a private draft folder')
    record = json.loads((folder / 'inputs.json').read_text())
    require(record['windows'] == SOURCE and record['family'] in FAMILIES, 'wrong reference')
    for name, digest in record['files'].items():
        require(Path(name).name == name and ref.digest(folder/name) == digest, f'changed input: {name}')
    rows = json.loads((folder / 'audit.json').read_text())
    validate(rows)
    for row in rows:
        print('UNVERIFIED', row['id'])
    print(len(rows), 'draft findings; review sources and reproduce before changing the catalog')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare', choices=FAMILIES)
    mode.add_argument('--review', type=Path)
    args = parser.parse_args()
    if args.review:
        review(args.review)
    else:
        print(prepare(args.prepare))
