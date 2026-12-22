"""Component checks for retail chapter handoffs, independent of tactical wins."""

import json
import subprocess

from . import brigade, reference as ref, resume
from .chapter_rules import check_transfer
from .player import check_contacts, check_view
from .trace import require

# Expected income, intro event IDs, number of public strategic messages.
INTRO = {3: (20, [0], 1), 4: (30, [0], 1), 5: (90, [0, 2], 2), 6: (20, [1], 1),
         7: (20, [1], 1), 8: (40, [1], 1), 9: (20, [16], 1), 10: (90, [], 0)}


# End(n) mission, money and XP from the original LEVEL_NN definitions.
FINALS = {
    2: [('m02_05a', 250, 150)], 3: [('m03_13a', 200, 900)], 4: [('m04_16a', 750, 2400)],
    5: [('m05_09a', 350, 2000)], 6: [('m06_13a', 380, 2000)],
    7: [('m07_14a', 0, 800), ('m07_14b', 400, 5000)], 8: [('m08_20a', 400, 8000)],
    9: [('m09_13a', 600, 15000)], 10: [('m10_03a', 200, 10000), ('m10_03b', 50, 20)],
}


def check_chain(n, save, folders):
    money, xp = save['money'], save['player']['experience']
    expected = []
    for i, (token, cash, award) in enumerate(FINALS[n], 1):
        money += cash
        xp += award
        conquered = i == len(FINALS[n])
        successor = n + 1 if conquered and n < 10 else 0
        expected.append(f'{token} {int(conquered)} {money} {xp} {successor} {int(conquered and n == 10)}')
    for folder in folders:
        require((folder / f'{n}.chain').read_text().splitlines() == expected, f'chapter {n} result chain')


def probe(exe, args, folder, slot, answers):
    folder.mkdir()
    (folder / 'commands.txt').write_bytes(answers)
    with (folder / 'responses.jsonl').open('wb') as stdout, (folder / 'engine.log').open('wb') as stderr:
        result = subprocess.run([exe, '--check-chapters', slot, *args[1:], 'scratch', '197', '100000', 'original'],
                                cwd=folder, input=answers, stdout=stdout, stderr=stderr, timeout=ref.TIMEOUT)
    require(result.returncode == 0, f'chapter transfer probe exited {result.returncode}: {folder}')
    decision, = (folder / 'responses.jsonl').read_bytes().splitlines()
    prompt = json.loads(decision)['state']
    require(prompt['phase'] == 'decision' and prompt['title'] == 'Protiútok' and prompt['message'] and
            prompt['actions'] == ['yes', 'no'], 'missing chapter 5 intro defence decision')
    return folder / 'scratch/chapters'


def check_intro(n, public, save, *, allocation=3):
    income, events, messages = INTRO[n]
    flow = save['mission_flow']
    require(public['income'] == income and public['allocation'] == allocation and
            len(public['messages']) == messages and all(public['messages']) and
            not any(c['selected'] for c in public['companies']) and
            [t['number'] for t in public['territories'] if t['owned']] == save['owned_territories'],
            f'chapter {n} starting economy, selection, ownership or messages')
    require(flow['triggered_events'] == events and not flow['activated_events'] and
            flow['last_enemy_attack_turn'] == 1, f'chapter {n} stale or missing events')
    if n == 5:
        attack, = flow['counter_attacks']
        require(attack['triggered'] and not attack['completed'] and not attack['territory_lost'] and
                attack['attack_id'] == 1 and attack['territory_id'] == 3 and
                attack['enemy_units'] == [38]*14 + [37]*10 + [61]*18 + [47]*3 + [48]*3 and
                any(t['number'] == attack['territory_id'] and t['owned'] and t['attackable']
                    for t in public['territories']), 'intro counterattack missing')
    else:
        require(not flow['counter_attacks'], 'old chapter attack survived')
    if n == 3:
        require([u['custom_name'] for u in save['units'] if u['temporary']] ==
                ['1.Těžká pěchota', '2.Těžká pěchota', '3.Lehká pěchota'], 'incorrect Czech company names')


def slot_metadata(path, save, canonical):
    raw = path.read_bytes()
    # The embedded engine JSON is the final length-prefixed field. Compare
    # it separately because its wall-clock timestamp changes on each save.
    start = raw.index(b'\n{') + 1
    header, size = raw[:start-1].rsplit(b'\n', 1)
    require(int(size) == len(raw) - start and canonical(json.loads(raw[start:])) == save,
            'slot does not contain its strategic checkpoint')
    return header


def check_sortie(exe, args, out, slot, snapshots):
    # Use a transferred battalion with one named chapter reinforcement.
    folder = out / 'chapter-sortie'
    orders = b'observe\nformation 1\ncompany 6\nlaunch 2\nconfirm_retreat\nend_turn\n'
    rows = [json.loads(row) for row in resume.run(exe, args, folder, orders, slot)]
    require(len(rows) == 6 and all(row['ok'] for row in rows), 'chapter 3 sortie rejected')
    state = rows[3]['state']
    check_view(state, 'M03_02A')
    check_contacts(state, json.loads(resume.contacts(folder)))
    friends = [u for u in state['units'] if u['side'] == 'friendly']
    require([(u['name'], u['formation']['level']) for u in friends] ==
            [('Lehká pěchota', 1), ('Lehká pěchota', 1), ('Rangeři', 1), ('1.Těžká pěchota', 0)],
            'chapter 3 deployment lost formation or company identity')
    saves = snapshots(folder)
    require(len(saves) == 6 and rows[4]['state']['lastBattle'] == 'defeat' and
            [u['uid'] for u in saves[-2]['units'] if u['cooldown']] == [1, 2, 3, 6] and
            saves[-1]['units'] == saves[0]['units'] and saves[-1]['player_commanders'][0]['battles_fought'] == 7 and
            saves[-1]['turn'] == 2 and saves[-1]['money'] == saves[0]['money'] + 11 and
            saves[-1]['research_state']['progress'] == {'104': 6}, 'chapter 3 return or research tick')


def verify(exe, args, out, snapshots, canonical, check_strategy):
    # Start with a real assigned battalion, a part-funded project and an
    # existing loss ledger. The probe never simulates or awards a victory.
    start = out / 'chapter-start'
    rows = resume.run(exe, args, start, b'research 1\nallocate 3\nend_turn\nsave\n',
                      resume.saved_slot(out / 'formation'))
    before = snapshots(start)[-1]
    require(len(rows) == 4 and all(json.loads(row)['ok'] for row in rows) and before['hierarchy'] and
            before['player_commanders'] and before['research_state']['progress'] == {'104': 3} and
            before['statistics']['level_alliance']['light'] == 1, 'weak transfer fixture')
    a, b = [probe(exe, args, out / f'chapters-{label}', resume.saved_slot(start), b'yes\n') for label in 'ab']
    require((a.parents[1] / 'responses.jsonl').read_bytes() == (b.parents[1] / 'responses.jsonl').read_bytes(),
            'different chapter defence prompts')
    brigade.verify(a, b)
    hashes = {}
    next_uid = 6
    for n in range(2, 11):
        save, other = [canonical(json.loads((p / f'{n}.json').read_bytes())) for p in (a, b)]
        state = (a / f'{n}.public').read_bytes()
        require(save == other and state == (b / f'{n}.public').read_bytes(), f'chapter {n} diverged')
        public = json.loads(state)
        check_chain(n, save, (a, b))
        check_strategy(public, save, chapter=n)
        if n == 2:
            require(before == save and json.loads(rows[-1])['state'] == public, 'source slot changed')
            continue
        check_transfer(before, save)
        check_intro(n, public, save)
        folder = out / f'chapter-{n}-restored'
        slot = a / f'{n}.scstrategy'
        replies = resume.run(exe, args, folder, b'observe\nsave\n', slot)
        require(replies == [b'{"ok":true,"state":' + state + b'}\n'] * 2 and
                snapshots(folder) == [save] * 3, f'chapter {n} changed after resume')
        metadata = slot_metadata(slot, save, canonical)
        next_uid += sum(u['temporary'] for u in save['units'])
        require(metadata == slot_metadata(b / f'{n}.scstrategy', save, canonical) ==
                slot_metadata(resume.saved_slot(folder), save, canonical) and
                metadata.splitlines()[0].split()[-2:] == [str(next_uid).encode(), b'2'],
                f'chapter {n} changed native metadata or recycled IDs')
        hashes[n] = ref.digest(slot)
        before = save
    check_sortie(exe, args, out, a / '3.scstrategy', snapshots)
    return hashes
