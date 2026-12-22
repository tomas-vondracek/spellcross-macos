"""Play two branches of the Czech counterattack: hold the sector or retake it."""

from contextlib import redirect_stdout
import json

from mission.play import session
from . import army, reference as ref, resume
from .player import check_contacts, check_view
from .sector import SETUP as SECTOR, check_sector
from .trace import require, snapshots as tactical_snapshots

# Strategic and placement fixtures only. The isolated pilots choose every
# tactical order. Pin their combined output, never feed it back to the pilots.
RECAPTURE = ('hire 1', 'post 1 1', 'post 2 1', 'post 3 1', 'appoint 1 battalion 1', 'host 1 3',
             'buy 6', 'end_turn', 'no', 'buy 5', 'end_turn', 'end_turn', 'formation 1',
             'company 4', 'company 5', 'launch 2')
CONQUEST = ('hire 1', 'post 1 1', 'post 3 1', 'post 4 1', 'post 5 1', 'appoint 1 battalion 1',
            'host 1 5', 'launch 2')
DEFENCE = ('end_turn', 'yes', 'formation 1', 'deploy 2', 'place 4 16', 'place 5 16', 'place 4 17',
           'place 5 15', 'finish')
ORDERS = {
    'sector': 'b18a3d0f66de44851259b7b85d6ff906f068ebc1743bdd052ebd7ac219784d20',
    'recapture': 'faf2c29d6ec8062a20ca615dbf9e97e9cd3e65c25b2f27387b75419384ab4b88',
    'battalion': '766117ca0561834daffe8f8b793028de634ca6f6081a2d193c4f5ce6b5a1a839',
    'defence': '53b3d00f17ab9944b4ba254fa7d43030137b9854dd85f6773f2152c5e8bc8bfc',
}


def check_ownership(state, save, pools):
    require(state['income'] == 30 and state['territories'] == [
        dict(number=1, owned=True, attackable=False, remaining=pools[0]),
        dict(number=2, owned=True, attackable=False, remaining=pools[1]),
        *(dict(number=n, owned=False, attackable=True) for n in (3, 4, 6))] and
        save['owned_territories'] == [1, 2] and
        [(r['id'], r['remaining']) for r in save['resources'] if r['id'] in (1, 2)] == [(1, pools[0]), (2, pools[1])],
        'wrong ownership or income')
    require(all(a['completed'] and not a['territory_lost'] and not a['enemy_units']
                for a in save['mission_flow']['counter_attacks']), 'occupation survived victory')


def check_battle(folder, states, setup, start, end, turn, survivors):
    mission = {CONQUEST: 'M02_02A', SECTOR: 'M02_04A', RECAPTURE: 'M02_02', DEFENCE: 'M02_02'}[setup]
    states = states[len(setup):-1]
    lines = (folder / 'scratch/replay.txt').read_text().splitlines()
    require(lines[:3] == ['format=1 seed=197 mode=original', f'resume={start}', f'boundary={start}'] and
            lines[-1] == f'result=mission_end ticks={end}', 'wrong battle clock')
    frames = tactical_snapshots(lines[3:-1])
    first = last = next(frames)
    milestones = []
    for frame in frames:
        if setup == SECTOR and frame['objectives'] != last['objectives']:
            done = sum(o['done'] == '1' for o in frame['objectives'].values())
            milestones.append((int(frame['state']['round']), done))
        require(frame['tick'] > start, 'battle clock reset after resume')
        last = frame
    require(first['state']['round'] == '1' and first['state']['mission_pending'] == first['state']['mission_success'] == '0'
            and first['objectives'][0]['done'] == '0' and last['tick'] == end and last['state']['round'] == str(turn)
            and last['state']['mission_pending'] == last['state']['mission_success'] == '1'
            and last['state']['campaign_defeat'] == '0' and last['objectives'][0]['done'] == '1',
            'unconfirmed victory')
    require(sorted((int(u['uid']), int(u['man']), int(u['wounded'])) for u in last['units'].values()
                   if u['dead'] == '0') == survivors, 'wrong tactical survivors')
    for state, record in zip(states, resume.contacts(folder).splitlines(), strict=True):
        check_view(state, mission)
        check_contacts(state, json.loads(record))
    friends = [u for u in states[0]['units'] if u['side'] == 'friendly']
    levels = {CONQUEST: [1, 0, 1, 1, 1], RECAPTURE: [1, 1, 1, 0, 0], DEFENCE: [1, 1, 1, 1],
              SECTOR: [1, 1, 1, 1, 0, 0, 0]}
    if setup == SECTOR:
        progress = [s['objectives']['done'] for s in states]
        public = [(s['turn'], n) for s, n, prior in zip(states[1:], progress[1:], progress[:-1], strict=True)
                  if n != prior]
        require(progress[0] == 0 and milestones == public + [(turn, 6)] and
                public == [(16, 1), (17, 2), (19, 3), (39, 4), (46, 5)] and
                [o['type'] for o in first['objectives'].values()] == ['6'] + ['2'] * 5 and
                len(last['objectives']) == 6 and all(o['done'] == '1' for o in last['objectives'].values()),
                'incorrect six-objective mission progress')
    require([u['formation']['level'] for u in friends] == levels[setup] and
            [u['name'] for u in friends if u['formation']['host']] == ['Hummer'] and
            states[-1]['turn'] == turn, 'wrong formation, host or final turn')
    return list(first['units'].values())


def check_generated(folder, states, saves, defence):
    before, after = saves[-2:]
    army.check_force(before, not defence)
    slots = {h['slot']: h for h in before['hierarchy']}
    require(slots['battalion_1_commander']['commander_uid'] == 1 and
            slots['battalion_1_commander']['assigned_unit_uid'] == slots['battalion_1_commander_unit']['unit_uid'] == 5,
            'incorrect officer host')
    require(before['turn'] == after['turn'] == (6 if defence else 8) and
            before['money'] == after['money'] == (120 if defence else 24) and
            before['player']['experience'] == after['player']['experience'] == 40 and
            before['resources'] == after['resources'], 'generated battle repeated rewards or changed pools')
    stats = after['statistics']
    expected = (3, 0, 1, 0) if defence else (3, 0, 2, 1)
    require((stats['missions_completed'], stats['missions_failed'], stats['territories_conquered'],
             stats['territories_lost']) == expected and
            stats['all_enemy'] == stats['level_enemy'] == dict(light=33, heavy=0, air=3, commanders=0) and
            stats['all_alliance'] == stats['level_alliance'] == dict(light=4 if defence else 7, heavy=0, air=0,
                                                                    commanders=int(not defence)),
            'incorrect generated battle losses or victory count')
    if defence:
        army.check_prompt(states[1], 'území 2')
        units = check_battle(folder, states, DEFENCE, 16465, 23239, 14, [(1, 1, 32), (5, 6, 4)])
        deployed = [(1, 0, 4, 16), (3, 2, 5, 16), (4, 3, 4, 17), (5, 29, 5, 15)]
        survivors = [(1, 0, 33, 1, 108), (5, 29, 100, 1, 274)]
        attack, = before['mission_flow']['counter_attacks']
        require(after['mission_flow']['counter_attacks'] == [dict(attack, completed=True, enemy_units=[])] and
                after['player_commanders'] == [dict(uid=1, name='Kalinin', rank=1, battles_fought=8)] and
                states[-1]['formations'] == [dict(tier='battalion', number=1, commander=1, host=2,
                                                  active=False, ready=False, members=[1, 2])],
                'defence lost the officer, left an active attack or retained dead companies')
    else:
        army.check_prompt(states[8], 'území 2')
        units = check_battle(folder, states, RECAPTURE, 17857, 23059, 12, [(2, 74, 8)])
        deployed = [(2, 0, 14, 14), (3, 2, 16, 13), (5, 29, 15, 13), (6, 25, 14, 13), (7, 5, 14, 12)]
        survivors = [(2, 0, 82, 2, 354)]
        require(states[9]['income'] == 10 and not after['mission_flow']['counter_attacks'] and
                not after['player_commanders'] and after['hierarchy'] ==
                [dict(slot='battalion_1_unit_1', unit_uid=2, commander_uid=0, assigned_unit_uid=0)],
                'occupation or officer persisted after recapture')
    require(sorted(int(u['type']) for u in units if u['enemy'] == '1') == army.FORCE and
            sorted(tuple(int(u[k]) for k in ('uid', 'type', 'x', 'y')) for u in units if u['enemy'] == '0') == deployed,
            'wrong generated forces or positions')
    require([(u['uid'], u['unit_id'], u['health'], u['level'], u['experience']) for u in after['units']] == survivors
            and all(u['cooldown'] == u['cooldown_reason'] == 1 for u in after['units']),
            'wrong survivor, recovery or cooldown')


def verify(exe, args, out, snapshots, check_strategy, evidence):
    results = {}
    for name, setup, source in [('recapture', RECAPTURE, 'resume-attack/rest'),
                                ('battalion', CONQUEST, 'resume-attack/start'),
                                ('defence', DEFENCE, 'battalion-replay'),
                                ('sector', SECTOR, 'defence-replay')]:
        slot = resume.saved_slot(out / source)
        played, replay = out / name, out / f'{name}-replay'
        played.mkdir()
        patrol = name in ('battalion', 'sector')
        policy = 'patrol' if patrol else 'guard'
        with (played / 'pilot.log').open('w') as log, redirect_stdout(log):
            outcome = session(played, None, 1200, campaign=True, executable=exe, resume_slot=slot,
                              setup=setup, battle_policy=policy)
        require(outcome == 'victory' and ref.digest(played / 'commands.txt') == ORDERS[name], f'{name} pilot changed')
        commands = (played / 'commands.txt').read_bytes()
        replies = (played / 'responses.jsonl').read_bytes().splitlines(keepends=True)
        states = [json.loads(r)['state'] for r in replies]
        for previous, order in zip(states[:-1], commands.decode().splitlines()[1:], strict=True):
            require(order in previous['actions'], f'unadvertised {name} order')
        saves = snapshots(played)
        # The replay may advance past its save. Compare to the original victory.
        previous_run = out / source.removesuffix('-replay')
        source_reply = (previous_run / 'responses.jsonl').read_bytes().splitlines(keepends=True)[-1]
        require(saves[0] == saves[1] == snapshots(previous_run)[-1] and replies[0] == source_reply and
                states[-1]['lastBattle'] == 'victory', 'changed campaign handoff or unexpected strategic return')
        require(not any(c['selected'] for c in states[-1]['companies']) and
                not any(a.startswith('company ') for a in states[-1]['actions']), 'returning companies selectable')
        for state, save in zip((s for s in states if s['phase'] == 'strategy'), saves[1:], strict=True):
            check_strategy(state, save)
        if name == 'battalion':
            check_battle(played, states, CONQUEST, 6982, 16465, 36,
                         [(1, 100, 0), (3, 20, 0), (4, 9, 6), (5, 10, 0)])
            require(saves[-1]['money'] == 90 and saves[-1]['player']['experience'] == 40 and
                    saves[-1]['player_commanders'] == [dict(uid=1, name='Kalinin', rank=1, battles_fought=7)],
                    'incorrect battalion conquest rewards')
        elif name == 'sector':
            units = check_battle(played, states, SECTOR, 23239, 35247, 74,
                                 [(5, 5, 4), (6, 19, 0), (7, 10, 0), (8, 95, 0), (10, 8, 0)])
            check_sector(saves[-2], saves[-1], states, units)
        else:
            check_generated(played, states, saves, name == 'defence')
        if name != 'sector':
            pools = {'battalion': (60, 180), 'defence': (50, 160), 'recapture': (30, 180)}[name]
            check_ownership(states[-1], saves[-1], pools)
        results[name] = evidence(played, saves)

        # Replay the actual orders and save the victory. After generated
        # battles, also resume separately and check the next income tick.
        suffix = b'save\n' if patrol else b'save\nend_turn\n'
        rows = resume.run(exe, args, replay, commands + suffix, slot)
        continued = snapshots(replay)
        require(rows[:len(replies)+1] == replies + [replies[-1]] and continued[:len(saves)+1] == saves + [saves[-1]]
                and resume.contacts(played) == resume.contacts(replay) and
                (played / 'scratch/replay.txt').read_bytes() == (replay / 'scratch/replay.txt').read_bytes(),
                f'{name} replay differs')
        if patrol:
            continue
        rest = out / f'{name}-restored'
        restored = resume.run(exe, args, rest, b'observe\nend_turn\n', resume.saved_slot(replay))
        require(restored == rows[-2:] and snapshots(rest) == continued[-3:] and not resume.contacts(rest),
                f'{name} continuation differs')
        resume.check_trace(*[(f / 'scratch/replay.txt').read_bytes() for f in (played, rest, replay)])
        final = json.loads(restored[-1])['state']
        check_strategy(final, continued[-1])
        check_ownership(final, continued[-1], (pools[0]-10, pools[1]-20))
        ready = {f'company {i+1}' for i in range(len(saves[-1]['units']))}
        require(final['turn'] == states[-1]['turn'] + 1 and final['money'] == states[-1]['money'] + 30 and
                {a for a in final['actions'] if a.startswith('company ')} == ready and
                not any(c['selected'] for c in final['companies']) and
                continued[-1]['units'] == [dict(u, cooldown=0, cooldown_reason=0) for u in saves[-1]['units']],
                'wrong restored income, roster or cooldown')
    return results
