"""Compare a retail English defensive volley under both Reloaded reaction rules."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import time

from .. import reference as ref
from ..trace import require, snapshots
from . import audit, experience, formation, windows

# (menu entries before New Game, rule): Orc active/wounded, Alexander's
# fractional damage, Light Infantry XP in the Windows save, final Mac tick.
CASES = {(1, 'original'): (83, 14, 516, 31, 229), (1, 'enhanced'): (66, 28, 529, 41, 313),
         (2, 'original'): (23, 7, 350, 40, 229), (2, 'enhanced'): (23, 7, 160, 40, 229)}
# ID: type, x, y, final AP. This exact English v9 fixture has five known
# records immediately before the selected ID and numbered groups. Reject
# layout changes rather than searching event templates for matching bytes.
UNITS = {1:(37,14,52,29), 2:(41,13,54,1), 31:(2,11,52,70), 32:(0,12,51,56), 48:(79,13,52,71)}
OFFSETS = {48:227600, 31:227802, 32:227994, 1:228186, 2:228376}
RESERVE = 'b6aef4adba159f22fc099bf22d35d0be6acbbeaa44e07a051b2303b4a1bed326'
SETTLED = 'afd8c02106e1b3a7f8b6a00a59cb339492e4cad01d15bbf9ffcd36f1e7c7a1ef'


def expected(case):
    men, wounded, damage, _, _ = CASES[case]
    return {1:(men,wounded,0), 2:(20,0,0), 31:(20,0,0), 32:(100,0,0), 48:(1,0,damage)}


def check_save(data, case):
    # The textual preamble contains unescaped Windows paths.
    header, marker, payload = data.partition(b'--PAYLOAD--\nSSCV\x09\x00\x00\x00')
    require(marker and b'M01_01A.DEF' in header and len(data) == 270889, 'unexpected Windows save')
    require(len(payload) == 270670 and struct.unpack_from('<6i',payload,228566) == (31,1,3,48,31,32),
            'wrong selection, group or unit layout')
    result, xp = {}, {}
    for ident, (kind, x, y, ap) in UNITS.items():
        key = struct.pack('<4i', ident, kind, x, y)
        require(payload.startswith(key, OFFSETS[ident]), f'wrong live unit {ident}')
        # scsave_write_unit: experience, level, men, wounded, remainder, adjusted, AP.
        start = OFFSETS[ident] + len(key)
        xp[ident], _, men, wounded, damage, adjusted, actual = struct.unpack_from('<5iBi', payload, start)
        require(actual == ap and adjusted == int(ident in (1,2)), f'wrong AP or adjustment for {ident}')
        result[ident] = (men, wounded, damage)
    require(result == expected(case), f'Windows strength or damage differs: {result}')
    require(xp == ({1:731,2:1112,31:88,32:CASES[case][3],48:17148} if case[0] == 1 else
                   {1:926,2:453,31:6,32:40,48:17573}), f'Windows experience differs: {xp}')
    return result, xp


def check_trace(lines, case):
    men, wounded, _, _, end = CASES[case]
    second = case == (1, 'enhanced')
    require(lines[:2] == [f'format=1 seed=197 mode={case[1]}','before'] and
            lines[-1] == f'result=round_complete ticks={end}', 'wrong trace mode or result')
    frames = list(snapshots(lines[2:-1]))
    queues = [(55,[(48,1,16)])] + ([(162,[(32,1,9)])] if second else [])
    require([(f['tick'],f['queue']) for f in frames if f['queue']] == queues, 'wrong shooter, target or timing')
    for f in frames:
        t, state = f['tick'], f['state']
        require(int(state['reaction_started']) == int(t >= 56) + int(second and t >= 163), 'wrong reaction count')
        if 55 <= t < end:
            require((state['round'], state['enemy'], state['blocked']) == ('2','1','enemy_turn'), 'wrong phase')
    units = {f['tick']:f['units'] for f in frames}
    require(56 in units and (not second or 163 in units), 'missing reaction start')
    require([units[t][48]['ap'] for t in (55,60)] == ['21','4'] and units[55][32]['ap'] == '28' and
            units[55][1]['man'] == '100' and units[125][1]['man'] == str(83 if second else men), 'wrong first shot')
    if second:
        require(units[168][32]['ap'] == '0' and units[215][1]['man'] == str(men) and
                units[215][1]['wounded'] == str(wounded), 'wrong infantry shot')
    last = frames[-1]['state']
    require(frames[-1]['tick'] == end and (last['round'],last['enemy'],last['blocked']) == ('3','0','none'),
            'player control not restored')
    result = {}
    for ident, (kind, x, y, ap) in UNITS.items():
        u = units[end][ident]
        require(tuple(int(u[k]) for k in ('type','x','y','ap')) == (kind,x,y,ap), f'wrong unit {ident}')
        result[ident] = tuple(int(u[k]) for k in ('man','wounded','fraction'))
    require(result == expected(case), f'Mac strength or damage differs: {result}')
    return result


def appkit(app, out, case):
    count, mode = case
    (out/'.disposable').touch()
    # Exercise the default, both menu choices, and changing the preference
    # during play. Only the next New Game may use that new preference.
    choice = [['new_fire','original']]
    if mode == 'enhanced':
        choice = [] if count == 1 else choice + [['new_fire','enhanced']]
    opposite = 'original' if mode == 'enhanced' else 'enhanced'
    events = choice + [['move',x-95,y-95] for x,y in experience.TWO[:count]] + [
        ['click',525,265], ['key','\r'], ['pan',396,197], ['move',545,315], ['key','1'], ['altkey','a'],
        ['move',545,270], ['click',545,270], ['move',837,580], ['click',837,580], ['move',950,455],
        ['ldown',950,455], ['alt_lup',950,455], ['new_fire',opposite], ['move',837,580], ['click',837,580]]
    rows = audit.mac_probe(app, out, [dict(events=[e]) for e in events], edition='en')
    require(all(r['ok'] for row in rows for r in row['responses']) and rows[-1]['state']['turn'] == 3,
            'AppKit did not complete both turns')
    slot = (out/'slot-0.scmac').read_bytes()
    lines = slot.decode().splitlines()
    header = 'SC-MAC-3 EN original DEF' if mode == 'original' else 'SC-MAC-4 EN enhanced DEF'
    require(lines[0] == header and
            lines[2] == f'{experience.advanced(2+count)} 1 17000 "end_turn"' and
            lines[4:-1] == ['sample']*3 + ['group 1','group_all','group_move 10 47','sample','sample',
                           'end_turn','reserve_move 14 53','sample','sample','end_turn'], 'wrong live journal')
    restore = [['new_fire',opposite], ['click',525,313], ['key','k'], ['click',540,277]]
    _, loaded, _, saved = audit.mac_probe(app,out,[dict(events=[e]) for e in restore],edition='en')
    ui = loaded['responses'][0]['ui']
    require(ui['panel'] == 'loaded' and ui['reaction'] == mode and loaded['state'] == rows[-1]['state'] and
            saved['responses'][0]['ui']['panel'] == 'saved' and
            (out/'slot-1.scmac').read_bytes().startswith((header+'\n').encode()), 'saved rules did not survive Continue')
    return slot


def native(app, out, case, slot):
    count, mode = case
    contents = app.resolve()/'Contents'
    data = contents/'Resources'
    # Same input history and pre-film stream. Bind both private traces to
    # the corresponding AppKit run via a byte-identical autosave.
    orders = (b'begin\naccept\nhover 525 265\npan 396 197\nhover 525 265\nhover 545 315\n'
              b'group 1\nhover 545 315\ngroup_all\nhover 545 315\nhover 545 270\nclick 545 270\nhover 545 270\n'
              b'hover 837 580\nclick 837 580\nhover 837 580\nhover 950 455\ngroup_reserve 950 455\n'
              b'hover 950 455\nhover 837 580\nclick 837 580\nhover 837 580\n')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        env = dict(SC_SAVE_ROOT=tmp, SC_LIVE='1', SC_RETAIL='1', SC_ENGLISH='1', SC_FAST_PROBE='1',
                   SC_START_STREAM=str(experience.advanced(2+count)), HOME=tmp, TMPDIR=tmp, LANG='en_US.UTF-8')
        subprocess.run([contents/'MacOS/SpellEngine','--desktop',data/'opening.scsave',data/'en',data/'en',
                        data/'data','battle','197','10000',mode], env=env, cwd=tmp, input=orders,
                       stdout=subprocess.DEVNULL, timeout=60, check=True)
        auto = (Path(tmp)/'slot-0.scmac').read_bytes()
        require(auto == slot, 'engine differs from AppKit')
        trace = (Path(tmp)/'battle/replay.txt').read_bytes()
    (out/'reaction.txt').write_bytes(trace)
    lines = trace.decode().splitlines()
    result = check_trace(lines, case)
    if mode == 'enhanced':
        original = (out.parent/'original/reaction.txt').read_text().splitlines()
        boundary = 'tick=162' if count == 1 else 'tick=204'
        require(lines[1:lines.index(boundary)] == original[1:original.index(boundary)], 'early mode divergence')
    return result


def wine(out, case):
    count, mode = case

    def menu(send):
        for x,y in experience.TWO[:count]:
            frame = send('move',x,y)
            require(audit.rgb(frame,(550,443,730,469)) == experience.LOAD[y == 456] and
                    audit.rgb(frame,(550,490,730,516)) == experience.TUTORIAL[y == 503], 'wrong menu hover')

    with audit.windows_session(out/'windows', english=True, menu_control=menu, original=mode=='original') as (send,_):
        start = time.monotonic()
        for i, cmd in enumerate([('tap','1'), ('tap','alt+a'), ('click',640,365), ('shot',), ('move',932,675),
                                 ('click',932,675), ('shot',), ('move',1045,550), ('ldown',), ('lup','late-alt'),
                                 ('shot',), ('move',932,675), ('click',932,675), ('shot',)]):
            if cmd == ('shot',):
                time.sleep({3:.4, 6:1.6, 10:.4, 13:5}[i])
            frame = send(*cmd)
            frame.save(out/f'{i}.png')
            canvas = frame.crop(audit.CANVAS)
            m = audit.measure(canvas)
            if i < 2:
                require(m['field'] == formation.FIELDS[('empty','squad')[i]], 'wrong opening')
            if i == 3:
                require(formation.measure(canvas,'march',audit.rgb)['field'] == formation.FIELDS['march'], 'wrong march')
            if i in (6,10,11,13):
                require(m['selection'] == {6:formation.HUD['start'][0],10:RESERVE,11:RESERVE,13:SETTLED}[i],
                        f'unexpected selection at step {i}')
            if i == 12:
                elapsed = time.monotonic() - start
                # Allow time for the volley itself. Windows does not expose
                # its ambient clock; this bounds the input, not that clock.
                if elapsed >= 13:
                    raise ref.Blocked('late second click: cannot isolate ambient scheduling')
        for key, box, digest in [('ctrl+shift+s',(365,40,480,60),'5a78570f0d688725a05cdcc60479cdfc357dfc2390a5b78b068bfeb67e712b17'),
                                 ('z',(353,498,361,512),'0b51bdb8ffc3e4d3ea84ceb6fb201bfff59962f8d4a17294d0b553676568e7d6')]:
            frame = send('key',key)
            frame.save(out/f'{key}.png')
            require(audit.rgb(frame,box) == digest, 'unexpected save dialog')
        require(audit.measure(send('key','Return').crop(audit.CANVAS))['selection'] == SETTLED, 'save did not return')
        data = send('volley-save')
    (out/'z.scsave').write_bytes(data)
    result, xp = check_save(data, case)
    return result, xp, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--wine', action='store_true')
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(dir=ref.ROOT/'local', prefix='volley-'))
    print(root, flush=True)
    report = dict(cases={}, gameplayApproval='NOT RUN', windows=windows.EXE if args.wine else 'NOT RUN',
                  scope='five final unit positions, AP and strength including damage remainder; queue Mac only')
    try:
        binaries = args.app/'Contents/MacOS'
        report.update(engine=ref.digest(binaries/'SpellEngine'), launcher=ref.digest(binaries/'Spellcross'),
                      verifierSHA256=ref.digest(Path(__file__)), auditSHA256=ref.digest(Path(audit.__file__)))
        report.update(agentSHA256=ref.digest(ref.ROOT/'agent.sh'), configSHA256=ref.digest(ref.ROOT/'agent/config.ini'),
                      original='AppKit and engine; Windows reaction_fire_mode=0',
                      enhanced='AppKit and engine; Windows GUI default',
                      retail={f:ref.digest(args.app/'Contents/Resources/en'/f) for f in ref.EN_RETAIL})
        retail = json.loads((ref.ROOT/'native/mac/retail.json').read_text())['en']
        require(report['retail'] == {f:r['sha256'] for f,r in retail.items()}, 'wrong English data')
        for count in (1,2):
            folder = root/str(count)
            folder.mkdir()
            for mode in ('original','enhanced'):
                out = folder/mode
                out.mkdir()
                case = (count,mode)
                record = report['cases'][f'{count}-{mode}'] = dict(status='UNVERIFIED')
                slot = appkit(args.app, out, case)
                record['mac'] = native(args.app, out, case, slot)
                if args.wine:
                    result, xp, elapsed = wine(out, case)
                    record.update(windows=result, windowsXP=xp, secondClickSeconds=elapsed)
                    require(result == record['mac'], 'volley result differs')
                record['status'] = 'MATCH' if args.wine else 'MAC PASS'
                print(count, mode, record['status'], flush=True)
        report['status'] = 'PASS'
    except ref.Blocked as error:
        report.update(status='BLOCKED', error=str(error))
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        report.update(status='FAIL', error=str(error))
    (root/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['status'], report.get('error',''))
    return {'PASS':0,'FAIL':1,'BLOCKED':2}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
