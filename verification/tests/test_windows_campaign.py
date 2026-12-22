"""Synthetic cross-platform checkpoint controls; no retail media or Docker."""

import json
import unittest
from verification import campaign
from verification.native import SOURCE
from verification.windows_campaign import WORKFLOW, check_inputs, compare_saves, unique_fields


class WindowsCampaignChecks(unittest.TestCase):
    def setUp(self):
        self.mac = dict(timestamp='a', level_def='temp/COMMON/LEVEL_02.DEF', money=24,
                        units=[dict(uid=1, health=100)], private=dict(remaining=10))
        self.win = dict(private=dict(remaining=10), units=[dict(uid=1, health=100)], money=24,
                        level_def=r'temp\COMMON\LEVEL_02.DEF', timestamp='b')

    def test_revision_and_inventory_are_required(self):
        build = dict(source=SOURCE, workflow=WORKFLOW)
        files = {'czturn001.scsave': campaign.SAVE, 'data/a': 'a', 'game_data/cz/COMMON.FS': 'b'}
        native = {'save': campaign.SAVE, 'data/a': 'a', 'COMMON.FS': 'b'}
        check_inputs(dict(build=build, files=files), native)
        with self.assertRaisesRegex(ValueError, 'revision'):
            check_inputs(dict(build=dict(build, workflow='other'), files=files), native)
        for extra in ({'data/b': 'b'}, {'data/a': 'changed'}):
            with self.assertRaisesRegex(ValueError, 'inventory'):
                check_inputs(dict(build=build, files=files), native | extra)
            with self.assertRaisesRegex(ValueError, 'inventory'):
                check_inputs(dict(build=build, files=files | extra), native)

    def test_allows_only_representation_changes(self):
        compare_saves([self.mac], [self.win])

    def test_rejects_duplicate_nested_fields(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            json.loads('{"units":[{"uid":2,"uid":1}]}', object_pairs_hook=unique_fields)

    def test_rejects_missing_or_non_string_timestamp(self):
        missing = {k: v for k, v in self.win.items() if k != 'timestamp'}
        for changed in (missing, dict(self.win, timestamp=2)):
            with self.assertRaisesRegex(ValueError, 'timestamp'):
                compare_saves([self.mac], [changed])

    def test_rejects_save_content_changes(self):
        for changed in (dict(self.win, level_def='temp/COMMON/LEVEL_03.DEF'),
                        dict(self.win, money=25),
                        dict(self.win, private=dict(remaining=9))):
            with self.assertRaises(ValueError):
                compare_saves([self.mac], [changed])

    def test_rejects_length_and_reordered_lists(self):
        mac2 = dict(self.mac, timestamp='c', units=[dict(uid=2, health=80)])
        win2 = dict(self.win, timestamp='d', units=[dict(uid=2, health=80)])
        for mac, win in (([self.mac], []), ([self.mac, mac2], [win2, self.win]),
                         ([dict(self.mac, units=self.mac['units'] + mac2['units'])],
                          [dict(self.win, units=win2['units'] + self.win['units'])])):
            with self.assertRaises(ValueError):
                compare_saves(mac, win)


if __name__ == '__main__':
    unittest.main()
