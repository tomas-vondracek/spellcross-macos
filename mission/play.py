"""Run the Czech opening pilot against an isolated native player process."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import select
import subprocess
import sys
import sysconfig
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'local'


def start_pilot(policy='scout'):
    # Load the trusted policy before sandboxing, so the child needs no read
    # access to the project, game files, history or private engine output.
    python = Path(sys.executable).resolve()
    library = Path(sysconfig.get_path('stdlib')).resolve().parent
    filename = {'scout': 'pilot.py', 'blind': 'blind.py', 'patrol': 'patrol.py',
                'guard': 'guard.py', 'sweep': 'sweep.py'}[policy]
    common = Path(__file__).with_name('tactics.py').read_text()
    script = common + '\n' + Path(__file__).with_name(filename).read_text()
    profile = Path(__file__).with_name('pilot.sb').resolve()
    return subprocess.Popen(['/usr/bin/sandbox-exec', '-D', f'PYTHON={python}', '-D', f'LIBDIR={library}',
                             '-f', profile, python, '-I', '-B', '-S', '-c', script],
                            cwd='/', env={}, stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def player_state(reply, order):
    if reply.get('ok') is not True:
        raise RuntimeError(f'engine rejected advertised order: {order}')
    if set(reply) != {'ok', 'state'} or not isinstance(reply['state'], dict):
        raise RuntimeError('invalid player response envelope')
    return reply['state']


def session(folder, live, limit, commander=None, campaign=False, *, executable=None,
            resume_slot=None, setup=(), battle_policy='patrol'):
    cz = LOCAL / 'reloaded/game_data/cz'
    mode = '--spectate' if live else '--player'
    resumed = resume_slot is not None
    if resumed:
        if not campaign or commander is not None or not setup or battle_policy not in ('patrol', 'guard', 'sweep'):
            raise ValueError('expected a campaign fixture and an isolated battle pilot')
        mode = '--spectate-resume' if live else '--resume-campaign'
    elif setup or battle_policy != 'patrol':
        raise ValueError('fixture orders require a campaign slot')
    elif campaign:
        mode = '--spectate-campaign' if live else '--campaign'
    command = [executable or LOCAL / 'replay-release/tactical_replay', mode,
               resume_slot if resumed else LOCAL / 'reference/50894730597/czturn001.scsave', cz, cz,
               LOCAL / 'spellcross-reloaded/spellcross-remaster-main/data', 'scratch', '197', '100000', 'original']
    with (ExitStack() as agents,
          (folder / 'commands.txt').open('w') as history,
          (folder / 'responses.jsonl').open('wb') as replies,
          (folder / 'engine.log').open('wb') as log,
          subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as game):
        pilot = None
        in_chapter, in_battle = resumed, False
        try:
            policy = battle_policy if resumed else 'blind' if commander is not None else 'scout'
            pilot = agents.enter_context(start_pilot(policy))
            order = 'observe'
            for step in range(limit + 1):
                if live and step:
                    live.announce(order)
                    time.sleep(1.0)
                print(order, file=history, flush=True)
                game.stdin.write((order + '\n').encode())
                game.stdin.flush()
                if not select.select([game.stdout], [], [], 100)[0]:
                    raise TimeoutError('no engine response')
                line = game.stdout.readline()
                if not line:
                    raise RuntimeError('engine stopped before responding')
                replies.write(line)
                replies.flush()
                state = player_state(json.loads(line), order)
                if live and state['phase'] in ('player', 'strategy'):
                    live.update(state)
                    if step == 0:
                        live.wait_for_start()
                if resumed and not in_battle:
                    # Fixtures can supply strategic and placement orders only.
                    # The sandbox receives the first tactical view and plays from there.
                    if step < len(setup):
                        order = setup[step]
                        if state['phase'] not in ('strategy', 'decision', 'deployment') or order not in state['actions']:
                            raise RuntimeError(f'unavailable fixture order: {order}')
                        continue
                    if state['phase'] != 'player':
                        raise RuntimeError('fixture did not reach a battle')
                if campaign and state['phase'] == 'strategy':
                    print(step, 'strategy', state['turn'], order, 'money', state['money'], flush=True)
                    if in_battle:
                        break
                    if not in_chapter:
                        pilot.stdin.close()
                        pilot.wait(timeout=5)
                        pilot = agents.enter_context(start_pilot('patrol'))
                        in_chapter = True
                elif state['phase'] == 'player':
                    in_battle = in_chapter
                    friends = [u for u in state['units'] if u['side'] == 'friendly']
                    pos = [(u['x'], u['y'], u['ap'], u['healthBar']) for u in friends]
                    print(step, state['mission'], 'turn', state['turn'], order, pos, 'known', len(state['tiles']), flush=True)
                else:
                    break
                if step == limit:
                    break
                packet = {'state': state}
                if commander is not None and not in_chapter:
                    packet['plan'] = commander.decide(state, live.announce if live else None)
                pilot.stdin.write(json.dumps(packet, ensure_ascii=False).encode() + b'\n')
                pilot.stdin.flush()
                if not select.select([pilot.stdout], [], [], 5)[0]:
                    raise TimeoutError('no pilot response')
                order = pilot.stdout.readline(128).decode('ascii').removesuffix('\n')
                if order not in state['actions']:
                    raise RuntimeError('pilot chose an unavailable order')
            game.stdin.close()
            if game.wait(timeout=10):
                raise RuntimeError('engine failed during shutdown')
        finally:
            if pilot is not None and pilot.poll() is None:
                pilot.kill()
                pilot.wait()
            if game.poll() is None:
                game.kill()
                game.wait()
    outcome = state['phase']
    if outcome == 'strategy' and in_battle:
        outcome = state['lastBattle']
    elif outcome in ('player', 'strategy'):
        outcome = 'action limit'
    print('Result:', outcome, flush=True)
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headless', action='store_true', help='fast simulation without spectator frames')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--campaign', action='store_true', help='continue through one strategic sortie')
    parser.add_argument('--nemo', action='store_true', help='blind play with the local NemoChonk commander')
    args = parser.parse_args()
    maximum = 1500 if args.campaign else 500
    if args.limit is None:
        args.limit = 1200 if args.campaign else 450
    if not 1 <= args.limit <= maximum:
        parser.error(f'expected a limit from 1 to {maximum}')
    folder = Path(tempfile.mkdtemp(prefix='mission-', dir=LOCAL))
    print('Session:', folder, flush=True)
    with ExitStack() as stack:
        commander = live = None
        if args.nemo:
            from .commander import Commander
            commander = Commander(stack.enter_context((folder / 'plans.jsonl').open('w')))
        if not args.headless:
            from .viewer import Viewer
            live = stack.enter_context(Viewer(folder))
        outcome = session(folder, live, args.limit, commander, args.campaign)
        if live:
            live.finish(outcome)


if __name__ == '__main__':
    main()
