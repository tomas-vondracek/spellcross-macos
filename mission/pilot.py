"""Known route for the Czech opening. Never loaded in a blind attempt."""

# The sandbox receives the shared tactics and exactly one policy as source.
if __name__ != '__main__':
    from .tactics import Squad, distance


# Eastward progress thresholds and rows learned in earlier playthroughs.
LANES = ((11, 35), (55, 53), (68, 61), (90, 69))


class Scout(Squad):
    def __init__(self):
        super().__init__()
        self.east = 0

    def prepare(self, state, leader):
        self.east = max(self.east, leader['x'])

    def navigate(self, pos, markers):
        row = next((y for boundary, y in LANES if self.east < boundary), None)
        if self.turn == 1:
            row = 39
        head_for_base = row is None and markers
        if row is None:
            row = markers[0][1] if markers else pos[1]
        ahead = (pos[0] + (4 if self.clear_path else 2), pos[1] + max(-4, min(4, row - pos[1])))
        reserve = 38 if self.east < 68 else 35
        if self.turn == 1:
            reserve = 0

        def progress(dest):
            if head_for_base:
                return min(distance(pos, p) for p in markers) - min(distance(dest, p) for p in markers)
            lateral = abs(pos[1] - row) - abs(dest[1] - row)
            steering = 1.7 if 11 <= self.east < 18 else 0.8
            return dest[0] - pos[0] + steering * lateral

        return ahead, reserve, progress


if __name__ == '__main__':
    run(Scout())
