"""Synthetic negative controls for strategic evidence, no retail input required."""

import unittest
from verification.campaign import canonical, check_strategy, check_transition


class CampaignChecks(unittest.TestCase):
    def test_only_wall_clock_ignored(self):
        save = dict(timestamp='a', mission_flow=dict(triggered_events=[1]))
        self.assertEqual(canonical(save), canonical(dict(save, timestamp='b')))
        self.assertNotEqual(canonical(save), canonical(dict(save, mission_flow={})))

    def test_no_hidden_mutation_on_rejection_or_observation(self):
        state = dict(actions=['allocate 1'])
        private = dict(remaining=10)
        for command in ('observe', 'allocate 4'):
            reply = dict(state=state, ok=True) if command == 'observe' else dict(
                state=state, ok=False, error='illegal_action')
            check_transition(state, reply, command, private, private)
            with self.assertRaisesRegex(ValueError, 'changed campaign'):
                check_transition(state, reply, command, private, dict(remaining=9))
            with self.assertRaisesRegex(ValueError, 'acceptance'):
                check_transition(state, dict(reply, ok=not reply['ok']), command, private, private)

    def test_reject_private_fields_and_identity_collisions(self):
        unit = dict(name='Scout', level=1, health=100, cooldown=0, temporary=False)
        state = dict(phase='strategy', chapter=2, turn=1, money=0, allocation=0, income=10, rank=2,
                     territories=[], companies=[unit, unit], officers=[], messages=[], projects=[], actions=[])
        save = dict(level_def='temp/COMMON/LEVEL_02.DEF', game_mode=True, turn=1, money=0, research=0,
                    player=dict(rank=2), units=[dict(unit, uid=1), dict(unit, uid=2)], available_commanders=[])
        check_strategy(state, save)
        with self.assertRaisesRegex(ValueError, 'internal fields'):
            check_strategy(dict(state, companies=save['units']), save)
        with self.assertRaisesRegex(ValueError, 'unexpected strategic state'):
            check_strategy(dict(state, mission_flow={}), save)
        with self.assertRaisesRegex(ValueError, 'duplicate roster'):
            check_strategy(state, dict(save, units=save['units'][:1] * 2))
