"""Synthetic only. Neither Docker nor retail files are needed."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from verification import reference as ref
from verification.trace import check_turn


def frame(turn, enemy, shots, x, ap, damage):
    blocked = 'enemy_turn' if enemy else 'none'
    return (f'round={turn} enemy={enemy} blocked={blocked} reaction_started={shots} '
            'messages=0 mission_pending=0 mission_success=0 campaign_defeat=0\n'
            f'unit 1 enemy=0 x=1 y=2 ap={ap} man=1 dead=0 fraction={damage}\n'
            f'unit 2 enemy=1 x={x} y=5\n'
            'objective 0 type=7 done=0 trigger=1\n')


TRACE = ('format=1 seed=197 mode=original\nbefore\n'
         + frame(-1, 0, 0, 5, 40, 0)
         + 'tick=1\n' + frame(-1, 1, 1, 4, 20, 10)
         + 'tick=3\n' + frame(-2, 0, 1, 4, 40, 10)
         + 'result=round_complete ticks=3\n')


class TurnChecks(unittest.TestCase):
    def test_relative_round_and_ap_refresh(self):
        outcome = check_turn(TRACE.splitlines(), 197, 'original', 3)
        self.assertEqual(outcome['rounds'], [-1, -2])
        self.assertEqual(outcome['friendlyAP'], [40, 20, 40])
        self.assertEqual(outcome['reactionStarts'], 1)

    def test_bad_traces(self):
        for old, new in [('seed=197', 'seed=198'), ('x=4', 'x=5'), ('done=0', 'done=1'),
                         ('round=-2', 'round=-3'), ('blocked=none', 'blocked=busy'),
                         ('enemy=1 blocked=', 'enemy=0 blocked='), ('ap=20', 'ap=40'),
                         ('reaction_started=1', 'reaction_started=0'), ('fraction=10', 'fraction=0'),
                         ('unit 2', 'unit 1'), ('tick=3', 'tick=1'), ('ticks=3', 'ticks=4'),
                         ('round_complete', 'mission_end'), ('result=round_complete ticks=3', '')]:
            with self.subTest(old=old), self.assertRaises((ValueError, KeyError)):
                check_turn(TRACE.replace(old, new).splitlines(), 197, 'original', 3)


class ReferenceChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def test_windows_checksums_and_original_paths(self):
        manifest = self.base / 'sums'
        manifest.write_bytes(b'abc  Spellcross.exe\r\ndef  session/local/reloaded/data/a\n')
        self.assertEqual(ref.sums(manifest), {'Spellcross.exe': 'abc', 'data/a': 'def'})

    def test_no_remote_docker(self):
        with patch.dict('os.environ', DOCKER_HOST='ssh://remote'), self.assertRaises(ref.Blocked):
            ref.docker_client()

    def test_approval_is_explicit_and_bound_to_inputs_and_trace(self):
        expected = self.base / 'expected.txt'
        expected.write_text(TRACE)
        with self.assertRaises(ref.Blocked):
            ref.approval(self.base, 'inputs')
        review = dict(reviewer='test', rationale='synthetic case', inputsSHA256='inputs',
                      traceSHA256=ref.digest(expected))
        (self.base / 'review.json').write_text(json.dumps(review))
        self.assertEqual(ref.approval(self.base, 'inputs'), review)
        with self.assertRaisesRegex(ValueError, 'different inputs'):
            ref.approval(self.base, 'different')
        expected.write_text(TRACE.replace('ap=20', 'ap=21'))
        with self.assertRaisesRegex(ValueError, 'trace changed'):
            ref.approval(self.base, 'inputs')

    def test_no_tick_normalization(self):
        expected, actual, diff = (self.base / f for f in ('expected', 'actual', 'diff'))
        expected.write_text(TRACE)
        actual.write_text(TRACE.replace('tick=1', 'tick=2'))
        with self.assertRaisesRegex(ValueError, 'trace mismatch'):
            ref.compare(expected, actual, diff)
        self.assertIn('+tick=2', diff.read_text())

    def test_verified_run_needs_two_matching_fresh_traces_and_review(self):
        def fake_replay(docker, image, bundle, folder):
            folder.mkdir()
            report = folder / 'replay.txt'
            report.write_text(TRACE)
            changed = folder.parent.name == 'cache-change' and folder.name == 'b'
            (folder / 'cache.sha256').write_text(('bad' if changed else 'abc') + '  COMMON/synthetic\n')
            return report

        expected = self.base / 'expected.txt'
        expected.write_text(TRACE)
        with (patch.object(ref, 'PRIVATE', self.base),
              patch.object(ref, 'stage', return_value={'fixture': 'synthetic'}),
              patch.object(ref, 'docker_client', return_value=['docker']),
              patch.object(subprocess, 'check_output', return_value='image'),
              patch.object(ref, 'replay', side_effect=fake_replay) as replay):
            captured = {'runs': {}}
            ref.execute('capture', self.base, self.base, captured)
            self.assertEqual(captured['reference'], 'NOT RUN')
            self.assertFalse((self.base / 'review.json').exists())
            review = dict(reviewer='test', rationale='synthetic case', inputsSHA256=captured['inputsSHA256'],
                          traceSHA256=ref.digest(expected))
            (self.base / 'review.json').write_text(json.dumps(review))
            out = self.base / 'fresh'
            out.mkdir()
            verified = {'runs': {}}
            ref.execute('verify', self.base, out, verified)
            self.assertEqual(verified['reference'], 'PASS')
            self.assertEqual(replay.call_count, 4)
            self.assertEqual(verified['cache']['files'], 1)
            changed = self.base / 'cache-change'
            changed.mkdir()
            with self.assertRaisesRegex(ValueError, 'archive cache mismatch'):
                ref.execute('capture', self.base, changed, {'runs': {}})

            expected.write_text(TRACE.replace('ap=20', 'ap=21'))
            review['traceSHA256'] = ref.digest(expected)
            (self.base / 'review.json').write_text(json.dumps(review))
            different = self.base / 'different'
            different.mkdir()
            mismatch = {'runs': {}}
            with self.assertRaisesRegex(ValueError, 'review.diff'):
                ref.execute('verify', self.base, different, mismatch)
            self.assertEqual(mismatch['repeatability'], 'PASS')
            self.assertEqual(mismatch['reference'], 'FAIL')

    def test_timeout_preserves_partial_trace_and_removes_container(self):
        def docker(args, **options):
            if '--tactical-replay' in args:
                raise subprocess.TimeoutExpired(args, 3)
            if 'scratch/replay.txt' in args:
                options['stdout'].write(b'partial')
            return subprocess.CompletedProcess(args, 0, stdout=b'cid')

        folder = self.base / 'run'
        with patch.object(subprocess, 'run', side_effect=docker) as run, tempfile.TemporaryFile() as bundle:
            with self.assertRaises(subprocess.TimeoutExpired):
                ref.replay(['docker'], 'image', bundle, folder)
        self.assertEqual(run.call_args.args[0], ['docker', 'rm', '-f', 'cid'])
        self.assertEqual((folder / 'replay.txt').read_bytes(), b'partial')
