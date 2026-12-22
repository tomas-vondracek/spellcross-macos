"""Tool-free Pi strategy calls from this game's public observations only."""

import json
from math import atan2, pi
from pathlib import Path
import subprocess

from .tactics import distance, position

SKILL = Path(__file__).resolve().parents[1] / '.agents/skills/spellcross-player/SKILL.md'
MODEL = 'sushi/nemochonk-flash-422b-a24b'
COMPASS = ('E', 'SE', 'S', 'SW', 'W', 'NW', 'N', 'NE')
HORIZON = 4


def parse_plan(text, markers):
    plan = json.loads(text)
    if (not isinstance(plan, dict) or set(plan) != {'heading', 'pace', 'focus', 'recover'} or
            plan['heading'] not in COMPASS + (('GOAL',) if markers else ()) or
            plan['pace'] not in ('guard', 'steady', 'dash') or plan['focus'] not in ('near', 'weak') or
            type(plan['recover']) is not bool):
        raise ValueError('invalid squad plan')
    return plan


def ask_pi(brief):
    # Explicitly opt into the local provider only. No project, session, tools,
    # inherited skills or other extensions. Pi expands the named skill itself.
    provider = Path.home() / '.pi/agent/extensions/local-openai-discovery.ts'
    command = ['pi', '--offline', '--no-extensions', '--no-mcp', '--no-tools', '--no-context-files',
               '--no-session', '--no-approve', '--no-prompt-templates', '--no-skills', '--skill', SKILL,
               '--model', MODEL, '--thinking', 'off', '--system-prompt',
               'You are a board game strategist. Output only the requested JSON object, no analysis.']
    if provider.is_file():
        command.extend(['-e', provider])
    prompt = '/skill:spellcross-player Squad briefing: ' + json.dumps(brief, ensure_ascii=False, separators=(',', ':'))
    reply = subprocess.run([*command, '-p', prompt], cwd='/', stdin=subprocess.DEVNULL,
                           capture_output=True, check=True, timeout=180)
    return parse_plan(reply.stdout, brief['goalCrosses'])


def sectors(state, origin):
    """For each heading show the farthest currently legal move and nearby terrain."""
    terrain = {(x, y): (height, kind) for x, y, _, height, kind in state['tiles']}
    result = {}
    for order in state['actions']:
        if not order.startswith('move '):
            continue
        x, y = map(int, order.split()[1:])
        angle = atan2((y - origin[1]) / 2, x - origin[0] + (origin[1] % 2 - y % 2) / 2)
        direction = COMPASS[round(angle * 4 / pi) % 8]
        if direction not in result or distance(origin, (x, y)) > distance(origin, result[direction]):
            result[direction] = [x, y, *terrain[x, y]]
    return result


class Commander:
    def __init__(self, log):
        self.log = log
        self.history = []
        self.plan = None
        self.turn = None

    def decide(self, state, announce=None):
        turn = state['turn']
        friends = [u for u in state['units'] if u['side'] == 'friendly']
        if not friends or self.turn == turn:
            return self.plan
        leader = next((u for u in friends if 'Alexander' in u['name']), friends[0])
        if self.plan and not leader['selected']:
            return self.plan
        self.turn = turn
        pos = position(leader)
        self.history.append([turn, *pos, leader['healthBar'], len(state['tiles'])])
        stuck = len(self.history) >= 3 and all(h[1:3] == list(pos) for h in self.history[-3:])
        if self.plan and turn < self.next_turn and not (stuck and turn >= self.next_turn - HORIZON + 2):
            return self.plan
        brief = dict(turn=turn, horizon=HORIZON, objective=state['objectives']['next'],
                     goalCrosses=state['markers'], units=state['units'],
                     historyTurnXYHealthExplored=self.history[-8:], previous=self.plan, stationary=stuck,
                     legalReachXYHeightTerrain=sectors(state, pos),
                     attacks=[a for a in state['actions'] if a.startswith('attack ')],
                     canHeal='heal' in state['actions'])
        if announce:
            announce('NemoChonk is choosing a plan…')
        print('NemoChonk deciding on turn', turn, flush=True)
        self.plan = ask_pi(brief)
        self.next_turn = turn + HORIZON
        print(json.dumps(dict(model=MODEL, briefing=brief, plan=self.plan), ensure_ascii=False),
              file=self.log, flush=True)
        print('Plan:', self.plan, flush=True)
        return self.plan
