"""Check spectator pixels and state invariance over strategic/tactical boundaries."""

import hashlib
import json
import select
import subprocess

from . import reference as ref, resume
from .trace import require

# Expected active toolbar slot, or None for a tactical frame. A pending
# decision must retain the previous complete view until the player answers it.
ATTACK = [('observe', 0), ('company 1', 0), ('research 1', 4), ('allocate 3', 6),
          ('hire 1', 3), ('post 1 1', 1), ('post 2 5', 1), ('launch 2', None), ('select 6 16 land', None),
          ('confirm_retreat', 0), ('end_turn', 0)]
DEFEND = [('observe', 0), ('hire 1', 3), ('buy 1', 3), ('end_turn', 3), ('yes', 0),
          ('recruit 1 1', 2), ('cancel 1', 2), ('company 3', 0), ('launch 2', None), ('confirm_retreat', 0)]


def watch(exe, args, folder, orders, slot, expected):
    folder.mkdir()
    command = [exe, '--spectate-resume', slot, *args[1:], 'scratch', '197', '100000', 'original']
    with ((folder / 'engine.log').open('wb') as log, (folder / 'responses.jsonl').open('wb') as replies,
          subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as game):
        try:
            for i, ((order, _), reply) in enumerate(zip(orders, expected, strict=True)):
                game.stdin.write((order + '\n').encode())
                game.stdin.flush()
                require(select.select([game.stdout], [], [], ref.TIMEOUT)[0], 'spectator timed out')
                line = game.stdout.readline()
                replies.write(line)
                require(line == reply and json.loads(line)['ok'], f'spectator divergence at {order}: {folder}')
                (folder / f'{i}.png').write_bytes((folder / 'scratch/live.png').read_bytes())
            game.stdin.close()
            require(game.wait(timeout=10) == 0 and not game.stdout.read(), 'spectator shutdown or extra reply')
        finally:
            if game.poll() is None:
                game.kill()


def inspect(folder, orders):
    from PIL import Image, ImageChops

    images = []
    for i, (order, page) in enumerate(orders):
        with Image.open(folder / f'{i}.png') as image:
            size = (1090, 652) if page is None else (640, 480)
            require(image.format == 'PNG' and image.mode == 'RGB' and image.size == size,
                    f'wrong spectator frame after {order}')
            require(image.crop((18, 18, 397, 277)).getbbox(), 'blank spectator view')
            if page is not None:
                active = [j for j in range(9) if image.getpixel((592, 132 + j*31)) == (245, 24, 16)]
                require(active == [page], f'wrong strategic page after {order}')
            images.append(image.copy())
    if orders == ATTACK:
        require(ImageChops.difference(*images[:2]).getbbox() == (423, 85, 525, 98),
                'selection must change only the first roster row')
        # The home pool centroid must show the light-coloured 10 (6) label.
        require(any(images[3].getpixel((x, y)) == (218, 222, 211)
                    for x in range(138, 181) for y in range(142, 160)), 'missing home income label')
        require(images[5].crop((323, 439, 393, 467)).tobytes() != images[6].crop((323, 439, 393, 467)).tobytes(),
                'hierarchy did not follow battalion 5 to page two')
        require(images[7].crop((0, 530, 1090, 652)).tobytes() != images[8].crop((0, 530, 1090, 652)).tobytes(),
                'selection left a stale tactical HUD')
        require(images[0].crop((18, 18, 397, 277)).tobytes() == images[-1].crop((18, 18, 397, 277)).tobytes(),
                'ordinary retreat changed territory visibility')
    else:
        require(images[2].tobytes() == images[3].tobytes(), 'decision exposed a partial turn')
        highlight = (77, 109, 69)
        require(images[5].getpixel((355, 360)) == highlight and images[5].getpixel((355, 380)) != highlight,
                'recruitment page did not highlight the requested quality')
        require(images[0].crop((18, 18, 397, 277)).tobytes() != images[-1].crop((18, 18, 397, 277)).tobytes(),
                'lost territory did not change the strategic map')
    return [hashlib.sha256(image.tobytes()).hexdigest() for image in images]


def verify(exe, args, out, snapshots):
    results = {}
    for name, split, orders in [('attack', 'start', ATTACK), ('defend', 'rest', DEFEND)]:
        slot = resume.saved_slot(out / 'resume-attack' / split)
        baseline = out / f'frames-{name}-baseline'
        commands = ''.join(order + '\n' for order, _ in orders).encode()
        replies = resume.run(exe, args, baseline, commands, slot)
        for label in ('a', 'b'):
            folder = out / f'frames-{name}-{label}'
            watch(exe, args, folder, orders, slot, replies)
            require(snapshots(folder) == snapshots(baseline) and resume.contacts(folder) == resume.contacts(baseline)
                    and ref.digest(folder / 'scratch/replay.txt') == ref.digest(baseline / 'scratch/replay.txt'),
                    f'spectator changed {name} campaign evidence')
            hashes = inspect(folder, orders)
            require(results.setdefault(name, hashes) == hashes, f'non-repeatable {name} spectator pixels')
    return results
