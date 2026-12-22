"""Earn the chapter 2 transition and compare chapter 3 before and after reload."""

from collections import deque
from contextlib import redirect_stdout
import json

from mission.play import session
from . import chapters, reference as ref, resume
from .player import check_contacts, check_view
from .trace import require, snapshots as tactical_snapshots

SETUP = ('hire 1', 'buy 2', 'buy 6', 'post_host 4 1', 'host 1 1', 'post 5 2', 'post 6 2', 'post 7 2',
         'appoint 2 battalion 2', 'host 2 6', 'end_turn', 'end_turn', 'buy 5', 'post_host 8 2', 'host 2 6',
         'recruit 1 1', 'recruit 2 1', 'recruit 4 1', 'recruit 5 1', 'end_turn', 'buy 6', 'end_turn', 'end_turn',
         'formation 1', 'formation 2', 'company 9', 'launch 5')
ORDERS = '58de2225d13411f2cf5b5100207cdf8aa1c0149a2923d5c4a4dc09c0c7a0cc4b'
DEPLOYED = [(5, 29), (6, 5), (7, 25), (8, 1), (10, 25), (11, 1), (12, 25), (13, 5), (14, 25)]


def check_final_battle(first, last, expected):
    fs, ls = first['state'], last['state']
    require(fs['mission_pending'] == fs['mission_success'] == '0' and fs['round'] == '1', 'initial mission state')

    def living(units, enemy):
        return [u for u in units.values() if u['enemy'] == enemy and u['dead'] == '0']

    initial = living(first['units'], '0')
    pairs = [(int(u['uid']), int(u['type'])) for u in initial]
    require(len(pairs) == len({uid for uid, _ in pairs}), 'duplicate initial company')
    require(sorted(pairs) == expected, 'initial units do not match expected')
    objectives = first['objectives']
    require(len(objectives) == 1 and objectives.keys() == last['objectives'].keys(), 'objective count')
    key, = objectives
    require(objectives[key]['type'] == '6' and objectives[key]['done'] == '0' and
            last['objectives'][key] == dict(objectives[key], done='1'), 'objective not completed')
    require(ls['mission_pending'] == ls['mission_success'] == '1' and ls['campaign_defeat'] == '0', 'final state')
    require(living(first['units'], '1') and not living(last['units'], '1'), 'missing enemy force or incomplete victory')
    survivors = living(last['units'], '0')
    require(survivors and len({u['uid'] for u in survivors}) == len(survivors) and
            all((int(u['uid']), int(u['type'])) in pairs for u in survivors), 'invalid friendly survivors')
    return sorted((int(u['uid']), int(u['man']), int(u['wounded'])) for u in survivors)


def check_result(before, after, public):
    require(before['turn'] == 18 and before['money'] == 41 and before['player']['experience'] == 70 and
            [(u['uid'], u['unit_id']) for u in before['units']] == DEPLOYED and
            all(u['health'] == 100 and not u['cooldown'] and not u['temporary'] for u in before['units']),
            'incorrect reinforcement or launch roster')
    require(public['lastBattle'] == 'victory' and after['turn'] == 1 and after['money'] == before['money'] + 250 and
            after['player'] == dict(before['player'], experience=220, actions=4, rank=2) and
            after['research_state'] == before['research_state'], 'wrong chapter rewards, player or research')
    chapters.check_intro(3, public, after, allocation=0)
    require(after['owned_territories'] == [1, 3] and
            [(t['number'], t['remaining']) for t in public['territories'] if t['owned']] == [(1, 100), (3, 100)] and
            [t['number'] for t in public['territories'] if t['attackable']] == [2, 4, 6, 8, 10] and
            [(r['id'], r['remaining']) for r in after['resources'] if r['id'] in (1, 3)] == [(1, 100), (3, 100)],
            'wrong chapter 3 territories')
    permanent = [(5, 29, 100, 350), (7, 25, 90, 218), (8, 1, 59, 106), (10, 25, 70, 160),
                 (12, 25, 100, 117), (13, 5, 60, 87), (14, 25, 90, 49)]
    recruits = [(15, 1, 100, 0), (16, 1, 100, 0), (17, 0, 100, 0)]
    require([(u['uid'], u['unit_id'], u['health'], u['experience']) for u in after['units']] == permanent + recruits
            and all(u['level'] == 1 and u['temporary'] == (i >= 7) and
                    u['cooldown'] == u['cooldown_reason'] == int(i < 7) for i, u in enumerate(after['units'])) and
            {a for a in public['actions'] if a.startswith('company ')} == {'company 8', 'company 9', 'company 10'},
            'incorrect recovery, temporary reinforcement or cooldown')
    require(before['player_commanders'] == [dict(uid=1, name='Kalinin', rank=1, battles_fought=9),
                                            dict(uid=2, name='Wrill', rank=1, battles_fought=6)] and
            after['player_commanders'] == [dict(before['player_commanders'][0], battles_fought=10)] and
            after['hierarchy'] == [r for r in before['hierarchy'] if r['unit_uid'] not in (6, 11) and
                                   r['commander_uid'] != 2] and len(after['hierarchy']) == 8,
            'wrong commander casualty or surviving formation')
    zero = dict(light=0, heavy=0, air=0, commanders=0)
    require(after['statistics'] == dict(before['statistics'], missions_completed=5, territories_conquered=3,
            all_alliance=dict(zero, light=8, commanders=1), all_enemy=dict(zero, light=86, heavy=2, air=4),
            level_alliance=zero, level_enemy=zero), 'wrong cumulative or chapter losses')


def check_played(folder, saves, check_strategy):
    commands = (folder / 'commands.txt').read_text().splitlines()
    require(commands[:len(SETUP)+1] == ['observe', *SETUP] and len(saves) == len(SETUP)+2,
            'wrong strategic setup')
    # The long sortie produces hundreds of MB of JSON. Keep one public view
    # at a time; the verifier alone receives the private visibility records.
    with (folder / 'responses.jsonl').open('rb') as replies, (folder / 'scratch/contacts.jsonl').open('rb') as contacts:
        previous = None
        for i, (order, line) in enumerate(zip(commands, replies, strict=True)):
            reply = json.loads(line)
            require(reply['ok'] is True and (i == 0 or order in previous['actions']), 'unadvertised finale order')
            state = reply['state']
            if i < len(SETUP):
                check_strategy(state, saves[i+1])
            elif i == len(commands)-1:
                check_strategy(state, saves[-1], chapter=3)
                require(previous['turn'] == 275, 'unexpected final turn')
                check_result(saves[-2], saves[-1], state)
            else:
                check_view(state, 'M02_05A')
                check_contacts(state, json.loads(contacts.readline()))
                if i == len(SETUP):
                    team = [u for u in state['units'] if u['side'] == 'friendly']
                    require(all(c['selected'] for c in previous['companies']) and
                            [u['name'] for u in team] == [c['name'] for c in previous['companies']] and
                            [u['formation']['level'] for u in team] == [1]*8 + [0] and
                            [j for j, u in enumerate(team, 1) if u['formation']['host']] == [1, 6],
                            'incorrect deployment or commander hosts')
            previous = state
        require(not contacts.readline(), 'extra finale contacts')
    lines = (folder / 'scratch/replay.txt').read_text().splitlines()
    require(lines[:3] == ['format=1 seed=197 mode=original', 'resume=35247', 'boundary=35247'] and
            lines[-1] == 'result=mission_end ticks=56963', 'wrong finale clock')
    frames = tactical_snapshots(lines[3:-1])
    first = last = next(frames)
    for frame in frames:
        require(frame['tick'] > 35247 and last['objectives'] == first['objectives'], 'early finale objective or clock')
        last = frame
    require(last['tick'] == 56963 and last['state']['round'] == '275' and
            check_final_battle(first, last, DEPLOYED) == [(5, 10, 0), (7, 9, 0), (8, 2, 57), (10, 4, 3),
                                                        (12, 10, 0), (13, 5, 7), (14, 9, 0)], 'wrong finale survivors')
    return line


def verify(exe, args, out, snapshots, check_strategy, evidence):
    slot = resume.saved_slot(out / 'sector-replay')
    played, replay, rest = (out / name for name in ('finale', 'finale-replay', 'finale-restored'))
    played.mkdir()
    with (played / 'pilot.log').open('w') as log, redirect_stdout(log):
        outcome = session(played, None, 4000, campaign=True, executable=exe, resume_slot=slot,
                          setup=SETUP, battle_policy='sweep')
    require(outcome == 'victory' and ref.digest(played / 'commands.txt') == ORDERS, 'finale pilot changed')
    saves = snapshots(played)
    with (played / 'responses.jsonl').open('rb') as replies, (out / 'sector/responses.jsonl').open('rb') as source:
        require(replies.readline() == deque(source, maxlen=1)[0] and saves[0] == saves[1] == snapshots(out / 'sector')[-1],
                'changed sector victory before finale')
    victory = check_played(played, saves, check_strategy)
    commands = (played / 'commands.txt').read_bytes()
    onward = b'end_turn\nformation 1\ncompany 8\nlaunch 2\n'
    path = resume.run_to_file(exe, args, replay, commands + b'save\n' + onward, slot)
    continued = snapshots(replay)
    with (played / 'responses.jsonl').open('rb') as replies, path.open('rb') as actual:
        require(all(line == actual.readline() for line in replies) and continued[:-3] == saves + [saves[-1]],
                'finale replay differs')
        tail = list(actual)
    restored = resume.run(exe, args, rest, b'observe\n' + onward, resume.saved_slot(replay))
    require(restored == tail and restored[0] == victory and snapshots(rest) == continued[-5:] and
            resume.contacts(played) + resume.contacts(rest) == resume.contacts(replay), 'chapter 3 continuation differs')
    resume.check_trace(*[(f / 'scratch/replay.txt').read_bytes() for f in (played, rest, replay)])
    replies = [json.loads(r) for r in restored]
    require(all(r['ok'] for r in replies) and 'save' in replies[0]['state']['actions'] and
            all(order in r['state']['actions'] for order, r in zip(onward.decode().splitlines(), replies[:-1], strict=True)),
            'unadvertised or rejected chapter 3 order')
    for reply, save in zip(replies[:-1], continued[-4:], strict=True):
        check_strategy(reply['state'], save, chapter=3)
    require(continued[-3]['turn'] == 2 and continued[-3]['money'] == 311 and
            continued[-3]['mission_flow']['triggered_events'] == [0] and
            [r['remaining'] for r in continued[-3]['resources'] if r['id'] in (1, 3)] == [90, 90] and
            continued[-3]['units'] == [dict(u, cooldown=0, cooldown_reason=0) for u in saves[-1]['units']],
            'wrong chapter 3 recovery or income')
    battle = replies[-1]['state']
    check_view(battle, 'M03_02A')
    check_contacts(battle, json.loads(resume.contacts(rest)))
    require([(u['name'], u['formation']['level'], u['formation']['host']) for u in battle['units']
             if u['side'] == 'friendly'] == [('Hummer', 1, True), ('Lehké dělo', 1, False),
                                             ('Těžká pěchota', 1, False), ('1.Těžká pěchota', 0, False)],
            'lost chapter 3 battalion or reinforcement')
    return evidence(played, saves)
