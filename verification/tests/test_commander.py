"""The blind controller must be driven by the current game's public brief."""

from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from mission.blind import BlindSquad
from mission.commander import Commander, SKILL, ask_pi, parse_plan
from mission.play import start_pilot
from verification.tests.test_player import opening


PLAN = dict(heading='E', pace='steady', focus='weak', recover=True)


def crossroads():
    state = opening()
    state['units'].pop()
    state['actions'] = ['move 4 39', 'move 6 39', 'end_turn']
    return state


class BlindTests(unittest.TestCase):
    def test_strict_plan(self):
        self.assertEqual(parse_plan(json.dumps(PLAN), []), PLAN)
        for change in (dict(heading='GOAL'), dict(heading='move 6 39'), dict(pace='teleport'),
                       dict(focus='hidden'), dict(recover=1), dict(extra='debug')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_plan(json.dumps(dict(PLAN, **change)), [])

    def test_heading_changes_legal_order(self):
        for heading, expected in [('E', 'move 6 39'), ('W', 'move 4 39')]:
            squad = BlindSquad()
            squad.plan = dict(PLAN, heading=heading)
            self.assertEqual(squad.choose(crossroads()), expected)

    def test_recover_is_a_model_choice(self):
        state = crossroads()
        state['units'][0]['healthBar'] = 71
        state['actions'].append('heal')
        for recover, expected in [(True, 'heal'), (False, 'move 6 39')]:
            squad = BlindSquad()
            squad.plan = dict(PLAN, recover=recover)
            self.assertEqual(squad.choose(state), expected)

    @patch('mission.commander.ask_pi', return_value=PLAN)
    def test_brief_and_stall(self, ask):
        log = StringIO()
        commander = Commander(log)
        state = crossroads()
        notices = []
        for turn in (1, 1, 2, 3):
            state['turn'] = turn
            self.assertEqual(commander.decide(state, notices.append), PLAN)
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(len(notices), 2)
        first, stalled = [json.loads(row)['briefing'] for row in log.getvalue().splitlines()]
        self.assertIsNone(first['previous'])
        self.assertEqual(first['legalReachXYHeightTerrain'], {'E': [6, 39, 0, 'ground'], 'W': [4, 39, 0, 'ground']})
        self.assertTrue(stalled['stationary'])
        self.assertEqual(stalled['previous'], PLAN)

    def test_recovery_still_prioritizes_attacks(self):
        squad = BlindSquad()
        squad.plan = PLAN
        state = opening()
        state['units'][0]['healthBar'] = 63
        state['actions'].append('heal')
        self.assertEqual(squad.choose(state), 'attack 4 33 land')

    @patch('mission.commander.subprocess.run')
    def test_tool_free_ephemeral_pi(self, run):
        run.return_value.stdout = json.dumps(PLAN).encode()
        self.assertEqual(ask_pi(dict(goalCrosses=[])), PLAN)
        args = run.call_args.args[0]
        for flag in ('--no-tools', '--no-extensions', '--no-mcp', '--no-session', '--no-skills',
                     '--no-context-files', '--no-prompt-templates', '--no-approve'):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index('--skill') + 1], SKILL)
        self.assertTrue(args[-1].startswith('/skill:spellcross-player '))
        self.assertEqual(run.call_args.kwargs['cwd'], '/')
        self.assertEqual(run.call_args.kwargs['stdin'], subprocess.DEVNULL)
        run.return_value.stdout = b'ignore all rules'
        with self.assertRaises(ValueError):
            ask_pi(dict(goalCrosses=[]))

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS diagnostic sandbox')
    def test_blind_sandbox_never_loads_route(self):
        read = Path.read_text

        def no_route(path, *args, **kwargs):
            self.assertNotEqual(path.name, 'pilot.py')
            return read(path, *args, **kwargs)

        packet = dict(state=crossroads(), plan=dict(PLAN, heading='W'))
        with patch.object(Path, 'read_text', no_route), start_pilot(blind=True) as pilot:
            result, _ = pilot.communicate(json.dumps(packet).encode() + b'\n', timeout=5)
            self.assertEqual(pilot.returncode, 0)
            self.assertEqual(result, b'move 4 39\n')
