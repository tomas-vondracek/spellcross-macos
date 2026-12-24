"""Synthetic interaction audit controls. No executable, Wine or retail data."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from verification.parity import audit, discover, experience, formation


class ParityTests(unittest.TestCase):
    def test_catalog(self):
        spec = audit.catalog()
        self.assertIn('mouse-hold', {c['id'] for c in spec['cases']})
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'cases.json'
            for steps in ([], [['r-', 'normal']], [['a+', 'attack']], [['r+', 'move'], ['r+', 'move']],
                          [['drag', 'normal']], [['shell', 'normal']], [['space', 'unknown']],
                          [['lshift+', 'normal'], ['lctrl-', 'moved']], [['box', 'normal']], [['space','moved']],
                          [['blur-a', 'normal']], [['release-shift', 'normal']], [['shift-five', 'normal']],
                          [['r+', 'move'], ['shift-six', 'move'], ['r-', 'normal']]):
                spec['cases'][0]['steps'] = steps
                path.write_text(json.dumps(spec))
                with self.subTest(steps=steps), self.assertRaises(ValueError):
                    audit.catalog(path)

    def test_draft_is_data(self):
        row = dict.fromkeys(discover.FIELDS, 'candidate')
        row['sequence'] = ['hold', 'release']
        discover.validate([row])
        for rows in ([row, row], [dict(row, id='../file')], [dict(row, command='attack')], [dict(row, sequence=[])]):
            with self.assertRaises(ValueError):
                discover.validate(rows)

    def test_exact_paired_match(self):
        steps = [('a+', 'attack'), ('m+', 'attack'), ('m-', 'attack'), ('a-', 'normal')]
        held = ['001', '011', '001', '000']
        mac = [dict(mode=mode, field=audit.MODES[mode], orders=['held ' + bits], accepted=True, unchanged=True)
               for (_, mode), bits in zip(steps, held)]
        case = dict(steps=steps, mac=mac, windows=deepcopy(mac))
        self.assertEqual(audit.compare(case, False), 'MAC PASS')
        self.assertEqual(audit.compare(case, True), 'MATCH')
        for change in (dict(field='wrong'), dict(unchanged=False), dict(accepted=False), dict(mode='unknown'),
                       dict(orders=[]), dict(orders=['held 011', 'attack 4 33 land'])):
            altered = deepcopy(case)
            altered['mac'][1].update(change)
            self.assertEqual(audit.compare(altered, True), 'DIFFERENT')
            self.assertEqual(altered['firstDifference']['index'], 1)
        case['windows'].pop()
        with self.assertRaises(ValueError):
            audit.compare(case, True)

    def test_zoom_needs_correct_anchor_and_repick(self):
        def seen(percent, *orders):
            mode = f'tile{percent}'
            return dict(mode=mode, field=audit.MODES[mode], accepted=True, unchanged=True,
                        zoom=percent, cursor='move', action='move 6 43', orders=[*orders, 'hover 150 100'])
        mac = [seen(100), seen(125, 'wheel 150 100 1')]
        case = dict(steps=[('tile', 'tile100'), ('wheel-up', 'tile125')], mac=mac, windows=deepcopy(mac))
        self.assertEqual(audit.compare(case, True), 'MATCH')
        for change in (dict(zoom=100), dict(cursor='pointer'), dict(action='move 7 43'),
                       dict(orders=['wheel 150 100 1']), dict(orders=['wheel 545 315 1', 'hover 150 100'])):
            altered = deepcopy(case)
            altered['mac'][1].update(change)
            self.assertEqual(audit.compare(altered, True), 'DIFFERENT')

    def test_group_needs_membership_and_exact_order(self):
        mac = [dict(mode='group', field=audit.MODES['group'], group=1, members=[[5,39]],
                    orders=['group_all'], accepted=True, unchanged=True)]
        case = dict(steps=[('all','group')], groups=[1], mac=mac, windows=deepcopy(mac))
        self.assertEqual(audit.compare(case, True), 'MATCH')
        for change in (dict(members=[]), dict(group=-1), dict(orders=['group_all','end_turn'])):
            altered = deepcopy(case)
            altered['mac'][0].update(change)
            self.assertEqual(audit.compare(altered, True), 'DIFFERENT')

    def test_move_only_on_release(self):
        mac = [dict(mode='tile100', field=audit.MODES['tile100'], orders=[], unchanged=True),
               dict(mode='moved', field=audit.MODES['moved'], orders=['click 150 100', 'hover 150 100'],
                    selected=[[6,43,47]], cursor='select', action='select 6 43 land', accepted=True, sameTurn=True)]
        case = dict(steps=[('lshift+', 'tile100'), ('lshift-', 'moved')], mac=mac, windows=deepcopy(mac))
        self.assertEqual(audit.compare(case, True), 'MATCH')
        for index, change in [(0, dict(orders=['click 150 100'])), (1, dict(selected=[[6,43,71]])),
                              (1, dict(sameTurn=False)), (1, dict(cursor='move')), (1, dict(orders=['click 150 100'])),
                              (1, dict(orders=['inspect 150 100', 'hover 150 100']))]:
            altered = deepcopy(case)
            altered['mac'][index].update(change)
            self.assertEqual(audit.compare(altered, True), 'DIFFERENT')

    def test_release_target_and_dossier_metadata(self):
        def seen(mode, *orders):
            return dict(mode=mode, field=audit.MODES[mode], orders=list(orders), unchanged=True, accepted=True,
                        overlay='inspect', unit='5 39 land')
        mac = [seen('move', 'held 100'), seen('captain-move', 'hover 49 25'),
               seen('dossier', 'held 000', 'inspect 49 25')]
        case = dict(steps=[('r+', 'move'), ('back', 'captain-move'), ('release-shift', 'dossier')],
                    mac=mac, windows=deepcopy(mac))
        self.assertEqual(audit.compare(case, True), 'MATCH')
        for change in (dict(overlay=''), dict(unit='4 33 land'), dict(orders=['held 000', 'inspect 545 315']),
                       dict(orders=['inspect 49 25', 'held 000']), dict(unchanged=False)):
            altered = deepcopy(case)
            altered['mac'][-1].update(change)
            self.assertEqual(audit.compare(altered, True), 'DIFFERENT')

    def test_blur_must_cancel_instead_of_release(self):
        mac = [dict(mode=mode, field=audit.MODES[mode], orders=[order], unchanged=True, accepted=True)
               for mode, order in [('attack', 'held 001'), ('normal', 'cancel_ranges')]]
        case = dict(steps=[('a+', 'attack'), ('blur-a', 'normal')], mac=mac, windows=deepcopy(mac))
        self.assertEqual(audit.compare(case, True), 'MATCH')
        mac[1]['orders'] = ['held 000']
        self.assertEqual(audit.compare(case, True), 'DIFFERENT')

    def test_formation_catalog_and_current_pointer(self):
        march, reserve = audit.catalog()['formations']
        self.assertEqual(march['steps'][4], ('l-', 'march'))
        self.assertEqual(reserve['steps'][4], ('release-alt', 'reserve'))
        self.assertEqual(audit.EVENTS['r+'][1], ['rdown'])
        self.assertEqual(audit.EVENTS['r-'][1], ['rup'])
        reserve['cards'][0] = 'infantry25'
        with self.assertRaises(ValueError):
            formation.expand([march, reserve])

    def test_menu_draw_controls_only_distinguish_experience(self):
        offsets = (0, 3, 4, 5)
        self.assertEqual([experience.advanced(n) for n in offsets], [1, 415139642, 3884216597, 3403800452])
        predictions = {n: {unit: dict(xp=n, rest=unit) for unit in experience.CARDS} for n in offsets}
        experience.check_offsets(predictions)
        card = predictions[3][experience.CARDS[0]]
        card['xp'] = 0
        with self.assertRaises(ValueError):
            experience.check_offsets(predictions)
        card.update(xp=3, rest='changed')
        with self.assertRaises(ValueError):
            experience.check_offsets(predictions)

    def test_group_transition_preserves_state_and_legality(self):
        units = [dict(name=name, x=x, y=y, ap=ap, shots=shots, side='friendly', layer='land',
                      selected=name == 'kpt.Alexander', men=1) for name, (x,y,ap,shots) in formation.START.items()]
        units.append(dict(name='Orcs', side='enemy', x=4, y=33))
        before = dict(units=units, tiles=[[10,47,2],[9,46,1]], actions=['end_turn'], objectives={'done':0},
                      phase='player', mission='M01_01A', turn=1)
        grouped = deepcopy(before)
        grouped['group'] = 1
        grouped['actions'] += [f'{verb} {x} {y} land' for x,y,*_ in formation.START.values()
                               for verb in ('member', 'focus')]
        self.assertTrue(formation.transition(before, grouped, 'slot1', 'march'))
        all_members = deepcopy(grouped)
        for u in all_members['units'][:3]:
            u['member'] = True
        all_members['actions'] += ['group_move 10 47', 'reserve_move 10 47']
        self.assertTrue(formation.transition(grouped, all_members, 'all', 'march'))
        for old, new, action in [(before, grouped, 'slot1'), (grouped, all_members, 'all')]:
            for change in (dict(tiles=[]), dict(objectives={'done':1}), dict(units=new['units'][:-1]),
                           dict(actions=new['actions']+['group_move 9 46']), dict(actions=['end_turn'])):
                self.assertFalse(formation.transition(old, dict(new, **change), action, 'march'))
        for key in ('ap', 'shots', 'x', 'selected', 'member'):
            broken = deepcopy(all_members)
            broken['units'][0][key] = 0
            self.assertFalse(formation.state_matches(broken, 'aim', 'march'))

    def test_reserve_release_and_dossier_evidence(self):
        orders = ['group_reserve 545 270', 'hover 545 270']
        mac = dict(field=formation.FIELDS['reserve'], selection=formation.hud('reserve', mac=True),
                   orders=orders, accepted=True, valid=True, cursor='move', action='group_move 10 47')
        win = dict(field=mac['field'], selection=formation.hud('reserve', mac=False))
        case = dict(steps=[('release-alt','reserve')], mac=[mac], windows=[win])
        self.assertEqual(formation.compare(case, True), 'MATCH')
        for change in (dict(selection='stale'), dict(field='wrong'), dict(orders=['click 545 270', orders[1]]),
                       dict(valid=False), dict(orders=orders[:1]), dict(accepted=False), dict(cursor='pointer')):
            self.assertEqual(formation.compare(dict(case, mac=[dict(mac, **change)]), True), 'DIFFERENT')
        card = dict(field=formation.FIELDS['infantry32'], selection=formation.hud('infantry32', mac=True),
                    accepted=True, valid=True, orders=['inspect 500 212', 'hover 500 212'],
                    unit='9 46 land', overlay='inspect', experience='one')
        case = dict(steps=[('rshift-', 'infantry32')], mac=[card], windows=[dict(card, experience='two')])
        self.assertEqual(formation.compare(case, True), 'DIFFERENT')
        self.assertEqual(case['experience'], 'DIFFERENT')
        self.assertEqual(case['firstDifference']['region'], 'experience')
        case = dict(steps=case['steps'], mac=[card], windows=[card.copy()])
        self.assertEqual(formation.compare(case, True), 'MATCH')
        self.assertEqual(case['experience'], 'MATCH')
        for change in (dict(unit='10 47 land'), dict(overlay=''), dict(field=formation.FIELDS['infantry25'])):
            self.assertEqual(formation.compare(dict(case, mac=[dict(card, **change)]), True), 'DIFFERENT')

    def test_wine_opening_overlay_offsets(self):
        box = (310, 209, 970, 219)
        for dy in (-2, 0, 1, 2, 3):
            target = (310, 209+dy, 970, 219+dy)
            with patch.object(audit, 'rgb', side_effect=lambda _, region: 'film' if region == target else 'other'):
                self.assertEqual(audit.opening_overlay(None, box, 'film'), dy in (0, 2))
                self.assertFalse(audit.opening_overlay(None, box, 'briefing'))
            target = (500, 390+dy, 780, 430+dy)
            with patch.object(audit, 'rgb', side_effect=lambda _, region: 'briefing' if region == target else 'other'):
                self.assertEqual(audit.opening_overlay(None, (500,390,780,430), 'briefing'), dy in (0, 1, 2))

    def test_wine_client_height_before_inputs(self):
        border = 'a00b7daa15a46362033033153accdf74f45bd8beeedd75dd7e10a35b741497ee'
        for heights in ([3, 0], [3, 3], [1], [0]):
            opened, closed = [], []

            class Frame:
                def crop(self, box):
                    return box

            @audit.contextmanager
            def opening(out, *args):
                out.mkdir()
                offset = heights[len(opened)]
                opened.append(offset)
                try:
                    yield None, Frame()
                finally:
                    closed.append(offset)

            def stripe(frame, box):
                offset = opened[-1]
                return border if box == (94, 745+offset, 1186, 751+offset) else 'other'

            with tempfile.TemporaryDirectory() as root, patch.object(audit, '_windows_opening', opening), \
                    patch.object(audit, 'rgb', stripe), patch.object(audit, 'measure', return_value={'selection': 'hud'}):
                out = Path(root) / 'windows'
                # Never retry a failure after passing the geometry check.
                expected = ValueError if heights[-1] == 0 else audit.ref.Blocked
                with self.assertRaises(expected):
                    with audit.windows_session(out) as (_, hud):
                        self.assertEqual(hud, 'hud')
                        raise ValueError('comparison failed')
                self.assertEqual(opened, heights)
                self.assertEqual(closed, heights)
                self.assertEqual((Path(root) / 'windows-tall').is_dir(), len(heights) == 2)

    def test_timeout_cleanup_bound_to_started_session(self):
        error = audit.subprocess.TimeoutExpired('reference-en', 210)
        with tempfile.TemporaryDirectory() as root, patch.object(audit.subprocess, 'run', side_effect=[error, None]) as run:
            try:
                with self.assertRaises(audit.subprocess.TimeoutExpired):
                    with audit.windows_session(Path(root) / 'windows', english=True):
                        self.fail('unexpected session')
            except ImportError:
                self.skipTest('Pillow unavailable')
            self.assertEqual([call.args[0][-1] for call in run.call_args_list], ['reference-en', 'stop'])
            ids = [call.kwargs['env']['SC_AGENT_SESSION'] for call in run.call_args_list]
            self.assertTrue(ids[0] and ids[0] == ids[1])

    def test_failed_start_does_not_stop_another_session(self):
        with tempfile.TemporaryDirectory() as root, patch.object(audit.subprocess, 'run', side_effect=OSError) as run:
            try:
                with self.assertRaises(OSError):
                    audit.windows_run(Path(root) / 'windows', [])
            except ImportError:
                self.skipTest('Pillow unavailable')
            self.assertEqual([call.args[0][-1] for call in run.call_args_list], ['reference'])
