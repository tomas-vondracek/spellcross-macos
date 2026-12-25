"""Run the same temporal inputs on Reloaded/Wine and windowless AppKit."""

import argparse
import base64
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

from .. import reference as ref
from ..frames import CANVAS, SIZE
from ..trace import require
from . import formation, windows

CATALOG = Path(__file__).with_name('catalog.json')
# Reviewed RGB playfields from Windows. Use (545,45) for 75% to keep the
# animated selection arrow above the crop; compare every playfield pixel.
# Exclude the HUD (the Wine client height varies with window decorations).
MODES = {
    'normal': '0e095f0bba17f6df5e683a2432a8d3b3b4cb19ba6e86b9c324a50a8669dd5bff',
    'group': 'c11e3fd232439cd8cccb65fce3f303c8d910930a2e906a8ccc7a80c55d6fc0f3',
    'box-start': 'cb3cbb5cdce689b9725c5ecb389befbdd09387cbc621c462dadf5623f8bc77f5',
    'marquee': 'f11eaa5441c343f81e136d8a9186464aa5241e990879936e1e6c71fc02ce410c',
    'box-end': '1a047608e9de31f698f2f285a7f2d19f29d6e22fdd813fd728bcaecf83ec34e7',
    'boxed': 'a2d96a14795d6ea21f55a478b0655f8595f474715897e3dec54e4286fbf518fe',
    'dragging': '2fc30bcd48b3ac578785a6802b4ddc91c46adeaf01b31a11c9b02c287e13b3de',
    'cancel-move': '893406ab1cbe973a0426d69bb66984b4eee256d971d8e3f6858f7609f7751711',
    'cancel-end': '1812eba5f44a2c2e23a81ba7a78aec0d90ebf5ac4c9922244a197b1e99da385e',
    'moved': 'eb706ccb32fb6f343d94dfd2812448279d336573a18d1bb8e2735f36096b293a',
    'move': '9dc60996a23eef2c86ee81f1b75166c62f963cbc222ce84d0a0c9e6a10db97cc',
    'attack': 'c4a738113232b9e4f3b2e9d92dff61f2b363e99d729d42686afe660dcbbe6b02',
    'zoom75': 'd7f6f4b932c5d995dd18a6312a01b80f35e902a44a4031f251f1d5fb79fdd236',
    'zoom125': 'ca000c89ee3cb882a2e0bfc8fc1c66ca43e30a3754c519fe574545052b597c26',
    'zoom150': '1f30a6c402609ab83e06372bcb06bacfc0a249df43ee282d87f7f8e55843bbf5',
    'move125': '9f01ade57c1d5de05a33ab15b533325c9d3560237b43bb7e850d656cce602a90',
    'center125': '0c77b2a4c2ac506f91face36d7a97089ce803b122732f8932e8493b6a4ac3503',
    # Visible open terrain with the original hover diamond at (150,100).
    'tile100': '8e1961bb5e51202b44005ea47e387227445a6c132309a915e558b2e1b885ce68',
    'tile125': 'ea1b8ba0605ab2d3f336d37987575af41f6612807e1806c4eda12eec76c580f1',
    'tile150': '1c8e298b18082c256e3bf9f527e3b921277d29e7bf346776694484a049e553e7',
    'tile175': '80ef1a6f1fa745183aaa7843e429d3bc7e7bed03b57acfd7d4e265fc411de584',
    'tile200': '817ef352c9d04a62e78d2fa2083d9419130fb2bfefafe3cb9655767d1cf5cbac',
    'tile250': '5272dff8a5efafcfbc9610352fd3d20d7c54f1978e151dbf5f64953e76d4bf43',
    'tile300': 'c4a0c2b22399afa02696e223c3949f59a9e0019733ecdaad8e38add069348cce',
}
MODES.update({
    'captain': 'b3e97856c30a48e74449292d52ac5a592363400b0dfbb1ebcdb82b180c1ba17d',
    'captain-move': '4ede422ca0dac90602402e43cada828f7565d9b181bf02fd6b5ed81881094110',
    'dossier': '00d45790dd98b2292cb392cb471e81cb7a6c86d918aa76824182a89eb860012f',
    'orc-card': 'd3e6b90aab5a8a4d26183bb714c76658be2299b46fefc1155ef9ee2158cc6630',
})
CARDS = {'dossier': '5 39 land', 'orc-card': '4 33 land'}
# Hovering a unit highlights comparison stats in the selected company's HUD.
CAPTAIN_HUD = ('44e1c2621c906495ef72503eb5cce7bec565f865e13c283f527116c378bde2b6',
               'bd4e741ff03417abf63c76f77047c3fe20e9aec5febde692432f99a8cc0a8cf6')
CARD_HUD = 'b0157665419c4ecd7451054af8a5de82c1451de53094c86ef0049243e70990a3'


def expected_hud(mode, original, *, mac):
    if mode in CARDS:
        return CARD_HUD
    if mode in ('captain', 'captain-move'):
        return CAPTAIN_HUD[int(mac)]
    if mode == 'moved' and not mac:
        return '81f31b42279da1e29ab5c9f2f2571f1edc4b5e5574e4b7076cce38b1da8eb8a4'
    return original


FORMATION_EVENTS = {
    'target': (['move', 640, 365], ['move', 545, 270]),
    'member': (['move', 595, 307], ['move', 500, 212]),
    'release-alt': (['lup', 'late-alt'], ['alt_lup']),
}

# Commands are allowlisted here, never interpreted as shell input from an audit.
EVENTS = {
    'blur-a': (['restore'], ['blur']),
    'captain': (['move', 144, 120], ['move', 49, 25]),
    'rshift+': (['rdown', 'shift'], ['shift_rdown']),
    'rshift-': (['rup', 'shift'], ['shift_rup']),
    'release-shift': (['rup', 'late-shift'], ['shift_rup']),
    'shift-five': (['move', 149, 120], ['shift_rdrag', 54, 25]),
    'shift-six': (['move', 150, 120], ['shift_rdrag', 55, 25]),
    'shift-back': (['move', 144, 120], ['shift_rdrag', 49, 25]),
    'six': (['move', 150, 120], ['rdrag', 55, 25]),
    'back': (['move', 144, 120], ['rdrag', 49, 25]),
    'next-card': (['tap', 'Right'], ['key', '\uf703']),
    'previous-card': (['tap', 'Left'], ['key', '\uf702']),
    'close-card': (['tap', 'Escape'], ['key', '\x1b']),
    'slot1': (['tap', '1'], ['key', '1']),
    'slot2': (['tap', '2'], ['key', '2']),
    'pad1': (['tap', 'KP_1'], ['keypad', '1']),
    'all': (['tap', 'alt+a'], ['altkey', 'a']),
    'leave': (['tap', 'Escape'], ['key', '\x1b']),
    'corner': (['move', 395, 195], ['move', 300, 100]),
    'box': (['move', 215, 105], ['ldrag', 120, 10]),
    'short-box': (['move', 330, 230], ['ldrag', 235, 135]),
    **{'l' + mod + sign: ([kind, mod] if mod else [kind], [mod + '_' + kind if mod else kind])
       for mod in ('', 'ctrl', 'shift') for sign, kind in [('+', 'ldown'), ('-', 'lup')]},
    'field': (['move', 450, 300], ['move', 355, 205]),
    'upper': (['move', 640, 140], ['move', 545, 45]),
    'tile': (['move', 245, 195], ['move', 150, 100]),
    'away': (['move', 640, 410], ['move', 545, 315]),
    'hud': (['move', 780, 675], ['move', 685, 580]),
    'wheel-up': (['wheel', 'up'], ['wheel', 0, 1]),
    'wheel-down': (['wheel', 'down'], ['wheel', 0, -1]),
    'wheel-left': (['wheel', 'left'], ['wheel', 1, 0]),
    'wheel-right': (['wheel', 'right'], ['wheel', -1, 0]),
    'r+': (['rdown'], ['rdown']),
    'hold': (['shot'], ['hold']),
    'drag': (['move', 780, 445], ['rdrag', 685, 350]),
    'r-': (['rup'], ['rup']),
    'space': (['tap', 'space'], ['key', ' ']),
    'shift-space': (['tap', 'Shift_L+space'], ['shiftkey', ' ']),
    **{key + sign: ([kind, key], [kind, key])
       for key in 'ma' for sign, kind in [('+', 'keydown'), ('-', 'keyup')]},
}


def catalog(path=CATALOG):
    spec = json.loads(path.read_text())
    require(spec['mission'] == 'M01_01A' and spec['cases'], 'wrong or empty catalog')
    seen = set()
    formation.expand(spec['formations'])
    for case in spec['cases'] + spec['formations'] + spec['backlog']:
        name = case['id']
        require(name.replace('-', '').isalnum() and name not in seen and case['lines'], 'bad case ID/source')
        seen.add(name)
    for case in spec['cases']:
        held = {}
        if 'groups' in case:
            require(len(case['groups']) == len(case['steps']) and all(n in range(-1, 9) for n in case['groups']),
                    'invalid expected groups')
        for index, (action, mode) in enumerate(case['steps']):
            require(action in EVENTS and mode in MODES, f'unknown step: {action} / {mode}')
            if mode == 'moved':
                require(index == len(case['steps'])-1 and action in ('lshift-', 'lctrl-'), 'unexpected movement')
            if action.endswith('+'):
                require(action[0] not in held, 'duplicate press')
                held[action[0]] = action[:-1]
            elif action.endswith('-'):
                require(held.pop(action[0], None) == action[:-1], 'orphan or mismatched release')
            elif action == 'blur-a':
                require(held == {'a': 'a'}, 'expected only A held before losing focus')
                held.clear()
            elif action == 'release-shift':
                require(held.pop('r', None) == 'r', 'expected plain RMB press')
            elif action in ('hold', 'drag', 'six', 'back', 'shift-five', 'shift-six', 'shift-back'):
                require(held.get('r') == ('rshift' if action.startswith('shift-') else 'r'), 'wrong button gesture')
            elif action in ('box', 'short-box'):
                require('l' in held, 'left button not held')
        require(not held and case['steps'] and case['steps'][-1][1] in ('normal', 'moved'), 'invalid case end')
    return spec


def rgb(image, box):
    return hashlib.sha256(image.crop(box).tobytes()).hexdigest()


def measure(canvas, moved=False):
    require(canvas.size == SIZE and canvas.mode == 'RGB', 'invalid canvas')
    if moved:
        # Only the post-move arrow oscillates; keep the AP bars and sprite.
        canvas = canvas.copy()
        canvas.paste((0, 0, 0), (140, 50, 160, 79))
    field = rgb(canvas, (0, 0, 1090, 526))
    mode = next((name for name, value in MODES.items() if field == value), 'unknown')
    return dict(mode=mode, field=field, selection=rgb(canvas, (235, 555, 438, 643)))


def opening_overlay(frame, box, expected):
    # Wine client heights place centered overlays 0–2 pixels lower.
    # Never shift the tactical field.
    left, top, right, bottom = box
    offsets = (0, 1, 2) if box == (500, 390, 780, 430) else (0, 2)
    return any(rgb(frame, (left, top+dy, right, bottom+dy)) == expected for dy in offsets)


@contextmanager
def windows_session(out, *, english=False, samples=True, menu_control=None, original=False):
    # Wine occasionally makes the client three rows taller. That rescales
    # every dossier. Check only the status-bar border before any test input;
    # retain the rejected start and never retry a comparison or an action.
    border = 'a00b7daa15a46362033033153accdf74f45bd8beeedd75dd7e10a35b741497ee'
    for attempt in range(2):
        with _windows_opening(out, english, samples, menu_control, original) as (send, frame):
            if rgb(frame, (94, 745, 1186, 751)) == border:
                yield send, measure(frame.crop(CANVAS))['selection']
                return
            if attempt or rgb(frame, (94, 748, 1186, 754)) != border:
                raise ref.Blocked('unexpected Wine client height; inspect opening.png')
        out.rename(out.with_name(out.name + '-tall'))


@contextmanager
def _windows_opening(out, english, samples, menu_control, original=False):
    from PIL import Image

    require(english or (samples and menu_control is None), 'menu controls require English')
    reference = 'reference-en' if english else 'reference'
    if original:
        require(english and samples, 'original-mode control requires English with samples')
        reference = 'reference-en-original'
    elif not samples:
        reference = 'reference-en-no-samples'
    env = dict(os.environ, SC_AGENT_SESSION=secrets.token_hex(16))

    def command(*args, timeout=130):
        subprocess.run([ref.ROOT / 'agent.sh', *map(str, args)], check=True, env=env,
                       stdout=subprocess.DEVNULL, timeout=timeout)

    def send(*args):
        if args == ('volley-save',):
            return subprocess.check_output([ref.ROOT/'agent.sh', 'volley-save'], env=env, timeout=15)
        if args:
            command(*args)
        with Image.open(ref.ROOT / 'local/agent/frame.png') as frame:
            require(frame.size == (1280, 800), 'wrong Wine desktop')
            return frame.convert('RGB')

    def opening(frame):
        frame.save(out / 'menu.png')
        # The hovered row pulses. Require stable art and edition-specific rows.
        if english:
            # Continue pulses at y=380..442. Include Start New Game above it.
            require(rgb(frame, (420, 202, 827, 378)) == '4a4c513e334e4e076079fff299a1b37ed0c57862db5e4698a965ea94a7d48214' and
                    rgb(frame, (470, 445, 789, 656)) == '0e9bf6c4c05894830a62090c6ccee4d7780ee64af75e75a791da34d7708bcf39',
                    'English New Game not visible')
            briefing = '14413437b526d49f33ad9b99ca5ceb24230b96d2acdd39ac1b2d4fb93ae11a9b'
        else:
            require(rgb(frame, (420, 202, 827, 382)) == 'd44e3fbd06de70ceaaf7e8025b023674816376d081fdea9e90b374f9366f6427' and
                    rgb(frame, (475, 445, 792, 633)) == 'f9b11afb35bc5a08385697c2bacb27a857074bb227763a73ec8272bf5392ea76',
                    'Czech New Game not visible')
            briefing = '1cc7b13d3a36c600c67ce87c237b97b6f74b0ace06efb79145c3f41da8c31016'
        if menu_control is not None:
            menu_control(send)
        frame = send('click', 640, 365 if english else 410)
        deadline, skipped, acknowledged = time.monotonic() + 55, False, False
        while time.monotonic() < deadline:
            if acknowledged and measure(frame.crop(CANVAS))['field'] == (formation.FIELDS['empty'] if english else MODES['normal']):
                return frame
            if not acknowledged and opening_overlay(frame, (500, 390, 780, 430), briefing):
                frame.save(out / 'briefing.png')
                acknowledged = True
                frame = send('click', 640, 410)
            elif not skipped and not acknowledged and opening_overlay(
                    frame, (310, 209, 970, 219), '6acb076009c6bff602790866b618f8cbd46e09709b21180b596f8bd6f8445dee'):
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
    try:
        command(reference, timeout=210)
    except subprocess.TimeoutExpired:
        # SIGKILL bypasses the shell's EXIT trap. The session label prevents
        # stopping a preexisting or replacement desktop, even in this checkout.
        try:
            command('stop', timeout=15)
        except subprocess.CalledProcessError:
            pass  # No matching container was created or remains.
        raise
    try:
        frame = opening(send())
        frame.save(out / 'opening.png')
        yield send, frame
    finally:
        command('stop', timeout=15)


def windows_run(out, cases):
    # A real move consumes AP. Give each such case its own fresh battle.
    # Wine may change the client height on restore. Exercise focus last so
    # that subsequent dossiers cannot inherit a different aspect ratio.
    idle = [c for c in cases if c['steps'][-1][1] == 'normal']
    windows_batch(out, sorted(idle, key=lambda c: c['id'] == 'focus-recovery'))
    for case in cases:
        if case['steps'][-1][1] == 'moved':
            windows_batch(out / case['id'], [case])


def windows_batch(out, cases):
    with windows_session(out) as (send, hud):
        for case in cases:
            hud_offset = 0
            frame = send('move', 640, 410)
            require(measure(frame.crop(CANVAS))['mode'] == 'normal', 'wrong case entry')
            for i, (action, expected) in enumerate(case['steps']):
                if action == 'hold':
                    time.sleep(.5)
                if action == 'blur-a':
                    # Observe the empty Wine desktop both before and after the
                    # missing key-up. Compare the field only once restored.
                    for args in [('minimize',), ('keyup', 'a')]:
                        hidden = send(*args)
                        hidden.save(out / f'{case["id"]}-{args[0]}.png')
                        require(hidden.getbbox() is None, 'Wine window still visible during focus loss')
                frame = send(*EVENTS[action][0])
                frame.save(out / f'{case["id"]}-{i}.png')
                observed = measure(frame.crop(CANVAS), expected == 'moved')
                if action == 'blur-a' and observed['selection'] != hud:
                    # Wine can reclaim the 20-row status bar after restoring.
                    # Require the exact same 203x88 HUD, not a second baseline.
                    hud_offset = 20
                if hud_offset:
                    observed.update(hudOffset=hud_offset, selection=rgb(frame, (330, 670, 533, 758)))
                case['windows'].append(observed)
                selection = expected_hud(expected, hud, mac=False)
                require(observed['mode'] == expected and observed['selection'] == selection,
                        f'{case["id"]} step {i} {action}: reference {observed}, expected {expected}')


def mac_probe(app, cwd, steps, *, edition=None, samples=True):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    launcher = exe.read_bytes()
    require(b'--ui-probe\0' in launcher, 'launcher lacks offscreen probe')
    env = {}
    if edition:
        require(b'SC_TEST_EDITION' in launcher and (Path(cwd) / '.disposable').is_file(),
                'edition probe requires isolated slots')
        env.update(SC_TEST_SLOT_ROOT=str(Path(cwd).resolve()), SC_RETAIL='1', SC_TEST_EDITION=edition)
        if not samples:
            require(b'SC_TEST_NO_SAMPLES' in launcher, 'launcher lacks no-sample control')
            env['SC_TEST_NO_SAMPLES'] = '1'
    data = ''.join(json.dumps(step) + '\n' for step in steps)
    run = subprocess.run([exe, '--ui-probe'], input=data.encode(), stdout=subprocess.PIPE,
                         env=env, cwd=cwd, timeout=90, check=True)
    lines = run.stdout.splitlines()
    require(len(lines) == len(steps), 'incomplete probe')
    return [json.loads(line) for line in lines]


def mac_frames(app, out, name, inputs, *, english=False, menu_moves=(), samples=True, retail=False):
    from PIL import Image

    # Align the centered fixture with the New Game camera (400,1100).
    events = [['pan', 396, 197], ['move', 545, 315]]
    if english or retail:
        events[:0] = [['move', x-95, y-95] for x, y in menu_moves] + [
            ['click', 525, 265 if english else 312], ['key', '\r']]
    start = len(events)
    pointer = [545, 315]
    for event in inputs:
        if event[0] in ('move', 'rdrag', 'shift_rdrag', 'ldrag'):
            pointer = event[1:]
        if len(event) == 1 and event[0].endswith(('rdown', 'rup', 'ldown', 'lup')):
            event = [event[0], *pointer]
        events.append(event)
    steps = [dict(events=[event], capture=1) for event in events]
    with tempfile.TemporaryDirectory(dir=out) as cwd:
        (Path(cwd) / '.disposable').touch()
        rows = mac_probe(app, cwd, steps, edition='en' if english else 'cz' if retail else None, samples=samples)
    for i, row in enumerate(rows, -start):
        png = base64.b64decode(row.pop('png'), validate=True)
        (out / f'{name}-{i}.png').write_bytes(png)
        with Image.open(io.BytesIO(png)) as image:
            require(image.size == (1090, 696), 'wrong Mac view')
            yield i, row, image.convert('RGB').crop((0, 0, *SIZE))


def mac_run(app, out, case):
    inputs = [EVENTS[action][1] for action, _ in case['steps']]
    for i, row, canvas in mac_frames(app, out, case['id'], inputs):
        current = measure(canvas, i >= 0 and case['steps'][i][1] == 'moved')
        if i == -2:
            state, hud = row['state'], current['selection']
            require(state['phase'] == 'player' and state['mission'] == 'M01_01A' and state['turn'] == 1 and
                    any(u.get('selected') and u['ap'] == 71 and (u['x'], u['y']) == (5, 39)
                        for u in state['units']), 'wrong fixture')
        orders = [r['order'] for r in row['responses']]
        ui = row['responses'][-1]['ui'] if orders else {}
        now = row['state']
        units = now.get('units', [])
        group = now.get('group', 0)
        members = [[u['x'], u['y']] for u in units if u.get('member')]
        selected = [[u['x'], u['y'], u['ap']] for u in units if u.get('selected')]
        public = dict(now)
        if group:
            # Only group membership and the corresponding legal commands may change.
            legal = {'member 5 39 land', 'focus 5 39 land', 'end_turn'}
            if members:
                legal.update(f'{verb} {x} {y}' for x, y, sight, *_ in state['tiles'] if sight == 2
                             for verb in ('group_move', 'reserve_move'))
            public.pop('group')
            public['units'] = [{k: v for k, v in u.items() if k != 'member'} for u in units]
            if sorted(now['actions']) == sorted(legal):
                public['actions'] = state['actions']
        current.update(orders=orders, cursor=row['cursor'], action=ui.get('action'), zoom=ui.get('zoom'),
                       group=group, members=members, selected=selected, accepted=all(r['ok'] for r in row['responses']),
                       sameTurn=all(now.get(k) == state[k] for k in ('phase', 'mission', 'turn')),
                       overlay=ui.get('overlay'), unit=ui.get('unit'),
                       unchanged=public == state and current['selection'] == expected_hud(current['mode'], hud, mac=True))
        if i < 0:
            require(matches(current, 'normal') and orders and orders[0] == ('pan 396 197' if i == -2 else 'hover 545 315'),
                    f'wrong Mac entry: {current}')
        else:
            case['mac'].append(current)


def formation_run(app, out, case, paired):
    name = case['id']
    events = EVENTS | FORMATION_EVENTS
    if paired:
        folder = out / 'windows' / name
        with windows_session(folder, english=True) as (send, _):
            for i, (action, mode) in enumerate(case['steps']):
                frame = send(*events[action][0])
                expected = formation.FIELDS[mode]
                observed = formation.measure(frame.crop(CANVAS), mode, rgb)
                if action in ('l-', 'release-alt'):
                    deadline = time.monotonic() + 15
                    while observed['field'] != expected and time.monotonic() < deadline:
                        frame = send('shot')
                        observed = formation.measure(frame.crop(CANVAS), mode, rgb)
                frame.save(folder / f'{name}-{i}.png')
                case['windows'].append(observed)
                require(observed['field'] == expected and observed['selection'] == formation.hud(mode, mac=False),
                        f'{name} step {i}: unexpected Windows {mode} field or HUD')
    inputs = [events[action][1] for action, _ in case['steps']]
    for i, row, canvas in mac_frames(app, out / 'mac', name, inputs, english=True):
        if i < 0:
            setup = [['click 525 265'], ['accept', 'hover 525 265'], ['pan 396 197', 'hover 525 265'], ['hover 545 315']]
            require([r['order'] for r in row['responses']] == setup[i] and all(r['ok'] for r in row['responses']) and
                    row['state']['phase'] == ('message' if i == -4 else 'player'), 'English setup rejected')
            if i == -1:
                previous = row['state']
                require(formation.state_matches(previous, 'opening', name) and
                        measure(canvas)['field'] == formation.FIELDS['empty'], 'wrong English opening')
            continue
        action, mode = case['steps'][i]
        observed = formation.measure(canvas, mode, rgb)
        observed.update(formation.observe(row, previous, action, mode, name))
        case['mac'].append(observed)
        previous = row['state']
    return formation.compare(case, paired)


def matches(observed, expected):
    if expected == 'moved':
        return (observed['mode'] == expected and observed['accepted'] and observed['sameTurn'] and
                observed['selected'] == [[6, 43, 47]] and observed['cursor'] == 'select' and
                observed['action'] == 'select 6 43 land' and observed['orders'][-1:] == ['hover 150 100'])
    if expected in CARDS and (observed['overlay'] != 'inspect' or observed['unit'] != CARDS[expected]):
        return False
    if expected.startswith('tile') and not (
            observed['cursor'] == 'move' and observed['action'] == 'move 6 43' and
            observed['zoom'] == int(expected[4:]) and observed['orders'][-1:] == ['hover 150 100']):
        return False
    return observed['mode'] == expected and observed['accepted'] and observed['unchanged']


def compare(case, paired):
    count = len(case['steps'])
    require(count and len(case['mac']) == count and (not paired or len(case['windows']) == count),
            'incomplete observations')
    held = set()
    pointer = [545, 315]
    groups = case.get('groups', [0]*count)
    for i, (action, expected) in enumerate(case['steps']):
        mac = case['mac'][i]
        required = []
        event = EVENTS[action][1]
        if event[0] in ('move', 'rdrag', 'shift_rdrag', 'ldrag'):
            pointer = event[1:]
        elif action == 'blur-a':
            held.clear()
            required = ['cancel_ranges']
        elif action in ('rshift+', 'rshift-', 'release-shift'):
            if action == 'release-shift':
                held.remove('r')
                required.append('held 000')
            if expected in CARDS:
                required.append(f'inspect {pointer[0]} {pointer[1]}')
        elif action in ('next-card', 'previous-card', 'close-card'):
            required = [{'next-card': 'next', 'previous-card': 'previous', 'close-card': 'dismiss'}[action]]
        elif action in ('slot1', 'pad1', 'slot2', 'leave', 'all'):
            required = ['group_all' if action == 'all' else 'group ' + ('0' if action == 'leave' else action[-1])]
        elif event[0].endswith(('ldown', 'lup')):
            if expected == 'box-end':
                required = ['box 300 100 120 10']
            elif expected == 'moved':
                required = ['click 150 100']
        elif event[0] == 'wheel' and event[2]:
            required = [f'wheel {pointer[0]} {pointer[1]} {event[2]}']
        elif action.endswith(('+', '-')) and not groups[i]:
            if action.endswith('+'):
                held.add(action[0])
            else:
                held.remove(action[0])
            required = ['held ' + ''.join('1' if key in held else '0' for key in 'rma')]
        elif action == 'space':
            required = ['range']
        actual = [order for order in mac['orders'] if not order.startswith('hover ')]
        members = [[5, 39]] if expected in ('group', 'boxed', 'box-end') else []
        selection = mac.get('group', 0) == groups[i] and mac.get('members', []) == members
        if event[0].endswith('ldown'):
            result = mac['mode'] == expected and mac['unchanged'] and not mac['orders']
        else:
            result = matches(mac, expected)
        if not selection or actual != required or not result or (paired and mac['field'] != case['windows'][i]['field']):
            case['firstDifference'] = dict(index=i, input=action, expected=expected, observed=mac['mode'],
                                           expectedOrders=required, actualOrders=actual,
                                           expectedGroup=groups[i], expectedMembers=members)
            return 'DIFFERENT'
    return 'MATCH' if paired else 'MAC PASS'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--wine', action='store_true', help='also drive a fresh pinned Windows reference')
    parser.add_argument('--english', action='store_true', help='run English New Game formation cases instead')
    args = parser.parse_args()
    spec = catalog()
    formations = spec.pop('formations')
    if args.english:
        spec.update(cases=formations, formationSHA256=ref.digest(Path(formation.__file__)))
    spec['edition'] = 'en' if args.english else 'cz'
    out = Path(tempfile.mkdtemp(dir=ref.ROOT / 'local', prefix='parity-'))
    print(out, flush=True)
    mac = args.app / 'Contents/MacOS'
    spec.update(source=windows.SOURCE, executable=windows.EXE, paired=args.wine, status='BLOCKED',
                catalogSHA256=ref.digest(CATALOG), verifierSHA256=ref.digest(Path(__file__)))
    for case in spec['cases']:
        case.update(status='UNVERIFIED', mac=[], windows=[])
    try:
        spec.update(launcher=ref.digest(mac / 'Spellcross'), engine=ref.digest(mac / 'SpellEngine'))
        resources = args.app / 'Contents/Resources'
        if args.english:
            retail = json.loads((ref.ROOT / 'native/mac/retail.json').read_text())['en']
            spec['retail'] = {file: ref.digest(resources / 'en' / file) for file in ref.EN_RETAIL}
            require(spec['retail'] == {file: entry['sha256'] for file, entry in retail.items()}, 'wrong English data')
            if args.wine:
                (out / 'windows').mkdir()
        else:
            require(ref.digest(resources / 'opening.scsave') == '23b1a12518a533b26f4c411ee41b417a3a9660ae5a16a121dc58d80f4924f291',
                    'wrong Mac opening fixture')
            if args.wine:
                windows_run(out / 'windows', spec['cases'])
        (out / 'mac').mkdir()
        for case in spec['cases']:
            if args.english:
                case['status'] = formation_run(args.app, out, case, args.wine)
                print('Dossier experience:', case['experience'], flush=True)
            else:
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
