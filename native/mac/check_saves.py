"""Fresh-process save continuations and failed-load rollback in isolated slots."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_input import require, has_unit


def check_slots(run):
    def go(commands, points):
        replies = run(commands)
        for command, reply, ap in zip(commands, replies, points, strict=True):
            require(reply['ok'] and has_unit(reply['state'], 'friendly', selected=True, ap=ap),
                    f'{command}: expected {ap} AP, got {reply.get("desktop")}')
            if command.startswith(('store ', 'restore ')):
                panel = 'loaded' if command.startswith('restore ') else 'saved'
                require(reply['desktop']['panel'] == panel, f'{command}: expected {panel}')
        return [r['state'] for r in replies]

    a = go(['observe', 'click 445 96', 'store 1', 'click 545 216', 'store 2', 'end_turn'], [71,54,54,44,44,71])
    b = go(['observe', 'restore 1', 'click 545 216', 'end_turn'], [71,54,44,71])
    c = go(['observe', 'restore 2', 'end_turn', 'restore 0'], [71,44,71,71])
    require(a[1] == a[2] and a[3] == a[4], 'saving changed battle state')
    require(has_unit(a[1], 'enemy', x=4, y=33, men=74), 'unexpected seeded attack')
    require(b == [a[0], a[2], a[4], a[5]] and c == [a[0], a[4], a[5], a[5]], 'continuation divergence')
    d = go(['observe', 'store 3', 'end_turn', 'restore 3', 'click 445 96'], [71,71,71,71,54])
    require(d[3:] == a[:2], 'empty history did not restore opening RNG')
    return a, go


def check_groups(go):
    # Box coordinates depend on the viewport, so a fresh process must restore
    # the resolved members even though it never replays the pan or zoom.
    grouped = go(['observe', 'group 1', 'click 545 275', 'store 3', 'group 0', 'pan 396 197',
                  'wheel 545 45 -1', 'box 300 100 120 10', 'store 4', 'group_move 5 37', 'group 1'],
                 [71]*9 + [61,61])
    boxed = go(['observe', 'restore 4', 'group_move 5 37', 'group 1'], [71,71,61,61])
    numbered = go(['observe','restore 3','group_move 5 37','store 4','group 0'], [71,71,61,61,61])
    moved = go(['observe','restore 4','group 0'], [71,61,61])
    require(grouped[7].get('group') == -1 and boxed[1:] == grouped[8:] and numbered[1] == grouped[3] and
            numbered[2] == grouped[-1] and moved[1:] == numbered[3:], 'group journal or continuation mismatch')


def check(app):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    require(b'--probe\0' in exe.read_bytes() and b'SC_TEST_SLOT_ROOT' in exe.read_bytes(), 'rebuild save-capable launcher')
    with tempfile.TemporaryDirectory(prefix='Spellcross verification ') as tmp:
        folder = Path(tmp)
        (folder / '.disposable').touch()

        def run(commands):
            p = subprocess.run([exe, '--probe'], cwd=tmp, timeout=65, check=True,
                               env={'SC_TEST_SLOT_ROOT':tmp}, input=('\n'.join(commands)+'\n').encode(),
                               stdout=subprocess.PIPE)
            replies = [json.loads(line) for line in p.stdout.splitlines()]
            require(len(replies) == len(commands), 'wrong response count')
            return replies

        a, go = check_slots(run)
        # Use the same AppKit event handlers as normal play, including the
        # explicit second click on a populated manual slot and cancellation.
        events = [['key','k'], ['click',540,277], ['key','\x1b'], ['click',445,96],
                  ['key','k'], ['click',540,407], ['click',545,216], ['key','l'],
                  ['click',540,407], ['key','k'], ['click',540,322], ['click',540,322]]
        data = ''.join(json.dumps({'events':[e]})+'\n' for e in events).encode()
        p = subprocess.run([exe,'--ui-probe'], cwd=tmp, timeout=50, check=True,
                           env={'SC_TEST_SLOT_ROOT':tmp}, input=data, stdout=subprocess.PIPE)
        ui = [json.loads(row) for row in p.stdout.splitlines()]
        require(len(ui)==len(events) and ui[6]['state']==a[3] and ui[8]['state']==a[1], 'UI load failed')
        require(ui[10]['responses'][0]['ui']['panel']=='slots' and
                ui[11]['responses'][0]['ui']['panel']=='saved', 'missing overwrite confirmation')
        require(run(['observe','restore 2'])[1]['state']==a[1], 'wrong overwritten slot')
        check_groups(go)
        # A translated click must not authorize the next raw pipe command.
        hidden = ['group_move 13 54', 'reserve_move 13 54', 'march_point']
        rows = run(['observe', 'group 1', 'click 545 275', *hidden, 'store 3'])
        squad = rows[2]['state']
        require(rows[2]['ok'] and any(u.get('member') for u in squad['units']) and
                not any((x,y) == (13,54) for x,y,*_ in squad['tiles']) and
                all(not r['ok'] and r['state'] == squad for r in rows[3:-1]) and rows[-1]['ok'],
                'raw order bypassed visible formation actions')
        journal = (folder/'slot-3.scmac').read_text().splitlines()
        require(not set(hidden).intersection(journal), 'rejected command entered journal')
        slot = folder / 'slot-1.scmac'
        data = slot.read_bytes()
        require(data.startswith(b'SC-MAC-1 CZ 197 original\n'), 'wrong slot format')
        for damaged in (data[:-1], data.replace(b'attack 4 33', b'attack 5 33')):
            require(damaged != data, 'test did not change slot')
            slot.write_bytes(damaged)
            replies = run(['observe', 'restore 1', 'click 445 96'])
            require(not replies[1]['ok'] and replies[1]['desktop']['panel'] == 'load_failed', 'accepted damaged slot')
            require([r['state'] for r in replies] == [a[0],a[0],a[1]], 'failed load lost current battle')
        require(not list(folder.glob('*.tmp.*')), 'stale autosave staging file')
    print('PASS: independent manual slots, turn autosave, fresh continuation and rollback after slot damage')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
