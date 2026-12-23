"""Retail audio and film path. The probe never plays to the system output."""
from pathlib import Path
import sys
import tempfile

from check_campaign import play
from check_input import require, has_unit
from check_menu import run, step


def check(app):
    with tempfile.TemporaryDirectory(prefix='Spellcross media ') as tmp:
        root = Path(tmp)
        (root/'.disposable').touch()
        rows = run(app, root, {
            'menu':step(['move',525,312]),
            'credits':step(['click',525,457]),
            'next':step(['key',' ']),
            'skip':step(['key','\x1b']),
            'intro':step(['click',525,503]),
            'click':step(['click',525,503]),
            'start':step(['click',525,312]),
            **{i:step(['key',' '],capture=int(i in (2,6))) for i in range(1,11)},
            'new':step(['key','\r']),
            'attack':step(['click',445,96]),
            'pause':step(['key','\x1b']),
        }, media=True)
        def ui(name):
            return rows[name]['responses'][-1]['ui']
        for name, row in rows.items():
            require(row['responses'] and all(r['ok'] for r in row['responses']),f'{name}: rejected')
        for name, clip, frame in [('credits','CREDITS.DPK',0),('next','CREDITS.DPK',15),
                                  ('intro','INTRO.CAN',0),('start','L_01.CAN',0),(9,'L_01.CAN',135)]:
            state = rows[name]['state']
            require(state['phase']=='movie' and state['clip']==clip and state['audio'] and state['frame']==frame,
                    f'{name}: wrong video, sound or clock')
        require(rows[2]['png']!=rows[6]['png'] and rows[10]['state']['phase']=='message', 'frozen film or bad ending')
        for name in ('menu','skip','click','pause'):
            require(ui(name)['music']=='MUS00' and ui(name)['overlay']=='menu', f'{name}: missing menu soundtrack')
        require(ui('menu')['effects']>0 and ui('attack')['effects']>ui('new')['effects'], 'no UI/combat effects')
        require(has_unit(rows['new']['state'],'friendly',selected=True,ap=71) and
                has_unit(rows['attack']['state'],'friendly',selected=True,ap=54), 'cinematic changed battle')
        # A legal turn-two loss checks the speech archive and DP2 companion sound.
        orders = ['observe','click 525 312'] + ['attack 4 33 land']*3 + ['move 7 39','end_turn'] + \
                 ['attack 6 38 land']*2 + ['attack 6 39 land']*2 + ['end_turn']
        movies = []
        end = play(app,root,orders,retail=True,movies=movies)[-1]
        require(end['phase']=='defeat' and movies==['L_01.CAN','S_OVER.DP2'], f'wrong defeat sequence: {movies}')
    print('PASS: offline MIDI synthesis, UI and combat samples, CAN/DPK/DP2 audio, clock, skip and defeat')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
