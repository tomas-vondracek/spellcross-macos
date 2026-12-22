import json
from pathlib import Path
import unittest

from mission.operations import Staff
from mission.play import check_order, session, start_pilot


def strategy(*actions):
    infantry = dict(name='rifles', selected=False, cooldown=0, health=100, level=1)
    return dict(phase='strategy', chapter=2, money=0, income=10, allocation=0, projects=[],
                commanders=[], formations=[], shop=[], companies=[dict(infantry) for _ in range(3)],
                territories=[dict(number=9, owned=True, attackable=False)], actions=list(actions))


def question():
    return dict(phase='decision', title='Protiútok', actions=['yes', 'no'],
                message='PROTIÚTOK!\n\nNepřítel útočí na území 9!\n\nBránit toto území?')


class OperationsTests(unittest.TestCase):
    def test_defence_needs_recent_strength_and_exact_question(self):
        staff = Staff()
        prompt = question()
        self.assertEqual(staff.choose(prompt), 'pause')
        for changed in (dict(title='Varování před protiútokem'), dict(message='Bránit toto území?'),
                        dict(message=prompt['message'].replace('9!', '8!')),
                        dict(message='Vzdát území bez obrany?')):
            self.assertEqual(staff.choose(strategy('end_turn')), 'end_turn')
            self.assertEqual(staff.choose(dict(prompt, **changed)), 'pause')
        self.assertEqual(staff.choose(strategy('end_turn')), 'end_turn')
        self.assertEqual(staff.choose(prompt), 'yes')
        self.assertEqual(staff.choose(prompt), 'pause')
        weak = strategy('end_turn')
        weak['companies'][0]['cooldown'] = 2
        self.assertEqual(staff.choose(weak), 'end_turn')
        self.assertEqual(staff.choose(prompt), 'no')

    def test_unavailable_defence_answer_is_not_submitted(self):
        staff = Staff()
        self.assertEqual(staff.choose(strategy('end_turn')), 'end_turn')
        self.assertEqual(staff.choose(dict(question(), actions=['no'])), 'pause')

    def test_new_battle_invalidates_pre_battle_strength(self):
        staff = Staff()
        self.assertEqual(staff.choose(strategy('end_turn')), 'end_turn')
        state = strategy('launch 8')
        state['territories'].extend(dict(number=i, owned=False, attackable=True) for i in [3, 8])
        self.assertEqual(staff.choose(state), 'launch 8')
        self.assertEqual(staff.choose(question()), 'pause')
        state['actions'].append('launch 3')
        self.assertEqual(staff.choose(state), 'launch 3')
        state['territories'][0]['attackable'] = True
        self.assertEqual(staff.choose(state), 'pause')
        state['actions'].append('deploy 9')
        self.assertEqual(staff.choose(state), 'deploy 9')

    def test_wait_is_bounded_and_unattended_orders_exclude_destructive_actions(self):
        staff = Staff()
        self.assertEqual([staff.choose(strategy('end_turn')) for _ in range(7)], ['end_turn']*6 + ['pause'])
        for order in ('confirm_retreat', 'confirm_disband 2', 'confirm_rearm 1 1', 'save'):
            with self.assertRaisesRegex(RuntimeError, 'unsupported unattended'):
                check_order(order, dict(phase='player' if order == 'confirm_retreat' else 'strategy', actions=[order]), 2)
        with self.assertRaisesRegex(RuntimeError, 'unavailable order'):
            check_order('buy 1', strategy('end_turn'), 2)
        with self.assertRaises(ValueError):
            session(Path('.'), None, 100, campaign=True, operations=2, setup=('launch 2',))

    def test_recruitment_before_purchase_and_available_quotes_only(self):
        staff = Staff()
        state = strategy('buy 2', 'recruit 3 1')
        state['money'] = 80
        state['companies'][2]['health'] = 40
        state['shop'] = [dict(name='not available', cost=1), dict(name='gun', cost=44)]
        self.assertEqual(staff.choose(state), 'recruit 3 1')
        state['actions'].remove('recruit 3 1')
        self.assertEqual(staff.choose(state), 'buy 2')

    def test_assigns_diverse_battalion_and_protects_valuable_host(self):
        staff = Staff()
        state = strategy('post 2 4', 'post 3 4', 'appoint 1 battalion 4')
        state['territories'].append(dict(number=3, owned=False, attackable=True))
        state['commanders'] = [dict(name='officer', rank=1)]
        state['companies'][2]['name'] = 'vehicle'
        state['shop'] = [dict(name='vehicle', cost=95), dict(name='rifles', cost=40)]
        formation = dict(tier='battalion', number=4, members=[1], commander=0)
        state['formations'].append(formation)
        self.assertEqual(staff.choose(state), 'post 3 4')
        formation.update(members=[1, 3, 2], commander=1)
        state['actions'] = ['host 1 1', 'host 1 2', 'host 1 3']
        self.assertEqual(staff.choose(state), 'host 1 3')

    def test_isolated_staff_uses_alternate_deployment_layout(self):
        state = dict(phase='deployment', companies=[dict(row=1, selected=True, tile=None)],
                     actions=['place 33 11', 'place 30 12', 'place 31 12'])
        with start_pilot('staff') as pilot:
            for expected in ('place 30 12', 'place 31 12', 'finish'):
                pilot.stdin.write(json.dumps({'state': state}).encode() + b'\n')
                pilot.stdin.flush()
                self.assertEqual(pilot.stdout.readline().decode().strip(), expected)
                if expected != 'finish':
                    state['companies'][-1].update(selected=False, tile=list(map(int, expected.split()[1:])))
                    state['actions'].remove(expected)
                    if len(state['companies']) == 1:
                        state['companies'].append(dict(row=2, selected=True, tile=None))
                    else:
                        state['actions'].append('finish')
