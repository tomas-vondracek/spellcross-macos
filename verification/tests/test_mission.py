"""Synthetic tests for the scout, its process boundary and the local viewer."""

from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mission.patrol import Patrol
from mission.pilot import Scout
from mission.play import start_pilot
from mission.viewer import Viewer
from verification.mission import check_heal, check_orders, check_outcome
from verification.tests.test_player import opening


class PatrolTests(unittest.TestCase):
    def test_slow_column_moves_in_fog_but_reserves_fire_on_contact(self):
        gun = dict(name='gun', x=5, y=0, layer='land', side='friendly', ap=30, shots=1, selected=True)
        state = dict(phase='player', turn=1, size=[12, 1], markers=[],
                     units=[gun, *(dict(gun, x=i, selected=False, ap=0) for i in range(5))],
                     tiles=[[x, 0, 2, 0, 'ground'] for x in range(7)], actions=['move 6 0', 'end_turn'])
        pilot = Patrol()
        self.assertEqual(pilot.choose(state), 'move 6 0')
        state['turn'] += 1
        state['units'].pop()
        state['units'].append(dict(x=7, y=0, layer='land', side='enemy', healthBar=112))
        state['tiles'].append([7, 0, 2, 0, 'ground'])
        self.assertEqual(pilot.choose(state), 'end_turn')
        self.assertTrue(pilot.column)
        state['turn'] += 1
        state['actions'].append('attack 7 0 land')
        self.assertEqual(pilot.choose(state), 'attack 7 0 land')


class ScoutTests(unittest.TestCase):
    def test_goal_requires_advertised_move(self):
        state = opening()
        state['markers'] = [[7, 39]]
        pilot = Scout()
        # A visible goal is not permission to move. Fight before advancing,
        # unless the captain can actually enter a goal square now.
        self.assertEqual(pilot.choose(state), 'attack 4 33 land')
        state['actions'].append('move 7 39')
        self.assertEqual(pilot.choose(state), 'move 7 39')

    def test_focus_wounded_then_nearby_target(self):
        state = opening()
        enemy = state['units'][1]
        state['units'].append(dict(enemy, x=5, y=38))
        state['tiles'].append([5, 38, 2, 0, 'ground'])
        state['actions'].append('attack 5 38 land')
        pilot = Scout()
        self.assertEqual(pilot.choose(state), 'attack 5 38 land')
        enemy['healthBar'] = 10
        self.assertEqual(pilot.choose(state), 'attack 4 33 land')
        state['actions'].remove('attack 4 33 land')
        self.assertEqual(pilot.choose(state), 'attack 5 38 land')

    def test_reaction_reserve_does_not_prevent_shooting(self):
        state = opening()
        state['turn'] = 2
        state['units'][0].update(ap=34, shots=2)
        pilot = Scout()
        self.assertEqual(pilot.choose(state), 'attack 4 33 land')
        state['actions'].remove('attack 4 33 land')
        self.assertEqual(pilot.choose(state), 'end_turn')
        state['turn'] += 1
        state['units'][0].update(ap=71, shots=4)
        self.assertEqual(pilot.choose(state), 'move 6 39')

    def test_hills_and_cover_break_equal_progress_ties(self):
        for height, kind in [(1, 'ground'), (0, 'forest')]:
            with self.subTest(height=height, kind=kind):
                state = opening()
                state['tiles'].extend([[7, 38, 2, 0, 'ground'], [7, 40, 2, height, kind]])
                state['actions'] = ['move 7 38', 'move 7 40', 'end_turn']
                self.assertEqual(Scout().choose(state), 'move 7 40')
                state['actions'].append('attack 4 33 land')
                self.assertEqual(Scout().choose(state), 'attack 4 33 land')
                state['markers'] = [[7, 38]]
                self.assertEqual(Scout().choose(state), 'move 7 38')

    def test_escort_clears_a_blocked_crossing(self):
        state = opening()
        captain = state['units'][0]
        captain.update(name='kpt.Alexander', x=62, y=61)
        escort = dict(captain, name='infantry', x=64, selected=False, ap=56, shots=2)
        state.update(turn=36, units=[captain, escort], actions=['select 64 61 land', 'end_turn'],
                     tiles=[[x, 61, 2, 2, 'ground'] for x in range(62, 67)])
        pilot = Scout()
        self.assertEqual(pilot.choose(state), 'select 64 61 land')
        captain['selected'], escort['selected'] = False, True
        state['actions'] = ['select 62 61 land', 'move 66 61', 'end_turn']
        self.assertEqual(pilot.choose(state), 'move 66 61')

    def test_heal_only_when_legal_and_safe(self):
        state = opening()
        unit = state['units'][0]
        unit['healthBar'] = 71  # Alexander can heal without wounded infantry.
        state['actions'].append('heal')
        pilot = Scout()
        self.assertEqual(pilot.choose(state), 'attack 4 33 land')
        state['actions'].remove('attack 4 33 land')
        self.assertNotEqual(pilot.choose(state), 'heal')  # close enemy, no clear shot
        state['units'].pop()
        self.assertEqual(pilot.choose(state), 'heal')
        state['actions'].remove('heal')
        self.assertEqual(pilot.choose(state), 'move 6 39')

    def test_wounded_infantry_heals_before_advancing(self):
        state = opening()
        captain = state['units'][0]
        captain.update(ap=0, shots=0, selected=False)
        state['units'][1] = dict(captain, name='infantry', x=3, ap=56, shots=2, selected=True,
                                 healthBar=19, men=17, wounded=34)
        state['actions'] = ['move 6 39', 'heal', 'end_turn']
        self.assertEqual(Scout().choose(state), 'heal')

    def test_infantry_shoots_without_cycling_selection(self):
        state = opening()
        captain = state['units'][0]
        captain.update(name='kpt.Alexander', ap=3, shots=0)
        escort = dict(captain, name='infantry', x=7, ap=56, shots=2, selected=False)
        state['units'].append(escort)
        state['actions'] = ['select 5 39 land', 'select 7 39 land', 'end_turn']
        pilot = Scout()
        self.assertEqual(pilot.choose(state), 'select 7 39 land')
        captain['selected'], escort['selected'] = False, True
        state['actions'].extend(['attack 4 33 land', 'move 6 39'])
        self.assertEqual(pilot.choose(state), 'attack 4 33 land')
        state['actions'] = state['actions'][:3]
        self.assertEqual(pilot.choose(state), 'end_turn')
        state['turn'] += 1
        captain.update(ap=71, shots=4)
        self.assertEqual(pilot.choose(state), 'select 5 39 land')

    def test_reselect_attack_wait(self):
        state = opening()
        unit = state['units'][0]
        unit['selected'] = False
        pilot = Scout()
        self.assertEqual(pilot.choose(state), 'select 5 39 land')
        unit['selected'] = True
        state['actions'].remove('move 6 39')
        self.assertEqual(pilot.choose(state), 'attack 4 33 land')
        state['actions'] = ['end_turn']
        self.assertEqual(pilot.choose(state), 'end_turn')

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS diagnostic sandbox')
    def test_pipes_and_private_files(self):
        line = json.dumps(dict(ok=True, state=opening())).encode() + b'\n'
        with start_pilot() as pilot:
            out, _ = pilot.communicate(line, timeout=5)
            self.assertEqual(pilot.returncode, 0)
            self.assertEqual(out, b'attack 4 33 land\n')
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp) / 'replay.txt'
            private.write_text('private')
            probe = (f'try:\n    open({str(private)!r}).read()\n'
                     'except PermissionError:\n    print("denied")')
            with patch.object(Path, 'read_text', side_effect=['', probe]), start_pilot() as pilot:
                out, _ = pilot.communicate(timeout=5)
                self.assertEqual(pilot.returncode, 0)
                self.assertEqual(out, b'denied\n')


class MissionChecks(unittest.TestCase):
    def test_heal_consumes_turn_and_preserves_survivors(self):
        before = opening()
        unit = before['units'][0]
        unit.update(men=17, wounded=34, healthBar=19, ap=56)
        before['actions'] = ['heal', 'end_turn']
        treated = dict(unit, men=34, wounded=17, healthBar=38, ap=0)
        after = dict(units=[treated], actions=['end_turn'])
        self.assertEqual(check_heal(before, after), (1, 5, 39, 34, 17))
        for change in (dict(ap=1), dict(men=35), dict(healthBar=19)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_heal(before, dict(after, units=[dict(treated, **change)]))

    def test_false_or_missing_public_victory(self):
        replies = [dict(ok=True, state=opening()), dict(ok=True, state=dict(phase='defeat', actions=[]))]
        with self.assertRaisesRegex(ValueError, 'missing player victory'):
            check_orders(['observe', 'end_turn'], replies)
        replies[-1]['state']['phase'] = 'victory'
        with self.assertRaisesRegex(ValueError, 'unadvertised order'):
            check_orders(['observe', 'move 98 50'], replies)
        with self.assertRaisesRegex(ValueError, 'captain and infantry'):
            check_orders(['observe', 'end_turn'], replies)

    def test_engine_must_confirm_living_captain_on_completed_goal(self):
        lines = ['format=1 seed=197 mode=original', 'before', 'round=-1 mission_pending=0',
                 'unit 7 enemy=0 dead=0 man=1 x=5 y=39', 'objective 0 done=0 trigger=7', 'tick=8',
                 'round=-2 mission_pending=1 mission_success=1 campaign_defeat=0',
                 'unit 7 enemy=0 dead=0 man=1 x=8 y=39', 'objective 0 done=1 trigger=7',
                 'result=mission_end ticks=8']
        self.assertEqual(check_outcome(lines, 2, [[8, 39]]), (8, [8, 39]))
        for original, changed in [('mission_success=1', 'mission_success=0'), ('dead=0', 'dead=1'),
                                  ('done=1', 'done=0'), ('x=8', 'x=7'), ('ticks=8', 'ticks=7')]:
            with self.subTest(original=original), self.assertRaises(ValueError):
                check_outcome([s.replace(original, changed) for s in lines], 2, [[8, 39]])


class ViewerTests(unittest.TestCase):
    def test_strategy_replaces_tactical_details_and_clears_on_return(self):
        with tempfile.TemporaryDirectory() as tmp, Viewer(Path(tmp)) as live:
            live.update(opening())
            live.announce('company 1')
            live.update(dict(phase='strategy', chapter=2, turn=5, money=40, income=10, allocation=0,
                             companies=[dict(selected=True, uid=99), dict(selected=False)],
                             territories=[dict(owned=True), dict(owned=False)],
                             messages=['previous', 'latest'], lastBattle='victory', private='secret'))
            self.assertEqual(live.info, dict(phase='live', order='company 1', chapter=2, turn=5,
                                             money=40, income=10, allocation=0, selected=1, owned=1,
                                             message='latest', lastBattle='victory'))
            live.update(opening())
            self.assertEqual(set(live.info), {'phase', 'order', 'mission', 'objective', 'turn', 'known'})

    def test_only_public_frame_and_explicit_start(self):
        with tempfile.TemporaryDirectory() as tmp, Viewer(Path(tmp)) as live:
            def request(path, method='GET', **headers):
                conn = HTTPConnection(live.host, timeout=3)
                try:
                    conn.request(method, live.path + path, headers=headers)
                    response = conn.getresponse()
                    return response.status, response.read()
                finally:
                    conn.close()

            live.frame.parent.mkdir()
            live.frame.write_bytes(b'frame')
            live.frame.with_name('replay.txt').write_text('private')
            live.update(opening())
            self.assertEqual(request('frame.png'), (200, b'frame'))
            version = json.loads(request('state')[1])['frame']
            self.assertEqual(request('frame.png?v=' + version), (200, b'frame'))
            live.frame.write_bytes(b'updated')
            self.assertEqual(request('frame.png?v=2'), (200, b'updated'))
            self.assertEqual(request('scratch/replay.txt?v=2')[0], 404)
            self.assertEqual(request('scratch/replay.txt')[0], 404)
            self.assertEqual(request('state', Host='other')[0], 403)
            self.assertNotIn('units', json.loads(request('state')[1]))
            self.assertEqual(request('start')[0], 404)
            self.assertEqual(request('start', 'POST', Origin='http://other')[0], 403)
            self.assertFalse(live.start.is_set())
            self.assertEqual(request('start', 'POST', Origin='http://' + live.host)[0], 204)
            self.assertTrue(live.start.is_set())
