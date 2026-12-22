"""Exercise the packaged AppKit responders and view tree without a display."""
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

from check_input import has_unit, require


def step(*events, capture=0, **answer):
    return dict(events=events, answer=answer, capture=capture)


# Coordinates are logical view points, NOT engine pixels. Events within a step
# arrive before the first engine reply, even on a very fast machine.
STEPS = {
    'opening': step(capture=1),
    'enemy': step(['move', 445, 96], capture=1),
    'inspect': step(['right', 445, 96]),
    'friendly': step(['move', 545, 275]),
    'shift': step(['move', 445, 96], ['shift', 445, 96]),
    'terrain': step(['move', 545, 216]),
    'fog': step(['move', 8, 8]),
    'sprite': step(['right', 445, 60]),
    'cleared': step(['move', 10, 680], capture=1),
    'info': step(['click', 730, 624]),
    'queued': step(['move', 445, 96], ['click', 445, 96]),
    'rearm': step(['key', 'i']),
    'escape': step(['move', 545, 275], ['key', '\x1b'], ['move', 445, 96]),
    'button': step(['move', 775, 624]),
    'settings': step(['click', 775, 624], capture=1, button='Apply', gamma=10,
                     **{'Original unit shadows': False, 'Smooth scaling': False}),
    'cancel': step(['key', 's'], gamma=17, capture=1),
    'defaults': step(['key', 's'], button='Defaults', capture=1),
    'roster': step(['click', 775, 580], button='Select'),
    'stay': step(['click', 837, 624]),
    'map': step(['click', 685, 580], capture=1),
    'blocked': step(['key', '\r'], ['click', 1030, 670]),
    'back': step(['key', '\x1b']),
    'shortcut': step(['move', 685, 580], ['key', 'm']),
    'dismiss': step(['right', 540, 310]),
    'travel': step(['key', 'm']),
    'jump': step(['click', 540, 310], capture=1),
    'double': step(['double', 540, 310]),
    'center': step(['key', 'c']),
    'zoom': step(['click', 900, 670], capture=1),
    'reset': step(['key', '-'], capture=1),
    'wide': step(['size', 1400, 746], ['move', 100, 96], capture=1),
    'margin': step(['click', 100, 96]),
    'offset': step(['right', 600, 96]),
    'tall': step(['size', 1090, 906], ['move', 10, 40], capture=2),
    'scaled': step(['move', 445, 176], ['right', 445, 176]),
    'small': step(['size', 920, 580], ['move', 386, 72]),
    'attack': step(['click', 386, 72]),
    'move': step(['click', 460, 161]),
    'end': step(['key', '\r'], ['key', '\r'], ['click', 386, 72]),
}


def run_view(app):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    # Old launchers opened the regular window when given an unknown flag.
    require(b'--ui-probe\0' in exe.read_bytes(), 'launcher lacks offscreen UI support; rebuild first')
    commands = ''.join(json.dumps(s) + '\n' for s in STEPS.values()).encode()
    with tempfile.TemporaryDirectory(prefix='Spellcross view ') as cwd:
        run = subprocess.run([exe, '--ui-probe'], cwd=cwd, timeout=70,
                             input=commands, stdout=subprocess.PIPE)
    lines = run.stdout.splitlines()
    names = list(STEPS)
    require(not run.returncode and len(lines) == len(names),
            f'UI probe exit {run.returncode} after {len(lines)} steps; next: {names[len(lines):][:1]}')
    return {name: json.loads(line) for name, line in zip(names, lines)}


def check_pixels(results):
    def image(name, size=(1090, 746)):
        data = base64.b64decode(results[name]['png'], validate=True)
        with Image.open(io.BytesIO(data)) as im:
            require(im.size == size, f'{name}: unexpected view size {im.size}')
            return im.convert('RGB')

    def canvas(name):
        return image(name).crop((0, 0, 1090, 652))

    def changed(first, second):
        diff = ImageChops.difference(first, second).convert('L')
        return diff.width * diff.height - diff.histogram()[0]

    opening = image('opening')
    base = canvas('opening')
    def pixels(im, left, top, right, bottom):
        return (im.getpixel((x, y)) for y in range(top, bottom) for x in range(left, right))

    red = pixels(opening, 425, 33, 467, 45)
    require(sum(r > 180 and g < 80 and b < 80 for r, g, b in red) >= 60,
            'missing enemy health bar or vertically flipped view')
    for name in ('opening', 'jump'):
        hud = pixels(image(name), 270, 560, 442, 590)
        require(sum(g > 150 and r < 120 and b < 120 for r, g, b in hud) >= 20,
                f'{name}: missing green company name')
    require(changed(canvas('map'), canvas('jump')) > 50000, 'map stayed open after travel')
    footer = opening.crop((0, 688, 1090, 742)).convert('L')
    require(sum(footer.histogram()[170:]) > 100, 'missing footer text')
    right = (650, 540, 1090, 652)
    require(changed(canvas('enemy').crop(right), base.crop(right)) > 200, 'missing enemy HUD')
    for name in ('map', 'jump', 'zoom', 'settings'):
        require(changed(canvas(name), base) > 50000, f'{name}: canvas did not change')
    require(not ImageChops.difference(canvas('settings'), canvas('cancel')).getbbox(), 'Cancel applied settings')
    for name in ('cleared', 'defaults', 'reset'):
        require(not ImageChops.difference(canvas(name), base).getbbox(), f'{name}: battlefield not restored')
    wide = image('wide', (1400, 746))
    delta = ImageChops.difference(wide.crop((155, 0, 1245, 652)), base)
    require(delta.getbbox() is None, f'wide: canvas mismatch {delta.getbbox()} {delta.getextrema()}')
    for box in ((0, 0, 155, 652), (1245, 0, 1400, 652)):
        require(wide.crop(box).getbbox() is None, 'wide: non-black letterbox')
    tall = image('tall', (2180, 1812))
    require(tall.crop((0, 0, 2180, 160)).getbbox() is None and
            tall.crop((0, 1464, 2180, 1624)).getbbox() is None, '2x: incorrect letterbox')
    require(tall.crop((862, 236, 920, 241)).getchannel('R').getextrema()[1] > 180,
            '2x: misplaced enemy health bar')


def check(app):
    results = run_view(app)
    for name, result in results.items():
        for reply in result['responses']:
            require(reply['ok'] is True, f'{name}: rejected {reply["order"]}')
        if name not in ('attack', 'move', 'end'):
            require(result['state'] == results['opening']['state'], f'{name}: changed gameplay')
    for name, orders in {
        'shift': ['hover 445 96', 'inspect 445 96', 'hover 445 96'],
        'queued': ['hover 445 96', 'inspect 445 96', 'hover 445 96'],
        'roster': ['click 775 580', 'focus 5 39 land', 'hover 775 580'],
        'end': ['end_turn', 'hover 446 97'],
    }.items():
        actual = [reply['order'] for reply in results[name]['responses']]
        require(actual == orders, f'{name}: wrong order sequence {actual}')
    require(results['blocked']['disabledHit'], 'end turn button active over map')
    require(results['attack']['wait'] and results['end']['wait'], 'missing wait cursor')
    for name, expected in {'enemy':'attack', 'friendly':'select', 'terrain':'move', 'fog':'pointer',
                           'cleared':'arrow', 'info':'info', 'queued':'attack', 'rearm':'info',
                           'escape':'attack', 'button':'button', 'map':'crosshair', 'shortcut':'crosshair',
                           'offset':'attack', 'wide':'arrow', 'tall':'arrow', 'small':'attack'}.items():
        require(results[name]['cursor'] == expected, f'{name}: expected {expected}, got {results[name]["cursor"]}')
    require('Orkové' in results['enemy']['status'] and '71 AP' in results['cleared']['status'],
            'status did not follow pointer')
    for name in ('inspect', 'shift', 'sprite', 'queued', 'offset', 'scaled'):
        dialog = results[name]['dialog'] or {}
        require(dialog.get('title') == 'Orkové' and 'Enemy' in dialog['text'] and
                'Active: 100' in dialog['text'] and 'Action points' not in dialog['text'],
                f'{name}: incorrect enemy information: {dialog}')
    for name, title in [('roster', 'Select a company'), ('stay', 'Leave the opening mission?'),
                        ('settings', 'Battlefield settings')]:
        require((results[name]['dialog'] or {}).get('title') == title, f'{name}: wrong dialog')
    for name in ('double', 'blocked', 'margin'):
        require(not results[name]['responses'], f'{name}: input passed through')
    for name, panel in [('back', 'back'), ('jump', 'back'), ('dismiss', 'back'), ('roster', 'roster')]:
        require(results[name]['responses'][0]['ui']['panel'] == panel, f'{name}: wrong panel')
    settings = results['settings']['responses'][1]['ui']
    require([settings[k] for k in ('gamma', 'shadows', 'smooth')] == [10, 0, 0], 'settings controls failed')
    require(has_unit(results['attack']['state'], 'enemy', men=74, x=4, y=33) and
            has_unit(results['attack']['state'], 'friendly', selected=True, ap=54), 'resized attack failed')
    require(has_unit(results['move']['state'], 'friendly', selected=True, ap=44, x=5, y=37), 'resized move failed')
    end = results['end']['state']
    require(end['turn'] == 2 and has_unit(end, 'friendly', selected=True, ap=71, x=5, y=37),
            'enemy turn or busy input suppression failed')
    check_pixels(results)
    print(f'PASS: {len(results)} offscreen AppKit steps, {sum("png" in r for r in results.values())} view renders')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
