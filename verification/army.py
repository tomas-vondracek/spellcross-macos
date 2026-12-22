"""Post-conquest regression: roster orders and a real scripted Army attack."""

from .player import check_contacts, check_view
from .trace import require

# Decisions are explicit: accept the defence, refuse to skip it, then launch.
ORDERS = ('hire 1', 'hire 1', 'buy 7', 'buy 1', 'company 4', 'end_turn', 'observe', 'company 1',
          'yes', 'end_turn', 'no', 'recruit 1 1', 'cancel 1', 'recruit 1 2', 'recruit 2 3',
          'company 3', 'launch 2', 'confirm_retreat', 'end_turn', 'cancel 1', 'end_turn',
          'end_turn', 'confirm_disband 4', 'confirm_rearm 1 1', 'end_turn', 'company 1',
          'launch 2', 'confirm_retreat')
FORCE = [37, 37, 37, 37, 37, 38, 38]


def check_force(save, lost):
    attacks = save['mission_flow']['counter_attacks']
    require(len(attacks) == 1, 'missing attack or duplicate force')
    attack = attacks[0]
    require(attack['attack_id'] == 1 and attack['territory_id'] == 2 and attack['trigger_turn'] == 6 and
            attack['counter_mission'] == 'r0202' and attack['triggered'] is True and
            attack['completed'] is lost and attack['territory_lost'] is lost and attack['enemy_units'] == FORCE,
            'incorrect Army event, battle identity or occupation')
    require(save['owned_territories'] == ([1] if lost else [1, 2]) and
            save['statistics']['territories_lost'] == int(lost), 'incorrect defence ownership')


def check_prompt(prompt, phrase):
    require(set(prompt) == {'phase', 'title', 'message', 'actions'} and prompt['phase'] == 'decision' and
            prompt['title'] and phrase in prompt['message'] and prompt['actions'] == ['yes', 'no'],
            'missing counter-attack decision')


def check(rows, checkpoints, segments, contacts):
    # Index by command including modal responses. No save during a partial turn.
    require(len(rows) == len(ORDERS) + 1 and [i for i, r in enumerate(rows) if not r['ok']] == [2, 3, 5, 8, 20],
            'incorrect army response count or rejections')
    states = [r['state'] for r in rows]
    require(set(checkpoints) == set(range(len(rows))) - {6, 7, 8, 10, 17, 27}, 'unexpected strategic decisions')
    for i, phrase in ((6, 'území 2'), (10, 'bez obrany')):
        check_prompt(states[i], phrase)
    require(checkpoints[9] == checkpoints[11] and states[9] == states[11], 'declined end turn mutated game')
    require([item['cost'] for item in states[0]['shop']] == [56, 54, 70, 64, 52, 44, 98], 'wrong shop or prices')
    require(states[0]['officers'] == states[1]['commanders'] == [dict(name='Kalinin', rank=1)] and
            not states[1]['officers'] and checkpoints[1]['player_commanders'] ==
            [dict(name='Kalinin', rank=1, uid=1, battles_fought=6)] and states[1]['money'] == 90,
            'wrong officer identity or price')
    new = checkpoints[4]['units'][-1]
    require((new['uid'], new['unit_id'], new['health'], new['cooldown'], new['cooldown_reason']) ==
            (6, 0, 100, 2, 4) and states[4]['money'] == 34 and
            [checkpoints[i]['units'][-1]['cooldown'] for i in (9, 19)] == [1, 0], 'incorrect purchase or timer')
    for i, save in checkpoints.items():
        if i >= 9:
            check_force(save, i >= 18)
    require(states[9]['income'] == 30 and states[18]['income'] == 10 and
            states[18]['lastBattle'] == states[28]['lastBattle'] == 'defeat', 'incorrect defence result')
    require(states[12]['money'] == 62 and 'cancel 1' in states[12]['actions'] and
            checkpoints[13] == checkpoints[11], 'same-turn refund mismatch')
    require(states[15]['money'] == 56 and [u['cooldown'] for u in states[15]['companies']] == [2, 3, 0, 1]
            and not {'company 1', 'company 2', 'company 4'}.intersection(states[15]['actions']),
            'incorrect recruitment cost or lockout')
    for i, expected in ((19, [(86, 44), (90, 168)]), (21, [(100, 41), (90, 168)]), (22, [(100, 41), (100, 168)])):
        require([(u['health'], u['experience']) for u in states[i]['companies'][:2]] == expected,
                'incorrect veteran or elite recovery')
    require(states[22]['money'] == 86 and states[23]['money'] == 114 and
            checkpoints[23]['units'] == checkpoints[22]['units'][:-1], 'wrong disband refund or identity')
    pending = checkpoints[24]['units'][0]
    require(states[24]['money'] == 107 and (pending['unit_id'], pending['pending_kind'], pending['pending_value']) ==
            (0, 3, 1) and states[25]['money'] == states[28]['money'] == 117 and
            checkpoints[25]['units'][0]['unit_id'] == 1 and checkpoints[25]['units'][0]['experience'] == 33 and
            checkpoints[28]['statistics']['missions_failed'] == 2 and checkpoints[28]['player']['experience'] == 40,
            'wrong delayed re-arm, XP penalty or battle rewards')
    require(len(segments) == 4 and len(contacts) == 2, 'missing defence or recapture')
    for n, (uid, kind) in enumerate(((5, 29), (2, 1))):
        view = states[17 + 10*n]
        check_view(view, 'M02_02')
        check_contacts(view, contacts[n])
        for offset in range(2):
            snap, final = segments[2*n + offset]
            require(snap == final and snap['state']['mission_pending'] == str(offset) and
                    snap['state']['mission_success'] == '0', 'generated mission unexpectedly advanced')
            units = list(snap['units'].values())
            require(sorted(int(u['type']) for u in units if u['enemy'] == '1') == FORCE and
                    [(int(u['uid']), int(u['type'])) for u in units if u['enemy'] == '0'] == [(uid, kind)],
                    'incorrect generated defence or recapture force')
