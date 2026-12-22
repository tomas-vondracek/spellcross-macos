"""Keep a column together while searching for the last opposing companies."""

if __name__ != '__main__':
    from collections import Counter
    from .tactics import Squad, distance, position


class Sweep(Squad):
    def __init__(self):
        super().__init__()
        self.planned_turn = self.target = self.known = None
        self.stalled = 0
        self.penalty = Counter()
        self.last_fire = -10
        self.cover_after_move = False
        self.last_contacts = set()
        self.blocked = 0
        self.last_seen = {}

    def prepare(self, state, leader):
        self.opponents = [u for u in state['units'] if u['side'] == 'enemy']
        friends = [position(u) for u in state['units'] if u['side'] == 'friendly']
        self.center = tuple(round(sum(axis) / len(friends)) for axis in zip(*friends))
        if self.turn == self.planned_turn:
            return
        self.planned_turn = self.turn
        self.cover_after_move = False
        contacts = {position(u) for u in self.opponents}
        self.blocked = self.blocked + 1 if contacts & self.last_contacts and self.turn - self.last_fire > 1 else 0
        self.last_contacts = contacts
        self.stalled = self.stalled + 1 if self.known == len(state['tiles']) else 0
        self.known = len(state['tiles'])
        # Clear local traffic penalties without forgetting blocked frontiers.
        if self.stalled and self.stalled % 3 == 0:
            self.visits.clear()
        if self.target and self.stalled >= 2:
            self.penalty[self.target] += 5
        known = {(x, y) for x, y, *_ in state['tiles']}
        for x, y, sight, *_ in state['tiles']:
            if sight == 2:
                self.last_seen[x, y] = self.turn
        if self.target and self.target not in known and self.stalled < 2 and self.turn % 4:
            return
        width, height = state['size']
        fog = {}
        for y in range(height):
            for x in range(width):
                if (x, y) not in known:
                    fog.setdefault((x // 4, y // 8), []).append((x, y))
        if not fog:
            # Explored ground can conceal a returning opponent. Revisit the
            # stalest unseen tiles, preferring nearby ground on ties.
            stale = [(x, y) for x, y, sight, *_ in state['tiles'] if sight == 1]
            self.target = min(stale, default=self.center, key=lambda p: (
                self.last_seen.get(p, 0) + self.penalty[p], distance(p, self.center)))
            return

        def priority(cells):
            p = cells[len(cells) // 2]
            return distance(p, self.center) - len(cells) / 5 + 2 * self.penalty[p]

        cells = min(fog.values(), key=priority)
        self.target = cells[len(cells) // 2]
        if distance(self.center, self.target) < 6:
            self.penalty[self.target] += 1

    def order(self, state, unit, leader):
        shots = [a for a in state['actions'] if a.startswith('attack ')]
        if shots:
            self.last_fire = self.turn
            visible = {(*position(u), u['layer']): u for u in self.opponents}

            def priority(order):
                _, x, y, layer = order.split()
                u = visible[int(x), int(y), layer]
                threat = 50 if u['name'] in ('Šípomety', 'Ka-Orkové') else 0
                return u['healthBar'] + 10 * distance(position(u), self.center) - threat

            return min(shots, key=priority)
        # After firing, hold the line through the next enemy approach. Let
        # the moving company shoot on contact before handing off to another.
        if self.turn - self.last_fire <= 1:
            return None
        if 'heal' in state['actions'] and not self.opponents:
            return 'heal'
        # Stop to cover each advance. If the mover exhausted its AP or was
        # lost, keep the next available company stationary for reaction fire.
        if self.cover_after_move:
            self.cover_after_move = False
            return None
        if not unit['shots'] or unit['ap'] < 25:
            return None
        pos = position(unit)
        target = self.target
        if self.opponents:
            target = min(map(position, self.opponents), key=lambda p: distance(p, self.center))
            if distance(pos, target) < 5 and self.blocked < 3:
                return None
        # Relax the formation and give slow guns more movement after a stall.
        stalled = self.stalled >= 4
        reserve = 15 if stalled else min(22, unit['ap'] - 12)
        radius, weight = (3.5, 0.7) if stalled else (2.4, 1.1)
        moves = [tuple(map(int, a.split()[1:])) for a in state['actions'] if a.startswith('move ')]
        if not moves:
            return None
        terrain = {(x, y): (h, k) for x, y, _, h, k in state['tiles']}

        def score(p):
            height, kind = terrain[p]
            spread = max(0, distance(p, self.center) - radius)
            return -distance(p, target) - weight * spread + 0.5 * height + 0.25 * (kind == 'forest')

        def rate(p):
            over = max(0, distance(p, pos) - (unit['ap'] - reserve) / 11)
            return score(p) - 3 * over - 0.75 * self.visits[p]

        best = max(moves, key=rate)
        if rate(best) <= score(pos):
            return None
        self.visits[pos] += 1
        self.cover_after_move = True
        return f'move {best[0]} {best[1]}'


if __name__ == '__main__':
    run(Sweep())
