"""Translate the model's current plan to local movement scores. No map data."""

if __name__ != '__main__':
    from .tactics import Squad, distance


class BlindSquad(Squad):
    def prepare(self, state, leader):
        self.focus = self.plan['focus']
        self.recover = self.plan['recover']
        self.shot_cost = leader['ap'] // leader['shots'] if leader['shots'] else 0

    def navigate(self, pos, markers):
        heading = self.plan['heading']
        if heading == 'GOAL':
            target = min(markers, key=lambda p: distance(pos, p))
        else:
            dx = int('E' in heading) - int('W' in heading)
            dy = int('S' in heading) - int('N' in heading)
            target = pos[0] + 8 * dx, pos[1] + 16 * dy
        dx, dy = target[0] - pos[0], target[1] - pos[1]
        scale = (4 if self.clear_path else 2) / max(1, abs(dx), abs(dy) / 2)
        ahead = pos[0] + round(dx * scale), pos[1] + round(dy * scale)
        reserve = self.shot_cost * {'guard': 3, 'steady': 2, 'dash': 0}[self.plan['pace']]
        return ahead, reserve, lambda dest: distance(pos, target) - distance(dest, target)


if __name__ == '__main__':
    run(BlindSquad())
