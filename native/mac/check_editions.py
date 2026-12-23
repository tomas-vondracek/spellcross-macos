"""Exercise the two retail editions and a clean, offline first-run import."""
from pathlib import Path
import subprocess
import sys
import tempfile

from check_input import require, has_unit
from check_menu import run, step


LOCAL = Path(__file__).resolve().parents[2] / 'local'


def verify(rows):
    for key, row in rows.items():
        require(row['responses'] and all(r['ok'] for r in row['responses']),f'{key}: rejected event')
    movie = rows['intro']['state']
    require(movie['phase']=='movie' and movie['clip']=='L_01.SMK' and movie['audio'], 'English movie')
    require(rows['brief']['state']['phase']=='message', 'missing briefing')
    for key, ap in [('start',71), ('attack',54)]:
        state = rows[key]['state']
        require(state['phase']=='player' and state['mission']=='M01_01A', f'{key}: wrong mission')
        require(state['objectives']['next']=='Fight through to the base', 'wrong objective')
        require({'Orcs','Light Infantry','Rangers','kpt.Alexander'} <= {u['name'] for u in state['units']},
                f'{key}: English unit names missing')
        require(has_unit(state,'friendly',selected=True,ap=ap), f'{key}: wrong Alexander AP')
        require(all('ap' not in u for u in state['units'] if u['side']=='enemy'), 'disclosed enemy AP')
    for key, panel in [('save','saved'),('loaded','loaded')]:
        require(rows[key]['state']==rows['attack']['state'] and rows[key]['responses'][0]['ui']['panel']==panel,
                f'{key}: wrong continuation')


def check(app, portable):
    with tempfile.TemporaryDirectory(prefix='Spellcross edition ') as tmp:
        root = Path(tmp)
        (root/'.disposable').touch()
        if portable:
            resources = app/'Contents/Resources'
            require(not any((resources/name).exists() for name in ('cz','en','opening.scsave')), 'embedded retail content')
        english = LOCAL/'original/Spellcross_EN.iso' if portable else None
        rows = run(app,root,{
            'menu':step(['move',525,265]), 'intro':step(['click',525,265]),
            'brief':step(['key','\x1b']), 'start':step(['key','\r']),
            'attack':step(['click',445,96]), 'slots':step(['key','k']),
            'save':step(['click',540,277]),
        }, edition='en', source=english, media=True)
        rows.update(run(app,root,{'loaded':step(['click',525,313])}, edition='en', source=english))
        verify(rows)
        slot = root/'slot-1.scmac'
        saved = slot.read_bytes()
        require(saved.startswith(b'SC-MAC-2 EN 197 original DEF\n'), 'wrong slot edition')
        # Force the foreign save into a disposable Czech directory. The old
        # engine and menu must survive rejection of the candidate process.
        cz = LOCAL/'original/Spellcross.iso' if portable else None
        rejected = run(app,root,{'foreign':step(['click',525,361]), 'new':step(['click',525,312])}, source=cz)
        require(rejected['foreign']['responses'][0]['ui']['panel']=='load_failed' and
                rejected['new']['state']['phase']=='message', 'foreign save accepted or game stopped')
        if not portable:
            enter = step(['key','\r'])
            for i,y in enumerate((295,338,382,424),1):
                events = {'panel':step(['click',525,409]), 'open':step(['click',525,y])}
                if i==1:
                    events.update({1:enter, 2:enter, 3:enter, 4:enter, 'map':step(['key','m']),
                                   'right':step(['right',545,275]), 6:enter, 7:enter})
                if i==2:
                    events['brief'] = enter
                lesson = run(app,root,events,edition='en')
                last = lesson[list(events)[-1]]
                require(last['state'].get('mission')==f'TUT0{i}', f'training mission {i} did not open')
                if i==1:
                    for key in ('open',1,2,3,'right',6):
                        require(lesson[key]['state']['phase']=='message', f'missing guide at {key}')
                    require(lesson['map']['responses'][0]['ui']['training']==4 and
                            last['responses'][0]['ui']['training']==7 and last['state']==lesson[4]['state'],
                            'Basic did not advance through the map and right-click gates')
        require(saved==slot.read_bytes(), 'lost English slot')
        exe = app.resolve()/'Contents/MacOS/Spellcross'
        for path in (root,slot):
            bad = subprocess.run([exe,'--probe'], input=b'observe\n', cwd=root, capture_output=True, timeout=10,
                                 env={'SC_TEST_SLOT_ROOT':str(root), 'SC_TEST_IMPORT':str(path)})
            require(bad.returncode==2 and not bad.stdout, 'incomplete data accepted')
    print('PASS: English SMK, mission, attack, save/load, edition isolation and invalid data rejection; ' +
          ('two ISO imports' if portable else 'four training missions'))


if __name__ == '__main__':
    check(Path(sys.argv[1]), '--portable' in sys.argv[2:])
