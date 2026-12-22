"""One strategic sortie, then search the fog with the deployed companies.

This policy runs in its own sandbox, after the opening scout exits. It receives
neither a map file nor a list of waypoints or contacts from another run.
"""

if __name__ != '__main__':
    from .tactics import Squad, distance, position


class Patrol(Squad):
    def __init__(self):
        super().__init__()
        self.last_turn = self.known = self.last_search = self.target = None
        self.stalled = 0
        self.column = self.contact = False

    def choose(self, state):
        if state['phase'] == 'strategy':
            # Fixed opening for this regression: bank four turns of income.
            if state['turn'] < 5 and 'end_turn' in state['actions']:
                return 'end_turn'
            # Select the ready roster and the first advertised enemy territory.
            for i, unit in enumerate(state['companies'], 1):
                order = f'company {i}'
                if not unit['selected'] and order in state['actions']:
                    return order
            return next(a for a in state['actions'] if a.startswith('launch '))
        return super().choose(state)

    def prepare(self, state, leader):
        friends = [position(u) for u in state['units'] if u['side'] == 'friendly']
        if self.last_turn is None:
            # Keep the initial spacing policy even after casualties.
            self.column = len(friends) >= 6
        self.center = tuple(round(sum(axis) / len(friends)) for axis in zip(*friends))
        if self.last_turn != state['turn']:
            self.last_turn = state['turn']
            self.stalled = self.stalled + 1 if self.known == len(state['tiles']) else 0
            self.known = len(state['tiles'])
            if self.stalled == 2:
                self.visits.clear()
            if self.stalled >= 2 and self.target is not None:
                self.visits[self.target] += 5
        enemies = [position(u) for u in state['units'] if u['side'] == 'enemy']
        self.contact = bool(enemies)
        if enemies:
            self.target = min(enemies, key=lambda p: distance(self.center, p))
            # Regroup under fire, but close on a contact if nobody can shoot.
            if distance(self.center, self.target) < 6 and self.stalled < 2:
                self.target = self.center
            self.last_search = None
            return
        key = state['turn'], len(state['tiles'])
        if key == self.last_search:
            return
        self.last_search = key
        width, height = state['size']
        known = {(x, y) for x, y, *_ in state['tiles']}
        # Group unknown tiles into small sectors. Prefer fresh sectors close
        # to the squad, discounting the ground around repeated dead ends.
        fog = {}
        for y in range(height):
            for x in range(width):
                if (x, y) not in known:
                    fog.setdefault((x // 4, y // 8), []).append((x, y))
        if not fog:
            self.target = self.center
            return

        def priority(points):
            p = points[len(points) // 2]
            return distance(self.center, p) - len(points) / 6 + 2 * self.visits[p]

        sector = min(fog.values(), key=priority)
        self.target = sector[len(sector) // 2]
        if distance(self.center, self.target) < 6:
            self.visits[self.target] += 1

    def order(self, state, unit, leader):
        # A two-shot company must still be able to close on a contact beyond
        # firing range. Don't spend its last shot advancing through fog.
        self.reserve = 34 if unit['shots'] else 0
        # A long column can stall behind slow guns. Outside contact, use a
        # fixed movement margin even after the last shot: avoid a final dash
        # into fog with no covering fire.
        if self.column and not self.contact and (self.stalled or unit['ap'] < 50):
            self.reserve = 15
        # Every company shares the same fire/healing rules and destination,
        # rather than acting as an escort to a single mission-critical unit.
        return super().order(state, unit, unit)

    def navigate(self, pos, markers):
        radius = 3 if self.column else 2
        cohesion = 0.8 if self.column and not self.contact else 1.6

        def score(p):
            return distance(p, self.target) + cohesion * max(0, distance(p, self.center) - radius)
        return self.target, self.reserve, lambda dest: score(pos) - score(dest)


if __name__ == '__main__':
    run(Patrol())
