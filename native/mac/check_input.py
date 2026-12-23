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


def probe(app, commands):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    with tempfile.TemporaryDirectory(prefix='Spellcross probe ') as cwd:
        run = subprocess.run([exe, '--probe'], cwd=cwd, timeout=45, check=True,
                             input=('\n'.join(commands) + '\n').encode(), stdout=subprocess.PIPE)
    replies = [json.loads(line) for line in run.stdout.splitlines()]
    require(len(replies) == len(commands), 'wrong response count')
    return replies


def check_controls(app):
    # (command, expected panel, cursor, original pixels, accepted)
    cases = (
        ('observe', None, None, True, True),
        ('hover 445 96', 'hover', 'attack', False, True),
        ('inspect 445 96', 'inspect', 'attack', False, True),
        ('end_turn', None, None, False, False),
        ('next', 'inspect', 'pointer', False, True),
        ('dismiss', 'dismiss', 'pointer', True, True),
        ('inspect 445 60', 'inspect', 'info', False, True),
        ('dismiss', 'dismiss', 'pointer', True, True),
        ('hover 545 275', 'hover', 'select', False, True),
        ('hover 545 216', 'hover', 'move', False, True), # original tile diamond
        ('hover 8 8', 'hover', 'pointer', True, True),
        ('inspect 8 8', None, None, True, False),
        ('hover 775 624', 'hover', 'button', True, True),
        ('click 775 624', 'settings', 'button', False, True),
        ('end_turn', None, None, False, False),
        ('dismiss', 'dismiss', 'pointer', True, True),
        ('display 10 0 0', 'display', 'pointer', False, True),
        ('display 21 1 1', None, None, False, False),
        ('display 13 1 1', 'display', 'pointer', True, True),
        ('click 730 624', 'info', 'pointer', True, True),
        ('click 775 580', 'roster', 'button', False, True),
        ('click 545 290', 'focus', 'pointer', True, True),
        ('focus 5 39 land', None, None, True, True),
        ('click 685 624', None, None, False, True),
        ('click 685 624', None, None, True, True),
        ('click 730 580', None, None, False, True),
        ('click 730 580', None, None, True, True),
        ('click 837 624', 'leave', 'button', False, True),
        ('dismiss', 'dismiss', 'pointer', True, True),
        ('click 685 580', 'map', 'pointer', False, True),
        ('end_turn', None, None, False, False),
        ('dismiss', 'back', 'pointer', True, True),
        ('map', 'map', 'pointer', False, True),
        ('click 540 310', 'back', 'pointer', False, True),
        ('center', None, None, True, True),
    )
    replies = probe(app, [case[0] for case in cases] + list(COMMANDS[-3:]))
    for (command, panel, cursor, opening, ok), reply in zip(cases, replies):
        ui = reply.get('desktop', {})
        require(reply['state'] == replies[0]['state'], f'{command} changed gameplay')
        require(reply['ok'] is ok and reply['openingPixels'] is opening, f'wrong result or pixels: {command}')
        require((ui.get('panel'), ui.get('cursor')) == (panel, cursor), f'wrong controls: {command} {ui}')
        if command.startswith(('inspect 445', 'hover 445')):
            require(ui['unit'] == '4 33 land', 'expected a visible orc')
        if command.startswith('hover 8 '):
            require(not ui['unit'] and not ui['action'], 'unexpected contact through fog')
        if panel == 'display':
            require([ui[k] for k in ('gamma', 'shadows', 'smooth')] == list(map(int, command.split()[1:])),
                    'settings did not apply')
    print('PASS: cursor feedback, safe inspection, toolbar, settings and map navigation')
    return replies[-3:]


def check(app):
    after_controls = check_controls(app)
    replies = probe(app, COMMANDS)
    require(after_controls == replies[-3:], 'toolbar use changed subsequent combat')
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
