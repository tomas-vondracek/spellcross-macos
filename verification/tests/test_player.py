"""Synthetic negative controls for the player/verifier boundary."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from verification import player


def opening():
    friendly = dict(side='friendly', x=5, y=39, name='captain', layer='land', men=1,
                    wounded=0, healthBar=112, selected=True, ap=71, shots=4)
    enemy = dict(side='enemy', x=4, y=33, name='orc', layer='land', men=100,
                 wounded=0, healthBar=112)
    tiles = [[x, 39, 2, 0, 'ground'] for x in range(86)] + [[4, 33, 2, 0, 'forest']]
    return dict(phase='player', mission='M01_01A', turn=1, units=[friendly, enemy], markers=[],
                objectives=dict(done=0, total=1, next='Probojovat se na základnu'), tiles=tiles,
                actions=['select 5 39 land', 'move 6 39', 'attack 4 33 land', 'end_turn'])


class PlayerChecks(unittest.TestCase):
    def test_baseline(self):
        rows = [dict(ok=True, state=opening()) for _ in player.BASELINE]
        for row in rows[2:-2]:
            row.update(ok=False, error='illegal_action')
        rows[-1]['state']['turn'] = 2
        player.check_replies(rows, player.BASELINE)
        rows[2]['state']['units'][0]['ap'] -= 1
        with self.assertRaisesRegex(ValueError, 'rejection changed state'):
            player.check_replies(rows, player.BASELINE)

    def test_full_state_leak(self):
        for key in ('id', 'trigger', 'fraction', 'ap', 'morale'):
            state = opening()
            state['units'][1][key] = 0
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'unexpected unit information'):
                player.check_view(state)

    def test_hidden_tile_or_contact(self):
        state = opening()
        state['tiles'][-1][2] = 0
        with self.assertRaisesRegex(ValueError, 'known tile'):
            player.check_view(state)
        state['tiles'].pop()
        with self.assertRaisesRegex(ValueError, 'outside player knowledge'):
            player.check_view(state)

    def test_cannot_probe_unknown_or_remembered_destination(self):
        state = opening()
        state['tiles'][6][2] = 1
        with self.assertRaisesRegex(ValueError, 'action outside'):
            player.check_view(state)
        state = opening()
        state['actions'].append('attack 3 29 land')
        with self.assertRaisesRegex(ValueError, 'action outside'):
            player.check_view(state)

    def test_optional_checkpoints_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(player.ref, 'PRIVATE', Path(tmp)):
            record = {}
            player.scenarios(Path(tmp), record)
            self.assertEqual(record['wineCheckpoints'], 'NOT RUN')
            path = Path(tmp) / 'player-wine'
            path.mkdir()
            (path / 'attack.scsave').write_bytes(b'wrong input')
            with self.assertRaisesRegex(ValueError, 'wrong checkpoint save'):
                player.scenarios(Path(tmp), record)

    def test_differing_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            for label in ('a', 'b'):
                folder = Path(tmp) / label
                folder.mkdir()
                (folder / 'responses.jsonl').write_text(label)
            with self.assertRaisesRegex(ValueError, 'not repeatable'):
                player.repeated_replies(Path(tmp), '')
