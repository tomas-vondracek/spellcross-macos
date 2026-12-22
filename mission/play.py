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
                'guard': 'guard.py', 'sweep': 'sweep.py', 'staff': 'operations.py'}[policy]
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


# An advertised order is necessary, but unattended play also excludes
# disbandment, rearming, retreat and any unrecognized future action.
OPERATION_VERBS = {
    'strategy': {'allocate', 'research', 'company', 'launch', 'deploy', 'buy', 'hire', 'recruit',
                 'post', 'post_host', 'appoint', 'host', 'formation', 'end_turn'},
    'decision': {'yes', 'no'}, 'deployment': {'place', 'finish'},
    'player': {'select', 'move', 'attack', 'heal', 'end_turn'},
}


def check_order(order, state, operations):
    if order not in state['actions']:
        raise RuntimeError('pilot chose an unavailable order')
    if operations and order.partition(' ')[0] not in OPERATION_VERBS[state['phase']]:
        raise RuntimeError('unsupported unattended order')


def session(folder, live, limit, commander=None, campaign=False, *, executable=None,
            resume_slot=None, setup=(), battle_policy='patrol', operations=0):
    cz = LOCAL / 'reloaded/game_data/cz'
    mode = '--spectate' if live else '--player'
    resumed = resume_slot is not None
    if operations:
        if not campaign or commander is not None or setup or battle_policy != 'patrol' or not 1 <= operations <= 5:
            raise ValueError('autonomous operations require a campaign without fixture orders')
    elif resumed:
        if not campaign or commander is not None or not setup or battle_policy not in ('patrol', 'guard', 'sweep'):
            raise ValueError('expected a campaign fixture and an isolated battle pilot')
    elif setup or battle_policy != 'patrol':
        raise ValueError('fixture orders require a campaign slot')
    if resumed:
        mode = '--spectate-resume' if live else '--resume-campaign'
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
        pilot = staff = None
        in_chapter, in_battle = resumed, False
        completed = 0
        paused = False
        next_policy = 'patrol'
        try:
            if operations:
                staff = agents.enter_context(start_pilot('staff'))
            if not (resumed and operations):
                policy = battle_policy if resumed else 'blind' if commander is not None else 'scout'
                pilot = agents.enter_context(start_pilot(policy))
            order = 'observe'
            # A settled sortie can still be checkpointed at the action cap.
            for step in range(limit + 1 + bool(operations)):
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
                if resumed and not operations and not in_battle:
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
                        if not operations:
                            break
                        if order != 'save':
                            completed += 1
                            print('Sortie', completed, state['lastBattle'], flush=True)
                            if 'save' not in state['actions']:
                                raise RuntimeError('cannot save operation result')
                            order = 'save'
                            continue
                        if completed == operations or state['lastBattle'] != 'victory':
                            break
                    if not in_chapter or in_battle:
                        pilot.stdin.close()
                        pilot.wait(timeout=5)
                        pilot = None if operations else agents.enter_context(start_pilot('patrol'))
                    in_chapter, in_battle = True, False
                elif state['phase'] == 'player':
                    if operations and in_chapter and not in_battle:
                        pilot = agents.enter_context(start_pilot(next_policy))
                    in_battle = in_chapter
                    friends = [u for u in state['units'] if u['side'] == 'friendly']
                    pos = [(u['x'], u['y'], u['ap'], u['healthBar']) for u in friends]
                    print(step, state['mission'], 'turn', state['turn'], order, pos, 'known', len(state['tiles']), flush=True)
                elif not (operations and in_chapter and state['phase'] in ('decision', 'deployment')):
                    break
                if step >= limit:
                    break
                # The staff sees strategic decisions only. Each tactical pilot
                # starts with a fresh sandbox and the current battle view.
                actor = staff if operations and state['phase'] != 'player' else pilot
                packet = {'state': state}
                if commander is not None and not in_chapter:
                    packet['plan'] = commander.decide(state, live.announce if live else None)
                actor.stdin.write(json.dumps(packet, ensure_ascii=False).encode() + b'\n')
                actor.stdin.flush()
                if not select.select([actor.stdout], [], [], 5)[0]:
                    raise TimeoutError('no pilot response')
                order = actor.stdout.readline(128).decode('ascii').removesuffix('\n')
                if actor is staff and order == 'pause':
                    paused = True
                    break
                check_order(order, state, operations)
                if operations and order.startswith(('launch ', 'deploy ')):
                    target = int(order.split()[1])
                    defending = any(t['owned'] and t['number'] == target for t in state['territories'])
                    # Keep the short patrol for the first push from home.
                    # Subsequent offensives need longer-range exploration.
                    expanding = sum(t['owned'] for t in state['territories']) > 1
                    next_policy = 'guard' if defending else 'sweep' if expanding else 'patrol'
            game.stdin.close()
            if game.wait(timeout=10):
                raise RuntimeError('engine failed during shutdown')
        finally:
            for actor in (pilot, staff):
                if actor is not None and actor.poll() is None:
                    actor.kill()
                    actor.wait()
            if game.poll() is None:
                game.kill()
                game.wait()
    outcome = state['phase']
    if paused:
        outcome = 'decision required'
    elif outcome == 'strategy' and in_battle:
        outcome = state['lastBattle']
    elif outcome in ('player', 'strategy') or (operations and outcome in ('decision', 'deployment')):
        outcome = 'action limit'
    print('Result:', outcome, flush=True)
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headless', action='store_true', help='fast simulation without spectator frames')
    parser.add_argument('--limit', type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--campaign', action='store_true', help='continue through one strategic sortie')
    mode.add_argument('--operations', type=int, choices=range(1, 6), metavar='N',
                      help='let the strategic pilot command up to N sorties (1–5), stopping on defeat')
    parser.add_argument('--nemo', action='store_true', help='blind play with the local NemoChonk commander')
    args = parser.parse_args()
    if args.operations and args.nemo:
        parser.error('--operations uses the sandboxed strategic pilot and cannot be combined with --nemo')
    maximum = 6000 if args.operations else 1500 if args.campaign else 500
    if args.limit is None:
        args.limit = 450 + 1000 * args.operations if args.operations else 1200 if args.campaign else 450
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
        outcome = session(folder, live, args.limit, commander, args.campaign or bool(args.operations),
                          operations=args.operations or 0)
        if live:
            live.finish(outcome)


if __name__ == '__main__':
    main()
