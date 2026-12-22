"""Synthetic negative controls for strategic evidence, no retail input required."""

import unittest
from mission.play import player_state
from verification.army import check_force, FORCE
from verification.campaign import battle_segments, canonical, check_casualty, check_strategy, check_transition
from verification.conquest import check_rewards
from verification.hierarchy import check_casualty as check_officer_loss
from verification.player import check_contacts
from verification.resume import check_trace


class CampaignChecks(unittest.TestCase):
    def test_only_state_reaches_pilot(self):
        reply = dict(ok=True, state={'actions': []})
        self.assertEqual(player_state(reply, 'observe'), reply['state'])
        with self.assertRaisesRegex(RuntimeError, 'envelope'):
            player_state(dict(reply, private={'contacts': []}), 'observe')

    def test_historical_tile_needs_retained_contact(self):
        view = dict(units=[dict(x=3, y=4, side='enemy', layer='land')])
        check_contacts(view, [[3, 4, 0, 0, 2, 1]])
        for flags in ([1, 2, 2], [0, 1, 1], [0, 2, 0]):
            with self.assertRaisesRegex(ValueError, 'contacts'):
                check_contacts(view, [[3, 4, 0, *flags]])

    def test_boundary_does_not_reset_or_consume_ticks(self):
        opening = b'before\r\nresult=mission_end ticks=6982\r\n'
        trace = b'before\r\nboundary=6982\r\nround=1\r\ntick=6983\r\nround=2\r\nresult=mission_end ticks=6983\r\n'
        self.assertEqual(len(list(battle_segments(trace, opening))), 1)
        for change in (b'boundary=0', b'boundary=6983'):
            with self.assertRaisesRegex(ValueError, 'timestamp'):
                list(battle_segments(trace.replace(b'boundary=6982', change), opening))

    def test_same_type_retreat_and_rewards(self):
        units = [dict(uid=i, unit_id=0, cooldown=0, cooldown_reason=0) for i in (1, 2)]
        stats = dict(all_alliance=dict(light=1), level_alliance=dict(light=1), missions_failed=2)
        before = dict(units=units, statistics=stats, money=24, owned_territories=[1])
        lost = dict(all_alliance=dict(light=2), level_alliance=dict(light=2), missions_failed=3)
        after = dict(before, units=[dict(units[0], cooldown=1, cooldown_reason=1)], statistics=lost)
        check_casualty(before, after)
        with self.assertRaisesRegex(ValueError, 'same-type casualty'):
            check_casualty(before, dict(after, units=[dict(after['units'][0], uid=2)]))
        with self.assertRaisesRegex(ValueError, 'EndOK'):
            check_rewards(before, after)

    def test_officer_and_exact_host_removed_together(self):
        save = dict(player_commanders=[], units=[dict(uid=i) for i in (1, 3, 4, 5)],
                    statistics=dict(all_alliance=dict(light=2, heavy=0, air=0, commanders=1)),
                    hierarchy=[dict(slot=f'battalion_1_unit_{i}', unit_uid=i) for i in (1, 3)])
        check_officer_loss(save)
        for change in (dict(player_commanders=[dict(uid=1)]), dict(hierarchy=[]),
                       dict(units=[dict(uid=i) for i in (2, 3, 4, 5)])):
            with self.assertRaisesRegex(ValueError, 'officer'):
                check_officer_loss(dict(save, **change))

    def test_generated_force_survives_surrender(self):
        attack = dict(attack_id=1, territory_id=2, trigger_turn=6, counter_mission='r0202', triggered=True,
                      completed=True, territory_lost=True, enemy_units=FORCE)
        save = dict(mission_flow=dict(counter_attacks=[attack]), owned_territories=[1], statistics=dict(territories_lost=1))
        check_force(save, True)
        for change in (dict(enemy_units=FORCE[:-1]), dict(counter_mission='m02_02a'), dict(completed=False)):
            with self.assertRaisesRegex(ValueError, 'occupation'):
                check_force(dict(save, mission_flow=dict(counter_attacks=[dict(attack, **change)])), True)

    def test_resume_preserves_absolute_ticks(self):
        start = b'format=1\r\nbefore\r\nresult=mission_end ticks=42\r\n'
        suffix = b'format=1\r\nresume=42\r\nboundary=42\r\ntick=43\r\nresult=mission_end ticks=43\r\n'
        full = b'format=1\r\nbefore\r\nboundary=42\r\ntick=43\r\nresult=mission_end ticks=43\r\n'
        check_trace(start, suffix, full)
        for changed in (suffix.replace(b'resume=42', b'resume=0'), suffix.replace(b'tick=43', b'tick=44')):
            with self.assertRaisesRegex(ValueError, 'resume'):
                check_trace(start, changed, full)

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
        unit = dict(name='Scout', level=1, experience=0, health=100, cooldown=0, temporary=False, selected=False,
                    options=[], installed=[], pendingUpgrades=[])
        state = dict(phase='strategy', chapter=2, turn=1, money=0, allocation=0, income=10, rank=2, lastBattle='victory',
                     territories=[], companies=[unit, unit], officers=[], commanders=[], formations=[], shop=[],
                     messages=[], projects=[], actions=[])
        save = dict(level_def='temp/COMMON/LEVEL_02.DEF', game_mode=True, turn=1, money=0, research=0,
                    player=dict(rank=2), units=[dict(unit, uid=1), dict(unit, uid=2)], hierarchy=[],
                    available_commanders=[], player_commanders=[])
        check_strategy(state, save)
        with self.assertRaisesRegex(ValueError, 'internal fields'):
            check_strategy(dict(state, companies=save['units']), save)
        with self.assertRaisesRegex(ValueError, 'unexpected strategic state'):
            check_strategy(dict(state, mission_flow={}), save)
        with self.assertRaisesRegex(ValueError, 'duplicate roster'):
            check_strategy(state, dict(save, units=save['units'][:1] * 2))
