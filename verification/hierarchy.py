"""Exercise the two infantry identities as members of a real battalion."""

import json

from . import resume
from .player import check_contacts, check_view
from .trace import require, snapshots as tactical_snapshots


SETUP = ('observe', 'company 2', 'company 4', 'company 5', 'hire 1',
         'post 1 1', 'post 2 1', 'post 3 1', 'post 2 2', 'appoint 1 regiment 1',
         'appoint 1 battalion 1', 'host 1 4', 'host 1 2', 'unhost 1', 'host 1 2',
         'withdraw 2', 'post_host 2 1', 'relieve 1', 'appoint 1 battalion 1',
         'host 1 2', 'formation 1', 'save')
SORTIES = ('launch 2', 'confirm_retreat', 'end_turn', 'formation 1', 'deploy 2',
           'place 7 15', 'place 7 14', 'place 12 15', 'finish', 'select 7 14 land',
           'move 4 8', 'confirm_retreat')


def check_host(save, battles):
    require(save['player_commanders'] == [dict(uid=1, name='Kalinin', rank=1, battles_fought=battles)],
            'incorrect officer experience')
    slots = {h['slot']: h for h in save['hierarchy']}
    require(len(slots) == 5 and slots['battalion_1_commander']['commander_uid'] == 1 and
            slots['battalion_1_commander']['assigned_unit_uid'] == slots['battalion_1_commander_unit']['unit_uid'] == 2
            and [slots[f'battalion_1_unit_{i}']['unit_uid'] for i in (1, 2, 3)] == [1, 2, 3],
            'wrong company carries officer')


def check_casualty(save):
    require(not save['player_commanders'] and [u['uid'] for u in save['units']] == [1, 3, 4, 5] and
            save['statistics']['all_alliance'] == dict(light=2, heavy=0, air=0, commanders=1) and
            [(h['slot'], h['unit_uid']) for h in save['hierarchy']] ==
            [('battalion_1_unit_1', 1), ('battalion_1_unit_3', 3)], 'wrong host or officer lost')


def verify(exe, args, out, snapshots, check_strategy):
    baseline, restored, partial = out / 'formation', out / 'formation-restored', out / 'partial'
    slot = resume.saved_slot(out / 'resume-attack/start')
    orders = SETUP + SORTIES
    rows = resume.run(exe, args, baseline, ('\n'.join(orders) + '\n').encode(), slot)
    checkpoint = resume.saved_slot(baseline)
    after = resume.run(exe, args, restored, ('observe\n' + '\n'.join(SORTIES) + '\n').encode(), checkpoint)
    require(len(rows) == len(orders) and rows[len(SETUP)-1:] == after and
            resume.contacts(baseline) == resume.contacts(restored) and
            (baseline / 'scratch/replay.txt').read_bytes() == (restored / 'scratch/replay.txt').read_bytes(),
            'formation continuation differs')
    saves = snapshots(baseline)
    require(len(saves) == len(SETUP) + 5 and snapshots(restored) == saves[len(SETUP)-1:],
            'private hierarchy changed across resume')
    replies = [json.loads(row) for row in rows]
    states = [r['state'] for r in replies]
    strategic = [s for s in states if s['phase'] == 'strategy']
    for state, snapshot in zip(strategic, saves[1:], strict=True):
        check_strategy(state, snapshot)
    for i, (order, reply) in enumerate(zip(orders, replies, strict=True)):
        legal = i not in (8, 9, 11)
        require(reply['ok'] is legal and (i == 0 or (order in states[i-1]['actions']) == legal),
                f'wrong hierarchy action: {order}')
        if not legal or order == 'save':
            require(states[i] == states[i-1] and saves[i] == saves[i+1], 'changed denied order or save')
    require([states[i]['formations'][0]['host'] for i in range(12, 20)] == [2, 0, 2, 0, 2, 0, 0, 2] and
            'post_host 2 1' in states[15]['actions'] and 'post 2 1' not in states[15]['actions'],
            'host transfer or detachment changed')
    active = dict(tier='battalion', number=1, commander=1, host=2, active=True, ready=True, members=[1, 2, 3])
    require(states[21]['formations'] == states[24]['formations'] == [active] and
            states[23]['formations'] == [dict(active, ready=False)] and 'formation 1' not in states[23]['actions'] and
            [u['selected'] for u in states[20]['companies']] == [True, True, True, False, False],
            'incorrect formation readiness or selection')
    check_host(saves[22], 6)
    check_host(saves[23], 7)
    contacts = resume.contacts(baseline).splitlines()
    for (i, host), record in zip(((22, (7, 15)), (30, (7, 14)), (31, (7, 14)), (32, (4, 8))), contacts, strict=True):
        state = states[i]
        check_view(state, 'M02_02A' if i == 22 else 'M02_02B')
        check_contacts(state, json.loads(record))
        friends = [u for u in state['units'] if u['side'] == 'friendly']
        require(len(friends) == 3 and all(u['formation']['level'] == 1 for u in friends) and
                [(u['x'], u['y']) for u in friends if u['formation']['host']] == [host], 'wrong battalion bonus or host')
    check_casualty(saves[-1])
    require(states[-1]['formations'] == [dict(active, host=0, commander=0, active=False, ready=False, members=[1, 2])],
            'dead officer retained in public hierarchy')

    # Leave the host home. Its battalion must not give a bonus or officer XP.
    subset = resume.run(exe, args, partial, b'company 2\nlaunch 2\nconfirm_retreat\n', checkpoint)
    require(len(subset) == 3 and all(json.loads(r)['ok'] for r in subset), 'partial deployment failed')
    view = json.loads(subset[1])['state']
    check_view(view, 'M02_02A')
    check_contacts(view, json.loads(resume.contacts(partial)))
    friends = [u for u in view['units'] if u['side'] == 'friendly']
    require(len(friends) == 2 and all(u['formation'] == dict(level=0, attack=0, defence=0, host=False)
                                      for u in friends), 'absent commander granted bonuses')
    trace = (partial / 'scratch/replay.txt').read_text().splitlines()
    start, end = [i for i, line in enumerate(trace) if line.startswith('boundary=')]
    launch, = tactical_snapshots(trace[start+1:end])
    retreat, = tactical_snapshots(trace[end+1:-1])
    for snap in (launch, retreat):
        require(sorted(int(u['uid']) for u in snap['units'].values() if u['enemy'] == '0') == [1, 3],
                'absent officer or host deployed')
    final = snapshots(partial)[-1]
    require(retreat['state']['mission_pending'] == '1' and retreat['state']['mission_success'] == '0' and
            json.loads(subset[-1])['state']['lastBattle'] == 'defeat' and final['statistics']['missions_failed'] == 1,
            'missing partial formation debrief')
    check_host(final, 6)
