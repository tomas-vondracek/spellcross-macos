"""Sector four unlocks the final chapter-two territory after a six-objective battle."""

from .trace import require


SETUP = ('end_turn', 'recruit 1 1', 'buy 5', 'buy 6', 'post_host 3 1', 'post_host 4 1', 'host 1 2',
         'end_turn', 'end_turn', 'buy 2', 'end_turn', 'end_turn', 'buy 2', 'buy 6', 'end_turn', 'end_turn',
         'formation 1', 'company 5', 'company 6', 'company 7', 'launch 4')


def check_sector(before, after, states, deployed):
    for state in states[:len(SETUP)]:
        require(all(t['number'] != 5 for t in state['territories']) and
                not {'launch 5', 'deploy 5'}.intersection(state['actions']), 'premature final territory disclosure')
    selected = [(u['uid'], u['unit_id']) for u, c in zip(before['units'], states[len(SETUP)-1]['companies'], strict=True)
                if c['selected']]
    require(selected == [(1, 0), (5, 29), (6, 5), (7, 25), (8, 1), (9, 1), (10, 25)] and
            sorted((int(u['uid']), int(u['type'])) for u in deployed if u['enemy'] == '0') == selected,
            'incorrect sector deployment')
    require(before["turn"] == after["turn"] == 13, "invalid turn")
    require(before["money"] == 53 and after["money"] == 123, "invalid money")
    require(before["player"]["experience"] == 40 and after["player"]["experience"] == 70, "invalid experience")
    require(before["owned_territories"] == [1, 2], "invalid initial territories")
    require(after["owned_territories"] == [1, 2, 4], "invalid final territories")
    require(before["resources"] == after["resources"], "resources changed")
    stats = after['statistics']
    require((stats['missions_completed'], stats['missions_failed'], stats['territories_lost'],
             stats['territories_conquered']) == (4, 0, 0, 2) and
            stats['all_enemy'] == stats['level_enemy'] == dict(light=54, heavy=0, air=3, commanders=0) and
            stats['all_alliance'] == stats['level_alliance'] == dict(light=6, heavy=0, air=0, commanders=0),
            'incorrect sector four victory or losses')
    require(after["player_commanders"] == [dict(uid=1, name="Kalinin", rank=1, battles_fought=9)], "invalid commanders")
    expected = [(5, 29, 90, 324), (6, 5, 95, 89), (7, 25, 100, 125), (8, 1, 95, 26), (10, 25, 80, 38)]
    units = after["units"]
    require([(u["uid"], u["unit_id"], u["health"], u["experience"]) for u in units] == expected, "invalid units")
    require(all(u["cooldown"] == 1 and u["cooldown_reason"] == 1 for u in units), "invalid cooldowns")
    require(states[-1]['income'] == 40 and states[-1]['territories'] == [
        dict(number=1, owned=True, attackable=False, remaining=0),
        dict(number=2, owned=True, attackable=False, remaining=20),
        dict(number=3, owned=False, attackable=True),
        dict(number=4, owned=True, attackable=False, remaining=200),
        *(dict(number=n, owned=False, attackable=True) for n in (5, 6))],
        'wrong sector income or final territory visibility')
