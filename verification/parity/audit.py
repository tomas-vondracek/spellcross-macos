"""Run the same temporal inputs on Reloaded/Wine and windowless AppKit."""

import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from .. import reference as ref
from ..frames import CANVAS, SIZE
from ..trace import require
from . import windows

CATALOG = Path(__file__).with_name('catalog.json')
# Reviewed RGB playfields from the idle, held RMB and held A Windows frames.
# Exclude the HUD (the Wine client height varies with window decorations).
MODES = {
    'normal': '0e095f0bba17f6df5e683a2432a8d3b3b4cb19ba6e86b9c324a50a8669dd5bff',
    'move': '9dc60996a23eef2c86ee81f1b75166c62f963cbc222ce84d0a0c9e6a10db97cc',
    'attack': 'c4a738113232b9e4f3b2e9d92dff61f2b363e99d729d42686afe660dcbbe6b02',
}
# Commands are allowlisted here, never interpreted as shell input from an audit.
EVENTS = {
    'r+': (['rdown'], ['rdown', 545, 315]),
    'hold': (['shot'], ['hold']),
    'drag': (['move', 780, 445], ['rdrag', 685, 350]),
    'r-': (['rup'], ['rup', 545, 315]),
    'space': (['tap', 'space'], ['key', ' ']),
    'shift-space': (['tap', 'Shift_L+space'], ['shiftkey', ' ']),
    **{key + sign: ([kind, key], [kind, key])
       for key in 'ma' for sign, kind in [('+', 'keydown'), ('-', 'keyup')]},
}


def catalog(path=CATALOG):
    spec = json.loads(path.read_text())
    require(spec['mission'] == 'M01_01A' and spec['cases'], 'wrong or empty catalog')
    seen = set()
    for case in spec['cases'] + spec['backlog']:
        name = case['id']
        require(name.replace('-', '').isalnum() and name not in seen and case['lines'], 'bad case ID/source')
        seen.add(name)
    for case in spec['cases']:
        held = set()
        for action, mode in case['steps']:
            require(action in EVENTS and mode in MODES, f'unknown step: {action} / {mode}')
            if action.endswith('+'):
                require(action[0] not in held, 'duplicate press')
                held.add(action[0])
            elif action.endswith('-'):
                require(action[0] in held, 'orphan release')
                held.remove(action[0])
            elif action in ('hold', 'drag'):
                require('r' in held, 'button not held')
        require(not held and case['steps'] and case['steps'][-1][1] == 'normal', 'case must restore normal')
    return spec


def rgb(image, box):
    return hashlib.sha256(image.crop(box).tobytes()).hexdigest()


def measure(canvas):
    require(canvas.size == SIZE and canvas.mode == 'RGB', 'invalid canvas')
    field = rgb(canvas, (0, 0, 1090, 526))
    mode = next((name for name, value in MODES.items() if field == value), 'unknown')
    return dict(mode=mode, field=field, selection=rgb(canvas, (235, 555, 438, 643)))


def windows_run(out, cases):
    from PIL import Image

    def command(*args):
        subprocess.run([ref.ROOT / 'agent.sh', *map(str, args)], check=True, stdout=subprocess.DEVNULL, timeout=130)

    def send(*args):
        if args:
            command(*args)
        with Image.open(ref.ROOT / 'local/agent/frame.png') as frame:
            require(frame.size == (1280, 800), 'wrong Wine desktop')
            return frame.convert('RGB')

    def opening(frame):
        frame.save(out / 'menu.png')
        # The hovered New Game row pulses. Require the logo and other Czech rows.
        require(rgb(frame, (420, 202, 827, 382)) == 'd44e3fbd06de70ceaaf7e8025b023674816376d081fdea9e90b374f9366f6427' and
                rgb(frame, (475, 445, 792, 633)) == 'f9b11afb35bc5a08385697c2bacb27a857074bb227763a73ec8272bf5392ea76',
                'Czech New Game not visible')
        frame = send('click', 640, 410)
        deadline, skipped, acknowledged = time.monotonic() + 55, False, False
        while time.monotonic() < deadline:
            if acknowledged and measure(frame.crop(CANVAS))['mode'] == 'normal':
                return frame
            if not acknowledged and rgb(frame, (500, 390, 780, 430)) == '1cc7b13d3a36c600c67ce87c237b97b6f74b0ace06efb79145c3f41da8c31016':
                frame.save(out / 'briefing.png')
                acknowledged = True
                frame = send('click', 640, 410)
            elif not skipped and not acknowledged and rgb(frame, (310, 209, 970, 219)) == '6acb076009c6bff602790866b618f8cbd46e09709b21180b596f8bd6f8445dee':
                skipped = True
                frame = send('key', 'Escape')
            else:
                time.sleep(.5)
                frame = send('shot')
        frame.save(out / 'blocked.png')
        raise ref.Blocked('unrecognized film, briefing or opening; inspect blocked.png')

    out.mkdir()
    # A failed start already cleans up its own container. Never stop a session
    # which was running before our start attempt.
    command('reference')
    try:
        frame = opening(send())
        hud = measure(frame.crop(CANVAS))['selection']
        frame.save(out / 'opening.png')
        for case in cases:
            frame = send('move', 640, 410)
            require(measure(frame.crop(CANVAS))['mode'] == 'normal', 'wrong case entry')
            for i, (action, expected) in enumerate(case['steps']):
                if action == 'hold':
                    time.sleep(.5)
                frame = send(*EVENTS[action][0])
                frame.save(out / f'{case["id"]}-{i}.png')
                observed = measure(frame.crop(CANVAS))
                case['windows'].append(observed)
                require(observed['mode'] == expected and observed['selection'] == hud,
                        f'{case["id"]} step {i} {action}: reference {observed}, expected {expected}')
    finally:
        subprocess.run([ref.ROOT / 'agent.sh', 'stop'], check=True, timeout=15, stdout=subprocess.DEVNULL)


def mac_run(app, out, case):
    from PIL import Image

    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    require(b'--ui-probe\0' in exe.read_bytes(), 'launcher lacks offscreen probe')
    # Align the centered fixture with the New Game camera (400,1100).
    events = [[['pan', 396, 197]], [['move', 545, 315]]]
    pointer = [545, 315]
    for action, _ in case['steps']:
        event = EVENTS[action][1]
        if action == 'drag':
            pointer = event[1:]
        if action in ('r+', 'r-'):
            event = [event[0], *pointer]
        events.append([event])
    data = ''.join(json.dumps(dict(events=row, capture=1)) + '\n' for row in events)
    with tempfile.TemporaryDirectory(dir=out) as cwd:
        run = subprocess.run([exe, '--ui-probe'], input=data.encode(), stdout=subprocess.PIPE,
                             env={}, cwd=cwd, timeout=60, check=True)
    lines = run.stdout.splitlines()
    require(len(lines) == len(events), 'incomplete probe')
    for i, line in enumerate(lines, -2):
        row = json.loads(line)
        png = base64.b64decode(row.pop('png'), validate=True)
        (out / f'{case["id"]}-{i}.png').write_bytes(png)
        with Image.open(io.BytesIO(png)) as image:
            require(image.size == (1090, 696), 'wrong Mac view')
            current = measure(image.convert('RGB').crop((0, 0, *SIZE)))
        if i == -2:
            state, hud = row['state'], current['selection']
            require(state['phase'] == 'player' and state['mission'] == 'M01_01A' and state['turn'] == 1 and
                    any(u.get('selected') and u['ap'] == 71 and (u['x'], u['y']) == (5, 39)
                        for u in state['units']), 'wrong fixture')
        orders = [r['order'] for r in row['responses']]
        current.update(orders=orders, cursor=row['cursor'],
                       accepted=all(r['ok'] for r in row['responses']), unchanged=row['state'] == state and
                       current['selection'] == hud)
        if i < 0:
            require(matches(current, 'normal') and orders and orders[0] == ('pan 396 197' if i == -2 else 'hover 545 315'),
                    f'wrong Mac entry: {current}')
        else:
            case['mac'].append(current)


def matches(observed, expected):
    return observed['mode'] == expected and observed['accepted'] and observed['unchanged']


def compare(case, paired):
    count = len(case['steps'])
    require(count and len(case['mac']) == count and (not paired or len(case['windows']) == count),
            'incomplete observations')
    held = set()
    for i, (action, expected) in enumerate(case['steps']):
        mac = case['mac'][i]
        required = []
        if action.endswith(('+', '-')):
            if action.endswith('+'):
                held.add(action[0])
            else:
                held.remove(action[0])
            required = ['held ' + ''.join('1' if key in held else '0' for key in 'rma')]
        elif action == 'space':
            required = ['range']
        actual = [order for order in mac['orders'] if not order.startswith('hover ')]
        if actual != required or not matches(mac, expected) or (paired and mac['field'] != case['windows'][i]['field']):
            case['firstDifference'] = dict(index=i, input=action, expected=expected, observed=mac['mode'],
                                           expectedOrders=required, actualOrders=actual)
            return 'DIFFERENT'
    return 'MATCH' if paired else 'MAC PASS'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--wine', action='store_true', help='also drive a fresh pinned Windows reference')
    args = parser.parse_args()
    spec = catalog()
    out = Path(tempfile.mkdtemp(dir=ref.ROOT / 'local', prefix='parity-'))
    print(out, flush=True)
    mac = args.app / 'Contents/MacOS'
    spec.update(source=windows.SOURCE, executable=windows.EXE, paired=args.wine, status='BLOCKED',
                catalogSHA256=ref.digest(CATALOG), verifierSHA256=ref.digest(Path(__file__)))
    for case in spec['cases']:
        case.update(status='UNVERIFIED', mac=[], windows=[])
    try:
        spec.update(launcher=ref.digest(mac / 'Spellcross'), engine=ref.digest(mac / 'SpellEngine'))
        fixture = args.app / 'Contents/Resources/opening.scsave'
        require(ref.digest(fixture) == '23b1a12518a533b26f4c411ee41b417a3a9660ae5a16a121dc58d80f4924f291',
                'wrong Mac opening fixture')
        if args.wine:
            windows_run(out / 'windows', spec['cases'])
        (out / 'mac').mkdir()
        for case in spec['cases']:
            mac_run(args.app, out / 'mac', case)
            case['status'] = compare(case, args.wine)
            print(case['status'], case['id'], flush=True)
        spec['status'] = 'FAIL' if any(c['status'] == 'DIFFERENT' for c in spec['cases']) else 'PASS'
    except (ref.Blocked, OSError, subprocess.SubprocessError, ImportError, ValueError) as err:
        spec['error'] = str(err)
        print(err, file=sys.stderr)
    finally:
        (out / 'report.json').write_text(json.dumps(spec, indent=2) + '\n')
    print(spec['status'], 'paired' if args.wine else 'Mac only', '·', len(spec['backlog']), 'unverified')
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2}[spec['status']]


if __name__ == '__main__':
    sys.exit(main())
