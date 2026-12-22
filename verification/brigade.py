"""Independent expectations for an isolated, full-strength command hierarchy."""

import json
from .trace import require


def check_meta(case, meta):
    cases = {"full", "no_brigade", "no_first_regiment", "short", "withdrawn"}
    require(isinstance(case, str) and case in cases, "unknown case")
    require(isinstance(meta, list), "meta must be a list")
    require(all(isinstance(row, list) and len(row) == 6 and
               all(type(value) is int for value in row) for row in meta),
            "meta must contain six-int lists")
    omitted = {"short": {3}, "withdrawn": {1}}.get(case, set())
    masks = {1: 7, 4: 1, 7: 3, 10: 1}
    if case == "no_brigade":
        masks[1] = 3
    elif case == "no_first_regiment":
        masks[1] = 5
    elif case == "withdrawn":
        masks.pop(1)
    bonus = ((0, 0), (1, 1), (2, 1), (4, 3))
    expected = []
    for company in range(1, 13):
        if company in omitted:
            continue
        if case == "full":
            level = 3
        elif case == "no_brigade":
            level = 2
        elif case == "no_first_regiment":
            level = 1 if company <= 6 else 2
        else:
            level = 0 if company <= 3 else 1 if company <= 6 else 2
        attack, defence = bonus[level]
        expected.append([company, (company - 1) // 3 + 1, level,
                         attack, defence, masks.get(company, 0)])
    require(meta == expected, f'{case}: wrong participating units, bonuses or host masks')


def verify(a, b):
    records = (a / 'brigade.jsonl').read_bytes()
    require(records == (b / 'brigade.jsonl').read_bytes(), 'brigade probe diverged')
    detached = {'full': (), 'no_brigade': (7,), 'no_first_regiment': (5,), 'short': (), 'withdrawn': (1, 5, 7)}
    for case, line in zip(detached, records.splitlines(), strict=True):
        data = json.loads(line)
        require(data['case'] == case, 'missing brigade case')
        check_meta(case, data['meta'])
        # Equal officer names must not merge identities. An absent company
        # affects readiness, while physical withdrawal clears every host.
        expected = []
        for officer, (tier, number, first, size) in enumerate([
                ('battalion', 1, 1, 3), ('battalion', 2, 4, 3), ('battalion', 3, 7, 3), ('battalion', 4, 10, 3),
                ('regiment', 1, 1, 6), ('regiment', 2, 7, 6), ('brigade', 1, 1, 12)], 1):
            host = 0 if officer in detached[case] else first
            members = [i for i in range(first, first + size) if case != 'withdrawn' or i != 1]
            active = bool(host) and not (officer == 7 and case == 'no_first_regiment')
            ready = active and not (case == 'short' and 3 in members)
            expected.append(dict(tier=tier, number=number, commander=officer, host=host,
                                 active=active, ready=ready, members=members))
        require(data['formations'] == expected, f'{case}: wrong formation assignment or readiness')
