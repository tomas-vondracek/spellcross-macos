"""Research the chapter-two infantry vest, queue it, and check real deployed modifiers."""

import json

from . import resume
from .player import check_contacts, check_view
from .trace import require


# Switch away from the partly researched magic project. Each newly unlocked
# project takes the second visible row after its prerequisite is completed.
RESEARCH = ('observe', 'research 2', 'end_turn', 'end_turn', 'research 2', 'end_turn', 'end_turn',
            'end_turn', 'research 2', 'end_turn', 'end_turn', 'end_turn', 'upgrade 1 1', 'end_turn')
QUEUE = ('upgrade 5 1', 'upgrade 1 1', 'cancel 1', 'upgrade 1 1', 'upgrade 2 1', 'save')
DEPLOY = ('upgrade 1 1', 'company 1', 'end_turn', 'company 1', 'company 2', 'company 3', 'launch 2', 'confirm_retreat')


def verify(exe, args, out, snapshots, check_strategy):
    start, rest = out / 'equipment', out / 'equipment-restored'
    orders = RESEARCH + QUEUE + DEPLOY
    rows = resume.run(exe, args, start, ('\n'.join(orders) + '\n').encode(),
                      resume.saved_slot(out / 'resume-research/start'))
    after = resume.run(exe, args, rest, ('observe\n' + '\n'.join(DEPLOY) + '\n').encode(), resume.saved_slot(start))
    saves = snapshots(start)
    split = len(RESEARCH) + len(QUEUE)
    require(len(rows) == len(orders) and rows[split-1:] == after and snapshots(rest) == saves[split-1:] and
            resume.contacts(start) == resume.contacts(rest) and
            (start / 'scratch/replay.txt').read_bytes() == (rest / 'scratch/replay.txt').read_bytes(),
            'equipment continuation changed')
    states = []
    for i, (order, raw) in enumerate(zip(orders, rows, strict=True)):
        reply = json.loads(raw)
        state = reply['state']
        accepted = i not in (12, 14, 20, 21)
        require(reply['ok'] is accepted and (not i or (order in states[-1]['actions']) == accepted),
                f'wrong equipment order: {order}')
        if not accepted or order == 'save':
            require(state == states[-1] and saves[i] == saves[i+1], 'equipment rejection or save changed state')
        states.append(state)
    strategic = [s for s in states if s['phase'] == 'strategy']
    for state, save in zip(strategic, saves[1:], strict=True):
        check_strategy(state, save)
    for i, title, cost in ((0, 'Orkové', 6), (3, 'Ochrana pěchoty', 9), (7, 'UNT vesta', 12)):
        require(states[i]['projects'][1] == dict(name=title, cost=cost, progress=0, active=False) and
                all(title not in [p['name'] for p in s['projects']] for s in states[:i]),
                'premature or missing research unlock')
    research = saves[14]['research_state']
    require(research['progress'] == {'104': 3, '37': 6, '127': 9, '132': 12} and
            research['completed'] == [37, 127, 132], 'lost progress or wrong research completion')
    require(saves[14] == saves[17] and [s['money'] for s in states[15:19]] == [5, 10, 5, 0],
            'incorrect vest purchase or refund')
    for row in (0, 1):
        unit = saves[20]['units'][row]
        require((unit['uid'], unit['pending_armor_id'], unit['pending_armor_cost'], unit['pending_armor_turns']) ==
                (row+1, 11, 5, 1) and unit['pending_armor_cancelable'] is True and
                states[19]['companies'][row]['pendingUpgrades'] == ['UNT vesta'] and
                states[22]['companies'][row]['installed'] == ['UNT vesta'] and
                not states[22]['companies'][row]['pendingUpgrades'] and
                all(u['upgrades'] == [11] and not any(k.startswith('pending_') for k in u)
                    for u in (saves[23]['units'][row], saves[-1]['units'][row])),
                'wrong vest identity, timer or installation')
    battle = states[-2]
    check_view(battle, 'M02_02A')
    check_contacts(battle, json.loads(resume.contacts(start)))
    friends = [u for u in battle['units'] if u['side'] == 'friendly']
    require(sorted(u['name'] for u in friends) == ['Lehká pěchota', 'Lehká pěchota', 'Rangeři'] and
            all(u['equipment'] == dict(move=0, attack=0, shots=0, range=0, defence=int(u['name'] == 'Lehká pěchota'))
                for u in friends), 'deployed vest bonuses differ from purchased equipment')
