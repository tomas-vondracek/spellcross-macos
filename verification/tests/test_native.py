"""Synthetic cross-platform comparison tests; no engine, Docker or commercial data."""

import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from verification import native, reference as ref
from verification.tests.test_reference import TRACE


class NativeComparison(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.wine = self.root / 'wine'
        self.wine.mkdir()
        self.exe = self.root / 'runner'
        self.exe.write_bytes(b'fake')
        self.inputs = {'build': {'source': native.SOURCE}, 'fixture': 'synthetic'}
        self.data = TRACE.replace('\n', '\r\n').encode()
        self.member = b'synthetic map'
        manifest = dict(platform='Wine linux/amd64', repeatability='PASS', status='CAPTURE ONLY',
                        inputs=self.inputs, runs={}, evidenceSHA256={},
                        inputsSHA256=hashlib.sha256(json.dumps(self.inputs, sort_keys=True).encode()).hexdigest())
        for label in ('a', 'b'):
            folder = self.wine / label
            folder.mkdir()
            (folder / 'replay.txt').write_bytes(self.data)
            inventory = folder / 'cache.sha256'
            inventory.write_text(hashlib.sha256(self.member).hexdigest() + '  COMMON/map\n')
            manifest['runs'][label] = {'sha256': ref.digest(folder / 'replay.txt')}
            manifest['evidenceSHA256'][label + '/cache.sha256'] = ref.digest(inventory)
        (self.wine / 'manifest.json').write_text(json.dumps(manifest))
        self.record = dict(runs={}, executableSHA256=ref.digest(self.exe))
        self.out = self.root / 'out'
        self.out.mkdir()

    def compare(self, change=None):
        def stage(base, bundle):
            with tarfile.open(fileobj=bundle, mode='w'):
                pass
            return self.inputs

        def run(exe, cwd, folder, args):
            cache = cwd / 'scratch/temp/COMMON'
            cache.mkdir(parents=True)
            (cache / 'map').write_bytes(b'different' if change == 'cache' else self.member)
            trace = self.data
            if change == 'tick' or (change == 'repeat' and folder.name == 'b'):
                trace = trace.replace(b'tick=1', b'tick=2')
            if change == 'eol':
                trace = trace.replace(b'\r\n', b'\n')
            (folder / 'replay.txt').write_bytes(trace)
            return 0

        with (patch.object(ref, 'PRIVATE', self.root), patch.object(ref, 'stage', side_effect=stage),
              patch.object(native, 'run', side_effect=run)):
            native.compare_native(self.exe, self.root, self.wine, self.out, self.record)

    def test_exact_agreement_is_not_gameplay_approval(self):
        self.compare()
        self.assertEqual(self.record['equivalence'], 'PASS')
        self.assertNotIn('review', self.record)
        self.assertFalse((self.root / 'expected.txt').exists())

    def test_wrong_inputs(self):
        self.inputs['fixture'] = 'another'
        with self.assertRaisesRegex(ValueError, 'inputs differ'):
            self.compare()

    def test_tampered_wine_trace(self):
        (self.wine / 'b/replay.txt').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, 'Wine trace changed'):
            self.compare()

    def test_native_cache_changed(self):
        with self.assertRaisesRegex(ValueError, 'cache a differs'):
            self.compare('cache')

    def test_repeat_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'repeat.diff'):
            self.compare('repeat')

    def test_tick_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'wine.diff'):
            self.compare('tick')
        self.assertEqual(self.record['repeatability'], 'PASS')
        self.assertEqual(self.record['equivalence'], 'FAIL')

    def test_line_endings_are_not_normalized(self):
        with self.assertRaisesRegex(ValueError, 'wine.diff'):
            self.compare('eol')
