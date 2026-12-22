"""Route-independent order handling shared by the two sandboxed policies."""

import json
import sys
from collections import Counter
from math import hypot


def distance(a, b):
    # Odd and even rows on the staggered tactical grid are offset by half a tile.
    return hypot(a[0] - b[0] + (b[1] % 2 - a[1] % 2) / 2, (a[1] - b[1]) / 2)


def position(unit):
    return unit['x'], unit['y']


def select(unit):
    return f"select {unit['x']} {unit['y']} {unit['layer']}"


class Squad:
    def __init__(self):
        self.visits = Counter()
        self.turn = None
        self.finished = set()
        self.moved = set()
        self.clear_path = False
        self.focus = 'weak'
        self.recover = True

    def choose(self, state):
        actions = state['actions']
        friends = [u for u in state['units'] if u['side'] == 'friendly']
        if not friends:
            return 'end_turn'
        leader = next((u for u in friends if 'Alexander' in u['name']), friends[0])
        if state['turn'] != self.turn:
            self.turn = state['turn']
            self.finished.clear()
            self.moved.clear()
            self.clear_path = False
        self.prepare(state, leader)
        # Give Alexander first choice, then let each escort shoot or close up.
        # Mark finished units by their final public selection command, never ID.
        for unit in [leader] + [u for u in friends if u is not leader]:
            choice = select(unit)
            if choice in self.finished or not unit['ap']:
                continue
            if not unit['selected']:
                if choice in actions:
                    return choice
                continue
            order = self.order(state, unit, leader)
            if order:
                return order
            if unit is leader and unit['shots'] >= 2 and not self.moved:
                # A friendly screen can plug a narrow crossing. Move it ahead
                # when Alexander has AP but no productive way through.
                self.clear_path = True
            self.finished.add(choice)
        return 'end_turn'

    def order(self, state, unit, leader):
        pos = position(unit)
        captain = unit is leader
        markers = state['markers']
        enemies = {(u['x'], u['y'], u['layer']): u for u in state['units'] if u['side'] == 'enemy'}
        moves, targets = [], []
        for action in state['actions']:
            words = action.split()
            if words[0] not in ('move', 'attack'):
                continue
            dest = int(words[1]), int(words[2])
            if words[0] == 'attack':
                enemy = enemies[dest + (words[3],)]
                # Finish wounded opponents and prioritize threats near Alexander.
                threat = min(distance(pos, dest), distance(position(leader), dest))
                weight = 60 if self.focus == 'near' else 12
                targets.append((enemy['healthBar'] + weight * threat, action))
            elif captain and list(dest) in markers:
                return action
            elif not captain or dest not in self.moved:
                moves.append((dest, action))
        if targets:
            return min(targets)[1]
        # Healing consumes the entire turn and leaves the unit more vulnerable
        # until AP refill. Cover nearby contacts even without a clear shot.
        if self.recover and 'heal' in state['actions'] and all(distance(pos, p) > 6 for p in enemies):
            return 'heal'
        if not moves:
            return None
        # Only score known, advertised destinations. A height advantage adds
        # sight and ranged reach; trees can obstruct sight in both directions.
        terrain = {(x, y): (height, kind) for x, y, _, height, kind in state['tiles']}
        origin, _ = terrain[pos]

        def terrain_bonus(dest):
            height, kind = terrain[dest]
            rise = max(-2, min(2, height - origin))
            return 0.45 * rise + (0.35 if kind == 'forest' else 0)

        ahead, reserve, progress = self.navigate(position(leader), markers)
        if not captain:
            # Keep escorts between the captain and the next stretch of fog.
            here = distance(pos, ahead)
            if here <= 1:
                return None
            closer = [m for m in moves if distance(m[0], ahead) < here]
            if not closer:
                return None
            return min(closer, key=lambda m: distance(m[0], ahead) - terrain_bonus(m[0]))[1]

        # Keep AP for reaction fire rather than entering new ground defenseless.
        if unit['ap'] <= reserve:
            return None
        self.visits[pos] += 1

        def score(item):
            dest, _ = item
            # Estimate travel from the staggered grid; re-evaluate actual AP
            # and newly visible contacts after every accepted order.
            over = max(0, distance(pos, dest) - (unit['ap'] - reserve) / 11)
            return progress(dest) - 3 * over - 1.5 * self.visits[dest] + terrain_bonus(dest)

        best = max(moves, key=score)
        if score(best) <= 0:
            return None
        self.moved.add(pos)
        return best[1]


def run(squad):
    for line in sys.stdin.buffer:
        packet = json.loads(line)
        squad.plan = packet.get('plan')
        print(squad.choose(packet['state']), flush=True)
