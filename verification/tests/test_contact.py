"""Synthetic negative controls for formation and defensive-fire evidence."""

import hashlib
import unittest

from verification.parity import contact, formation


class ContactTests(unittest.TestCase):
    def test_squad_can_aim_without_publishing_a_point(self):
        row = dict(valid=True, accepted=True, orders=['group_all','hover 545 315'],
                   field=formation.FIELDS['squad'], selection=formation.hud('squad', mac=True),
                   cursor='move', action='', unit='')
        self.assertTrue(formation.matches(row, 'all', 'squad'))
        for change in (dict(cursor='pointer'), dict(action='group_move 10 49'), dict(unit='10 49 land')):
            self.assertFalse(formation.matches(dict(row, **change), 'all', 'squad'))

    def test_blind_actions(self):
        tiles = hashlib.sha256(b'[[1,2,2],[2,2,1]]').hexdigest()
        state = dict(tiles=[[1,2,2],[2,2,1]], units=[dict(side='enemy')],
                     actions=['group_move 1 2','reserve_move 1 2','end_turn'])
        contact.check_actions(state, tiles)
        for extra in ('group_move 2 2','reserve_move 2 2','group_move 3 2','march_point','move 3 2','end_turn'):
            with self.assertRaises(ValueError):
                contact.check_actions(dict(state,actions=state['actions']+[extra]), tiles)
        with self.assertRaises(ValueError):
            contact.check_actions(dict(state, units=[dict(side='enemy',ap=10)]), tiles)
        with self.assertRaises(ValueError):
            contact.check_actions(dict(state, tiles=state['tiles']+[[3,2,2]],
                                       actions=state['actions']+['group_move 3 2','reserve_move 3 2']), tiles)

    def test_reaction_needs_queue_shot_cost_and_handoff(self):
        lines = ['format=1 seed=197 mode=original','before','round=1 enemy=0 blocked=none reaction_started=0']
        for tick,ap,men in ((49,17,100),(50,17,100),(54,0,100),(119,0,74),(256,71,74)):
            phase = 'round=3 enemy=0 blocked=none' if tick == 256 else 'round=2 enemy=1 blocked=enemy_turn'
            lines.extend([f'tick={tick}', f'{phase} reaction_started={int(tick >= 50)}',
                          f'unit 48 enemy=0 ap={ap}', f'unit 1 enemy=1 man={men} wounded={16 if men==74 else 0}'])
            if tick == 49:
                lines.append('queued 48 1 16')
        lines.append('result=round_complete ticks=256')
        contact.check_reaction(lines)
        for old,new in (('queued 48 1','queued 1 48'),('enemy=1 blocked=enemy_turn','enemy=0 blocked=none'),
                        ('ap=0','ap=17'),('wounded=16','wounded=0'),('reaction_started=1','reaction_started=0'),
                        ('round=3','round=2')):
            with self.assertRaises(ValueError):
                contact.check_reaction([line.replace(old,new) for line in lines])
