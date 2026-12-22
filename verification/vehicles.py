"""Defend the research income twice, then equip and deploy the reserve M113."""

from collections import deque
from contextlib import redirect_stdout
import json

from mission.play import session
from . import army, reference as ref, resume
from .finish import check_final_battle
from .player import check_contacts, check_view
from .trace import require, snapshots as tactical_snapshots
from .vehicle_rules import check_vehicle

FIRST = ('buy 7', 'buy 10', 'allocate 6', 'research 4', 'end_turn', 'end_turn', 'research 4', 'end_turn',
         'end_turn', 'end_turn', 'research 12', 'end_turn', 'yes', 'hire 1', 'post_host 7 1', 'host 1 1',
         'post 12 2', 'appoint 2 battalion 2', 'host 2 12', 'formation 1', 'formation 2', 'company 8',
         'company 9', 'company 10', 'deploy 3', 'place 24 21', 'place 24 20', 'place 24 22', 'place 24 19',
         'place 23 21', 'place 25 21', 'place 24 23', 'place 23 20', 'place 25 20', 'place 23 22', 'place 25 22', 'finish')
SECOND = ('buy 6', 'buy 6', 'post_host 7 1', 'post_host 8 1', 'host 1 1', 'end_turn', 'recruit 2 1',
          'recruit 3 1', 'recruit 4 1', 'research 4', 'end_turn', 'yes', 'formation 1', 'company 3', 'company 4',
          'company 5', 'deploy 3', 'place 10 37', 'place 10 38', 'place 9 37', 'place 10 39', 'place 9 36',
          'place 11 36', 'place 9 38', 'finish')
DIGESTS = ('68dd6b7037c3fab05a98cae7b2639422ae53b42d42cf0b1e9fd130f24cf895d3',
           '36776ba958f0398a5178ea9d2361c69f902941ef85c70a52e92f025d03dcc286')


FORCES = ([41, 41, 37, 56, 61, 41, 55, 38, 55, 55, 41], [61]*2 + [37]*6 + [38]*3 + [48]*2,
          [55]*4 + [61]*10 + [37]*12 + [38]*5 + [48])


def attack(index, *, completed, lost=False):
    turn = 7 + 2*index
    return dict(attack_id=index+1, territory_id=3, conquest_turn=turn, trigger_turn=turn, counter_mission='r0303',
                triggered=True, completed=completed, territory_lost=lost,
                enemy_units=[] if completed and not lost else FORCES[index])


def check_return(after, index):
    # UID, type, recovered health, cumulative XP, level. The M113 stayed home.
    expected = ([(5, 29, 100, 1417, 3), (7, 25, 20, 1866, 2), (10, 25, 70, 625, 2), (12, 25, 80, 1225, 2),
                 (17, 0, 97, 92, 1), (18, 18, 100, 0, 1)],
                [(5, 29, 100, 2015, 3), (10, 25, 100, 1265, 2), (12, 25, 100, 1410, 2), (17, 0, 65, 272, 2),
                 (18, 18, 100, 0, 1), (20, 25, 90, 409, 2), (21, 25, 100, 466, 2)])[index]
    require([(u['uid'], u['unit_id'], u['health'], u['experience'], u['level']) for u in after['units']] == expected
            and all(u['temporary'] == (u['uid'] == 17) and u['cooldown'] == u['cooldown_reason'] == int(u['uid'] != 18)
                    for u in after['units']), 'incorrect defence recovery, experience or cooldown')
    stats = after['statistics']
    require(stats['level_alliance'] == dict(light=5+index, heavy=1, air=0, commanders=1) and
            stats['level_enemy'] == dict(light=(7, 20)[index], heavy=4, air=0, commanders=0) and
            stats['all_alliance'] == dict(light=13+index, heavy=1, air=0, commanders=2) and
            stats['all_enemy'] == dict(light=(93, 106)[index], heavy=6, air=4, commanders=0), 'wrong defence losses')


def check_defence(folder, states, saves, index):
    setup = (FIRST, SECOND)[index]
    start, end = ((56963, 65584), (65584, 72999))[index]
    lines = (folder / 'scratch/replay.txt').read_text().splitlines()
    require(lines[:3] == ['format=1 seed=197 mode=original', f'resume={start}', f'boundary={start}'] and
            lines[-1] == f'result=mission_end ticks={end}', 'wrong chapter 3 defence clock')
    frames = tactical_snapshots(lines[3:-1])
    first = last = next(frames)
    for frame in frames:
        require(frame['tick'] > start, 'defence clock reset')
        last = frame
    before, after = saves[-2:]
    selected = [u for u in before['units'] if u['uid'] != 18]
    deployed = [(u['uid'], u['unit_id']) for u in selected]
    returned = check_final_battle(first, last, deployed)
    expected = ([(5, 10, 0), (7, 1, 1), (10, 3, 4), (12, 1, 7), (17, 90, 7)],
                [(5, 3, 7), (10, 10, 0), (12, 10, 0), (17, 19, 46), (20, 6, 3), (21, 10, 0)])[index]
    require(returned == expected and last['tick'] == end and last['state']['round'] == str(11-index),
            'wrong chapter 3 tactical result')
    prompt, = [s for s in states if s['phase'] == 'decision']
    army.check_prompt(prompt, 'území 3!')
    battle = states[len(setup):-1]
    for state, record in zip(battle, resume.contacts(folder).splitlines(), strict=True):
        check_view(state, 'M03_03')
        check_contacts(state, json.loads(record))
    friends = [u for u in battle[0]['units'] if u['side'] == 'friendly']
    require([u['formation']['level'] for u in friends] == ([1]*7 + [0]*3 + [1] if not index else [1, 1, 0, 0, 0, 1, 1])
            and [u['name'] for u in friends if u['formation']['host']] == (['Hummer'] if index else ['Hummer', 'AMX 13'])
            and [f"place {u['x']} {u['y']}" for u in friends] == list(setup[-len(friends)-1:-1]),
            'wrong placement or officer bonuses')
    require(states[-1]['lastBattle'] == 'victory' and states[-1]['income'] == 20 and after['owned_territories'] == [1, 3]
            and before['money'] == after['money'] == (150, 48)[index] and after['player'] == dict(before['player'], actions=5+index)
            and after['statistics']['missions_completed'] == 6+index and after['statistics']['missions_failed'] == 0
            and after['statistics']['territories_lost'] == 0 and after['turn'] == 7 + 2*index,
            'defence changed rewards or ownership')
    earlier = [attack(i, completed=True) for i in range(index)]
    require(before['mission_flow']['counter_attacks'] == earlier + [attack(index, completed=False)] and
            after['mission_flow']['counter_attacks'] == earlier + [attack(index, completed=True)] and
            sorted(int(u['type']) for u in first['units'].values() if u['enemy'] == '1') == sorted(FORCES[index]),
            'wrong generated force or defence left an occupation')
    check_return(after, index)
    reserve, = [u for u in before['units'] if u['uid'] == 18]
    require(reserve in after['units'] and reserve['unit_id'] == 18 and reserve['cooldown'] == 0 and
            [u['uid'] for u in after['units'] if u != reserve] == [uid for uid, _, _ in returned] and
            after['player_commanders'] == [dict(name='Kalinin', uid=1, rank=1, battles_fought=11+index)],
            'lost reserve, combatant identity or officer experience')


def verify(exe, args, out, snapshots, check_strategy, evidence):
    # Compare two separately piloted defences with one uninterrupted replay.
    origin = slot = resume.saved_slot(out / 'finale-replay')
    source = out / 'finale'
    prior = snapshots(source)[-1]
    with (source / 'responses.jsonl').open('rb') as stream:
        previous = deque(stream, maxlen=1)[0]
    commands, replies, checkpoints, contacts, traces, results = [], [], [], [], [], []
    for index, setup in enumerate((FIRST, SECOND)):
        folder = out / f'hold-{index+1}'
        folder.mkdir()
        with (folder / 'pilot.log').open('w') as log, redirect_stdout(log):
            outcome = session(folder, None, 350, campaign=True, executable=exe, resume_slot=slot,
                              setup=setup, battle_policy='guard')
        require(outcome == 'victory' and ref.digest(folder / 'commands.txt') == DIGESTS[index], 'guard orders changed')
        orders = (folder / 'commands.txt').read_bytes().splitlines(keepends=True)
        rows = (folder / 'responses.jsonl').read_bytes().splitlines(keepends=True)
        states = [json.loads(row)['state'] for row in rows]
        saves = snapshots(folder)
        require(rows[0] == previous and saves[0] == saves[1] == prior, 'changed chapter 3 handoff')
        for state, save in zip((s for s in states if s['phase'] == 'strategy'), saves[1:], strict=True):
            check_strategy(state, save, chapter=3)
        require(all(o.decode().strip() in s['actions'] for s, o in zip(states[:-1], orders[1:], strict=True)),
                'unadvertised defence order')
        check_defence(folder, states, saves, index)
        results.append(evidence(folder, saves))
        prior, previous = saves[-1], rows[-1]
        commands.extend(orders[index:])
        replies.extend(rows[index:])
        checkpoints.extend(saves[2*index:])
        contacts.append(resume.contacts(folder))
        traces.append((folder / 'scratch/replay.txt').read_bytes())
        replay = out / f'hold-{index+1}-replay'
        replayed = resume.run(exe, args, replay, b''.join(commands) + b'save\n', origin)
        require(replayed == replies + [previous] and snapshots(replay) == checkpoints + [prior] and
                resume.contacts(replay) == b''.join(contacts), 'uninterrupted defence replay differs')
        trace = (replay / 'scratch/replay.txt').read_bytes()
        if index:
            resume.check_trace(*traces, trace)
        else:
            require(trace == traces[0], 'first guard trace changed')
        slot = resume.saved_slot(replay)
    verify_queue(exe, args, out, slot, previous, prior, snapshots, check_strategy)
    return results


# Declining the third attack leaves three research points for the final
# armour tick. Queue both slots, refund both, then repeat and save mid-job.
QUEUE = ('observe', 'end_turn', 'end_turn', 'no', 'upgrade 5 1', 'upgrade 5 1', 'upgrade 5 1', 'company 5',
         'cancel 5', 'upgrade 5 1', 'upgrade 5 1', 'save')
DEPLOY = ('end_turn', 'cancel 5', 'company 5', 'end_turn', 'company 5', 'launch 2')


def verify_queue(exe, args, out, slot, previous, prior, snapshots, check_strategy):
    folder, rest = out / 'vehicle', out / 'vehicle-restored'
    orders = QUEUE + DEPLOY
    rows = resume.run(exe, args, folder, ('\n'.join(orders) + '\n').encode(), slot)
    after = resume.run(exe, args, rest, ('observe\n' + '\n'.join(DEPLOY) + '\n').encode(), resume.saved_slot(folder))
    saves = snapshots(folder)
    require(rows[0] == previous and saves[0] == saves[1] == prior and rows[len(QUEUE)-1:] == after and
            snapshots(rest) == saves[len(QUEUE)-2:] and resume.contacts(folder) == resume.contacts(rest) and
            (folder / 'scratch/replay.txt').read_bytes() == (rest / 'scratch/replay.txt').read_bytes(),
            'vehicle upgrade split changed gameplay')
    states, records = [], {}
    it = iter(saves[1:])
    for i, (order, row) in enumerate(zip(orders, rows, strict=True)):
        reply = json.loads(row)
        state = reply['state']
        legal = i not in (6, 7, 13, 14)
        require(reply['ok'] is legal and (i == 0 or (order in states[-1]['actions']) == legal),
                f'wrong equipment action {i}: {order}')
        if state['phase'] == 'strategy':
            records[i] = next(it)
            check_strategy(state, records[i], chapter=3)
        if not legal or order == 'save':
            require(state == states[-1] and records[i] == records[i-1], 'vehicle rejection or save mutated state')
        states.append(state)
    require(next(it, None) is None and len(records) == len(orders)-2, 'extra vehicle checkpoint')
    army.check_prompt(states[2], 'území 3!')
    research = records[3]['research_state']
    require(research['completed'] == [56, 84, 89, 101] and research['progress'] == {'56': 9, '84': 12, '89': 18, '101': 15}
            and records[3]['owned_territories'] == [1] and records[3]['statistics']['territories_lost'] == 1 and
            records[3]['statistics']['missions_failed'] == 0 and records[3]['mission_flow']['counter_attacks'] ==
            prior['mission_flow']['counter_attacks'] + [attack(2, completed=True, lost=True)],
            'incorrect research or surrender')
    require(records[8] == records[3] and records[10] == records[5], 'wrong two-slot refund or repurchase')
    indices = (3, 4, 5, 12, 15)
    check_vehicle([states[i] for i in indices], [records[i] for i in indices])
    battle = states[-1]
    check_view(battle, 'M03_02A')
    check_contacts(battle, json.loads(resume.contacts(rest)))
    vehicle, = [u for u in battle['units'] if u['side'] == 'friendly']
    require(vehicle['name'] == 'M113' and vehicle['equipment'] == dict(move=0, defence=1, attack=0, shots=0, range=0),
            'incorrect combined engine and armour effects')
    # Isolate each effect. The speed increase and armour penalty cancel out
    # in the joint deployment and could conceal two ignored modifiers.
    for module, move, defence in ((1, 1, 0), (2, -1, 1)):
        single = out / f'vehicle-slot-{module}'
        branch = f'cancel 5\nupgrade 5 {module}\nend_turn\nend_turn\ncompany 5\nlaunch 2\n'.encode()
        replies = [json.loads(r) for r in resume.run(exe, args, single, branch, resume.saved_slot(folder))]
        require(len(replies) == 6 and all(r['ok'] for r in replies) and replies[0]['state'] == states[8],
                'single module branch or refund changed')
        view = replies[-1]['state']
        check_view(view, 'M03_02A')
        check_contacts(view, json.loads(resume.contacts(single)))
        unit, = [u for u in view['units'] if u['side'] == 'friendly']
        require(unit['name'] == 'M113' and unit['equipment'] == dict(move=move, defence=defence, attack=0, shots=0, range=0),
                'incorrect individual vehicle effect')
