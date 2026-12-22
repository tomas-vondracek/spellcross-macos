"""Exercise the strategic pilot without giving it any fixture orders."""

from contextlib import redirect_stdout
import json

from mission.play import session
from . import army, reference as ref, resume
from .player import check_contacts, check_view
from .trace import require

# Regression outputs only. The supervisor never supplies these to a pilot.
SORTIES = '5532b577c346e70a7477cf156c1de7deb4977e0a1dfaee40587debf57db51d77'
REBUILD = 'ec4dce97be83839da3f5b45478ca8afaeb06088319c19fd1e9fb00961e92d2b2'


def play(exe, folder, snapshots, check_strategy, slot=None):
    folder.mkdir()
    # First stop exactly when the second victory resolves. The supervisor
    # must still checkpoint it. After reload, play the next pilot's first order.
    with (folder / 'pilot.log').open('w') as log, redirect_stdout(log):
        outcome = session(folder, None, 30 if slot else 988, campaign=True, executable=exe,
                          resume_slot=slot, operations=1 if slot else 2)
    require(outcome == ('action limit' if slot else 'victory') and
            ref.digest(folder / 'commands.txt') == (REBUILD if slot else SORTIES), 'autonomous orders changed')
    commands = (folder / 'commands.txt').read_bytes().splitlines(keepends=True)
    replies = (folder / 'responses.jsonl').read_bytes().splitlines(keepends=True)
    saves = snapshots(folder)
    checkpoints = iter(saves[1:] if slot else saves)
    contacts = iter(resume.contacts(folder).splitlines())
    previous = None
    for order, line in zip(commands, replies, strict=True):
        reply = json.loads(line)
        state = reply['state']
        require(reply['ok'] is True and (order == b'observe\n' if previous is None else
                order.decode().strip() in previous['actions']), 'unadvertised staff or tactical order')
        if state['phase'] == 'strategy':
            check_strategy(state, next(checkpoints))
        elif state['phase'] == 'player':
            mission = state['mission']
            check_view(state, mission)
            if mission != 'M01_01A':
                check_contacts(state, json.loads(next(contacts)))
        elif state['phase'] == 'decision':
            army.check_prompt(state, 'území 2!')
        else:
            require(set(state) == {'phase', 'companies', 'actions'} and state['phase'] == 'deployment' and
                    all(set(c) == {'row', 'selected', 'tile'} for c in state['companies']), 'deployment disclosed extras')
        if order == b'save\n':
            require(previous == state and state['lastBattle'] == 'victory', 'checkpoint changed the victory')
        previous = state
    require(next(checkpoints, None) is None and next(contacts, None) is None, 'unexpected checkpoint or contact record')
    return commands, replies, saves


def verify(exe, out, opening, snapshots, check_strategy, evidence):
    main, rest, replay = (out / n for n in ('operations', 'operations-restored', 'operations-replay'))
    orders, rows, saves = play(exe, main, snapshots, check_strategy)
    trace = (main / 'scratch/replay.txt').read_bytes()
    # Compare against previously verified battles. The staff posts a different
    # slot order; membership, hosts, casualties and tactical bytes must agree.
    prefix = (opening / 'scratch/replay.txt').read_bytes().rsplit(b'result=', 1)[0]
    sections = []
    for name in ('battalion', 'defence'):
        data = (out / name / 'scratch/replay.txt').read_bytes()
        sections.append(data[data.index(b'boundary='):])
    require(trace == prefix + sections[0].rsplit(b'result=', 1)[0] + sections[1] and
            resume.contacts(main) == resume.contacts(out / 'battalion') + resume.contacts(out / 'defence'),
            'autonomous combat or visibility diverged')
    victories = [json.loads(rows[i])['state'] for i, order in enumerate(orders) if order == b'save\n']
    require([(s['turn'], s['money'], s['income'], s['formations'][0]['host']) for s in victories] ==
            [(5, 90, 30, 4), (6, 120, 30, 2)] and saves[-1] == saves[-2], 'wrong strategic victories')
    reference = snapshots(out / 'defence')[-1]
    require(saves[-1] == dict(reference, hierarchy=saves[-1]['hierarchy']) and
            [(h['slot'], h['unit_uid'], h['commander_uid'], h['assigned_unit_uid']) for h in saves[-1]['hierarchy']] ==
            [('battalion_1_unit_2', 1, 0, 0), ('battalion_1_unit_4', 5, 0, 0),
             ('battalion_1_commander', 0, 1, 5), ('battalion_1_commander_unit', 5, 0, 0)],
            'wrong surviving roster, officer or slot assignment')

    further, replies, continued = play(exe, rest, snapshots, check_strategy, resume.saved_slot(main))
    require(replies[0] == rows[-1] and continued[0] == continued[1] == saves[-1], 'staff reload changed victory')
    launched = continued[-1]
    require((launched['turn'], launched['money']) == (12, 42) and
            launched['research_state']['progress'] == {'37': 6, '41': 6, '55': 3} and
            launched['research_state']['completed'] == [37, 41] and
            [(u['uid'], u['unit_id'], u['experience']) for u in launched['units']] ==
            [(1, 0, 36), (5, 29, 274), (6, 25, 0), (7, 5, 0), (8, 1, 0), (9, 25, 0)] and
            all(u['health'] == 100 and not u['cooldown'] for u in launched['units']), 'wrong autonomous rebuilding')
    battle = json.loads(replies[-1])['state']
    check_view(battle, 'M02_03A')
    team = [u for u in battle['units'] if u['side'] == 'friendly']
    require([u['formation']['level'] for u in team] == [1, 1, 1, 1, 0, 0] and
            [u['name'] for u in team if u['formation']['host']] == ['Hummer'], 'wrong rebuilt formation')
    # Run fresh pilots continuously too. Do not feed the first attempt's
    # commands into this run: staff memory must not change the decisions.
    replay.mkdir()
    with (replay / 'pilot.log').open('w') as log, redirect_stdout(log):
        outcome = session(replay, None, len(orders) + len(further) - 2, campaign=True, executable=exe, operations=3)
    require(outcome == 'action limit' and (replay / 'commands.txt').read_bytes() == b''.join(orders + further[1:]) and
            (replay / 'responses.jsonl').read_bytes() == b''.join(rows + replies[1:]) and
            snapshots(replay) == saves + continued[2:] and
            resume.contacts(replay) == resume.contacts(main) + resume.contacts(rest), 'autonomous replay differs')
    resume.check_trace(trace, (rest / 'scratch/replay.txt').read_bytes(), (replay / 'scratch/replay.txt').read_bytes())
    return dict(sorties=evidence(main, saves), rebuild=evidence(rest, continued))
