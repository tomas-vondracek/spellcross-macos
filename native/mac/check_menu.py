"""Retail DEF startup and menu flow in the windowless AppKit view."""
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops
from check_input import require, has_unit
from check_ui import step


def run(app, root, events, *, media=False, edition='cz', source=None):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    require(b'--ui-probe\0' in exe.read_bytes() and b'SC_RETAIL' in exe.read_bytes(), 'wrong launcher')
    commands = ''.join(json.dumps(row) + '\n' for row in events.values()).encode()
    env = {'SC_TEST_SLOT_ROOT':str(root), 'SC_RETAIL':'1'}
    if edition != 'cz' or source:
        require(b'SC_TEST_EDITION' in exe.read_bytes(), 'wrong edition launcher')
        env['SC_TEST_EDITION'] = edition
    if source:
        env['SC_TEST_IMPORT'] = str(source.resolve())
    if media:
        require(b'SC_MEDIA_PROBE' in exe.read_bytes(), 'wrong media launcher')
        env['SC_MEDIA_PROBE'] = '1'
    result = subprocess.run([exe, '--ui-probe'], input=commands, cwd=root, stdout=subprocess.PIPE,
                            env=env, timeout=90)
    lines = result.stdout.splitlines()
    require(result.returncode == 0 and len(lines) == len(events), f'menu probe failed after {len(lines)} steps')
    return {name: json.loads(line) for name, line in zip(events, lines)}


def check(app):
    with tempfile.TemporaryDirectory(prefix='Spellcross menu ') as tmp:
        root = Path(tmp)
        (root/'.disposable').touch()
        rows = run(app, root, {
            'menu':step(capture=1),
            'hover':step(['move',525,312],capture=1),
            'load':step(['click',525,408]),
            'cancel':step(['key','\x1b']),
            'brief':step(['click',525,312],capture=1),
            'double':step(['double',525,312]),
            'new':step(['key','\r'],capture=1),
            'attack':step(['click',445,96]),
            'pause':step(['key','\x1b']),
            'quit':step(['click',525,552]),
            'stay':step(['key','\x1b']),
            'resume':step(['click',525,361]),
            'slots':step(['key','k']),
            'save':step(['click',540,277]),
            'paused':step(['key','\x1b']),
            'confirm':step(['click',525,312]),
            'decline':step(['key','\x1b']),
            'again':step(['click',525,312]),
            'restarting':step(['click',700,354]),
            'restart':step(['key','\r']),
        })
        continued = run(app,root,{'continue':step(['click',525,361])})['continue']
        for name, row in rows.items():
            require(all(r['ok'] for r in row['responses']), f'{name}: rejected {row["responses"]}')
        def panel(name):
            return rows[name]['responses'][0]['ui']['panel']
        require(rows['hover']['cursor']=='button' and panel('load')=='slots' and panel('cancel')=='dismiss', 'menu picking')
        require(panel('brief')=='message' and panel('new')=='back' and not rows['double']['responses'], 'new game click leaked')
        opening = rows['new']['state']
        require(opening['mission']=='M01_01A' and has_unit(opening,'friendly',selected=True,ap=71), 'wrong mission')
        attacked = rows['attack']['state']
        require(has_unit(attacked,'friendly',selected=True,ap=54), 'retail attack failed')
        require(rows['quit']['state'].get('question') and rows['stay']['state']==attacked, 'unsafe exit')
        require(panel('pause')=='menu' and panel('resume')=='back' and rows['resume']['state']==attacked, 'lost pause')
        require(panel('save')=='saved' and continued['state']==attacked and
                continued['responses'][0]['ui']['panel']=='loaded', 'cold Continue failed')
        require(rows['confirm']['state'].get('question') and rows['decline']['state']==attacked and
                rows['restart']['state']==opening, 'new game confirmation failed')
        def canvas(name):
            with Image.open(io.BytesIO(base64.b64decode(rows[name]['png']))) as image:
                return image.convert('RGB').crop((0,0,1090,652))
        menu = canvas('menu')
        diff = ImageChops.difference(menu,canvas('hover')).getbbox()
        require(diff and 335 < diff[0] < 525 < diff[2] < 700 and 262 < diff[1] < 312 < diff[3] < 370,
                f'wrong first row highlight: {diff}')
        require(menu.crop((0,0,110,652)).getbbox() is None and menu.crop((979,0,1090,652)).getbbox() is None,
                'menu not centered')
        require(canvas('new').crop((0,0,110,652)).getbbox(), 'menu still visible')
    print('PASS: retail main menu, DEF startup, pause, restart and fresh Continue')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
