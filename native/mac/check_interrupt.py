"""Interrupt a live formation, restore the exact stop, then march again."""

from pathlib import Path
import sys
import tempfile

from check_input import require
from check_menu import run, step


START = {'kpt.Alexander': (5, 39, 71), 'Rangers': (6, 43, 70), 'Light Infantry': (8, 42, 56)}


def positions(state):
    return {u['name']: (u['x'], u['y'], u['ap']) for u in state['units'] if u['side'] == 'friendly'}


def check(app, reserve, immediate, blind=False):
    with tempfile.TemporaryDirectory(prefix='Spellcross march ') as tmp:
        root = Path(tmp)
        (root / '.disposable').touch()
        point, destination = ((940,460), ['13','54']) if blind else ((545,270), ['10','47'])
        release = ['alt_lup' if reserve else 'lup', *point]
        escape = ['key', '\x1b']
        events = dict(new=step(['click', 525, 265]), brief=step(['key', '\r']),
                      align=step(['pan', 396, 197]), group=step(['key', '1']), all=step(['altkey', 'a']),
                      target=step(['move', *point]), down=step(['ldown', *point]),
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
        require(len(records) == 1 and records[0][2:] == ['reserve_move' if reserve else 'group_move', *destination]
                and (int(records[0][1]) == 0) == immediate, 'interruption missing from slot')
        restored = run(app, root, dict(load=step(['click', 525, 313]), **follow), edition='en')
        require(restored['load']['responses'][0]['ui']['panel'] == 'loaded' and
                restored['load']['state'] == stopped, 'interruption restore failed')
        require(all(restored[k]['state'] == rows[k]['state'] for k in follow), 'continuation changed')
        require(rows['recall']['state'].get('group') == rows['march']['state'].get('group') == 1 and
                not rows['leave']['state'].get('group') and
                positions(rows['march']['state']) == positions(rows['leave']['state']) != after,
                f'late Escape or stale stop changed the next march: {rows["march"]["state"].get("phase")}')
        if immediate:
            # Keep the checksum valid so replay must reject the unreachable
            # stop itself, and the original child must still accept input.
            slot = root / 'slot-1.scmac'
            header, _, body = slot.read_bytes().split(b'\n', 2)
            # The same tile with a noncanonical spelling would otherwise
            # reproduce the exact tick-zero state and pass the final check.
            if blind:
                require(b'reserve_move 13 54\n' in body, 'missing blind destination')
                body = body.replace(b'reserve_move 13 54\n', b'reserve_move 013 54\n', 1)
            else:
                body = body.replace(b'interrupted 0 ', b'interrupted 999999 ', 1)
            checksum = 14695981039346656037
            require(header == b'SC-MAC-4 EN enhanced DEF', 'wrong live reaction rules')
            for byte in header + body:
                checksum = ((checksum ^ byte) * 1099511628211) & ((1 << 64)-1)
            slot.write_bytes(b'\n'.join((header, str(checksum).encode(), body)))
            queued = run(app, root, dict(bad=step(['click',525,313]),
                **{k:events[k] for k in ('new','brief','align','group','all')},
                hud=step(['move',685,580]),
                idle=step(['wheel',0,1], ['click',545,270], escape),
                recall=step(['key','1']), hover=step(['move',545,271], ['alt',545,270], escape)), edition='en')
            require(queued['bad']['responses'][0]['ui']['panel'] == 'load_failed', 'invalid interruption loaded')
            for k in ('idle','hover'):
                orders = [r['order'] for r in queued[k]['responses']]
                require('group 0' in orders and not any(o.startswith(('click ', 'group_reserve ')) for o in orders)
                        and not queued[k]['state'].get('group') and positions(queued[k]['state']) == START,
                        f'{k}: queued march survived Escape: {orders}')
        print('PASS:', *records[0], after, 'restore and continuation')


if __name__ == '__main__':
    for reserve, immediate in ((False, True), (False, False), (True, False)):
        check(Path(sys.argv[1]), reserve, immediate)
    check(Path(sys.argv[1]), reserve=True, immediate=True, blind=True)
