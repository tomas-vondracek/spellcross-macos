"""Send canvas clicks through the packaged app, without opening a desktop window."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

VIEWS = ('observe', 'click -1 0', 'pan 120 30', 'zoom_in', 'zoom_out', 'center',
         'range', 'range', 'range')
COMMANDS = VIEWS + ('click 445 96', 'click 545 216', 'click 837 580')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def has_unit(state, side, **match):
    return any(u['side'] == side and all(u.get(k) == v for k, v in match.items())
               for u in state['units'])


def check(app):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    with tempfile.TemporaryDirectory(prefix='Spellcross probe ') as cwd:
        run = subprocess.run([exe, '--probe'], cwd=cwd, timeout=45, check=True,
                             input=('\n'.join(COMMANDS) + '\n').encode(), stdout=subprocess.PIPE)
    replies = [json.loads(line) for line in run.stdout.splitlines()]
    require(len(replies) == len(COMMANDS), 'wrong response count')
    for i, reply in enumerate(replies):
        require(reply['ok'] is (i != 1), f'unexpected result for {COMMANDS[i]}')
        require((reply['frames'] > 0) == (i != 1), f'missing or unexpected frame: {COMMANDS[i]}')
        require(reply['openingPixels'] is (i in (0, 1, 5, len(VIEWS) - 1)), f'wrong rendered view: {COMMANDS[i]}')
        state = reply['state']
        require((state['phase'], state['mission'], state['turn']) == ('player', 'M01_01A', 2 if i == len(COMMANDS) - 1 else 1),
                f'wrong mission or turn after {COMMANDS[i]}')
    base, *views, attack, move, end = [reply['state'] for reply in replies]
    require(has_unit(base, 'friendly', selected=True, x=5, y=39, ap=71) and
            has_unit(base, 'enemy', x=4, y=33, men=100), 'initial units changed')
    require(all(view == base for view in views), 'view-only input changed the game')
    require(has_unit(attack, 'friendly', selected=True, x=5, y=39, ap=54) and
            has_unit(attack, 'enemy', x=4, y=33, men=74), 'attack mismatch')
    require(has_unit(move, 'friendly', selected=True, x=5, y=37, ap=44), 'move mismatch')
    require(has_unit(end, 'friendly', selected=True, x=5, y=37, ap=71), 'enemy turn mismatch')
    print('PASS: packaged opening, camera, attack, movement and HUD end turn')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
