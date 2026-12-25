"""English blind formation orders, contact stops and a Mac reaction continuation."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from .. import reference as ref
from ..trace import require, snapshots
from . import audit, formation


# Canvas point, private journal point, resulting x/y/AP/shots in START order.
CASES = {
    'fog': ((940,460), (13,54), [(10,47,3,0), (11,51,0,0), (11,50,4,0)]),
    'reserve': ((940,460), (13,54), [(8,46,20,1), (9,47,32,1), (10,46,28,1)]),
    'contact': ((135,58), (6,27), [(5,35,51,3), (6,43,70,3), (8,42,56,2)]),
    'brief': ((940,110), (14,41), [(12,39,1,0), (12,42,2,0), (13,42,4,0)]),
    'fire': ((1000,490), (14,55), [(13,54,17,1), (9,46,70,3), (12,51,28,1)]),
}
# Independently reviewed animation rectangles, field hashes and selection/AP
# strips (Windows, Mac). No allowance for unit, health or terrain differences.
FIELDS = {
    'north': ((92,202,106,220), 'e8b7b0bd667bb992ff2ec44ddeabcdcbc35693c8638e63855a6a40172c068c83',
              formation.HUD['start']),
    'squad': (None, formation.FIELDS['squad'], formation.HUD['start']),
    'fog': ((536,172,560,201), '6d79dcf47a5503c24e76503701294d3b64d4cfa1a6f09d164f1783e73cec7212',
            ('b22bbe5f2810c7420e6fd4cdf305f1a92a1ccadce7caff7b1a18034eafcfd4c4',
             '7d9b8e1d50710763108d2930809bf36b39a7664fc13137cf16380c9be575dda3')),
    'reserve': ((386,141,410,171), 'f4319b5222cdf1a30a59e2a4093ee47465e8e7800e189a414ad4bf71b9e07444',
                ('968029b2e51d15d323f27378d39f4dd628961bd17478de77e014d9b65e4693dc',
                 '1590dfc7247970e9b19d59cedb5c9e4413f5de5ff372d3fa450e8d309ca195c1')),
    'contact': ((92,142,106,161), '22fe2e888992450c2b187053ea3d25b7d9159c9453c99672e28bb0381568ef10',
                ('5f46834027bfd86df432345119ce1918c4df42b3d813656f4947508c546af558',
                 '6563b2f8c1e7f846a87a10630af5f53e2f9b5610a421aede8328985e529f8f2b')),
}


def measure(canvas, name, mac):
    arrow, expected, hud = FIELDS[name]
    actual = audit.rgb(canvas, (235,555,438,643))
    require(actual == hud[int(mac)], f'{name}: changed selection/AP {actual}')
    if arrow:
        canvas = canvas.copy()
        canvas.paste(0, arrow)
    field = audit.rgb(canvas, (0,0,1090,526))
    require(field == expected, f'{name}: changed field {field}')
    return dict(field=field, selection=actual)


def windows(out, name):
    x, y = CASES[name][0]
    with audit.windows_session(out, english=True) as (send, _):
        def capture(label, *args):
            frame = send(*args)
            frame.save(out / f'{label}.png')
            return frame.crop(audit.CANVAS)

        require(audit.measure(capture('group','tap','1'))['field'] == formation.FIELDS['empty'], 'wrong group')
        measure(capture('all','tap','alt+a'), 'squad', False)
        if name == 'contact':
            capture('anchor','move',245,545)
            capture('75','wheel','down')
            capture('50','wheel','down')
        before = 'north' if name == 'contact' else 'squad'
        aim = measure(capture('aim','move',x+95,y+95), before, False)
        down = measure(capture('down','ldown'), before, False)
        capture('release','lup', *(['late-alt'] if name == 'reserve' else []))
        time.sleep(2)  # a release frame can still be mid-march
        capture('settle','shot')
        away = measure(capture('away','move',640,410), name, False)
        return dict(aim=aim, down=down, away=away)


# Public tile records before aiming and after settlement. Pin these separately
# so adding a hidden tile and its actions together cannot satisfy the check.
TILES = {
    'opening': '46aee30e21cac9a3f6a1d1b84983dd774a6189d18a2cf19d9bff20550420ba39',
    'turn2': 'dff974a65b4014a2059f88088f9effb9a590862dcb16fafccf55b983ddcc6ba2',
    'fog': 'c82817e6b67a852faec9ed41d21d9d6b7eeb9ab68f6a940ae310872db4d082ec',
    'reserve': '2137ee33d0074da4a25bb8b4ee0edfdfbe9a7969f9386b04a6bacd619cbb7c07',
    'contact': 'f8a02fab031f6aaf4534fc965cb75ba881c9709b302749a89e1c3135babe22d7',
    'brief': 'f69c46352b1630779c05f6ee690ef03c69ff917ce5e58059e60f2b472de2492b',
    'fire': 'cf999150dabaa0b3e673d5c02b2f9ab3395359acb2000a110aa4f8989553fdde',
}


def check_actions(state, tiles):
    data = json.dumps(state['tiles'], separators=(',',':')).encode()
    require(hashlib.sha256(data).hexdigest() == tiles, 'changed public terrain')
    visible = {(x,y) for x,y,sight,*_ in state['tiles'] if sight == 2}
    expected = {f'{verb} {x} {y}' for x,y in visible for verb in ('group_move','reserve_move')}
    expected.add('end_turn')
    for unit in state['units']:
        if unit['side'] == 'friendly':
            expected.update(f"{verb} {unit['x']} {unit['y']} land" for verb in ('member','focus'))
    require(sorted(state['actions']) == sorted(expected), 'public order list differs from current sight')
    require(all(not {'ap','shots','selected','member'} & u.keys() for u in state['units'] if u['side']=='enemy'),
            'private enemy data in observation')


def check_stop(name, state):
    require(state['phase'] == 'player' and state['mission'] == 'M01_01A' and state.get('group') == 1 and
            state['turn'] == (2 if name == 'fire' else 1), f'{name}: wrong phase or group')
    check_actions(state, TILES[name])
    friends = [(u['name'],u['x'],u['y'],u['ap'],u['shots'],u.get('member',False),u['selected'])
               for u in state['units'] if u['side'] == 'friendly']
    expected = [(unit,*stats,True,unit == 'kpt.Alexander') for unit, stats in zip(formation.START, CASES[name][2], strict=True)]
    if name == 'brief':
        expected.append(('Light Infantry',13,35,56,2,False,False))
    require(sorted(friends) == sorted(expected), f'{name}: unexpected formation {friends}')
    enemies = [(u['name'],u['x'],u['y'],u['men'],u['wounded']) for u in state['units'] if u['side']=='enemy']
    contacts = [('Wolves',17,57,20,0)] if name == 'fire' else [('Orcs',4,33,100,0)]
    if name == 'contact':
        contacts.append(('Orcs',2,30,100,0))
    require(sorted(enemies) == sorted(contacts), f'{name}: unexpected contacts {enemies}')


def check_reaction(lines):
    require(lines[:2] == ['format=1 seed=197 mode=original','before'] and
            lines[-1] == 'result=round_complete ticks=256', 'wrong continuation trace')
    frames = list(snapshots(lines[2:-1]))
    require([(f['tick'],f['queue']) for f in frames if f['queue']] == [(49,[(48,1,16)])], 'wrong defensive queue')
    for frame in frames:
        tick, state = frame['tick'], frame['state']
        require(int(state['reaction_started']) == int(tick >= 50), 'unexpected reaction count')
        if 49 <= tick < 256:
            require((state['round'],state['enemy'],state['blocked']) == ('2','1','enemy_turn'), 'wrong firing phase')
    by_tick = {f['tick']:f['units'] for f in frames}
    require(50 in by_tick and by_tick[49][48]['enemy'] == '0' and by_tick[49][1]['enemy'] == '1' and
            [by_tick[t][48]['ap'] for t in (49,54,256)] == ['17','0','71'] and
            [by_tick[t][1]['man'] for t in (49,119,256)] == ['100','74','74'] and
            by_tick[256][1]['wounded'] == '16', 'wrong reaction cost or casualties')
    last = frames[-1]['state']
    require((last['round'],last['enemy'],last['blocked']) == ('3','0','none'), 'reaction did not settle')


def reaction(app, out, slot, autosave):
    # The normal child discards its private trace at exit. Repeat the same load
    # in isolated storage and bind its trace to the AppKit result by autosave.
    contents = app.resolve() / 'Contents'
    data = contents / 'Resources'
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        root = Path(tmp)
        (root/'slot-1.scmac').write_bytes(slot)
        env = dict(SC_SAVE_ROOT=tmp, SC_RESTORE='1', SC_LIVE='1', SC_RETAIL='1', SC_ENGLISH='1',
                   SC_FAST_PROBE='1', HOME=tmp, TMPDIR=tmp, LANG='en_US.UTF-8')
        subprocess.run([contents/'MacOS/SpellEngine','--desktop',data/'opening.scsave',data/'en',data/'en',
                        data/'data','battle','197','10000','original'], cwd=root, env=env, timeout=60, check=True,
                       input=b'observe\nactivate\nend_turn\n', stdout=subprocess.DEVNULL)
        require((root/'slot-0.scmac').is_file() and (root/'slot-0.scmac').read_bytes() == autosave,
                'trace continuation differs from AppKit')
        require((root/'battle/replay.txt').is_file(), 'missing reaction trace')
        trace = (root/'battle/replay.txt').read_bytes()
    (out/'reaction.txt').write_bytes(trace)
    check_reaction(trace.decode().splitlines())


def mac(app, out, name):
    from PIL import Image

    (x,y), (tx,ty), _ = CASES[name]
    reserve = name in ('reserve','fire')
    events = dict(new=['click',525,265], start=['key','\r'], pan=['pan',396,197], pointer=['move',545,315],
                  group=['key','1'], all=['altkey','a'])
    if name == 'contact':
        events.update(anchor=['move',150,450], first=['wheel',0,-1], second=['wheel',0,-1])
    if name == 'fire':
        # Preserve the established Original-mode tick and continuation control.
        events = {'rule':['new_fire','original'], **events}
        events.update(target=['move',545,270], march=['click',545,270], turn=['key','\r'], center=['key','c'])
    events.update(aim=['move',x,y], down=['ldown',x,y], release=['alt_lup' if reserve else 'lup',x,y])
    if name == 'brief':
        events['accept'] = ['key','\r']
    events.update(away=['move',545,315], slots=['key','k'], save=['click',540,277], end=['key','\r'])
    captures = ('aim','down','away') if name in FIELDS else ()
    (out/'.disposable').touch()
    steps = [dict(events=[event], capture=int(k in captures)) for k,event in events.items()]
    rows = dict(zip(events, audit.mac_probe(app,out,steps,edition='en'), strict=True))
    fields = {}
    for key in captures:
        path = out / f'{key}.png'
        path.write_bytes(base64.b64decode(rows[key].pop('png'), validate=True))
        mode = name if key == 'away' else 'north' if name == 'contact' else 'squad'
        with Image.open(path) as image:
            require(image.size == (1090,696), 'wrong AppKit canvas')
            fields[key] = measure(image.convert('RGB'), mode, True)
    (out/'rows.json').write_text(json.dumps(rows))
    require(all(r['ok'] for row in rows.values() for r in row['responses']), f'{name}: rejected input')
    require(formation.state_matches(rows['all']['state'],'squad','march'), 'wrong group start')
    before = rows['aim']['state']
    check_actions(before, TILES['turn2' if name == 'fire' else 'opening'])
    require(before == rows['center' if name == 'fire' else 'all']['state'], 'aim changed game state')
    require(not any((a,b)==(tx,ty) for a,b,*_ in before['tiles']), 'destination already known')
    hover, = rows['aim']['responses']
    require(hover['order'] == f'hover {x} {y}' and rows['aim']['cursor'] == 'move' and
            hover['ui']['unit'] == hover['ui']['action'] == '' and not rows['down']['responses'] and
            before == rows['down']['state'], 'blind hover disclosed a target or press changed state')
    verb = 'group_reserve' if reserve else 'click'
    require(rows['release']['responses'][0]['order'] == f'{verb} {x} {y}', 'wrong release')
    if name == 'brief':
        require(rows['release']['state']['phase'] == 'message' and rows['accept']['responses'][0]['order'] == 'accept',
                'missing reinforcement message')
    stopped = rows['accept' if name == 'brief' else 'release']['state']
    check_stop(name, stopped)
    require(stopped == rows['away']['state'] == rows['save']['state'] and
            rows['save']['responses'][0]['ui']['panel'] == 'saved', 'save changed formation')
    require((out/'slot-1.scmac').is_file() and (out/'slot-0.scmac').is_file(), 'missing manual or turn save')
    slot = (out/'slot-1.scmac').read_bytes()
    journal = [line for line in slot.decode().splitlines()[4:-1] if line != 'sample']
    prefix = ['group 1','group_all'] + (['group_move 10 47','end_turn'] if name == 'fire' else [])
    order = ('reserve_move' if reserve else 'group_move') + f' {tx} {ty}'
    require(journal == prefix + [order], f'wrong march journal {journal}')
    end = rows['end']['state']
    require(end['phase'] == 'player' and end['turn'] == stopped['turn']+1, 'turn did not advance')
    autosave = (out/'slot-0.scmac').read_bytes()
    (out/'slot-0.scmac').unlink()  # require a new autosave after cold load
    load = [['click',525,361], ['click',540,277], ['key','\r']]
    _, loaded, continued = audit.mac_probe(app,out,[dict(events=[event]) for event in load],edition='en')
    require(loaded['responses'][0]['ui']['panel'] == 'loaded' and loaded['state'] == stopped and
            continued['state'] == end and (out/'slot-0.scmac').is_file() and
            (out/'slot-0.scmac').read_bytes() == autosave, 'cold continuation changed')
    if name == 'fire':
        reaction(app, out, slot, autosave)
    return dict(fields=fields, journal=journal, coldContinuation='PASS', turn=end['turn'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--wine', action='store_true', help='also pair the three movement cases with Windows')
    args = parser.parse_args()
    out = Path(tempfile.mkdtemp(dir=ref.ROOT/'local', prefix='contact-parity-'))
    print(out, flush=True)
    report = dict(cases={}, windowsReaction='NOT RUN', gameplayApproval='NOT RUN',
                  pairedScope='aim, press and settled field plus selected-unit HUD; other AP and shots Mac only')
    try:
        binaries = args.app/'Contents/MacOS'
        report.update(engine=ref.digest(binaries/'SpellEngine'), launcher=ref.digest(binaries/'Spellcross'),
                      verifierSHA256=ref.digest(Path(__file__)), auditSHA256=ref.digest(Path(audit.__file__)))
        for name in CASES:
            folder = out/name
            folder.mkdir()
            case = report['cases'][name] = dict(status='UNVERIFIED')
            case['mac'] = mac(args.app, folder, name)
            case['status'] = 'MAC PASS'
            if args.wine and name in FIELDS:
                case['windows'] = windows(folder/'windows', name)
                case['status'] = 'MATCH'
            print(name, case['status'], flush=True)
        report.update(status='PASS', macReaction='PASS')
    except ref.Blocked as error:
        report.update(status='BLOCKED', error=str(error))
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        report.update(status='FAIL', error=str(error))
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['status'], report.get('error',''))
    return {'PASS':0,'FAIL':1,'BLOCKED':2}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
