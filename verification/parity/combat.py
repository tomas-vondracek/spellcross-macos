"""Compare a seeded opening through reaction fire, not live GUI randomness."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from .. import campaign, reference as ref, resume, windows_campaign as win
from ..trace import require, snapshots
from . import windows


# First 70 commands of campaign.ROUTE, ending on return to the player after
# the first enemy phase with reaction fire. Pin inputs, never captured outputs.
PREFIX = '5f1050a045c15aa802442146a9d6bfd6bbccda49d0e2e5b0a0693d4a3ccb098f'


def combat_orders(history):
    orders = b''.join(history.splitlines(keepends=True)[:70])
    require(hashlib.sha256(orders).hexdigest() == PREFIX, 'unexpected combat orders')
    return orders


def check_prefix(commands, replies, lines):
    require(len(commands) == len(replies) == 70 and commands[0] == 'observe', 'incomplete combat prefix')
    turn = 1
    for i, reply in enumerate(replies):
        if i:
            require(commands[i] in replies[i-1]['state']['actions'], f'unadvertised order {i}')
            turn += commands[i] == 'end_turn'
        state = reply['state']
        require(reply['ok'] is True and state['phase'] == 'player' and state['mission'] == 'M01_01A'
                and state['turn'] == turn, f'unexpected reply {i}')
    attacks = sum(c.startswith('attack ') for c in commands)
    require(attacks == 24 and turn == 14, 'wrong attack or turn count')
    require(lines[:2] == ['format=1 seed=197 mode=original', 'before'] and
            lines[-1] == 'result=round_complete ticks=3113', 'wrong seed or incomplete battle trace')
    frames = list(snapshots(lines[2:-1]))
    last = frames[-1]
    counts = [int(f['state']['reaction_started']) for f in frames]
    starts = [(f['state']['round'], f['state']['enemy']) for i, f in enumerate(frames)
              if i and counts[i] != counts[i-1]]
    require(counts == sorted(counts) and set(counts) == {0, 1, 2} and
            starts == [('-13', '1'), ('-13', '1')] and last['tick'] == 3113 and
            last['state']['round'] == '-14' and last['state']['blocked'] == 'none' and
            last['state']['enemy'] == '0' and not last['queue'], 'missing reactions or unsettled turn')
    return dict(attacks=attacks, reactionsStarted=counts[-1], ticks=last['tick'], replies=len(replies), turn=turn)


def verify(exe, opening, out, record):
    args, native_inputs = campaign.inputs(opening)
    orders = combat_orders((opening / 'commands.txt').read_bytes())
    build = ref.PRIVATE / '51084632901/windows'
    require(ref.digest(build / 'SHA256SUMS') == win.PACKAGE, 'wrong Windows campaign package')
    docker = ref.docker_client()
    try:
        image = subprocess.check_output([*docker, 'image', 'inspect', '--format', '{{.Id}}', ref.IMAGE],
                                        text=True, timeout=15).strip()
    except subprocess.CalledProcessError as error:
        raise ref.Blocked('start local Docker and run ./agent.sh build') from error
    with tempfile.TemporaryFile(dir=out) as bundle:
        inputs = ref.stage(windows.BASE, bundle, campaign_build=build)
        win.check_inputs(inputs, native_inputs)
        record.update(inputs=inputs, image=image, engine=ref.digest(exe), orders=PREFIX,
                      seededCombat='FAIL', runs={})
        for suffix in ('a', 'b'):
            mac = out / ('mac-' + suffix)
            replies = resume.run(exe, args, mac, orders)
            trace = mac / 'scratch/replay.txt'
            record.update(check_prefix(orders.decode().splitlines(), list(map(json.loads, replies)),
                                       trace.read_text().splitlines()))
            folder = out / ('windows-' + suffix)
            ref.replay(docker, image, bundle, folder, campaign=(inputs, orders), collect_strategy=False)
            for path in (trace, mac / 'responses.jsonl'):
                ref.compare(path, folder / path.name, folder / (path.name + '.diff'))
            record['runs'][suffix] = {p.name: ref.digest(p) for p in
                                      (trace, mac / 'commands.txt', mac / 'responses.jsonl')}
    require(record['runs']['a'] == record['runs']['b'], 'paired combat results differ across runs')
    record.update(status='PASS', seededCombat='MATCH')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('engine', type=Path)
    parser.add_argument('opening', type=Path)
    args = parser.parse_args()
    out = Path(tempfile.mkdtemp(dir=ref.ROOT / 'local', prefix='combat-parity-'))
    print(out, flush=True)
    record = dict(status='FAIL', seededCombat='NOT RUN', liveGUI='NOT RUN', gameplayApproval='NOT RUN')
    try:
        verify(args.engine.resolve(), args.opening, out, record)
    except ref.Blocked as error:
        record.update(status='BLOCKED', error=str(error))
    except FileNotFoundError as error:
        record.update(status='FAIL' if 'runs' in record else 'BLOCKED', error=str(error))
    except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.SubprocessError) as error:
        record.update(error=str(error))
    finally:
        (out / 'report.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
    print(record['status'], record.get('error', 'seeded combat and reaction fire'))
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2}[record['status']]


if __name__ == '__main__':
    raise SystemExit(main())
