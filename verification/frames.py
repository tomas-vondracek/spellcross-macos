"""Presentation checks for the pinned Czech opening. Never approve gameplay here."""

import hashlib
import shutil

from . import reference as ref
from .trace import require

# Decoded RGB, top down. The independent Wine capture is a 1280x800 virtual
# desktop. Only crop the window chrome; do not resize, mask or smooth pixels.
CANVAS = (95, 95, 1185, 747)
SIZE = (1090, 652)
WINE_RGB = 'bffe5865cc81b091e64412e46297ac27d5cdd0ec4693273c5c2c1f4d5bab43d9'
# tick, zoom, camera x/y, device x/y, picked tile x/y
VIEWS = {
    'pan': (0, 100, 400, 1100, 50, 30, 5, 39),
    'zoom': (0, 150, 149, 950, 547, 327, 5, 39),
    'no-shadows': (0, 100, 4, 863, 545, 327, 5, 39),
    'before': (0, 100, 4, 863, 545, 327, 5, 39),
    'after': (473, 100, 4, 863, 545, 327, 5, 39),
}


def collect(scratch, folder):
    for name in ['frames.tsv', *(view + '.png' for view in VIEWS)]:
        require((scratch / name).is_file(), f'missing render output: {name}')
        shutil.copyfile(scratch / name, folder / name)


def inspect(folder):
    try:
        from PIL import Image, ImageChops
    except ImportError as exc:
        raise ref.Blocked('Pillow required for --render') from exc
    rows = (folder / 'frames.tsv').read_text().splitlines()
    require(len(rows) == len(VIEWS) + 1 and rows[0].split() ==
            'tick view zoom scroll_x scroll_y pixel_x pixel_y tile_x tile_y'.split(), 'invalid frame log')
    images = {}
    for row, (name, expected) in zip(rows[1:], VIEWS.items(), strict=True):
        tick, view, *values = row.split('\t')
        require(view == name and tuple(map(int, [tick, *values])) == expected,
                f'wrong tick, camera or tile: {name}')
        with Image.open(folder / (name + '.png')) as image:
            require(image.format == 'PNG' and image.mode == 'RGB' and image.size == SIZE,
                    f'wrong canvas or encoding: {name}')
            require(image.crop((0, 0, SIZE[0], 522)).getbbox(), f'blank battlefield: {name}')
            images[name] = image.copy()
    bounds = ImageChops.difference(images['before'], images['no-shadows']).getbbox()
    require(bounds and bounds[3] <= 522, 'shadow control did not change just the battlefield')
    hashes = {name: hashlib.sha256(image.tobytes()).hexdigest() for name, image in images.items()}
    require(len(set(hashes.values())) == len(VIEWS), 'duplicate render views')
    return hashes


def verify(out, record):
    record.update(frameRepeatability='FAIL', openingCanvas='NOT RUN', wineCanvasRGBSHA256=WINE_RGB,
                  wineCrop=CANVAS, displayScale=125)
    for label in ('a', 'b'):
        record['runs'][label]['frameRGBSHA256'] = inspect(out / label)
    first = record['runs']['a']['frameRGBSHA256']
    require(first == record['runs']['b']['frameRGBSHA256'], 'native frames differ between runs')
    record.update(frameRepeatability='PASS', openingCanvas='FAIL')
    require(first['pan'] == WINE_RGB, 'opening canvas differs from Wine')
    record['openingCanvas'] = 'PASS'
