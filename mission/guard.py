"""Hold the deployment line, saving unused AP for reaction fire."""

if __name__ != '__main__':
    from .tactics import Squad


class Guard(Squad):
    def prepare(self, state, leader):
        pass  # Stationary companies have no navigation target.

    def order(self, state, unit, leader):
        actions = [a for a in state['actions'] if a == 'heal' or a.startswith('attack ')]
        # Score threats relative to each stationary company, not the squad leader.
        return super().order(dict(state, actions=actions), unit, unit)


if __name__ == '__main__':
    run(Guard())
