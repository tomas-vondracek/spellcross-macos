"""Exercise the retail strategy handlers and deployment via AppKit events."""
import base64
import io
from pathlib import Path
import shutil
import sys
import tempfile

from PIL import Image, ImageChops
from check_input import require
from check_menu import run, step


def hit(x, y, kind='click'):
    return [kind, 110 + round(x*869/640), round(y*652/480)]


def page(n):
    return step(hit(607, 143+31*n), capture=1)


def check(app, fixture):
    require((fixture/'.disposable').is_file(), 'requires disposable chapter-2 save')
    enter = step(['key','\r'])
    escape = step(['key','\x1b'])
    start = {'load':step(['click',525,408]), 'map':step(['click',540,277],capture=1)}
    with tempfile.TemporaryDirectory(prefix='Spellcross strategy ') as tmp:
        folder = Path(tmp)
        (folder/'.disposable').touch()
        shutil.copyfile(fixture/'slot-1.scmac',folder/'slot-1.scmac')
        rows = run(app,folder,{
            **start, **{f'page{i}':page(i) for i in range(1,9)},
            'resources':page(6), 'allocate':step(hit(315,430)),
            'question':step(hit(610,450)), 'blocked':escape, 'no':step(['click',380,422]),
            'research':page(4), 'project':step(hit(480,46)), 'start':step(hit(345,449)),
            'return':page(0), 'sector':step(hit(170,72),capture=1), 'select':step(hit(480,88)),
            'deploy':step(hit(451,453),capture=1), 'blank':step(['click',838,578]),
            'zoom':step(['move',545,275],['wheel',0,1]), 'unzoom':step(['wheel',0,-1]),
            'place':step(['click',545,275],capture=1), 'finish':step(['click',565,580]),
            'begin':enter, 'save':step(['key','k']), 'saved':step(['click',540,322]),
            'reload':step(['key','l']), 'restored':step(['click',540,322]),
            'retreat':step(['click',837,624]), 'retreated':step(['click',660,354]),
        })
        army = run(app,folder,{
            **start, 'turn2':enter, 'warning':enter, 'turn3':enter, 'turn4':enter,
            'arrival':enter, 'morale':enter, 'turn5':enter,
            'shop':page(3), 'officer':step(hit(480,214)), 'hire':step(hit(515,455)),
            'hierarchy':page(1), 'company':step(hit(472,34)), 'member':step(hit(80,32)),
            'inspect':step(hit(80,32,'shift')), 'clear':step(hit(80,32,'right')),
            'again':step(hit(472,34)), 'assign':step(hit(80,32)),
            'pick':step(hit(472,134)), 'appoint':step(hit(220,58)),
            'options':page(8), 'store':step(hit(510,98)), 'load3':step(hit(50,98)),
            'all':step(hit(480,32)), 'sector':step(hit(170,72)), 'deploy':step(hit(451,453)),
            'automatic':enter, 'begin':enter,
            'group':step(['key','1']), 'join':step(['altkey','a']),
            'before_save':step(['key','k']), 'before':step(['click',540,407]),
            'interrupt':step(['alt',545,216], ['hold60'], ['key','\x1b']),
            'interrupt_save':step(['key','k']), 'replace':step(['click',540,277]), 'written':step(['click',540,277]),
            'reopen':step(['key','l']), 'original':step(['click',540,407]),
            'reserve':step(['alt',545,216]), 'rewind':step(['key','l']), 'ready':step(['click',540,407]),
            'march':step(['click',545,216]), 'stand':escape, 'recall':step(['keypad','1']),
            'group_save':step(['key','k']), 'overwrite':step(['click',540,407]), 'stored':step(['click',540,407]),
            'group_load':step(['key','l']), 'resumed':step(['click',540,407]),
        })
        recovered = run(app,folder, start)
    for group in (rows,army,recovered):
        for name,row in group.items():
            require(all(r['ok'] for r in row['responses']),f'{name}: rejected {row["responses"]}')
    def image(name):
        with Image.open(io.BytesIO(base64.b64decode(rows[name]['png']))) as im:
            return im.convert('RGB').crop((110,0,979,652))
    previous = image('map')
    for i in range(1,9):
        key = f'page{i}'
        require(rows[key]['state']==rows['map']['state'] and rows[key]['responses'][0]['ui']['screen']==i,
                f'wrong page or changed game: {key}')
        current = image(key)
        diff = ImageChops.difference(previous,current).convert('L')
        require(diff.histogram()[0] < diff.width*diff.height-25000, f'unchanged page: {key}')
        previous = current
    require(rows['allocate']['state']['allocation']==3 and rows['question']['state']['question'] and
            rows['blocked']['state']==rows['question']['state'] and rows['no']['state']==rows['allocate']['state'],
            'research warning bypassed')
    require(any(p['active'] for p in rows['start']['state']['projects']), 'research did not start')
    require(rows['select']['state']['companies'][0]['selected'] and rows['deploy']['state']['phase']=='deployment',
            'missing tactical deployment')
    for name, percent in [('zoom',125), ('unzoom',100)]:
        hover = rows[name]['responses'][-1]['ui']
        require(rows[name]['state']==rows['deploy']['state'] and hover['zoom']==percent and
                hover['action']=='place 12 58', f'{name}: deployment anchor changed')
    require(rows['blank']['state']==rows['deploy']['state'] and rows['place']['state']['companies'][0]['tile']==[12,58],
            'bad START picking or phantom end-turn button')
    require(rows['finish']['state']['phase']=='message' and rows['begin']['state']['mission']=='M02_04A' and
            rows['restored']['state']==rows['begin']['state'], 'manual deployment continuation')
    require(rows['retreated']['state']['phase']=='strategy' and rows['retreated']['state']['lastBattle']=='defeat',
            'retreat result missing')
    require(all(army[name]['state']=={'phase':'message','question':False} for name in ('warning','arrival','morale')) and
            army['turn3']['state']['turn']==3 and army['turn5']['state']['money']==40, 'missing attack warning')
    require([c['rank'] for c in army['hire']['state']['commanders']]==[1], 'officer not hired')
    require(army['member']['state']['formations'][0]['members']==[1] and army['inspect']['state']==army['member']['state']
            and not army['clear']['state']['formations'], 'hierarchy secondary click mismatch')
    require(army['appoint']['state']['formations'][0]['commander']==1 and
            army['load3']['state']==army['appoint']['state'], 'commander assignment not restored')
    require(len(army['deploy']['state']['companies'])==5 and army['automatic']['state']['phase']=='message' and
            army['begin']['state']['mission']=='M02_04A', 'automatic deployment failed')
    def formation(name):
        return sorted((u['x'], u['y'], u['ap'], u.get('member',False)) for u in army[name]['state']['units']
                      if u['side']=='friendly')
    require(formation('begin')==formation('group') and len(formation('join'))==5 and
            all(member for *_,member in formation('join')), 'group initialization or add-all')
    reserved = [(11,55,29), (11,56,34), (12,56,88), (12,57,54), (13,57,60)]
    require(formation('reserve')==[(*unit,True) for unit in reserved] and
            all(u['shots'] >= 1 for u in army['reserve']['state']['units'] if u['side']=='friendly') and
            army['reserve']['responses'][0]['order']=='group_reserve 545 216', 'reserve-shot formation')
    require(army['ready']['state']==army['join']['state']==army['original']['state'], 'pre-move group restore')
    require(army['interrupt']['state']==recovered['map']['state'] and not army['interrupt']['state'].get('group') and
            formation('interrupt') != [(*unit,False) for unit in reserved] and
            recovered['map']['responses'][0]['ui']['panel']=='loaded', 'deployed interruption or replay')
    expected = [(12,55,27), (12,56,88), (12,57,54), (13,55,3), (13,57,60)]
    require(formation('march')==[(*unit,True) for unit in expected] and
            formation('stand')==[(*unit,False) for unit in expected], 'five-company movement or exit')
    require(army['recall']['state']==army['march']['state']==army['resumed']['state'] and
            army['resumed']['responses'][0]['ui']['panel']=='loaded', 'group recall or replay')
    print(f'PASS: {len(rows)+len(army)+len(recovered)} strategic AppKit steps, all nine pages, research, army, deployment, group move, save and retreat')


if __name__ == '__main__':
    check(Path(sys.argv[1]), Path(sys.argv[2]))
