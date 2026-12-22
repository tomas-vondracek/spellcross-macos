"""Split a known campaign at a strategic decision; compare the entire continuation."""

import json
import subprocess

from . import army, reference as ref
from .trace import require


def run_to_file(exe, args, folder, orders, slot=None):
    folder.mkdir()
    (folder / 'commands.txt').write_bytes(orders)
    with (folder / 'responses.jsonl').open('wb') as stdout, (folder / 'engine.log').open('wb') as stderr:
        mode = '--resume-campaign' if slot else '--campaign'
        result = subprocess.run([exe, mode, slot or args[0], *args[1:], 'scratch', '197', '100000', 'original'],
                                cwd=folder, input=orders, stdout=stdout, stderr=stderr, timeout=ref.TIMEOUT)
    require(result.returncode == 0, f'{mode} exited {result.returncode}: {folder}')
    return folder / 'responses.jsonl'


def run(exe, args, folder, orders, slot=None):
    return run_to_file(exe, args, folder, orders, slot).read_bytes().splitlines(keepends=True)


def check_trace(before, resumed, full):
    prefix, result = before.rsplit(b'result=mission_end ticks=', 1)
    header = before.split(b'\r\n', 1)[0] + b'\r\nresume=' + result
    require(resumed.startswith(header), 'resume clock or replay configuration changed')
    require(prefix + resumed[len(header):] == full, 'resumed tactical trace mismatch')


def contacts(folder):
    path = folder / 'scratch/contacts.jsonl'
    return path.read_bytes() if path.exists() else b''


def saved_slot(folder):
    path = folder / 'scratch/campaign.scstrategy'
    require(path.is_file() and path.stat().st_size > 0, 'native save produced no slot')
    return path


def check_split(name, state, save):
    require('save' in state['actions'], 'save unavailable at requested decision')
    selected = [u['uid'] for c, u in zip(state['companies'], save['units'], strict=True) if c['selected']]
    if name == 'research':
        require(state['allocation'] == 3 and save['research_state']['progress'] == {'104': 3} and
                save['research_state']['active_id'] == 104, 'expected partially researched project')
    elif name == 'attack':
        require(selected == [1, 2, 3, 4, 5] and 'launch 2' in state['actions'] and state['officers'],
                'expected entire attack group and available officer')
    else:
        require(name == 'army' and selected == [5] and state['commanders'] and
                [u['cooldown'] for u in save['units']] == [2, 3, 0, 1], 'expected recruitment and purchase')
        army.check_force(save, False)


def verify(exe, args, baseline, out, name, index, snapshots):
    # Count only strategic decisions. The split must not depend on a number
    # of attack/movement orders or a hard-coded replay tick.
    replies = (baseline / 'responses.jsonl').read_bytes().splitlines(keepends=True)
    commands = (baseline / 'commands.txt').read_bytes().splitlines(keepends=True)
    decisions = [i for i, reply in enumerate(replies) if json.loads(reply)['state']['phase'] == 'strategy']
    split = decisions[index]
    expected = snapshots(baseline)
    check_split(name, json.loads(replies[split])['state'], expected[index])
    out.mkdir()
    start, rest = out / 'start', out / 'rest'
    prefix = run(exe, args, start, b''.join(commands[:split+1]) + b'save\n')
    require(prefix == replies[:split+1] + [replies[split]], 'save changed player state')
    slot = saved_slot(start)
    digest = ref.digest(slot)
    # Save again at the end so we can branch from the resumed conquest.
    suffix = run(exe, args, rest, b'observe\n' + b''.join(commands[split+1:]) + b'save\n', slot)
    require(ref.digest(slot) == digest and suffix == replies[split:] + [replies[-1]],
            'resumed responses or source slot changed')
    saved_slot(rest)
    # Saving adds one repeated checkpoint. Resume has an initial private
    # checkpoint followed by a response to the explicit observe command.
    require(snapshots(start) == expected[:index+1] + [expected[index]], 'save changed private campaign state')
    require(snapshots(rest) == [expected[index]] + expected[index:] + [expected[-1]],
            'resumed strategic checkpoints differ')
    require(contacts(start) + contacts(rest) == contacts(baseline), 'resumed player visibility changed')
    check_trace(*[(f / 'scratch/replay.txt').read_bytes() for f in (start, rest, baseline)])
    return dict(decision=index, slotSHA256=digest, traceSHA256=ref.digest(rest / 'scratch/replay.txt'))


def verify_loss(exe, args, out, snapshots):
    # At full allocation, losing territory 2 cuts the limit from 10 to 3.
    # Spend the last 50 home points, then verify income stays at zero.
    slot = saved_slot(out / 'resume-army/start')
    loss, rest = out / 'loss', out / 'depleted'
    turns = b'end_turn\n' * 4 + b'allocate 0\nend_turn\nend_turn\n'
    rows = run(exe, args, loss, b'research 1\nallocate 10\nlaunch 2\nconfirm_retreat\nsave\n' + turns, slot)
    suffix = run(exe, args, rest, b'observe\n' + turns, saved_slot(loss))
    require(len(rows) == 12 and suffix == rows[4:] and rows[3] == rows[4] and
            all(json.loads(r)['ok'] for r in rows), 'changed orders after second resume')
    states = [json.loads(r)['state'] for r in rows]
    require(states[1]['allocation'] == 10 and states[3]['allocation'] == 3 and states[3]['income'] == 10,
            'lost territory still funds research')
    saves = snapshots(loss)
    require(snapshots(rest) == saves[3:] and saves[3] == saves[4], 'second resume changed strategic state')
    army.check_force(saves[3], True)
    require([s['money'] for s in states[5:]] == [57, 58, 59, 60, 60, 70, 70] and
            [s['income'] for s in states[-2:]] == [0, 0] and 104 in saves[-1]['research_state']['completed'] and
            {r['id']: r['remaining'] for r in saves[-1]['resources'] if r['id'] in (1, 2)} == {1: 0, 2: 160},
            'wrong research, resource depletion or occupied territory yield')


def verify_surrender(exe, args, out, snapshots):
    slot = saved_slot(out / 'resume-attack/rest')
    paused, refused, skipped = out / 'paused', out / 'refused', out / 'skipped'
    prompt = run(exe, args, paused, b'end_turn\nsave\n', slot)
    require(len(prompt) == 2 and json.loads(prompt[0])['state']['phase'] == 'decision' and
            json.loads(prompt[1]) == dict(ok=False, error='illegal_action', state=json.loads(prompt[0])['state']) and
            not (paused / 'scratch/campaign.scstrategy').exists() and len(snapshots(paused)) == 1,
            'decision EOF or save published a partial turn')
    no = run(exe, args, refused, b'end_turn\nno\n', slot)
    yes = run(exe, args, skipped, b'end_turn\nyes\nend_turn\nyes\n', slot)
    require(len(no) == 2 and len(yes) == 4 and no[0] == yes[0] == prompt[0] and
            all(json.loads(r)['ok'] for r in no + yes), 'surrender decisions failed')
    for folder, turn, money in ((refused, 6, 100), (skipped, 7, 130)):
        saves = snapshots(folder)
        army.check_force(saves[-1], True)
        require(len(saves) == turn - 4 and saves[-1]['turn'] == turn and saves[-1]['money'] == money and
                saves[-1]['statistics']['missions_failed'] == 0, 'surrender charged a battle or wrong income')
