"""Interrupt a live formation, restore the exact stop, then march again."""

from pathlib import Path
import sys
import tempfile

from check_input import require
from check_menu import run, step


START = {'kpt.Alexander': (5, 39, 71), 'Rangers': (6, 43, 70), 'Light Infantry': (8, 42, 56)}


def positions(state):
    return {u['name']: (u['x'], u['y'], u['ap']) for u in state['units'] if u['side'] == 'friendly'}


def check(app, reserve, immediate):
    with tempfile.TemporaryDirectory(prefix='Spellcross march ') as tmp:
        root = Path(tmp)
        (root / '.disposable').touch()
        release = ['alt_lup' if reserve else 'lup', 545, 270]
        escape = ['key', '\x1b']
        events = dict(new=step(['click', 525, 265]), brief=step(['key', '\r']),
                      align=step(['pan', 396, 197]), group=step(['key', '1']), all=step(['altkey', 'a']),
                      target=step(['move', 545, 270]), down=step(['ldown', 545, 270]),
                      stop=step(release, *([] if immediate else [['hold60']]), escape),
                      away=step(['move', 545, 315]), slots=step(['key', 'k']), save=step(['click', 540, 277]))
        # The saved camera is deliberately not replayed. Center both views on
        # the interrupted mover before clicking an unoccupied tile to its west.
        follow = dict(center=step(['key', 'c']), recall=step(['key', '1']),
                      march=step(['click', 345, 275]), leave=step(escape))
        rows = run(app, root, events | follow, edition='en')
        before, stopped = rows['down']['state'], rows['stop']['state']
        require(before.get('group') == 1 and positions(before) == START, 'unexpected march start')
        require(not stopped.get('group') and stopped['turn'] == before['turn'] == 1 and
                stopped == rows['away']['state'] == rows['save']['state'], 'march did not stay stopped')
        after = positions(stopped)
        require(after['kpt.Alexander'] == START['kpt.Alexander'] and
                (after == START if immediate else after != START), 'wrong interruption window')
        require(sum(bool(u.get('selected')) for u in stopped['units']) == 1, 'lost selection')
        require(all(r['ok'] for row in rows.values() for r in row['responses']), 'rejected input')
        records = [line.split() for line in (root / 'slot-1.scmac').read_text().splitlines()
                   if line.startswith('interrupted ')]
        require(len(records) == 1 and records[0][2:] == ['reserve_move' if reserve else 'group_move', '10', '47']
                and (int(records[0][1]) == 0) == immediate, 'interruption missing from slot')
        restored = run(app, root, dict(load=step(['click', 525, 313]), **follow), edition='en')
        require(restored['load']['responses'][0]['ui']['panel'] == 'loaded' and
                restored['load']['state'] == stopped, 'interruption restore failed')
        require(all(restored[k]['state'] == rows[k]['state'] for k in follow), 'continuation changed')
        require(rows['recall']['state'].get('group') == rows['march']['state'].get('group') == 1 and
                not rows['leave']['state'].get('group') and
                positions(rows['march']['state']) == positions(rows['leave']['state']) != after,
                f'late Escape or stale stop changed the next march: {rows["march"]["state"].get("phase")}')
        print('PASS:', *records[0], after, 'restore and continuation')


if __name__ == '__main__':
    for reserve, immediate in ((False, True), (False, False), (True, False)):
        check(Path(sys.argv[1]), reserve, immediate)
