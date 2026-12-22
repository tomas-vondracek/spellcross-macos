"""Private integration checks for the line-oriented player channel."""

import json
import shutil
import subprocess

from . import reference as ref
from .trace import fields, require, snapshots

# Same input for both processes in each pair. The first pair must still
# reproduce the pinned, unmodified Windows end-turn trace byte for byte.
REJECT = ['select 4 33 land', 'attack 3 29 land', 'attack 4 33 air', 'attack 5 39 land',
          'move 4 33', 'move 94 15', 'move -1 39', 'move 5 37 extra', 'heal', 'heal 5 39', 'show_map', '']
BASELINE = ['observe', 'select 5 39 land', *REJECT, 'observe', 'end_turn']
ORDERS = ['observe', 'select 5 39 land', 'attack 4 33 land', 'move 5 37',
          'select 5 39 land', 'move 5 37', 'observe', 'end_turn']


# Optional unseeded Windows UI checkpoints. Pin the saves and both subsequent
# *seeded* Windows traces. Do not equate the UI damage roll with seed 197.
CHECKPOINTS = {
    'attack': ('dceb135afd1cb57bdbb742152d5c2140c6c900b8def6bb7259a53f4e1a0f2d74',
               '656d8c7db8517c1775174bc1a176e33dd95e21e815261e677b387ff60866b7ff'),
    'move': ('cfdd62a5a305d975f447d02a23ddbef27a64e46dc6f90f64f27ab506b2f1d900',
             'c96f3b757bf8247a17503849a0f68a26de8fdb20b1f8fa345d1427231d1e367d'),
}


def scenarios(fixture, record):
    record.update(player='NOT RUN', seededAttackComparison='NOT RUN', wineCheckpoints='NOT RUN')
    cases = {'': (None, BASELINE), 'orders-': (None, ORDERS)}
    folder = fixture / 'player-wine'
    if folder.exists():
        require(folder.resolve().is_relative_to(ref.PRIVATE.resolve()), 'expected private checkpoints')
        record['wineCheckpoints'] = 'FAIL'
        for name, (save_hash, trace_hash) in CHECKPOINTS.items():
            save = folder / (name + '.scsave')
            require(not save.is_symlink() and ref.digest(save) == save_hash, 'wrong checkpoint save')
            for suffix in ('.txt', '-repeat.txt'):
                require(ref.digest(folder / (name + suffix)) == trace_hash, 'wrong Wine checkpoint trace')
            cases[name + '-'] = (save, ['observe', 'end_turn'])
        cases['move-order-'] = (folder / 'attack.scsave', ['observe', 'move 5 37'])
        record['checkpointHashes'] = CHECKPOINTS
    return {prefix + label: scenario for prefix, scenario in cases.items() for label in ('a', 'b')}


def run(exe, cwd, folder, command, scenario):
    save, sequence = scenario
    if save:
        shutil.copyfile(save, cwd / command[1])
        require(ref.digest(cwd / command[1]) == CHECKPOINTS[save.stem][0], 'staged checkpoint changed')
    data = ('\n'.join(sequence) + '\n').encode()
    (folder / 'commands.txt').write_bytes(data)
    with (folder / 'responses.jsonl').open('wb') as replies, (folder / 'console.txt').open('wb') as log:
        try:
            return subprocess.run([exe, *command], cwd=cwd, input=data, stdout=replies,
                                  stderr=log, timeout=ref.TIMEOUT).returncode
        finally:
            report = cwd / 'scratch/replay.txt'
            if report.is_file():
                shutil.copyfile(report, folder / 'replay.txt')


def check_view(state, mission='M01_01A'):
    dimensions = {'M01_01A': (100, 84), 'M02_02A': (45, 65), 'M02_02B': (45, 65),
                  'M02_02': (45, 65), 'M02_03A': (60, 90), 'M02_04A': (35, 85), 'M02_05A': (55, 95),
                  'M03_02A': (60, 80), 'M03_03': (70, 95)}
    require(mission in dimensions, 'unverified battlefield')
    sortie = mission != 'M01_01A'
    keys = {'phase', 'turn', 'mission', 'objectives', 'markers', 'tiles', 'units', 'actions'}
    width, height = dimensions[mission]
    if sortie:
        keys.add('size')
        require(state.get('size') == [width, height], 'wrong battlefield dimensions')
    require(set(state) == keys and state['phase'] == 'player' and state['mission'] == mission, 'wrong player state')
    label = 'Zničení všech jednotek' if sortie else 'Probojovat se na základnu'
    if mission in ('M02_02', 'M03_03'):
        label = 'Destroy all enemies'
    total = 6 if mission == 'M02_04A' else 1
    done = state['objectives']['done']
    require(type(done) is int and 0 <= done < total and
            state['objectives'] == {'done': done, 'total': total, 'next': label}, 'wrong public objectives')
    for x, y in state['markers']:
        require(0 <= x < width and 0 <= y < height, 'invalid minimap marker')
    tiles = {}
    for x, y, sight, elevation, terrain in state['tiles']:
        require(sight in (1, 2) and (x, y) not in tiles and 0 <= x < width and 0 <= y < height and
                isinstance(elevation, int) and isinstance(terrain, str), 'invalid known tile')
        tiles[x, y] = sight
    common = {'name', 'side', 'layer', 'x', 'y', 'healthBar', 'men', 'wounded'}
    allowed = {'end_turn'}
    friendly_fields = common | {'ap', 'shots', 'selected'}
    if sortie:
        allowed.add('confirm_retreat')
        friendly_fields.update(('retreatLoss', 'formation', 'equipment'))
    for unit in state['units']:
        pos = unit['x'], unit['y']
        require(pos in tiles and unit['side'] in ('friendly', 'enemy'), 'unit outside player knowledge')
        friendly = unit['side'] == 'friendly'
        require(set(unit) == (friendly_fields if friendly else common),
                'unexpected unit information')
        if sortie and friendly:
            equipment = unit['equipment']
            require(set(equipment) == {'move', 'defence', 'attack', 'shots', 'range'} and
                    all(type(v) is int for v in equipment.values()), 'unexpected equipment modifiers')
            formation = unit['formation']
            require(set(formation) == {'level', 'attack', 'defence', 'host'} and
                    type(formation['host']) is bool and
                    all(type(formation[k]) is int for k in ('level', 'attack', 'defence')) and
                    (formation['level'], formation['attack'], formation['defence']) in
                    ((0, 0, 0), (1, 1, 1), (2, 2, 1), (3, 4, 3)), 'incorrect formation bonus')
        if friendly and unit['selected'] and unit['ap'] > 0 and unit['healthBar'] < 112:
            if unit['wounded'] > 0 or unit['men'] == 1:
                allowed.add('heal')
        allowed.add(('select' if friendly else 'attack') + f" {pos[0]} {pos[1]} {unit['layer']}")
    allowed.update(f'move {x} {y}' for (x, y), sight in tiles.items() if sight == 2)
    actions = state['actions']
    require(isinstance(actions, list) and len(actions) == len(set(actions)) and 'end_turn' in actions and
            set(actions) <= allowed, 'action outside player knowledge')


def check_contacts(state, records):
    # Historical tile sight is sufficient only with a retained company contact.
    expected = sorted((x, y, 'air' if air else 'land') for x, y, air, hidden, visible, sight in records
                      if not hidden and visible >= 2 and sight >= 1)
    actual = sorted((u['x'], u['y'], u['layer']) for u in state['units'] if u['side'] == 'enemy')
    require(actual == expected, 'public enemies differ from engine contacts')


def check_replies(replies, sequence):
    require(len(replies) == len(sequence), 'missing or extra response')
    states = []
    for order, reply in zip(sequence, replies, strict=True):
        state = reply['state']
        check_view(state)
        accepted = order == 'observe' or order in states[-1]['actions']
        if accepted:
            require(set(reply) == {'ok', 'state'} and reply['ok'] is True, 'advertised action rejected')
        else:
            require(reply == {'ok': False, 'error': 'illegal_action', 'state': states[-1]},
                    'rejection changed state or disclosed a reason')
        if states and order == 'observe':
            require(state == states[-1], 'observe advanced the simulation')
        states.append(state)
    initial = states[0]
    require(states[1] == initial and 'select 5 39 land' in initial['actions'] and
            'attack 4 33 land' in initial['actions'] and not set(REJECT).intersection(initial['actions']),
            'incorrect opening actions')
    require(len(initial['tiles']) == 87 and len(initial['units']) == 2 and
            {(u['side'], u['x'], u['y']) for u in initial['units']} ==
            {('friendly', 5, 39), ('enemy', 4, 33)}, 'incorrect opening visibility')
    require(all(s['turn'] == 1 for s in states[:-1]) and states[-1]['turn'] == 2, 'wrong turn progression')
    return states


def captain(state):
    friendly = [u for u in state['units'] if u['side'] == 'friendly']
    require(len(friendly) == 1 and friendly[0]['selected'], 'missing selected Alexander')
    unit = friendly[0]
    return unit['x'], unit['y'], unit['ap']


def check_orders(states, lines):
    require([captain(s) for s in states] == [(5, 39, 71)] * 2 + [(5, 39, 54)] +
            [(5, 37, 44)] * 4 + [(5, 37, 71)], 'move, attack or AP change missing')
    require('move 5 37' in states[2]['actions'] and 'move 5 37' not in states[3]['actions'] and
            'select 5 39 land' not in states[3]['actions'] and 'select 5 37 land' in states[3]['actions'],
            'stale selection or movement choices')
    require(len(states[3]['tiles']) > len(states[0]['tiles']), 'move did not explore terrain')
    enemy = [u for u in states[2]['units'] if u['side'] == 'enemy']
    require(len(enemy) == 1 and enemy[0]['men'] < 100, 'attack had no visible effect')
    # Independently inspect the private engine trace, not just JSON responses.
    result = fields(lines[-1].split())
    trace = list(snapshots(lines[2:-1]))
    require(result['result'] == 'round_complete' and trace[-1]['tick'] == int(result['ticks'])
            and trace[-1]['state']['blocked'] == 'none', 'incomplete player round')
    control = [f for f in trace if f['state']['enemy'] == '0']
    require(len(control) >= 4, 'missing player actions in engine trace')
    for s, frame in ((states[0], control[0]), (states[2], control[-3]),
                     (states[3], control[-2]), (states[-1], control[-1])):
        player = frame['units'][48]
        require(captain(s) == tuple(int(player[k]) for k in ('x', 'y', 'ap')), 'player trace mismatch')
        contacts = {(int(u['x']), int(u['y']), int(u['man'])) for u in frame['units'].values()
                    if u['enemy'] == '1' and u['visible'] == '2' and u['dead'] == '0'}
        require(contacts == {(u['x'], u['y'], u['men']) for u in s['units'] if u['side'] == 'enemy'},
                'visible contacts differ from engine')
    require(int(control[-2]['units'][51]['man']) == enemy[0]['men'], 'damage differs from engine')
    return dict(ticks=trace[-1]['tick'], attackAP=17, moveAP=10, targetMen=enemy[0]['men'],
                knownTiles=[len(states[0]['tiles']), len(states[3]['tiles'])])


def repeated_replies(out, prefix):
    data = (out / (prefix + 'a') / 'responses.jsonl').read_bytes()
    require(data == (out / (prefix + 'b') / 'responses.jsonl').read_bytes(), 'player responses not repeatable')
    return [json.loads(row) for row in data.splitlines()]


def verify(out, record):
    record['player'] = 'FAIL'
    for prefix, commands in (('', BASELINE), ('orders-', ORDERS)):
        a, b = out / (prefix + 'a'), out / (prefix + 'b')
        states = check_replies(repeated_replies(out, prefix), commands)
        if prefix:
            ref.compare(a / 'replay.txt', b / 'replay.txt', out / 'orders.diff')
            record['orders'] = check_orders(states, (a / 'replay.txt').read_text().splitlines())
        else:
            require(all(s == states[0] for s in states[:-1]), 'probe changed opening state')
    if 'checkpointHashes' in record:
        for name, (_, expected) in CHECKPOINTS.items():
            for label in ('a', 'b'):
                folder = out / (name + '-' + label)
                require(ref.digest(folder / 'replay.txt') == expected, f'{name} checkpoint differs from Wine')
            responses = repeated_replies(out, name + '-')
            require(len(responses) == 2 and all(r['ok'] for r in responses), 'checkpoint command failed')
            for reply in responses:
                check_view(reply['state'])
            start = (5, 39, 54) if name == 'attack' else (5, 37, 44)
            require(captain(responses[0]['state']) == start, 'Windows checkpoint position or AP differs')
        # Execute MOVE natively from the Windows post-attack state. Compare
        # every format-1 state field with the Windows UI's post-move save.
        expected = next(snapshots((out / 'move-a/replay.txt').read_text().splitlines()[2:-1]))
        replies = repeated_replies(out, 'move-order-')
        require(len(replies) == 2 and all(r['ok'] for r in replies) and
                [captain(r['state']) for r in replies] == [(5, 39, 54), (5, 37, 44)], 'checkpoint move failed')
        ref.compare(out / 'move-order-a/replay.txt', out / 'move-order-b/replay.txt', out / 'move.diff')
        lines = (out / 'move-order-a/replay.txt').read_text().splitlines()
        actual = list(snapshots(lines[2:-1]))[-1]
        require(fields(lines[-1].split())['result'] == 'action_complete' and actual['tick'] > 0 and
                actual == dict(expected, tick=actual['tick']), 'post-move state differs from Windows UI')
        record['wineCheckpoints'] = 'PASS'
    record['player'] = 'PASS'
