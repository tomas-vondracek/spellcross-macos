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


def step(*events, capture=0):
    return dict(events=events, capture=capture)


# Coordinates are logical view points, NOT engine pixels. Events within a step
# arrive before the first engine reply, even on a very fast machine.
STEPS = {
    'opening': step(capture=1),
    'enemy': step(['move', 445, 96], capture=1),
    'inspect': step(['shiftright', 445, 96], capture=1),
    'enemy_text': step(['key', 'i'], capture=1),
    'turn_page': step(['key', '\uf703'], capture=1),
    'rename_edge': step(['click', 536, 484]),
    'close_card': step(['click', 633, 484]),
    'card_double': step(['double', 633, 484]),
    'friendly': step(['move', 545, 275]),
    'queued_inspect': step(['move', 445, 96], ['shiftright', 445, 96]),
    'inspect_close': step(['key', '\x1b']),
    'terrain': step(['move', 545, 216]),
    'fog': step(['move', 8, 8]),
    'sprite': step(['shiftright', 445, 60]),
    'sprite_close': step(['right', 445, 96]),
    'cleared': step(['move', 10, 680], capture=1),
    'info': step(['click', 730, 624]),
    'queued': step(['move', 445, 96], ['click', 445, 96]),
    'queued_close': step(['key', '\x1b']),
    'rearm': step(['key', 'i']),
    'escape': step(['move', 545, 275], ['key', '\x1b'], ['move', 445, 96]),
    'button': step(['move', 775, 624]),
    'options': step(['click', 775, 624], capture=1),
    'gamma': step(['click', 316, 289]),
    'shadows': step(['click', 368, 355]),
    'smooth': step(['click', 368, 430]),
    'settings': step(['click', 578, 484], capture=1),
    'retina': step(capture=2),
    'open_again': step(['key', 's']),
    'change': step(['click', 410, 289]),
    # Compare Cancel at the same pointer position as Apply (tile highlight).
    'cancel': step(['key', '\x1b'], ['move', 578, 484], capture=1),
    'restore': step(['key', 's']),
    'reset_button': step(['click', 661, 449]),
    'defaults': step(['key', '\r'], ['move', 10, 680], capture=1),
    'roster': step(['click', 775, 580], capture=1),
    'focus': step(['click', 545, 290]),
    'leave': step(['click', 837, 624], capture=1),
    'stay': step(['click', 435, 354]),
    'slot_menu': step(['key', 'l'], capture=1),
    'slot_escape': step(['key', '\x1b']),
    'slot_options': step(['key', 's']),
    'slot_save': step(['click', 301, 517], capture=1),
    'slot_close': step(['right', 400, 280]),
    'report': step(['key', 't'], capture=1),
    'report_blocked': step(['key', 'h'], ['key', 'm']),
    'report_close': step(['key', '\r']),
    'map': step(['click', 685, 580], capture=1),
    'blocked': step(['key', '\r'], ['key', 'h']),
    'back': step(['key', '\x1b']),
    'shortcut': step(['move', 685, 580], ['key', 'o']),
    'dismiss': step(['right', 540, 310]),
    'travel': step(['key', 'o']),
    'jump': step(['click', 540, 310], capture=1),
    'double': step(['double', 540, 310]),
    'center': step(['key', 'c']),
    'zoom': step(['key', '+'], capture=1),
    'reset': step(['key', '-'], ['move', 10, 680], capture=1),
    'wide': step(['size', 1400, 696], ['move', 100, 96], capture=1),
    'margin': step(['click', 100, 96]),
    'offset': step(['shiftright', 600, 96]),
    'offset_close': step(['key', '\x1b']),
    'tall': step(['size', 1090, 856], ['move', 10, 40], capture=2),
    'scaled': step(['move', 445, 176], ['shiftright', 445, 176]),
    'scaled_close': step(['key', '\x1b']),
    'macbook': step(['size',1512,982], ['move',618,151], capture=2),
    'full_margin': step(['click',618,4]),
    'small': step(['size', 920, 530], ['move', 386, 72]),
    'attack': step(['click', 386, 72]),
    'move': step(['click', 460, 161]),
    'end': step(['key', '\r'], ['key', '\r'], ['click', 386, 72]),
}


def run_view(app, steps=STEPS):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    # Old launchers opened the regular window when given an unknown flag.
    require(b'--ui-probe\0' in exe.read_bytes(), 'launcher lacks offscreen UI support; rebuild first')
    commands = ''.join(json.dumps(s) + '\n' for s in steps.values()).encode()
    with tempfile.TemporaryDirectory(prefix='Spellcross view ') as cwd:
        run = subprocess.run([exe, '--ui-probe'], cwd=cwd, timeout=70,
                             input=commands, stdout=subprocess.PIPE)
    lines = run.stdout.splitlines()
    names = list(steps)
    require(not run.returncode and len(lines) == len(names),
            f'UI probe exit {run.returncode} after {len(lines)} steps; next: {names[len(lines):][:1]}')
    return {name: json.loads(line) for name, line in zip(names, lines)}


def check_pixels(results):
    def image(name, size=(1090, 696)):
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
    card = canvas('inspect')
    require(changed(card, base) > 400000, 'missing retail dossier')
    art = (292, 134, 648, 458)
    require(changed(card.crop(art), canvas('turn_page').crop(art)) > 50000, 'unit illustration missing')
    require(not ImageChops.difference(card.crop(art), canvas('enemy_text').crop(art)).getbbox(),
            'unresearched enemy description exposed')
    for name in ('options', 'roster', 'leave'):
        require(changed(canvas(name), base) > 100000, f'{name}: modal overlay missing')
    require(changed(canvas('report'), base) > 40000, 'mission message missing')
    require(changed(canvas('slot_menu'), base) > 100000 and changed(canvas('slot_menu'), canvas('slot_save')) > 50,
            'missing save or load screen')
    footer = opening.crop((0, 676, 1090, 696)).convert('L')
    require(sum(footer.histogram()[170:]) > 100, 'missing footer text')
    right = (650, 540, 1090, 652)
    require(changed(canvas('enemy').crop(right), base.crop(right)) > 200, 'missing enemy HUD')
    for name in ('map', 'jump', 'zoom', 'settings'):
        require(changed(canvas(name), base) > 50000, f'{name}: canvas did not change')
    require(not ImageChops.difference(canvas('settings'), canvas('cancel')).getbbox(), 'Cancel applied settings')
    for name in ('cleared', 'defaults', 'reset'):
        require(not ImageChops.difference(canvas(name), base).getbbox(), f'{name}: battlefield not restored')
    retina = image('retina', (2180,1392)).crop((0,0,2180,1304))
    sharp = canvas('settings').resize(retina.size, Image.Resampling.NEAREST)
    require(ImageChops.difference(sharp,retina).getbbox() is None, '2x: pixel mode interpolated')
    full = image('macbook',(3024,1964))
    require(full.crop((0,0,3024,31)).getbbox() is None and full.crop((0,1846,3024,1876)).getbbox() is None,
            'fullscreen-size viewport: misplaced frame')
    wide = image('wide', (1400, 696))
    delta = ImageChops.difference(wide.crop((155, 0, 1245, 652)), base)
    require(delta.getbbox() is None, f'wide: canvas mismatch {delta.getbbox()} {delta.getextrema()}')
    for box in ((0, 0, 155, 652), (1245, 0, 1400, 652)):
        require(wide.crop(box).getbbox() is None, 'wide: non-black letterbox')
    tall = image('tall', (2180, 1712))
    require(tall.crop((0, 0, 2180, 160)).getbbox() is None and
            tall.crop((0, 1464, 2180, 1624)).getbbox() is None, '2x: incorrect letterbox')
    require(tall.crop((862, 236, 920, 241)).getchannel('R').getextrema()[1] > 180,
            '2x: misplaced enemy health bar')


def check_gestures(app):
    # Stress input delivered before engine replies. These are Mac-only cases,
    # separate from the settled Windows/Wine comparisons.
    space = ['key', ' ']
    rows = run_view(app, {
        'idle': step(['move', 445, 96], capture=1),
        'normal-down': step(['rdown', 445, 96], capture=1),
        'normal-up': step(['rup', 445, 96], capture=1),
        'shift-down': step(['shift_rdown', 445, 96]),
        'drag': step(['shift_rdrag', 451, 96], ['shift_rdrag', 445, 96]),
        'drag-up': step(['shift_rup', 445, 96], capture=1),
        'rapid': step(['move', 540, 300], ['rdown', 540, 300], ['rup', 540, 300]),
        'press': step(['keydown', 'a'], ['repeat', 'a']),
        'camera': step(['key', '\uf703'], ['click', 445, 96], ['keyup', 'a']),
        'recenter': step(['key', 'c']),
        'zoom': step(['rdown', 445, 96], ['key', '+']),
        'release': step(['rup', -10, -10]),
        'reset': step(['key', '-']),
        'orphan': step(['rdown', 445, 96], ['move', 445, 96]),
        'blur': step(['keydown', 'm'], ['click', 445, 96], ['blur']),
        'clear': step(['keyup', 'm'], ['repeat', ' ']),
        'attack': step(['keydown', 'a'], capture=1),
        'release-a': step(['keyup', 'a']),
        'burst': step(space, *([['key', 'm']] * 8), space, capture=1),
        'restored': step(space, capture=1),
        'saturated': step(*([['key', 'a']] * 16), capture=1),
        'held-still': step(['keydown','a'], ['rdown',445,96], ['hold'], capture=1),
        'lost-up': step(['missing_up'], ['hold'], capture=1),
        'late-up': step(['shift_rup',445,96], ['keyup','a'], capture=1),
        'lost-shift': step(['shift_rdown',445,96], ['missing_up'], ['hold'], ['shift_rup',445,96]),
        'lost-left': step(['ldown',445,96], ['missing_up'], ['hold'], ['lup',445,96]),
        'early-motion': step(['keydown','a'], ['rdown',445,96], ['move',445,96], capture=1),
        'repress': step(['rdown',445,96], ['rdown',445,96], ['rup',445,96], capture=1),
        'key-release': step(['keyup','a'], capture=1),
    })
    def orders(name):
        return [r['order'] for r in rows[name]['responses'] if not r['order'].startswith('hover ')]

    def field(name):
        with Image.open(io.BytesIO(base64.b64decode(rows[name]['png']))) as image:
            return image.crop((0, 0, 1090, 526)).tobytes()

    for name, row in rows.items():
        require(row['state'] == rows['idle']['state'], f'{name}: gesture issued gameplay order')
        require(all(r['ok'] and not r['ui'].get('overlay') for r in row['responses']), f'{name}: rejected or opened panel')
    for name, expected in {
        'shift-down': [], 'drag': [], 'drag-up': [], 'rapid': ['held 100', 'held 000'],
        'press': ['held 001'], 'camera': ['pan 96 0', 'held 000'], 'zoom': ['held 100', 'zoom_in'],
        'release': ['held 000'], 'orphan': ['held 100', 'cancel_ranges'],
        'blur': ['held 010', 'cancel_ranges'], 'clear': [],
        'held-still': ['held 001','held 101'], 'lost-up': ['cancel_right 01'],
        'late-up': ['held 000'], 'lost-shift': [], 'lost-left': [],
        'early-motion': ['held 001', 'held 101', 'cancel_right 01'],
        'repress': ['held 101', 'cancel_right 01', 'held 101', 'held 001'], 'key-release': ['held 000'],
    }.items():
        require(orders(name) == expected, f'{name}: {orders(name)}')
    require(field('normal-down') != field('idle') == field('normal-up') == field('drag-up'), 'RMB on enemy')
    require(field('held-still') == field('normal-down') and field('lost-up') == field('attack') and
            field('early-motion') == field('repress') == field('attack') and
            field('late-up') == field('key-release') == field('idle'), 'lost-up recovery did not preserve the held key')
    require(field('attack') == field('burst') != field('restored'), 'Space lost a queued release')
    require(field('restored') == field('saturated') and orders('saturated')[-1] == 'held 000',
            'queue saturation lost the last release')
    print(f'PASS: {len(rows)} AppKit gesture stress steps')


def check_wheel(app):
    up, down = ['wheel', 0, 1], ['wheel', 0, -1]
    rows = run_view(app, {
        'enemy': step(['move', 445, 96]),
        'fraction': step(['precise', 0, 24]),
        'boundary': step(['precise_begin', 0, 0], ['precise', 0, 8]),
        'threshold': step(['precise', 0, 24]),
        'device': step(['precise', 0, 24], down),
        'burst': step(['rdown', 445, 96], up, up, ['rup', 445, 96]),
        'reverse': step(down, down, ['click', 445, 96]),
        'blur': step(['rdown', 445, 96], up, ['blur'], ['rup', 445, 96]),
        'queued': step(['move', 545, 216], up, ['click', 545, 216]),
        'reset': step(down),
        'hud': step(['move', 685, 580], up, ['click', 685, 580]),
        'overview': step(down),
        'dismiss': step(['key', '\x1b']),
        'stationary': step(['move', 600, 96]),
        'resize': step(['size', 1400, 696]),
        'wide': step(['move', 100, 96], up),
        'scaled': step(['move', 600, 96], up),
        'max': step(['wheel', 0, 8]),
        'max-stop': step(up),
        'min': step(['wheel', 0, -8]),
        'min-stop': step(down),
    })
    def orders(name):
        return [r['order'] for r in rows[name]['responses'] if not r['order'].startswith('hover ')]

    for name, row in rows.items():
        require(row['state'] == rows['enemy']['state'] and all(r['ok'] for r in row['responses']),
                f'{name}: wheel issued a gameplay order or was rejected')
    for name, expected in {
        'fraction': [], 'boundary': [], 'threshold': ['wheel 445 96 1'], 'device': ['wheel 445 96 -1'],
        'burst': ['held 100', 'wheel 445 96 1', 'wheel 445 96 1', 'held 000'],
        'reverse': ['wheel 445 96 -1'] * 2, 'blur': ['held 100', 'cancel_ranges'],
        'queued': ['wheel 545 216 1'], 'hud': ['wheel 685 580 1', 'click 685 580'],
        'overview': [], 'wide': [], 'scaled': ['wheel 445 96 1'],
    }.items():
        require(orders(name) == expected, f'{name}: {orders(name)}')
    require(rows['hud']['cursor'] == 'crosshair', 'HUD wheel swallowed the Map click')
    require(rows['resize']['cursor'] == 'attack' and rows['resize']['responses'][-1]['order'] == 'hover 445 96',
            'resize did not repick the stationary pointer')
    for name, percent in [('threshold',125), ('device',100), ('burst',150), ('reverse',100), ('blur',100),
                          ('queued',125), ('reset',100), ('scaled',125), ('max',300), ('max-stop',300),
                          ('min',50), ('min-stop',50)]:
        reply = rows[name]['responses'][-1]
        require(reply['ui']['zoom'] == percent, f'{name}: wrong zoom')
        if name in ('threshold', 'burst', 'scaled', 'max'):
            require(reply['order'] == 'hover 445 96' and reply['ui']['action'] == 'attack 4 33 land' and
                    rows[name]['cursor'] == 'attack', f'{name}: enemy no longer under pointer')
    print(f'PASS: {len(rows)} AppKit wheel steps')


def check_selection(app):
    down = ['ldown', 545, 216]
    up = ['lup', 545, 216]
    drag = ['ldrag', 650, 345]
    esc = ['key', '\x1b']
    rows = run_view(app, {
        'idle': step(['move', 545, 216]),
        'focus': step(down, drag, ['blur'], up),
        'orphan': step(down, ['move', 545, 216], up),
        'outside': step(down, ['lup', -1, 200]),
        'escape': step(down, drag, esc, up),
        'resize': step(down, ['size', 1400, 696], ['size', 1090, 696], up),
        'right-up': step(['rdown',545,216], down, ['rup',545,216], up),
        'rapid-exit': step(['key','1'], esc),
        'rapid-all': step(['move',545,275], ['key','2'], ['altkey','a']),
        'rapid-reset': step(esc),
        'threshold': step(down, ['lup', 551, 216]),
        'return': step(down, drag, up),
        'box': step(['ldown', 460, 180], drag, ['lup', 650, 345]),
        'suppress': step(['key','a'], ['key','m'], ['key',' '], ['right', 545, 216]),
        'remove': step(['click', 545, 275]),
        'layout': step(['physical1', '+']),
        'member': step(['click', 545, 275]),
        'air': step(['shift', 545, 216]),
        'ground': step(['shift', 545, 275]),
        'off': step(['keypad','1']),
        **{f'slot{i}':step(['key',str(i)]) for i in range(2,9)},
        'roster': step(['click',775,580]),
        'focus-group': step(['click',545,290]),
        'recall': step(['key','1']),
        'move': step(down, ['lup', 549, 217]),
        'leave': step(esc),
        'attack': step(['shift',445,96]),
    })
    def orders(name):
        return [r['order'] for r in rows[name]['responses'] if not r['order'].startswith('hover ')]

    for name, row in rows.items():
        state = row['state']
        require(all(r['ok'] for r in row['responses']), f'{name}: rejected {orders(name)}')
        if name not in ('move', 'leave', 'attack'):
            require(has_unit(state, 'friendly', selected=True, x=5, y=39, ap=71), f'{name}: premature order')
        if name in ('focus', 'orphan', 'outside', 'escape', 'resize', 'remove', 'off',
                    'right-up', 'rapid-exit', 'rapid-reset', 'focus-group'):
            require(state == rows['idle']['state'], f'{name}: selection did not clear')
        if name in ('box', 'suppress', 'member', 'air', 'ground', 'recall', 'move'):
            require(state.get('group') == (-1 if name in ('box','suppress') else 1) and
                    has_unit(state, 'friendly', member=True), f'{name}: group member missing')
            require(not any(a.startswith(('attack ', 'move ', 'select ')) for a in state['actions']), 'solo order leaked')
    for i in range(2,9):
        require(rows[f'slot{i}']['state'].get('group') == i, f'slot {i} missing')
    require(orders('right-up') == ['held 100', 'held 000'] and orders('rapid-exit') == ['group 1', 'group 0'] and
            orders('rapid-all') == ['group 2', 'group_all'] and has_unit(rows['rapid-all']['state'],'friendly',member=True),
            'lost a rapid group transition or failed reversed-button cancellation')
    require(rows['roster']['responses'][0]['ui']['panel']=='roster', 'group roster unavailable')
    require(orders('threshold') == ['box 545 216 551 216'] and orders('return') == ['box 545 216 545 216'],
            'six-point threshold or latched drag failed')
    require(not orders('suppress') and orders('layout') == ['group 1'], 'group shortcut priority')
    require(orders('move') == ['click 545 216'] and has_unit(rows['leave']['state'], 'friendly', ap=61, x=5, y=37),
            'sub-threshold release did not use press tile')
    require(orders('attack') == ['click 445 96'] and has_unit(rows['attack']['state'], 'friendly', ap=44),
            'Shift-left did not use ordinary combat routing')
    print(f'PASS: {len(rows)} AppKit selection and group steps')


def check(app, evidence=False):
    results = run_view(app)
    if evidence:
        folder = Path(tempfile.mkdtemp(prefix='app-ui-', dir=Path(__file__).resolve().parents[2] / 'local'))
        print('Private renders:', folder)
        for name, result in results.items():
            if 'png' in result:
                (folder / f'{name}.png').write_bytes(base64.b64decode(result['png'], validate=True))
    for name, result in results.items():
        for reply in result['responses']:
            require(reply['ok'] is True, f'{name}: rejected {reply["order"]}')
        if name in ('report', 'report_blocked'):
            require(result['state'] == {'phase':'message', 'question':False}, 'expected mission report')
        elif name not in ('attack', 'move', 'end'):
            require(result['state'] == results['opening']['state'], f'{name}: changed gameplay')
    for name, orders in {
        'queued_inspect': ['hover 445 96', 'inspect 445 96', 'hover 445 96'],
        'queued': ['hover 445 96', 'inspect 445 96', 'hover 445 96'],
        'focus': ['click 545 290', 'hover 545 290'],
        'end': ['end_turn', 'hover 446 97'],
    }.items():
        actual = [reply['order'] for reply in results[name]['responses']]
        require(actual == orders, f'{name}: wrong order sequence {actual}')
    require(results['focus']['responses'][0]['ui']['panel'] == 'focus', 'roster did not focus unit')
    require(results['attack']['wait'] and results['end']['wait'], 'missing wait cursor')
    for name, expected in {'enemy':'attack', 'friendly':'select', 'terrain':'move', 'fog':'pointer',
                           'cleared':'arrow', 'info':'info', 'queued':'pointer', 'rearm':'info',
                           'escape':'attack', 'button':'button', 'map':'crosshair', 'shortcut':'crosshair',
                           'offset':'pointer', 'wide':'arrow', 'tall':'arrow', 'macbook':'attack', 'small':'attack'}.items():
        require(results[name]['cursor'] == expected, f'{name}: expected {expected}, got {results[name]["cursor"]}')
    require('Orkové' in results['enemy']['status'] and '71 AP' in results['cleared']['status'],
            'status did not follow pointer')
    for name in ('inspect', 'queued_inspect', 'sprite', 'queued', 'offset', 'scaled'):
        ui = results[name]['responses'][-1]['ui']
        require(ui['overlay'] == 'inspect' and ui['unit'] == '4 33 land' and 'Orkové' in results[name]['status'],
                f'{name}: incorrect enemy information: {ui}')
    require(results['turn_page']['responses'][-1]['ui']['unit'] == '5 39 land', 'next dossier')
    require(results['rename_edge']['responses'][-1]['ui']['overlay'] == 'inspect', 'Rename activated Go To')
    require(all('ap' not in u and 'shots' not in u for u in results['inspect']['state']['units']
                if u['side'] == 'enemy'), 'dossier stats leaked into player state')
    for name, panel in [('roster', 'roster'), ('leave', 'leave'), ('options', 'settings')]:
        require(results[name]['responses'][-1]['ui']['overlay'] == panel, f'{name}: wrong overlay')
    for name in ('double', 'card_double', 'blocked', 'report_blocked', 'margin', 'full_margin'):
        require(not results[name]['responses'], f'{name}: input passed through')
    for name, panel in [('back', 'back'), ('jump', 'back'), ('dismiss', 'back'), ('roster', 'roster')]:
        require(results[name]['responses'][0]['ui']['panel'] == panel, f'{name}: wrong panel')
    settings = results['settings']['responses'][0]['ui']
    require([settings[k] for k in ('gamma', 'shadows', 'smooth')] == [10, 0, 0], 'settings controls failed')
    require(has_unit(results['attack']['state'], 'enemy', men=74, x=4, y=33) and
            has_unit(results['attack']['state'], 'friendly', selected=True, ap=54), 'resized attack failed')
    require(has_unit(results['move']['state'], 'friendly', selected=True, ap=44, x=5, y=37), 'resized move failed')
    end = results['end']['state']
    require(end['turn'] == 2 and has_unit(end, 'friendly', selected=True, ap=71, x=5, y=37),
            'enemy turn or busy input suppression failed')
    check_pixels(results)
    check_gestures(app)
    check_wheel(app)
    check_selection(app)
    print(f'PASS: {len(results)} offscreen AppKit steps, {sum("png" in r for r in results.values())} view renders')


if __name__ == '__main__':
    check(Path(sys.argv[1]), sys.argv[2:] == ['--evidence'])
