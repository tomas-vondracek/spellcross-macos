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


def start_pilot(*, blind=False):
    # Load the trusted policy before sandboxing, so the child needs no read
    # access to the project, game files, history or private engine output.
    python = Path(sys.executable).resolve()
    library = Path(sysconfig.get_path('stdlib')).resolve().parent
    common = Path(__file__).with_name('tactics.py').read_text()
    policy = Path(__file__).with_name('blind.py' if blind else 'pilot.py')
    script = common + '\n' + policy.read_text()
    profile = Path(__file__).with_name('pilot.sb').resolve()
    return subprocess.Popen(['/usr/bin/sandbox-exec', '-D', f'PYTHON={python}', '-D', f'LIBDIR={library}',
                             '-f', profile, python, '-I', '-B', '-S', '-c', script],
                            cwd='/', env={}, stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def session(folder, live, limit, commander=None):
    cz = LOCAL / 'reloaded/game_data/cz'
    command = [LOCAL / 'replay-release/tactical_replay', '--spectate' if live else '--player',
               LOCAL / 'reference/50894730597/czturn001.scsave', cz, cz,
               LOCAL / 'spellcross-reloaded/spellcross-remaster-main/data', 'scratch', '197', '100000', 'original']
    with (start_pilot(blind=commander is not None) as pilot,
          (folder / 'commands.txt').open('w') as history,
          (folder / 'responses.jsonl').open('wb') as replies,
          (folder / 'engine.log').open('wb') as log,
          subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as game):
        try:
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
                reply = json.loads(line)
                if not reply['ok']:
                    raise RuntimeError(f'engine rejected advertised order: {order}')
                state = reply['state']
                if state['phase'] != 'player':
                    break
                friends = [u for u in state['units'] if u['side'] == 'friendly']
                pos = [(u['x'], u['y'], u['ap'], u['healthBar']) for u in friends]
                print(step, 'turn', state['turn'], order, pos, 'known', len(state['tiles']), flush=True)
                if live:
                    live.update(state)
                    if step == 0:
                        live.wait_for_start()
                if step == limit:
                    break
                if commander is not None:
                    plan = commander.decide(state, live.announce if live else None)
                    line = json.dumps(dict(state=state, plan=plan), ensure_ascii=False).encode() + b'\n'
                pilot.stdin.write(line)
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
            if pilot.poll() is None:
                pilot.kill()
                pilot.wait()
            if game.poll() is None:
                game.kill()
                game.wait()
    outcome = state['phase'] if state['phase'] != 'player' else 'action limit'
    print('Result:', outcome, flush=True)
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headless', action='store_true', help='fast simulation without spectator frames')
    parser.add_argument('--limit', type=int, default=450)
    parser.add_argument('--nemo', action='store_true', help='blind play with the local NemoChonk commander')
    args = parser.parse_args()
    if not 1 <= args.limit <= 500:
        parser.error('expected a limit from 1 to 500')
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
        outcome = session(folder, live, args.limit, commander)
        if live:
            live.finish(outcome)


if __name__ == '__main__':
    main()
