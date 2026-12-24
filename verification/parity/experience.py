"""Test the English menu-sound draw hypothesis. Never change the launcher seed."""

import argparse
import io
import json
from pathlib import Path
import subprocess
import tempfile

from .. import reference as ref
from ..trace import require
from . import audit, formation, windows

# Two pointer moves per experiment. Inside one row only the first is an entry.
OUTSIDE = ((380, 456), (380, 503))
ONE = ((640, 456), (640, 458))
TWO = ((640, 456), (640, 503))
CASES = (('direct', True, (), 3), ('outside', True, OUTSIDE, 3), ('one', True, ONE, 4),
         ('two', True, TWO, 5), ('silent-outside', False, OUTSIDE, 0),
         ('silent-one', False, ONE, 0), ('silent-two', False, TWO, 0))
# Reviewed label pixels in their normal and highlighted states, excluding the pulsing lamp.
LOAD = ('5262919d054ad7617dbf9b673b1e8ddacb3bd18a16b8fad5ab7d5f9d9987274b',
        'ef55a484c648ee02da21cd417355381ed7ed87ffc5d26626bbe24bcd6a411e3d')
TUTORIAL = ('25735b757f1874fb5cfe9d3e67797213b8792f83ced45801fb8b19e68a3b94d2',
            '06e912b9233431c3796b6d0d16e8eafbb1048c8fdcbc28b0eb9d0ed753e346e7')
CARDS = ('4 33 land', '5 39 land', '6 43 land', '8 42 land')
FIELD = (0, 0, 1090, 526)


def advanced(draws):
    state = 1  # MSVC default before srand
    for _ in range(draws):
        state = (state * 214013 + 2531011) & 0xffffffff
    return state


def measure(canvas):
    card = canvas.crop(FIELD)
    xp = audit.rgb(card, formation.XP)
    card.paste(0, formation.XP)
    return dict(xp=xp, rest=audit.rgb(card, FIELD))


def check_offsets(predictions):
    for unit in CARDS:
        require(len({cards[unit]['xp'] for cards in predictions.values()}) == 4 and
                len({cards[unit]['rest'] for cards in predictions.values()}) == 1,
                f'expected only XP digits to distinguish offsets: {unit}')


def native(contents, out, seed):
    from PIL import Image

    # Drive the engine directly, with no GUI, real save root or audio devices.
    data = contents / 'Resources'
    folder = out / f'seed-{seed}'
    folder.mkdir()
    (folder / 'slots').mkdir()
    env = dict(SC_RETAIL='1', SC_ENGLISH='1', SC_SAVE_ROOT=str(folder / 'slots'),
               HOME=str(folder), TMPDIR=str(folder), LANG='en_US.UTF-8')
    commands = ('begin', 'accept', 'inspect 445 96', 'next', 'next', 'next')
    run = subprocess.run([contents / 'MacOS/SpellEngine', '--desktop', data / 'opening.scsave',
                          data / 'en', data / 'en', data / 'data', 'battle', str(seed), '1000000', 'original'],
                         input=('\n'.join(commands) + '\n').encode(), cwd=folder, env=env,
                         stdout=subprocess.PIPE, timeout=60, check=True)
    stream = io.BytesIO(run.stdout)
    result = {}
    for i, command in enumerate(commands):
        pixels, ui = None, {}
        while True:
            line = stream.readline()
            if line == b'RGB\n':
                pixels = stream.read(1090 * 652 * 3)
                continue
            row = json.loads(line)
            if 'desktop' not in row:
                break
            ui = row['desktop']
        require(row['ok'] is True, f'rejected {command}')
        if i == 1:
            opening = row['state']
            require(opening['mission'] == 'M01_01A' and opening['turn'] == 1, 'wrong opening')
        if i >= 2:
            unit = CARDS[i-2]
            require(ui.get('panel') == 'inspect' and ui.get('unit') == unit and pixels and
                    row['state'] == opening, 'wrong or state-changing dossier')
            card = Image.frombytes('RGB', audit.SIZE, pixels).crop(FIELD)
            card.save(folder / f'{unit}.png')
            result[unit] = measure(card)
    require(not stream.read(), 'unexpected extra response')
    return result


def capture(out, samples, moves):
    def menu_control(send):
        for i, (x, y) in enumerate(moves):
            frame = send('move', x, y)
            frame.save(out / f'menu-move-{i}.png')
            require(audit.rgb(frame, (550, 443, 730, 469)) == LOAD[x == 640 and y in (456, 458)] and
                    audit.rgb(frame, (550, 490, 730, 516)) == TUTORIAL[x == 640 and y == 503],
                    'unexpected menu highlight')

    cards = {}
    with audit.windows_session(out, english=True, samples=samples, menu_control=menu_control) as (send, _):
        for i, action in enumerate(('tile', 'rshift+', 'rshift-', 'next-card', 'next-card', 'next-card')):
            frame = send(*audit.EVENTS[action][0])
            frame.save(out / f'{i}.png')
            canvas = frame.crop(audit.CANVAS)
            require((audit.measure(canvas)['selection'] == audit.CARD_HUD) == (i >= 2), 'unexpected panel')
            if i >= 2:  # Starts on Rangers and wraps around to Alexander.
                cards[CARDS[i % 4]] = measure(canvas)
    return cards


def verify(contents, out, record):
    record.update(engine=ref.digest(contents / 'MacOS/SpellEngine'), windows=windows.EXE, cases={})
    predictions = {n: native(contents, out, advanced(n)) for n in (0, 3, 4, 5)}
    check_offsets(predictions)
    for name, samples, moves, draws in CASES:
        print(name, flush=True)
        observed = capture(out / name, samples, moves)
        record['cases'][name] = dict(samples=samples, moves=moves, draws=draws, seed=advanced(draws),
                                     predicted=predictions[draws], observed=observed)
        require(observed == predictions[draws], f'{name}: unexpected dossier pixels')
    record.update(status='PASS', menuDrawHypothesis='SUPPORTED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    args = parser.parse_args()
    out = Path(tempfile.mkdtemp(dir=ref.ROOT / 'local', prefix='menu-draws-'))
    print(out, flush=True)
    record = dict(status='FAIL', retailParity='NOT RUN')
    try:
        verify(args.app.resolve() / 'Contents', out, record)
    except (ref.Blocked, FileNotFoundError) as error:
        record.update(status='BLOCKED', error=str(error))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        record.update(error=str(error))
    finally:
        (out / 'report.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
    print(record['status'], record.get('error', 'menu draw hypothesis only'))
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2}[record['status']]


if __name__ == '__main__':
    raise SystemExit(main())
