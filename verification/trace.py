"""Read Reloaded format-1 tactical traces. Full snapshots are verifier-only."""


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(tokens):
    pairs = dict(token.split('=', 1) for token in tokens)
    require(len(pairs) == len(tokens), 'duplicate trace field')
    return pairs


def snapshots(lines):
    """The engine emits whole snapshots only when something changes."""
    current = None
    tick = 0
    for line in lines:
        if line.startswith('tick='):
            require(current is not None, 'missing snapshot')
            yield current
            current = None
            new_tick = int(line[5:])
            require(new_tick > tick, 'non-increasing tick')
            tick = new_tick
        elif line.startswith('round='):
            require(current is None, 'duplicate round header')
            current = dict(tick=tick, state=fields(line.split()), units={}, objectives={}, queue=[])
        elif current is not None and line.startswith(('unit ', 'objective ')):
            kind, ident, *tokens = line.split()
            records = current[kind + 's']
            ident = int(ident)
            require(ident not in records, f'duplicate {kind} ID')
            records[ident] = fields(tokens)
        elif current is not None and line.startswith('queued '):
            shooter, target, priority = map(int, line.split()[1:])
            current['queue'].append((shooter, target, priority))
        else:
            raise ValueError('unexpected trace record')
    require(current is not None, 'missing final snapshot')
    yield current


def check_turn(lines, seed, mode, max_ticks):
    """Check the opening Czech encounter, without approving a captured trace."""
    require(lines[:2] == [f'format=1 seed={seed} mode={mode}', 'before'], 'wrong trace header')
    result = fields(lines[-1].split())
    require(result['result'] == 'round_complete', 'expected a completed round')
    frames = list(snapshots(lines[2:-1]))
    first, last = frames[0], frames[-1]
    require(0 < last['tick'] == int(result['ticks']) <= max_ticks, 'invalid final tick')
    for frame in (first, last):
        state = frame['state']
        require(state['enemy'] == '0' and state['blocked'] == 'none' and not frame['queue'],
                'player must have control before and after the round')
    rounds = [int(f['state']['round']) for f in frames]
    # Standalone tactical saves can count relative turns as -1, -2, ...
    next_round = rounds[0] + (-1 if rounds[0] < 0 else 1)
    advances = [(a, b) for a, b in zip(rounds, rounds[1:]) if a != b]
    require(advances == [(rounds[0], next_round)], 'expected exactly one round advancement')
    require(len(frames) >= 3 and all(f['state']['enemy'] == '1' for f in frames[1:-1]),
            'expected one uninterrupted enemy phase')
    counts = [int(f['state']['reaction_started']) for f in frames]
    require(counts == sorted(counts) and counts[-1] > counts[0], 'missing reaction fire')

    ap = []
    damage = []
    moved = False
    for f in frames:
        require(all(f['state'][key] == '0' for key in ('mission_pending', 'mission_success', 'campaign_defeat')),
                'unexpected mission outcome')
        require(len(f['objectives']) == 1 and f['objectives'] == first['objectives'], 'objective changed')
        objective = next(iter(f['objectives'].values()))
        require(objective['done'] == '0', 'objective already completed')
        captain = int(objective['trigger'])
        units = f['units']
        require([i for i, u in units.items() if u['enemy'] == '0'] == [captain], 'wrong player unit')
        unit = units[captain]
        require(unit['dead'] == '0' and int(unit['man']) > 0, 'Alexander lost')
        require(all(unit[k] == first['units'][captain][k] for k in ('x', 'y')), 'Alexander moved')
        for history, key in ((ap, 'ap'), (damage, 'fraction')):
            value = int(unit[key])
            if not history or value != history[-1]:
                history.append(value)
        for uid, enemy in units.items():
            if f['state']['enemy'] == '1' and enemy['enemy'] == '1' and uid in first['units']:
                moved |= any(enemy[k] != first['units'][uid][k] for k in ('x', 'y'))
    require(moved, 'no enemy movement')
    require(0 <= min(ap) < ap[0] == ap[-1], 'expected AP expenditure and refresh')
    require(damage[-1] > damage[0], 'expected fractional damage')
    return dict(ticks=last['tick'], rounds=[rounds[0], rounds[-1]], reactionStarts=counts[-1] - counts[0],
                friendlyAP=ap, damageRemainder=damage, completedObjectives=0, playerControl=True)
