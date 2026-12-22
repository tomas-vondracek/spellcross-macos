"""Synthetic offscreen verification controls. No game data required."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from verification import frames

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipIf(Image is None, 'optional Pillow dependency missing')
class FrameChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.record = {'runs': {'a': {}, 'b': {}}}
        self.a, self.b = self.root / 'a', self.root / 'b'
        self.a.mkdir()
        self.b.mkdir()
        rows = ['tick\tview\tzoom\tscroll_x\tscroll_y\tpixel_x\tpixel_y\ttile_x\ttile_y']
        for i, (name, (tick, *values)) in enumerate(frames.VIEWS.items(), 1):
            rows.append('\t'.join(map(str, [tick, name, *values])))
            image = Image.new('RGB', frames.SIZE)
            image.putpixel((10, 10), (i, 0, 0))
            image.save(self.a / (name + '.png'))
            if name == 'pan':
                self.reference = hashlib.sha256(image.tobytes()).hexdigest()
        (self.a / 'frames.tsv').write_text('\n'.join(rows))
        frames.collect(self.a, self.b)

    def verify(self):
        with patch.object(frames, 'WINE_RGB', self.reference):
            frames.verify(self.root, self.record)

    def test_exact_rgb(self):
        self.verify()
        self.assertEqual(self.record['openingCanvas'], 'PASS')

    def test_wrong_tile(self):
        log = self.b / 'frames.tsv'
        log.write_text(log.read_text().replace('\t5\t39', '\t6\t39', 1))
        with self.assertRaisesRegex(ValueError, 'camera or tile'):
            self.verify()

    def test_single_hud_pixel_wrong_on_both_runs(self):
        for folder in (self.a, self.b):
            with Image.open(folder / 'pan.png') as image:
                image.putpixel((100, 640), (1, 0, 0))
                image.save(folder / 'pan.png')
        with self.assertRaisesRegex(ValueError, 'differs from Wine'):
            self.verify()
        self.assertEqual(self.record['frameRepeatability'], 'PASS')

    def test_changed_zoom_in_second_run(self):
        Image.new('RGB', frames.SIZE, 'red').save(self.b / 'zoom.png')
        with self.assertRaisesRegex(ValueError, 'between runs'):
            self.verify()

    def test_wrong_size(self):
        Image.new('RGB', (1089, 652)).save(self.b / 'after.png')
        with self.assertRaisesRegex(ValueError, 'canvas or encoding'):
            self.verify()

    def test_unchanged_shadow_control(self):
        (self.a / 'no-shadows.png').write_bytes((self.a / 'before.png').read_bytes())
        with self.assertRaisesRegex(ValueError, 'shadow control'):
            self.verify()
