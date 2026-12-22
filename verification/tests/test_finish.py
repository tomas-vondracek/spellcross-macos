import copy
import unittest

from mission.sweep import Sweep
from verification.finish import check_final_battle


def unit(uid, kind, enemy="0", dead="0"):
    return {"uid": str(uid), "type": str(kind), "enemy": enemy, "dead": dead}


def fixture():
    first = {
        "state": {"mission_pending": "0", "mission_success": "0", "round": "1"},
        "units": {"3": unit(3, 1), "5": unit(5, 29), "9": unit(9, 37, "1")},
        "objectives": {"o": {"type": "6", "done": "0"}},
    }
    last = copy.deepcopy(first)
    last["state"].update(mission_pending="1", mission_success="1", campaign_defeat="0")
    last["units"]["3"]["dead"] = "1"
    last["units"]["5"].update(man="6", wounded="4")
    last["units"]["9"]["dead"] = "1"
    last["objectives"]["o"]["done"] = "1"
    return first, last


class FinishTest(unittest.TestCase):
    def test_positive(self):
        first, last = fixture()
        self.assertEqual(check_final_battle(first, last, [(3, 1), (5, 29)]), [(5, 6, 4)])

    def test_negative(self):
        for case in ("objective", "enemy", "type", "uid", "mission", "friendlies", "duplicate", "defeat",
                     "empty", "extra objective", "deployment"):
            with self.subTest(case=case):
                first, last = fixture()
                if case == "objective":
                    last["objectives"]["o"]["done"] = "0"
                elif case == "enemy":
                    last["units"]["9"]["dead"] = "0"
                elif case == "type":
                    last["units"]["5"]["type"] = "1"
                elif case == "uid":
                    last["units"]["5"]["uid"] = "4"
                elif case == "mission":
                    last["state"]["mission_success"] = "0"
                elif case == "friendlies":
                    last["units"]["5"]["dead"] = "1"
                elif case == "duplicate":
                    last["units"]["7"] = dict(last["units"]["5"])
                elif case == "defeat":
                    last["state"]["campaign_defeat"] = "1"
                elif case == "empty":
                    first["units"].pop("9")
                elif case == "extra objective":
                    first["objectives"]["b"] = dict(type="2", done="0")
                elif case == "deployment":
                    first["units"]["3"]["uid"] = "6"
                with self.assertRaises(ValueError):
                    check_final_battle(first, last, [(3, 1), (5, 29)])


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.pilot = Sweep()
        self.gun = dict(name='gun', x=2, y=0, layer='land', side='friendly', ap=44, shots=2, selected=True)
        self.enemy = dict(name='enemy', x=5, y=0, layer='land', side='enemy', healthBar=112)
        self.state = dict(turn=1, size=[12, 1], units=[self.gun], actions=['move 3 0', 'end_turn'],
                          tiles=[[x, 0, 2, 0, 'ground'] for x in range(6)])

    def test_move_then_fire_hold_then_heal(self):
        self.assertEqual(self.pilot.choose(self.state), 'move 3 0')
        self.gun['x'] = 3
        self.state['units'].append(self.enemy)
        self.state['actions'] = ['attack 5 0 land', 'end_turn']
        self.assertEqual(self.pilot.choose(self.state), 'attack 5 0 land')
        self.state['units'].pop()
        self.state['actions'] = ['heal', 'move 4 0', 'end_turn']
        self.state['turn'] = 2
        self.assertEqual(self.pilot.choose(self.state), 'end_turn')
        self.state['turn'] = 3
        self.assertEqual(self.pilot.choose(self.state), 'heal')

    def test_cover_exhausted_mover_but_take_available_shot(self):
        self.state['units'].append(dict(self.gun, x=1, selected=False))
        self.assertEqual(self.pilot.choose(self.state), 'move 3 0')
        self.gun.update(x=3, ap=0, selected=False)
        self.state['units'][1]['selected'] = True
        self.state['actions'] = ['move 2 0', 'end_turn']
        covered = copy.deepcopy(self.pilot)
        self.assertEqual(covered.choose(self.state), 'end_turn')
        self.state['units'].append(self.enemy)
        self.state['actions'].append('attack 5 0 land')
        self.assertEqual(self.pilot.choose(self.state), 'attack 5 0 land')

    def test_blocked_contact_eventually_repositions(self):
        self.state['units'].append(self.enemy)
        for turn in range(1, 4):
            self.state['turn'] = turn
            self.assertEqual(self.pilot.choose(self.state), 'end_turn')
        self.state['turn'] = 4
        self.assertEqual(self.pilot.choose(self.state), 'move 3 0')

    def test_search_returns_to_stale_ground(self):
        self.state['size'] = [6, 1]
        self.state['tiles'][5][2] = 1
        self.assertEqual(self.pilot.choose(self.state), 'move 3 0')
        self.assertEqual(self.pilot.target, (5, 0))
