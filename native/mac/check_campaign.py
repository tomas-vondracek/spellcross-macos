"""Exercise the packaged campaign boundary using accepted, private legal orders."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_input import require


def play(app, folder, orders, *, retail=False, pilot=None, movies=None, english=False):
    exe = app.resolve() / 'Contents/MacOS/Spellcross'
    require(b'--probe\0' in exe.read_bytes() and b'SC_TEST_SLOT_ROOT' in exe.read_bytes(), 'wrong launcher')
    # Skip the animation wait for this long state test. Package/UI tests run
    # with normal frame presentation. Never send these commands to a GUI.
    env = {'SC_TEST_SLOT_ROOT':str(folder), 'SC_FAST_PROBE':'1'}
    if english:
        require(b'SC_TEST_EDITION' in exe.read_bytes(), 'wrong edition launcher')
        env['SC_TEST_EDITION'] = 'en'
    if retail:
        env['SC_RETAIL'] = '1'
    if movies is not None:
        require(b'SC_MEDIA_PROBE' in exe.read_bytes(), 'wrong media launcher')
        env['SC_MEDIA_PROBE'] = '1'
    with subprocess.Popen([exe,'--probe'], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env) as p:
        history = []
        try:
            for i, order in enumerate(orders):
                command = order
                for _ in range(100):
                    p.stdin.write((command+'\n').encode())
                    p.stdin.flush()
                    line = p.stdout.readline()
                    require(line, f'engine stopped at {i}: {command}')
                    response = json.loads(line)
                    require(response['ok'], f'{i}: rejected {command}: {response.get("desktop")}')
                    state = response['state']
                    if state['phase'] == 'movie':
                        require(movies is not None and state['frame']==0 and state['audio'] and
                                state['duration']>0 and response['frames']>0, 'missing cinematic audio or frame')
                        movies.append(state['clip'])
                        command = 'dismiss'
                        continue
                    if state['phase'] != 'message':
                        break
                    require(not state.get('question'), 'unexpected tactical question')
                    command = 'accept'
                else:
                    raise ValueError('notification loop')
                if order.startswith(('store ', 'restore ')):
                    panel = 'loaded' if order.startswith('restore ') else 'saved'
                    require(response['desktop']['panel'] == panel, f'failed {order}')
                history.append(state)
                if pilot and i+1 == len(orders) and state['phase']=='strategy' and order != 'store 1':
                    # The verifier checkpoints the earned handoff. The pilot
                    # never sees storage commands or strategic state.
                    orders.append('store 1')
                if pilot and i+1 == len(orders) and state['phase']=='player':
                    require(i < 550, 'opening order budget')
                    pilot.stdin.write((json.dumps({'state':state})+'\n').encode())
                    pilot.stdin.flush()
                    chosen = pilot.stdout.readline().decode().strip()
                    require(chosen in state['actions'], 'pilot order not advertised')
                    orders.append(chosen)
            p.stdin.close()
            require(p.wait(timeout=10) == 0, 'launcher did not close')
        finally:
            if p.poll() is None:
                p.kill()
    return history


def check(app, opening):
    folder = Path(tempfile.mkdtemp(prefix='app-campaign-', dir=Path(__file__).resolve().parents[2]/'local'))
    print('Private slots:', folder, flush=True)
    (folder / '.disposable').touch()
    orders = (opening/'commands.txt').read_text().splitlines()
    require(len(orders) == 354 and orders[0]=='observe', 'expected accepted Czech opening')
    history = play(app,folder,orders+['store 1','allocate 3','research 2','store 2','end_turn'])
    start, saved, _, allocated, saved2, next_turn = history[-6:]
    require(start == saved and start['phase']=='strategy' and start['chapter']==2, 'missing victory handoff')
    require(allocated == saved2 and allocated['allocation']==3, 'missing saved allocation')
    require(next_turn['turn']==start['turn']+1, 'turn did not advance')
    continued = play(app,folder,['observe','restore 1','allocate 3','research 2','end_turn','restore 2','end_turn'])
    require(continued[1:]==[start,history[-4],allocated,next_turn,allocated,next_turn], 'restored campaign diverged')
    battle = play(app,folder,['observe','restore 2','company 1','launch 2','store 3','end_turn'])
    require(battle[3] == battle[4] and battle[3]['mission']=='M02_02A', 'expected chapter 2 deployment')
    resumed = play(app,folder,['observe','restore 3','end_turn'])
    require(resumed[1:] == battle[-2:], 'deployed tactical slot diverged')
    print('PASS: packaged 353-order victory, chapter 2, two strategic slots and fresh continuation')
    from check_strategy import check as check_strategy
    check_strategy(app,folder)


def retail_check(app, english=False):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from mission.play import start_pilot
    folder = Path(tempfile.mkdtemp(prefix='app-new-game-', dir=Path(__file__).resolve().parents[2]/'local'))
    (folder / '.disposable').touch()
    print('Private retail run:',folder,flush=True)
    # The fresh DEF and the captured Windows save have different initial
    # random streams. Hold position after the opening fight, then hand over
    # to the isolated scout. Every action must pass normal game validation.
    orders = ['observe','click 525 265' if english else 'click 525 312'] + \
             ['attack 4 33 land']*(2 if english else 3) + ['end_turn']
    movies = []
    try:
        with start_pilot() as pilot:
            try:
                history = play(app,folder,orders,retail=True,pilot=pilot,movies=movies,english=english)
            finally:
                pilot.stdin.close()
    finally:
        if orders[-1] == 'store 1':
            orders.pop()
        (folder/'orders.txt').write_text('\n'.join(orders)+'\n')
    final = history[-1]
    require(final['phase']=='strategy' and final['chapter']==2 and final['lastBattle']=='victory',
            f'opening ended at {final["phase"]} after {len(orders)-2} orders')
    expected = (['L_01.SMK','ALEX.SMK','LEVEL1_1.SMK','L_02.SMK'] if english else
                ['L_01.CAN','LEVEL1_1.DPK','L_02.CAN','LEVEL2_1.DPK'])
    require(movies == expected, f'wrong movie order: {movies}')
    require(history[-2] == final, 'saving changed strategic handoff')
    load = ['observe','click 525 361' if english else 'click 525 408']
    battle = play(app,folder,load+['click 540 277','company 1','launch 2','store 3','end_turn'],
                  retail=True,english=english)
    resumed = play(app,folder,load+['click 540 367','end_turn'],retail=True,english=english)
    require(battle[2] == final and battle[4] == battle[5] and battle[4]['mission']=='M02_02A' and
            resumed[2:] == battle[-2:], 'retail campaign or deployed continuation diverged')
    # Loading a strategic snapshot and a deployed battle must each override
    # the current new-game preference before validating the embedded mode.
    from check_menu import run, step
    for number, y, state in ((1,277,final), (3,367,battle[5])):
        rows = run(app,folder,dict(rule=step(['new_fire','original']),
            load=step(['click',525,361 if english else 408]), saved=step(['click',540,y])),
            edition='en' if english else 'cz')
        ui = rows['saved']['responses'][0]['ui']
        require(ui['panel']=='loaded' and ui['reaction']=='enhanced' and rows['saved']['state']==state,
                f'wrong reaction rules restoring slot {number}')
    print(f'PASS: Enhanced retail victory in {len(orders)-2} orders, chapter 2, four movies and deployed continuation')


if __name__ == '__main__':
    if sys.argv[2] in ('--retail','--english'):
        retail_check(Path(sys.argv[1]), sys.argv[2]=='--english')
    else:
        check(Path(sys.argv[1]), Path(sys.argv[2]))
