"""Synthetic interaction audit controls. No executable, Wine or retail data."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from verification.parity import audit, discover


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

    def test_failed_start_does_not_stop_another_session(self):
        with tempfile.TemporaryDirectory() as root, patch.object(audit.subprocess, 'run', side_effect=OSError) as run:
            try:
                with self.assertRaises(OSError):
                    audit.windows_run(Path(root) / 'windows', [])
            except ImportError:
                self.skipTest('Pillow unavailable')
            self.assertEqual([call.args[0][-1] for call in run.call_args_list], ['reference'])
