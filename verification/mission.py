"""Check a completed native M01_01A run after the player process has exited."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .player import check_view
from .reference import ROOT, digest
from .trace import fields, require, snapshots


def check_heal(before, after):
    require(not any(a.startswith('attack ') for a in before['actions']), 'healed instead of shooting')
    selected = [u for u in before['units'] if u.get('selected')]
    treated = [u for u in after.get('units', []) if u.get('selected')]
    require(len(selected) == len(treated) == 1, 'missing healing unit')
    old, new = selected[0], treated[0]
    require(all(old[k] == new[k] for k in ('name', 'x', 'y', 'layer')) and
            old['ap'] > 0 and new['ap'] == 0 and 'heal' not in after['actions'], 'invalid healing cost')
    require(new['healthBar'] > old['healthBar'] and
            new['men'] + new['wounded'] == old['men'] + old['wounded'], 'invalid healing recovery')
    return (before['turn'], new['x'], new['y'], new['men'], new['wounded'])


def check_orders(commands, replies):
    require(len(commands) == len(replies) >= 2 and commands[0] == 'observe', 'incomplete order history')
    require(replies[-1] == {'ok': True, 'state': {'phase': 'victory', 'actions': []}},
            'missing player victory')
    attacks = Counter()
    heals = []
    turn = 1
    markers = replies[0]['state']['markers']
    for reply, action, result in zip(replies[:-1], commands[1:], replies[1:], strict=True):
        require(reply['ok'] is True, 'order rejected')
        state = reply['state']
        check_view(state)
        require(state['turn'] == turn and state['markers'] == markers, 'unexpected turn or goal change')
        require(action in state['actions'], 'unadvertised order')
        if action.startswith('attack '):
            selected = [u for u in state['units'] if u.get('selected')]
            require(len(selected) == 1, 'missing shooter')
            attacks[selected[0]['name']] += 1
        if action == 'heal':
            heals.append(check_heal(state, result['state']))
        if action == 'end_turn':
            turn += 1
    require(attacks['kpt.Alexander'] and sum(attacks.values()) > attacks['kpt.Alexander'],
            'expected captain and infantry attacks')
    return turn, markers, attacks, heals


def check_outcome(lines, turn, markers, heals=()):
    require(lines[:2] == ['format=1 seed=197 mode=original', 'before'], 'wrong trace header')
    result = fields(lines[-1].split())
    require(result['result'] == 'mission_end', 'incomplete mission')
    frames = snapshots(lines[2:-1])
    first = next(frames)
    goal = first['objectives'][0]
    require(goal['done'] == '0', 'objective already complete')
    captain = int(goal['trigger'])
    require([uid for uid, u in first['units'].items() if u['enemy'] == '0'] == [captain],
            'wrong starting unit')
    last = first
    treatments = []
    for frame in frames:
        require(last['state']['mission_pending'] == '0', 'continued after mission end')
        for uid, u in frame['units'].items():
            if (u['enemy'] == '0' and u.get('healing') == '1' and
                    last['units'].get(uid, {}).get('healing') != '1'):
                require(u['ap'] == '0', 'healing did not consume AP')
                treatments.append((-int(frame['state']['round']), int(u['x']), int(u['y']),
                                   int(u['man']), int(u['wounded'])))
        last = frame
    require(treatments == list(heals), 'healing differs from engine trace')
    state = last['state']
    require(0 < last['tick'] == int(result['ticks']) <= 100000 and int(state['round']) == -turn,
            'wrong victory timing')
    require(state['mission_pending'] == state['mission_success'] == '1' and state['campaign_defeat'] == '0',
            'engine did not confirm victory')
    require(last['objectives'] == {0: dict(goal, done='1')}, 'objective not completed')
    unit = last['units'][captain]
    tile = [int(unit['x']), int(unit['y'])]
    require(unit['enemy'] == unit['dead'] == '0' and int(unit['man']) > 0 and tile in markers,
            'Alexander did not reach a goal alive')
    return last['tick'], tile


def verify(folder):
    files = [folder / name for name in ('commands.txt', 'responses.jsonl', 'scratch/replay.txt')]
    require(all(p.resolve().is_relative_to((ROOT / 'local').resolve()) for p in files), 'expected private run')
    history, responses, trace = files
    commands = history.read_text().splitlines()
    replies = [json.loads(r) for r in responses.read_bytes().splitlines()]
    turn, markers, attacks, heals = check_orders(commands, replies)
    ticks, tile = check_outcome(trace.read_text().splitlines(), turn, markers, heals)
    return dict(turn=turn, ticks=ticks, tile=tile, orders=len(commands) - 1, attacks=attacks, heals=len(heals),
                hashes={p.name: digest(p) for p in files})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', nargs='+', type=Path)
    args = parser.parse_args()
    try:
        results = [verify(folder) for folder in args.runs]
        require(all(r == results[0] for r in results), 'mission runs differ')
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(victory=True, runs=len(results), **results[0]), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
