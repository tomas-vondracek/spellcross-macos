"""Choose one advertised strategic or placement order from the current public view."""

if __name__ != '__main__':
    from .tactics import distance


class Staff:
    def __init__(self):
        self.defence = {}
        self.waited = 0
        self.attempts = {}
        self.chapter = None

    def choose(self, state):
        if state['phase'] == 'deployment':
            return self.place(state)
        if state['phase'] == 'decision':
            # A prompt may arrive straight from a battle, before the new
            # roster is known. Only answer once, after our own end_turn.
            answers, self.defence = self.defence, {}
            answer = answers.get((state['title'], state['message']))
            return answer if answer in state['actions'] else 'pause'
        if state['phase'] != 'strategy':
            raise ValueError('expected strategic view')
        self.defence.clear()
        order = self.strategy(state)
        if order == 'end_turn':
            if self.waited >= 6:
                return 'pause'
            self.waited += 1
            strength = sum(c['cooldown'] <= 1 and c['health'] >= 30 for c in state['companies'])
            for t in state['territories']:
                if t['owned']:
                    prefix = f"PROTIÚTOK!\n\nNepřítel útočí na území {t['number']}!\n\n"
                    warning = 'Musíte území ubránit, jinak o něj přijdete.\nZahájit obranu?'
                    answer = 'yes' if strength >= 3 else 'no'
                    self.defence['Protiútok', prefix + 'Bránit toto území?'] = answer
                    self.defence['Varování před protiútokem', prefix + warning] = answer
        elif order.startswith(('launch ', 'deploy ')):
            self.waited = 0
        return order

    def strategy(self, state):
        if self.chapter != state['chapter']:
            self.chapter = state['chapter']
            self.attempts.clear()
        actions = set(state['actions'])
        rows = dict(enumerate(state['companies'], 1))
        ready = [n for n, c in rows.items() if not c['cooldown']]
        urgent = [t['number'] for t in state['territories'] if t['owned'] and t['attackable']]
        hostile = [t['number'] for t in state['territories'] if not t['owned'] and t['attackable']]
        if 'hire 1' in actions:
            return 'hire 1'
        # Wait for an officer only while building a four-turn cash reserve.
        if not urgent and not state['commanders'] and state['money'] < 4 * state['income'] and 'end_turn' in actions:
            return 'end_turn'
        if 'end_turn' not in actions and 'allocate 0' in actions and not any(p['active'] for p in state['projects']):
            return 'allocate 0'
        if not urgent:
            if rows and not ready and all(c['cooldown'] == 1 for c in rows.values()) and 'end_turn' in actions:
                return 'end_turn'
            upkeep = self.rebuild(state, rows, actions)
            if upkeep:
                return upkeep
        if ready and (urgent or hostile):
            action = self.organize(state, rows, ready, actions)
            if action:
                return action
            for n in ready:
                if not rows[n]['selected'] and f'company {n}' in actions:
                    return f'company {n}'
            if urgent:
                return next((f'deploy {n}' for n in sorted(urgent) if f'deploy {n}' in actions), 'pause')
            hostile = [n for n in hostile if f'launch {n}' in actions]
            if not hostile:
                return 'pause'
            # No map adjacency or hidden rewards are available. Prefer an
            # untried sector; break ties by public sector number.
            target = min(hostile, key=lambda n: (self.attempts.get(n, 0), n))
            self.attempts[target] = self.attempts.get(target, 0) + 1
            return f'launch {target}'
        if urgent or 'end_turn' not in actions:
            return 'pause'
        return 'end_turn'

    @staticmethod
    def rebuild(state, rows, actions):
        # Replace casualties first, then diversify toward six companies.
        for n in sorted(rows, key=lambda i: rows[i]['health']):
            if rows[n]['health'] < 85 and f'recruit {n} 1' in actions:
                return f'recruit {n} 1'
        if len(rows) < 4 or (len(rows) < 6 and (state['money'] >= 2 * state['income'] or
                                              all(not c['cooldown'] for c in rows.values()))):
            names = [c['name'] for c in rows.values()]
            choices = [(names.count(item['name']), item['cost'], n) for n, item in enumerate(state['shop'], 1)
                       if f'buy {n}' in actions]
            if choices:
                return f'buy {min(choices)[2]}'
        if any(c['cooldown'] for c in rows.values()) and 'end_turn' in actions:
            # Fund a short project while companies train if income allows.
            if state['income'] >= 20 and state['money'] >= 30 and state['projects']:
                if not any(p['active'] for p in state['projects']):
                    choices = [(p['cost'] - p['progress'], i) for i, p in enumerate(state['projects'], 1)
                               if f'research {i}' in actions]
                    if choices:
                        return f'research {min(choices)[1]}'
                elif not state['allocation'] and 'allocate 3' in actions:
                    return 'allocate 3'
            return 'end_turn'
        return None

    @staticmethod
    def organize(state, rows, ready, actions):
        # Build a diverse battalion, preferring veterans when roles repeat.
        # Host the officer on the most expensive healthy company in the unit.
        prices = {p['name']: p['cost'] for p in state['shop']}
        battalions = {f['number']: f for f in state['formations'] if f['tier'] == 'battalion'}
        for commander in range(1, len(state['commanders']) + 1):
            assigned = next((b for b, f in battalions.items() if f['commander'] == commander), None)
            number = assigned or next((b for b in range(1, 9) if f'appoint {commander} battalion {b}' in actions), None)
            if not number:
                continue
            formation = battalions.get(number, {})
            members = formation.get('members', [])
            verb = 'post_host' if assigned else 'post'
            eligible = [n for n in ready if f'{verb} {n} {number}' in actions]
            if eligible and len(members) < 4:
                roles = {rows[n]['name'] for n in members}
                n = max(eligible, key=lambda i: (rows[i]['name'] not in roles, rows[i]['level'], rows[i]['health']))
                return f'{verb} {n} {number}'
            if len(members) < 3:
                continue
            if not assigned:
                return f'appoint {commander} battalion {number}'
            candidates = [i for i in members if i in ready]
            if candidates:
                host = max(candidates, key=lambda i: (rows[i]['health'], prices.get(rows[i]['name'], 0)))
                if f'host {commander} {host}' in actions:
                    return f'host {commander} {host}'
            if f'formation {commander}' in actions:
                return f'formation {commander}'
        return None

    @staticmethod
    def place(state):
        if 'finish' in state['actions']:
            return 'finish'
        cells = [tuple(map(int, a.split()[1:])) for a in state['actions'] if a.startswith('place ')]
        if not cells:
            return 'pause'
        occupied = [c['tile'] for c in state['companies'] if c['tile'] is not None]
        if not occupied:
            best = min(cells)
        else:
            anchor = occupied[0]
            # Span the front first, then fill the closest ring around it.
            def score(p):
                span = len(occupied) == 1 and p[1] == anchor[1] and distance(p, anchor) <= 1
                return not span, distance(p, anchor), p
            best = min(cells, key=score)
        return f'place {best[0]} {best[1]}'


if __name__ == '__main__':
    run(Staff())
