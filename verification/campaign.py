"""Exercise the real opening handoff and strategic orders in fresh ARM64 processes."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from . import army, campaign_frames, chapters, conquest, counterattack, equipment, finish, generated
from . import hierarchy, mission, operations, resume, vehicles
from . import reference as ref
from .player import check_contacts, check_view
from .trace import require, snapshots as tactical_snapshots

# A regression input, not a golden result. Keep the actual tactical route private.
ROUTE = '1761a3e48f426944ad2be5ed42f7ecb448c09de892762eed7a0daa4597e62b79'
SAVE = '23b1a12518a533b26f4c411ee41b417a3a9660ae5a16a121dc58d80f4924f291'
ECONOMY = ('observe', 'allocate 4', 'research 0', 'allocate 3', 'end_turn', 'research 1',
           'end_turn', 'end_turn', 'end_turn', 'end_turn', 'allocate 0', 'end_turn')


def placement_orders(a, b, spare, invalid):
    return ('deploy 2', 'observe', 'finish', f'place {invalid}', 'end_turn', 'pick 2', f'place {a}',
            f'place {a}', 'finish', f'swap {a}', f'place {b}', f'place {spare}', f'place {b}', f'swap {a}')


PLACEMENT = placement_orders('7 15', '7 14', '12 15', '0 0')
GENERATED_PLACEMENT = placement_orders('10 19', '10 18', '14 12', '7 15')
# Both M02_02B and the generated DTA offer 50 land squares, but not the same ones.
START_DIGESTS = {
    PLACEMENT: '35017a484507e4f08996bba4383faf44dec5138a0fc19aaa2448d8ef00df28db',
    GENERATED_PLACEMENT: '4160277a0d3bd0e600abee4511611b399d02e2664df0417c8f524b5f949a36e0',
}
SORTIES = ('launch 2', 'company 2', 'company 4', 'launch 5', 'launch 2', 'observe',
           'confirm_retreat', 'company 2', 'company 1', 'launch 2', 'end_turn', 'confirm_retreat', 'end_turn',
           'company 1', 'company 2', *PLACEMENT, 'finish', 'select 7 14 land', 'move 4 8', 'confirm_retreat')


def canonical(save):
    # Compare every persisted gameplay field, including private mission/event data.
    result = dict(save)
    require(isinstance(result.pop('timestamp'), str), 'absent save timestamp')
    return result


def check_transition(previous, reply, command, before, after):
    allowed = command == 'observe' or command in previous['actions']
    require(reply['ok'] is allowed, f'unexpected acceptance: {command}')
    if not allowed or command == 'observe':
        expected = dict(ok=allowed, state=previous)
        if not allowed:
            expected['error'] = 'illegal_action'
        require(reply == expected and before == after, f'non-mutating order changed campaign: {command}')


def check_strategy(state, save, *, chapter=2):
    require(set(state) == {'phase', 'chapter', 'turn', 'rank', 'money', 'income', 'allocation', 'lastBattle',
                           'territories', 'companies', 'messages', 'projects', 'officers', 'commanders', 'shop',
                           'formations', 'actions'} and
            state['phase'] == 'strategy' and state['chapter'] == chapter, 'unexpected strategic state')
    require(save['level_def'] == f'temp/COMMON/LEVEL_{chapter:02d}.DEF' and save['game_mode'] is True and
            (save['turn'], save['money'], save['research'], save['player']['rank']) ==
            (state['turn'], state['money'], state['allocation'], state['rank']), 'status differs from save')
    require(len(state['companies']) == len(save['units']), 'missing company')
    require(bool(state['formations']) == bool(save['hierarchy']), 'unexpected formation state')
    for formation in state['formations']:
        require(set(formation) == {'tier', 'number', 'commander', 'host', 'active', 'ready', 'members'},
                'unexpected hierarchy fields')
        if formation['tier'] == 'battalion':
            base = f"battalion_{formation['number']}_unit_"
            members = [r['unit_uid'] for r in save['hierarchy'] if r['slot'].startswith(base)]
            require(all(1 <= i <= len(save['units']) for i in formation['members']) and
                    [save['units'][i-1]['uid'] for i in formation['members']] == members,
                    'incorrect battalion roster identities')
    for unit, stored in zip(state['companies'], save['units'], strict=True):
        require(set(unit) == {'name', 'level', 'experience', 'health', 'cooldown', 'temporary', 'selected',
                              'options', 'installed', 'pendingUpgrades'} and
                all(unit[k] == stored[k] for k in ('health', 'level', 'experience', 'cooldown', 'temporary')),
                'company differs from save or disclosed internal fields')
        for q in unit['options']:
            fields = {'order', 'target', 'cost', 'turns'}
            if q['order'].startswith('confirm_rearm '):
                fields.update(('clearsUpgrades', 'experienceLoss'))
                require(q['clearsUpgrades'] is True and q['experienceLoss'] == stored['experience'] // 5,
                        'incorrect re-arm warning')
            require(set(q) == fields and
                    (q['order'] in state['actions']) == (q['cost'] <= state['money']), 'incorrect work quote')
    require(state['commanders'] == [dict(name=o['name'], rank=o['rank']) for o in save['player_commanders']],
            'hired officers differ from save')
    require(all(set(item) == {'name', 'cost'} and item['cost'] > 0 for item in state['shop']), 'wrong shop fields')
    require(len({u['uid'] for u in save['units']}) == len(save['units']), 'duplicate roster identity')
    require(state['officers'] == [dict(name=o['name'], rank=o['rank']) for o in save['available_commanders']],
            'commander offers differ from save')
    for item in state['projects']:
        require(set(item) == {'name', 'cost', 'progress', 'active'}, 'unexpected research fields')
    require(len(set(state['actions'])) == len(state['actions']), 'duplicate strategic order')


def check_economy(rows, saves):
    require(len(rows) == len(saves) == 1 + len(ECONOMY) and rows[0]['ok'] is True, 'missing handoff')
    initial = rows[0]['state']
    require((initial['turn'], initial['money'], initial['rank'], initial['allocation']) == (1, 0, 2, 0)
            and len(initial['messages']) == 1 and initial['messages'][0], 'incorrect chapter introduction')
    stats = saves[0]['statistics']
    require(stats['missions_completed'] == 1 and stats['missions_failed'] == 0 and
            stats['all_alliance'] == stats['level_alliance'] == dict(light=1, heavy=0, air=0, commanders=0)
            and stats['all_enemy'] == stats['level_enemy'] == dict(light=15, heavy=0, air=1, commanders=0),
            'opening loss ledger did not transfer')
    require([(u['unit_id'], u['level'], u['health']) for u in saves[0]['units']] ==
            [(0, 1, 100), (0, 1, 100), (2, 1, 100), (3, 2, 100), (29, 1, 100)],
            'wrong starting army or mission-only escort transferred')
    require(len(initial['projects']) == 7 and initial['projects'][0]['cost'] == 12, 'wrong research choices')
    for i, (row, save) in enumerate(zip(rows, saves, strict=True)):
        state = row['state']
        check_strategy(state, save)
        if i:
            check_transition(rows[i - 1]['state'], row, ECONOMY[i - 1], saves[i - 1], save)
        turns = max(0, min(4, i - 6)) + int(i == 12)
        allocation = 3 if 4 <= i < 11 else 0
        require((state['turn'], state['income'], state['money'], state['allocation']) ==
                (1 + turns, 10, turns + 9 * int(turns == 5), allocation), 'incorrect strategic income')
        require(save['statistics']['turns_total'] == turns and save['owned_territories'] == [1],
                'wrong turn or territory ownership')
        # Independently decoded LEVEL_02.SSD mask for home sector: 0x1c.
        remaining = 100 - 10 * turns
        require(state['territories'] == [dict(number=1, owned=True, attackable=False, remaining=remaining),
                *(dict(number=n, owned=False, attackable=True) for n in (2, 3, 4))] and
                next(t for t in save['resources'] if t['id'] == 1)['remaining'] == remaining,
                'incorrect pool, adjacency or fog')
        research = save['research_state']
        require(research['progress'].get('104', 0) == min(turns * 3, 12) and
                (104 in research['completed']) == (turns >= 4), 'research progress or completion mismatch')
        if i >= 6 and turns < 4:
            require(state['projects'][0]['active'] and state['projects'][0]['progress'] == 3 * turns,
                    'incorrect public research progress')
        available = {p['name'] for p in state['projects']}
        require(all(p['name'] in available for p in initial['projects'][1:]), 'lost unrelated project')
        if turns >= 4:
            require(initial['projects'][0]['name'] not in available, 'completed research still offered')
    require([i for i, r in enumerate(rows) if not r['ok']] == [2, 3, 5], 'invalid orders not rejected')


def check_placement(rows, orders=PLACEMENT):
    require(len(rows) == len(orders) and [i for i, row in enumerate(rows) if not row['ok']] == [2, 3, 4, 7, 8, 9],
            'wrong placement rejections')
    squares = {a for a in rows[0]['state']['actions'] if a.startswith('place ')}
    digest = hashlib.sha256('\n'.join(sorted(squares)).encode()).hexdigest()
    require(len(squares) == 50 and digest == START_DIGESTS[orders], 'wrong START choices')
    a, b, spare = ([int(n) for n in orders[i].split()[1:]] for i in (6, 10, 11))
    for i, row in enumerate(rows):
        state = row['state']
        selected = 2 if i == 5 else 1
        if i:
            check_transition(rows[i-1]['state'], row, orders[i], None, None)
        first = None if i < 10 else [b, spare, b, a][i-10]
        second = None if i < 6 else a if i < 13 else b
        expected = [dict(row=1, selected=selected == 1, tile=first), dict(row=2, selected=selected == 2, tile=second)]
        require(set(state) == {'phase', 'companies', 'actions'} and state['phase'] == 'deployment' and
                state['companies'] == expected, 'wrong placement, selection or information leak')
        actions = squares | {f'pick {3 - selected}'}
        for tile in (first, second):
            if tile:
                actions.remove(f'place {tile[0]} {tile[1]}')
        if first and second:
            actions.update(('finish', f'swap {second[0]} {second[1]}'))
        require(set(state['actions']) == actions and len(state['actions']) == len(actions), 'wrong deployment actions')


def check_sorties(rows, saves, contacts):
    require(len(rows) == len(SORTIES) and len(saves) == 12, 'missing sortie evidence')
    require([i for i, row in enumerate(rows[:15]) if not row['ok']] == [0, 3, 7] and
            all(r['ok'] for r in rows[-4:]), 'wrong launch rejections')
    for previous, result, command in zip(rows[:-1], rows[1:], SORTIES[1:], strict=True):
        check_transition(previous['state'], result, command, None, None)
    check_placement(rows[15:-4])
    for i, save in zip((0, 1, 2, 3, 6, 7, 8, 11, 12, 13, 14, -1), saves, strict=True):
        check_strategy(rows[i]['state'], save)
    require(saves[2] == saves[3] and saves[4] == saves[5] and rows[2]['state'] == rows[3]['state'] and
            rows[6]['state'] == rows[7]['state'], 'hidden territory or cooldown order changed state')
    require(rows[4] == rows[5], 'battle observation advanced state')
    require(all(rows[i]['state']['lastBattle'] == 'defeat' for i in (6, 11, -1)), 'incorrect debrief')
    for i, expected in ((1, [2]), (2, [2, 4]), (6, []), (8, [1]), (14, [1, 2]), (-1, [])):
        require([n for n, u in enumerate(rows[i]['state']['companies'], 1) if u['selected']] == expected,
                'wrong selected companies')
    for i, raw in zip((4, 5, 9, 10, -4, -3, -2), contacts, strict=True):
        view = rows[i]['state']
        check_contacts(view, json.loads(raw))
        check_view(view, 'M02_02A' if i in (4, 5) else 'M02_02B')
        require(view['turn'] == (2 if i == 10 else 1), 'incorrect tactical turn')
        friends = [u for u in view['units'] if u['side'] == 'friendly']
        require('confirm_retreat' in view['actions'] and len(friends) == (1 if i in (9, 10) else 2),
                'incorrect deployment')
        require([(u['x'], u['y']) for u in friends if u['retreatLoss']] == ([(4, 8)] if i == -2 else []),
                'wrong retreat warning')
    for i, launches, cooldowns in ((4, 1, [2, 4]), (7, 2, [1, 2, 4]), (8, 2, [])):
        saved = saves[i]
        sector = next(t for t in saved['territories'] if t['id'] == 2)
        require(sector['launches'] == saved['statistics']['missions_failed'] == launches and
                sector['mission'] == 'm02_02b' and saved['owned_territories'] == [1] and
                saved['statistics']['missions_completed'] == 1 and saved['player']['experience'] == 0 and
                saved['money'] == saves[0]['money'] + (10 if i == 8 else 0), 'failed mission earned rewards')
        units = saved['units']
        require([u['uid'] for u in units] == [1, 2, 3, 4, 5] and all(u['health'] == 100 for u in units)
                and [u['uid'] for u in units if u['cooldown']] == cooldowns, 'wrong returning companies')


    check_casualty(*saves[-2:])


def check_casualty(before, after):
    expected = [dict(u) for u in before['units'] if u['uid'] != 2]
    expected[0].update(cooldown=1, cooldown_reason=1)
    require(after['units'] == expected, 'wrong same-type casualty or unaffected company changed')
    for key in ('all_alliance', 'level_alliance'):
        require(after['statistics'][key] == dict(before['statistics'][key], light=2), 'retreat loss ledger')
    require(after['statistics']['missions_failed'] == 3 and after['money'] == before['money'] and
            after['owned_territories'] == [1], 'wrong casualty mission result')


def battle_segments(trace, opening):
    prefix, result = opening.rsplit(b'result=', 1)
    require(result.strip() == b'mission_end ticks=6982' and trace.startswith(prefix), 'opening trace mismatch')
    events = trace[len(prefix):].decode('ascii').splitlines()
    offsets = [i for i, line in enumerate(events) if line.startswith('boundary=')]
    require(offsets and offsets[0] == 0 and events[-1].startswith('result=mission_end ticks='),
            'missing tactical boundaries')
    tick = 6982
    for start, stop in zip(offsets, offsets[1:] + [len(events) - 1], strict=True):
        require(events[start] == f'boundary={tick}', 'wrong boundary timestamp')
        first = last = None
        for frame in tactical_snapshots(events[start+1:stop]):
            if first is None:
                first = frame
            else:
                require(frame['tick'] > tick, 'non-increasing battle tick')
                tick = frame['tick']
            last = frame
        yield first, last
    require(events[-1] == f'result=mission_end ticks={tick}', 'incorrect campaign duration')


def check_boundaries(trace, opening):
    segments = list(battle_segments(trace, opening))
    require(len(segments) == 6, 'missing retreat or launch')
    for i, (first, last) in enumerate(segments):
        require(first['state']['mission_pending'] == str(i % 2) and first['state']['mission_success'] == '0'
                and first['state']['campaign_defeat'] == '0', 'incorrect battle boundary')
        friends = [u for u in first['units'].values() if u['enemy'] == '0']
        deployed = sorted((int(u['uid']), int(u['type'])) for u in friends)
        expected = ([(2, 0), (4, 3)], [(1, 0)], [(1, 0), (2, 0)])[i // 2]
        require(deployed == expected, 'wrong deployed roster UIDs')
        require([u['uid'] for u in friends if u['dead'] == '1'] == (['2'] if i == 5 else []),
                'incorrect retreat death')
        if i == 2:
            require(last['state']['round'] == '2', 'enemy turn did not run')
        if i == 4:
            require(sorted((u['uid'], u['x'], u['y'], u['ap']) for u in friends) ==
                    [('1', '7', '15', '56'), ('2', '7', '14', '56')], 'manual positions or initial AP changed')


def inputs(opening):
    checked = mission.verify(opening)
    require(checked['hashes']['commands.txt'] == ROUTE, 'expected verified terrain scout orders')
    fixture = ref.PRIVATE / '50894730597'
    save = fixture / 'czturn001.scsave'
    require(ref.digest(save) == SAVE, 'opening fixture changed')
    data = ref.ROOT / 'local/reloaded/game_data/cz'
    retail = ref.sums(fixture / 'retail.sha256')
    hashes = {'save': SAVE, **checked['hashes']}
    for name in (*ref.RETAIL, 'RESEARCH.FS'):
        hashes[name] = ref.digest(data / name)
        require(hashes[name] == retail['game_data/cz/' + name], f'changed archive: {name}')
    for path, digest in ref.sums(fixture / 'aux.sha256').items():
        require(path.startswith('data/') and '..' not in Path(path).parts and
                ref.digest(ref.ENGINE / path) == digest, f'changed auxiliary data: {path}')
        hashes[path] = digest
    return [save, data, data, ref.ENGINE / 'data'], hashes


def run(exe, args, folder, opening, orders):
    commands = (opening / 'commands.txt').read_bytes() + ('\n'.join(orders) + '\n').encode()
    replies = resume.run(exe, args, folder, commands)
    prior = (opening / 'responses.jsonl').read_bytes().splitlines(keepends=True)
    require(len(replies) == len(prior) + len(orders) and replies[:len(prior)-1] == prior[:-1],
            'opening player responses differ or missing strategic response')
    return [json.loads(row) for row in replies[len(prior)-1:]]


def snapshots(folder):
    files = folder / 'scratch/strategy'
    return [canonical(json.loads((files / f'{i}.json').read_bytes())) for i in range(len(list(files.glob('*.json'))))]


def evidence(folder, saves):
    canonical_saves = folder / 'strategy.jsonl'
    canonical_saves.write_text(''.join(json.dumps(s, sort_keys=True) + '\n' for s in saves))
    return {p.name: ref.digest(p) for p in (canonical_saves, folder / 'commands.txt', folder / 'responses.jsonl',
                                           folder / 'scratch/replay.txt', folder / 'scratch/contacts.jsonl')}


def verify_army(exe, args, folder, victory, saves, original):
    rows = run(exe, args, folder, victory, army.ORDERS)
    all_saves = snapshots(folder)
    require(all_saves[:len(saves)] == saves, 'army replay changed earlier campaign saves')
    require(rows[0] == json.loads((victory / 'responses.jsonl').read_bytes().splitlines()[-1]),
            'army replay changed conquest response')
    indices = [i for i, row in enumerate(rows) if row['state']['phase'] == 'strategy']
    by_order = dict(zip(indices, all_saves[len(saves)-1:], strict=True))
    for i, save in by_order.items():
        check_strategy(rows[i]['state'], save)
    for i, command in enumerate(army.ORDERS, 1):
        check_transition(rows[i-1]['state'], rows[i], command, by_order.get(i-1), by_order.get(i))
    contacts = (folder / 'scratch/contacts.jsonl').read_bytes()
    prior = (victory / 'scratch/contacts.jsonl').read_bytes()
    require(contacts.startswith(prior), 'army replay changed earlier contacts')
    trace = (folder / 'scratch/replay.txt').read_bytes()
    require(trace.startswith((victory / 'scratch/replay.txt').read_bytes().rsplit(b'result=', 1)[0]),
            'army replay changed conquest trace')
    segments = list(battle_segments(trace, original))
    army.check(rows, by_order, segments[1:], [json.loads(c) for c in contacts[len(prior):].splitlines()])
    return evidence(folder, all_saves)


def verify(exe, opening, out, record, *, patrol=False, render=False):
    require(subprocess.check_output(['lipo', '-archs', exe], text=True, timeout=10).strip() == 'arm64',
            'expected native ARM64 executable')
    args, hashes = inputs(opening)
    record.update(inputs=hashes, executableSHA256=ref.digest(exe), runs={})
    for label in ('a', 'b'):
        folder = out / label
        if patrol:
            states = conquest.run(exe, folder, opening)
        else:
            rows = run(exe, args, folder, opening, ECONOMY + SORTIES)
        saves = snapshots(folder)
        trace = (folder / 'scratch/replay.txt').read_bytes()
        original = (opening / 'scratch/replay.txt').read_bytes()
        if patrol:
            for state, save in zip(states, saves, strict=True):
                check_strategy(state, save)
            conquest.check(states, saves, list(battle_segments(trace, original)))
        else:
            cut = 1 + len(ECONOMY)
            check_economy(rows[:cut], saves[:cut])
            check_transition(rows[cut-1]['state'], rows[cut], SORTIES[0], saves[cut-1], saves[cut])
            check_sorties(rows[cut:], saves[cut:], (folder / 'scratch/contacts.jsonl').read_text().splitlines())
            check_boundaries(trace, original)
        record['runs'][label] = evidence(folder, saves)
        if patrol:
            record['runs'][label]['army'] = verify_army(exe, args, out / ('army-' + label), folder, saves, original)
    for name in ('strategy.jsonl', 'responses.jsonl'):
        ref.compare(out / 'a' / name, out / 'b' / name, out / (name + '.diff'))
    require(record['runs']['a'] == record['runs']['b'] and ref.digest(exe) == record['executableSHA256'],
            'campaign repeat or binary mismatch')
    cuts = [('attack', 'a', 9), ('army', 'army-a', 22)] if patrol else [('research', 'a', 7)]
    record['resume'] = {name: resume.verify(exe, args, out / label, out / ('resume-' + name), name, index, snapshots)
                        for name, label, index in cuts}
    if patrol:
        resume.verify_loss(exe, args, out, snapshots)
        resume.verify_surrender(exe, args, out, snapshots)
        generated.verify(exe, args, out, snapshots, check_strategy, GENERATED_PLACEMENT, check_placement)
        record['counterattackEvidence'] = counterattack.verify(exe, args, out, snapshots, check_strategy, evidence)
        record.update(generatedPlacement='PASS', recapture='PASS', defenceVictory='PASS', sectorFour='PASS')
        record['finaleEvidence'] = finish.verify(exe, args, out, snapshots, check_strategy, evidence)
        record.update(chapterTwoVictory='PASS', chapterThreeDeployment='PASS')
        record['defenceEvidence'] = vehicles.verify(exe, args, out, snapshots, check_strategy, evidence)
        record.update(chapterThreeDefences='PASS', vehicleUpgrades='PASS')
        record['operationsEvidence'] = operations.verify(exe, out, opening, snapshots, check_strategy, evidence)
        record.update(autonomousSorties='PASS', autonomousRebuild='PASS')
        hierarchy.verify(exe, args, out, snapshots, check_strategy)
        record.update(depletion='PASS', surrender='PASS', hierarchy='PASS')
        record['chapterSlotHashes'] = chapters.verify(exe, args, out, snapshots, canonical, check_strategy)
        record.update(chapterTransfers='PASS', brigadeComponent='PASS', campaignCompletion='NOT RUN')
        if render:
            record['campaignPixels'] = campaign_frames.verify(exe, args, out, snapshots)
            record.update(campaignFrames='PASS')
    else:
        equipment.verify(exe, args, out, snapshots, check_strategy)
        record.update(equipment='PASS')
    require(ref.digest(exe) == record['executableSHA256'], 'binary changed during resume checks')
    record.update(repeatability='PASS', handoff='PASS', deployment='PASS', saveResume='PASS')
    if patrol:
        record.update(conquest='PASS', recovery='PASS', rewards='PASS', army='PASS', counterattack='PASS')
    else:
        record.update(economy='PASS', manualPlacement='PASS', retreat='PASS', casualties='PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('opening', type=Path)
    parser.add_argument('--conquest', action='store_true', help='run both sandboxed pilots through a victory')
    parser.add_argument('--render', action='store_true', help='check campaign spectator with --conquest (Pillow)')
    args = parser.parse_args()
    if args.render and not args.conquest:
        parser.error('--render requires --conquest')
    out = Path(tempfile.mkdtemp(prefix='campaign-', dir=ref.ROOT / 'local'))
    print(out, flush=True)
    record = dict(status='FAIL', windowsEquivalence='NOT RUN', gameplayApproval='NOT RUN')
    try:
        verify(args.executable.resolve(), args.opening.resolve(), out, record, patrol=args.conquest, render=args.render)
        record['status'] = 'PASS'
    except (FileNotFoundError, ImportError) as e:
        record.update(status='BLOCKED', error=str(e))
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError, StopIteration, subprocess.SubprocessError) as e:
        record['error'] = str(e)
    finally:
        (out / 'manifest.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
    print(record['status'], record.get('error', 'native conquest and rewards' if args.conquest else
                                       'native handoff, economy, deployment and retreat'))
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2}[record['status']]


if __name__ == '__main__':
    raise SystemExit(main())
