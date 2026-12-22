import unittest

from verification.vehicle_rules import check_vehicle

NAMES = ["KTU3001", "Zesilněný pancíř"]
EXPECTED = [(11, 51, 0), (11, 36, 2), (11, 26, 2), (12, 26, 1), (13, 26, 0)]
MODULES = [("engine", 2, 15), ("armor", 6, 10)]


def fixture():
    states, saves = [], []
    for i, (turn, money, cooldown) in enumerate(EXPECTED):
        pending = NAMES[:1] if i == 1 else NAMES if i in (2, 3) else []
        installed = NAMES if i == 4 else []
        available = [(NAMES[0], 15), (NAMES[1], 10)][i:] if i < 2 else []
        options = [dict(order=f"upgrade 5 {n}", target=name, cost=cost, turns=2)
                   for n, (name, cost) in enumerate(available, 1)]
        company = dict(name="M113", cooldown=cooldown, pendingUpgrades=pending.copy(),
                       installed=installed.copy(), options=options)
        actions = (["cancel 5"] if i in (1, 2) else []) + (["company 5"] if i in (0, 4) else [])
        states.append(dict(turn=turn, money=money, income=0,
                           companies=[{}] * 4 + [company], actions=actions))
        unit = dict(uid=18, unit_id=18, cooldown=cooldown,
                    cooldown_reason=3 if pending else 0)
        if i == 4:
            unit["upgrades"] = [2, 6]
        for slot, ident, cost in MODULES[:len(pending)]:
            for field, value in (("id", ident), ("turns", cooldown), ("cost", cost),
                                 ("cancelable", turn == 11)):
                unit[f"pending_{slot}_{field}"] = value
        saves.append({"units": [{}] * 4 + [unit]})
    return states, saves


class VehicleRulesTest(unittest.TestCase):
    def test_valid(self):
        check_vehicle(*fixture())

    def test_negative_controls(self):
        cases = [
            ('wrong quote', lambda s, v: s[0]['companies'][4]['options'][0].update(cost=14)),
            ('wrong cost', lambda s, v: v[1]['units'][4].update(pending_engine_cost=14)),
            ('duplicate timer', lambda s, v: v[1]['units'][4].update(pending_armor_turns=2)),
            ('slot id', lambda s, v: v[2]['units'][4].update(pending_armor_id=2)),
            ('early installation', lambda s, v: s[0]['companies'][4].update(installed=NAMES[:1])),
            ('stale pending value', lambda s, v: v[4]['units'][4].update(pending_engine_cost=15)),
            ('late cancellation', lambda s, v: s[3]['actions'].append('cancel 5')),
            ('wrong cooldown', lambda s, v: v[2]['units'][4].update(cooldown=4)),
        ]
        for name, mutate in cases:
            with self.subTest(name):
                states, saves = fixture()
                mutate(states, saves)
                with self.assertRaises(ValueError):
                    check_vehicle(states, saves)
