"""English New Game: compare completed group orders and the units' AP cards."""

from ..trace import require

# Reviewed Windows fields. Measure experience separately so a draw-order
# regression is distinguishable from a movement, AP or selection difference.
FIELDS = {
    'empty': 'c292bd739ad019993160bd2d169234f4d605f3406d443822d53224ba290aa36a',
    'squad': 'a38a2a5aa79bee889e64d14e5db0f0f16c3f0a12409e7a527602f960fc34d6e4',
    'aim': '811f860f3b9bb45c0ff25c493b04414a5331f728efaa1d31c021a74a2d20e44c',
    'march': 'd7bb50f588810e8e406f5ede48f6606de22eb45632e33322e5796e7b27cd92ef',
    'march-hover': '8f4c0de4ecb9dfe112462794192cbc8098eedcf5eeb37dcd714f6878f2a51518',
    'reserve': '6ea6c8c30665092283e0cee67c73f494cac484d9fbb9421ff0fed9b9f71a1782',
    'reserve-hover': '525c4fb21886cec0b04121c0eb8ff4ac1eee6c8c950ff35e63644a11287cf72e',
    'rangers29': 'b5933433f3b6efd34e33612bf62d93f0645bd4bc5f3de0350d434f6ff3095a71',
    'infantry25': '885f16d4008bfb43d446b67afd624b210693ad80574aa805c22babb50b4da6a3',
    'orcs': 'ee258d16b47bbf8dedb2516f9abb208078fdbd187088eec17051f93adcc6cdb0',
    'captain4': '94aa7f6d569f6fb3b07806c9cd2d2ed3677dde03325a01851ebb86391e697446',
    'infantry32': '2e34a64151c8c0e8c5ab7e96c4708c1a856bbce1d4a088d184ddae3ebb5d3ddc',
    'captain23': '6fbb3e93fe37d0b0f96076773dfda3a21d1d522ad1178f561031a1d3388fecd7',
    'rangers32': '5fe79cea9d56a637d89146a0faafb74aa4d28e9a5381ef813570b5beab128923',
}
CARDS = {'rangers29': '9 46 land', 'infantry25': '10 47 land', 'orcs': '4 33 land',
         'captain4': '9 48 land', 'infantry32': '9 46 land', 'captain23': '9 43 land', 'rangers32': '9 47 land'}
ARROWS = {'march': (486, 191, 510, 220), 'reserve': (436, 50, 460, 79)}
XP = (735, 286, 782, 296)
# The Wine and AppKit clients have slightly different HUD baselines.
HUD = {
    'start': ('a13c993bbe5a7f145b758cfd4cc5c847c916632699d905fdf022e17cb0b27c3e',
              'f19962aff2b5ef325506bea05111672f0581895f05cbcb600666a8ffd1cad94d'),
    'march': ('d784378190ba1ed875950eafa358460870c97356eac7ad6dd7baa391e7acd724',
              '15a0c8c574960f20d7b824a62181da58694763db8f7bcd10a4085d8269731b22'),
    'reserve': ('d141bc607018420daed556875cec800d6c0382902866bf4f940d4e6fd98babae',
                'c5a859bb35ea378ae73e2e4df43702370eb17582ce87534c6ccddd566f7ae90b'),
    'reserve-hover': ('b822be333ce86b69f9e7cc5910d5dc80555a3ea6311d4e9c7821d0086ea5d1ed',
                      '12cf1f9a032e5a05a25316063a80e39f37de95b6fdec9aecec6bffc6d24097e5'),
}


def hud(mode, *, mac):
    if mode in CARDS:
        return 'b0157665419c4ecd7451054af8a5de82c1451de53094c86ef0049243e70990a3'
    key = 'march' if mode == 'march-hover' else mode
    return HUD.get(key, HUD['start'])[int(mac)]


# x, y, AP, shots in the public Mac observation. Windows AP is read from
# the cards; remaining shots on Windows are not a separate state readout.
START = {'kpt.Alexander': [5,39,71,4], 'Rangers': [6,43,70,3], 'Light Infantry': [8,42,56,2]}
END = {
    'march': {'kpt.Alexander': [9,48,4,0], 'Rangers': [9,46,29,1], 'Light Infantry': [10,47,25,0]},
    'reserve': {'kpt.Alexander': [9,43,23,1], 'Rangers': [9,47,32,1], 'Light Infantry': [9,46,32,1]},
}


def expand(cases):
    require([c['id'] for c in cases] == list(END), 'missing formation cases')
    for case in cases:
        name, cards = case['id'], case['cards']
        labels = {'kpt.Alexander': 'captain', 'Light Infantry': 'infantry', 'Rangers': 'rangers'}
        targets = {labels[unit] + str(ap): f'{x} {y} land' for unit, (x, y, ap, _) in END[name].items()}
        targets['orcs'] = '4 33 land'
        require(len(cards) == 4 and {card: CARDS.get(card) for card in cards} == targets and
                CARDS[cards[0]] == '9 46 land', 'invalid formation cards')
        hover = name + '-hover'
        case['steps'] = [('slot1', 'empty'), ('all', 'squad'), ('target', 'aim'), ('l+', 'aim'),
                         ('l-' if name == 'march' else 'release-alt', name), ('member', hover),
                         ('rshift+', hover), ('rshift-', cards[0]),
                         *(('next-card', card) for card in cards[1:]), ('close-card', hover)]


def measure(canvas, mode, rgb):
    extra = {}
    if mode in CARDS:
        extra['experience'] = rgb(canvas, XP)
        canvas = canvas.copy()
        canvas.paste(0, XP)
    elif mode.removesuffix('-hover') in ARROWS:
        arrow = ARROWS[mode.removesuffix('-hover')]
        extra['arrow'] = rgb(canvas, arrow)
        canvas = canvas.copy()
        canvas.paste(0, arrow)
    return dict(field=rgb(canvas, (0, 0, 1090, 526)), selection=rgb(canvas, (235, 555, 438, 643)), **extra)


def state_matches(state, mode, name):
    expected = START if mode in ('empty', 'squad', 'aim', 'opening') else END[name]
    friends = [u for u in state['units'] if u['side'] == 'friendly']
    return (state['phase'] == 'player' and state['turn'] == 1 and state['mission'] == 'M01_01A' and
            state.get('group', 0) == (0 if mode == 'opening' else 1) and len(friends) == 3 and
            {u['name']: [u['x'], u['y'], u['ap'], u['shots']] for u in friends} == expected and
            all(u['selected'] == (u['name'] == 'kpt.Alexander') and u['layer'] == 'land' and
                u.get('member', False) == (mode not in ('opening', 'empty')) for u in friends) and
            all(not {'ap','shots','member'} & u.keys() for u in state['units'] if u['side'] == 'enemy'))


def transition(previous, state, action, name):
    if action not in ('slot1', 'all', 'l-', 'release-alt'):
        return state == previous
    moving = action in ('l-', 'release-alt')
    units = []
    legal = {'end_turn'}
    for original in previous['units']:
        unit = original.copy()
        if unit['side'] == 'friendly':
            if action == 'all':
                unit['member'] = True
            if moving:
                unit['x'], unit['y'], unit['ap'], unit['shots'] = END[name][unit['name']]
            legal.update(f"{verb} {unit['x']} {unit['y']} land" for verb in ('member', 'focus'))
        units.append(unit)
    tiles = state['tiles'] if moving else previous['tiles']
    if action != 'slot1':
        legal.update(f'{verb} {x} {y}' for x, y, sight, *_ in tiles if sight == 2
                     for verb in ('group_move', 'reserve_move'))
    return sorted(state['actions']) == sorted(legal) and state == dict(
        previous, units=units, tiles=tiles, actions=state['actions'], group=1)


def observe(row, original, action, mode, name):
    state, replies = row['state'], row['responses']
    ui = replies[-1]['ui'] if replies else {}
    return dict(orders=[r['order'] for r in replies], accepted=all(r['ok'] for r in replies),
                action=ui.get('action'), cursor=row['cursor'], overlay=ui.get('overlay'), unit=ui.get('unit'),
                friendly=[u for u in state['units'] if u['side'] == 'friendly'],
                valid=state_matches(state, mode, name) and transition(original, state, action, name))


def matches(mac, action, mode):
    order = {'slot1': 'group 1', 'all': 'group_all', 'l-': 'click 545 270', 'release-alt': 'group_reserve 545 270',
             'rshift-': 'inspect 500 212', 'next-card': 'next', 'close-card': 'dismiss'}.get(action)
    orders = [order] if order else []
    if action not in ('l+', 'rshift+'):
        point = '545 315' if mode in ('empty', 'squad') else '545 270' if mode in ('aim', 'march', 'reserve') else '500 212'
        orders.append('hover ' + point)
    if not (mac['valid'] and mac['accepted'] and mac['orders'] == orders and
            mac['field'] == FIELDS[mode] and mac['selection'] == hud(mode, mac=True)):
        return False
    if mode in CARDS:
        return mac['overlay'] == 'inspect' and mac['unit'] == CARDS[mode]
    if action in ('l+', 'rshift+'):
        return mac['cursor'] == ('move' if action == 'l+' else 'select')
    if mode == 'squad':
        # (545,315) is in fog. A populated formation can aim there, but
        # hover must not publish the hidden command point or an occupant.
        return mac['cursor'] == 'move' and mac['action'] == mac['unit'] == ''
    if mode in ('aim', 'reserve'):
        return mac['cursor'] == 'move' and mac['action'] == 'group_move 10 47'
    if mode == 'march' or mode.endswith('-hover'):
        target = '10 47' if mode == 'march' else '9 46'
        return mac['cursor'] == 'select' and mac['action'] == f'member {target} land'
    return mac['cursor'] == 'pointer' and not mac['action']


def compare(case, paired):
    count = len(case['steps'])
    require(count and len(case['mac']) == count and (not paired or len(case['windows']) == count),
            'incomplete formation observations')
    case['experience'] = 'NOT RUN'
    for i, (action, mode) in enumerate(case['steps']):
        mac = case['mac'][i]
        if not matches(mac, action, mode) or (paired and (mac['field'] != case['windows'][i]['field'] or
                                                         case['windows'][i]['selection'] != hud(mode, mac=False))):
            case['firstDifference'] = dict(index=i, input=action, expected=mode, observed=mac)
            return 'DIFFERENT'
    if paired:
        cards = [i for i, (_, mode) in enumerate(case['steps']) if mode in CARDS]
        if cards:
            require(all(case[side][i].get('experience') for side in ('mac', 'windows') for i in cards),
                    'missing experience observation')
            for i in cards:
                if case['mac'][i]['experience'] != case['windows'][i]['experience']:
                    case['firstDifference'] = dict(index=i, input=case['steps'][i][0], region='experience')
                    case['experience'] = 'DIFFERENT'
                    return 'DIFFERENT'
            case['experience'] = 'MATCH'
    return 'MATCH' if paired else 'MAC PASS'
