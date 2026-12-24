"""Synthetic controls for the seeded opening comparison; no retail data."""

import unittest
from unittest.mock import patch

from verification.parity import combat


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.commands = ['observe'] + ['attack 4 33 land'] * 24 + ['move 1 1'] * 32 + ['end_turn'] * 13
        self.replies = []
        turn = 1
        for i, command in enumerate(self.commands):
            turn += command == 'end_turn'
            state = dict(phase='player', mission='M01_01A', turn=turn, actions=self.commands[i+1:i+2])
            self.replies.append(dict(ok=True, state=state))
        self.lines = ['format=1 seed=197 mode=original', 'before',
                      'round=-1 enemy=0 reaction_started=0 blocked=none', 'tick=2901',
                      'round=-13 enemy=1 reaction_started=1 blocked=enemy_turn', 'tick=3000',
                      'round=-13 enemy=1 reaction_started=2 blocked=enemy_turn', 'tick=3113',
                      'round=-14 enemy=0 reaction_started=2 blocked=none',
                      'result=round_complete ticks=3113']

    def test_orders_pinned_independently_of_counts(self):
        orders = ('\n'.join(self.commands) + '\n').encode()
        with patch.object(combat, 'PREFIX', combat.hashlib.sha256(orders).hexdigest()):
            self.assertEqual(combat.combat_orders(orders + b'end_turn\n'), orders)
            with self.assertRaises(ValueError):
                combat.combat_orders(orders.replace(b'4 33', b'4 34'))

    def test_reactions_during_enemy_turn(self):
        check = combat.check_prefix
        self.assertEqual(check(self.commands, self.replies, self.lines)['reactionsStarted'], 2)
        for i, replacement in [(0, 'format=1 seed=1 mode=original'), (4, self.lines[6]),
                               (6, self.lines[6].replace('enemy=1', 'enemy=0')),
                               (7, 'tick=3112'), (8, self.lines[8].replace('none', 'enemy_turn'))]:
            with self.subTest(i=i), self.assertRaises(ValueError):
                check(self.commands, self.replies, self.lines[:i] + [replacement] + self.lines[i+1:])

    def test_reject_incomplete_or_illegal_history(self):
        with self.assertRaises(ValueError):
            combat.check_prefix(self.commands, self.replies[:-1], self.lines)
        self.replies[10]['ok'] = False
        with self.assertRaisesRegex(ValueError, 'unexpected reply'):
            combat.check_prefix(self.commands, self.replies, self.lines)
        self.replies[10]['ok'] = True
        self.replies[10]['state']['actions'] = []
        with self.assertRaisesRegex(ValueError, 'unadvertised order'):
            combat.check_prefix(self.commands, self.replies, self.lines)
