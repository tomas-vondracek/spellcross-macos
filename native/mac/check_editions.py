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


def legacy_continuation(app):
    # The unmodified diagnostic mode can still create an original DEF slot.
    # Require Original restoration even when new games default to Enhanced.
    contents = app.resolve()/'Contents'
    data = contents/'Resources'
    for edition, wounded in (('en',30), ('cz',26)):
        with tempfile.TemporaryDirectory(prefix='Spellcross v2 ') as tmp:
            root = Path(tmp)
            (root/'.disposable').touch()
            env = dict(SC_RETAIL='1', SC_SAVE_ROOT=tmp, HOME=tmp, TMPDIR=tmp, LANG='en_US.UTF-8')
            if edition == 'en':
                env['SC_ENGLISH'] = '1'
            subprocess.run([contents/'MacOS/SpellEngine', '--desktop', data/'opening.scsave', data/edition,
                            data/edition, data/'data', 'battle', '197', '1000000', 'original'],
                           input=b'begin\naccept\nattack 4 33 land\nstore 1\n', cwd=root, env=env,
                           stdout=subprocess.DEVNULL, check=True, timeout=60)
            require((root/'slot-1.scmac').read_bytes().startswith(b'SC-MAC-2 '), 'missing legacy save')
            rows = run(app, root, dict(load=step(['click',525,313 if edition=='en' else 361]),
                                       shot=step(['click',445,96])), edition=edition)
            require(rows['load']['responses'][0]['ui']['panel']=='loaded' and
                    rows['load']['responses'][0]['ui']['reaction']=='original' and
                    has_unit(rows['shot']['state'],'friendly',selected=True,ap=37) and
                    has_unit(rows['shot']['state'],'enemy',men=5,wounded=wounded), 'legacy DEF stream changed')
    print('PASS: Czech and English v2 tactical continuations')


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
            'save':step(['click',540,277]), 'second':step(['click',445,96]),
        }, edition='en', source=english, media=True)
        rows.update(run(app,root,{'loaded':step(['click',525,313]), 'again':step(['click',445,96])},
                        edition='en', source=english))
        require(rows['second']['state']==rows['again']['state'] and
                has_unit(rows['again']['state'],'friendly',selected=True,ap=37), 'retail RNG continuation changed')
        verify(rows)
        slot = root/'slot-1.scmac'
        saved = slot.read_bytes()
        require(saved.startswith(b'SC-MAC-4 EN enhanced DEF\n'), 'wrong slot edition or default rules')
        # Prior to any reaction both policies can reproduce the same state.
        # A header-only downgrade must still fail, without losing the menu.
        slot.write_bytes(saved.replace(b'SC-MAC-4 EN enhanced DEF', b'SC-MAC-3 EN original DEF', 1))
        wrong = run(app,root,{'load':step(['click',525,313]), 'new':step(['click',525,265])},
                    edition='en', source=english)
        require(wrong['load']['responses'][0]['ui']['panel']=='load_failed' and
                wrong['new']['state']['phase']=='message', 'altered reaction rules accepted or menu lost')
        slot.write_bytes(saved)
        # Force the foreign save into a disposable Czech directory. The old
        # engine and menu must survive rejection of the candidate process.
        cz = LOCAL/'original/Spellcross.iso' if portable else None
        rejected = run(app,root,{'foreign':step(['click',525,361]), 'new':step(['click',525,312])}, source=cz)
        require(rejected['foreign']['responses'][0]['ui']['panel']=='load_failed' and
                rejected['new']['state']['phase']=='message', 'foreign save accepted or game stopped')
        if not portable:
            legacy_continuation(app)
            enter = step(['key','\r'])
            for i,y in enumerate((295,338,382,424),1):
                events = {'panel':step(['click',525,409]), 'open':step(['click',525,y])}
                if i==1:
                    events.update({1:enter, 2:enter, 3:enter, 4:enter, 'move':step(['key','m']),
                                   'hold':step(['rdown',545,275]), 'right':step(['rup',545,275]),
                                   6:enter, 7:step(['key','\r'], capture=1)})
                if i==2:
                    events['brief'] = enter
                lesson = run(app,root,events,edition='en')
                last = lesson[list(events)[-1]]
                require(last['state'].get('mission')==f'TUT0{i}', f'training mission {i} did not open')
                if i==1:
                    for key in ('open',1,2,3,'right',6):
                        require(lesson[key]['state']['phase']=='message', f'missing guide at {key}')
                    require(lesson['move']['responses'][0]['ui']['training']==4 and
                            lesson['hold']['state']==lesson[4]['state'] and
                            last['responses'][0]['ui']['training']==7 and last['state']==lesson[4]['state'],
                            'Basic did not advance through the M and right-button release gates')
                    # Holding M through the right-button release opens a modal
                    # while the movement preview is still requested.
                    interrupted = step(['rdown',545,275], ['move',545,275], *([['key','m']] * 8), ['keydown','m'])
                    held = run(app, root, {**events, 'move':interrupted,
                                          6:step(['keyup','m'], ['key','\r'])}, edition='en')
                    require(held['move']['state']==lesson[4]['state'] and held['hold']['state']==lesson[4]['state'],
                            'cancelled RMB advanced the Basic guide')
                    require(held['right']['state']['phase']=='message' and held[7]['state']==last['state'] and
                            held[7]['png']==last['png'], 'latched movement preview after Basic tutorial message')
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
