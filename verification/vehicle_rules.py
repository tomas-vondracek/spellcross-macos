"""Check both module slots independently of the combined tactical bonus."""

from .trace import require


def check_vehicle(states, saves):
    require(len(states) == 5 and len(saves) == 5, "exactly five states and saves")
    expected = [(11, 51, 0), (11, 36, 2), (11, 26, 2), (12, 26, 1), (13, 26, 0)]
    names = ["KTU3001", "Zesilněný pancíř"]
    modules = [('engine', 2, 15), ('armor', 6, 10)]
    for i, (state, save, (turn, money, cooldown)) in enumerate(zip(states, saves, expected)):
        require(state["turn"] == turn and state["money"] == money, f"state {i} turn/money")
        require(state["income"] == 0, f"state {i} income")
        company = state["companies"][4]
        require(company["name"] == "M113" and company["cooldown"] == cooldown, f"state {i} company")
        pending = names[:1] if i == 1 else names if i in (2, 3) else []
        installed = names if i == 4 else []
        require(company["pendingUpgrades"] == pending and company["installed"] == installed, f"state {i} upgrades")
        quotes = [q for q in company['options'] if q['order'].startswith('upgrade ')]
        available = [(names[0], 15), (names[1], 10)][i:] if i < 2 else []
        require(quotes == [dict(order=f'upgrade 5 {n}', target=name, cost=price, turns=2)
                           for n, (name, price) in enumerate(available, 1)], 'wrong vehicle upgrade quotes')
        actions = state["actions"]
        require(('cancel 5' in actions) == (i in (1, 2)), f"state {i} cancel legality")
        require(('company 5' in actions) == (i in (0, 4)), f"state {i} company legality")
        unit = save["units"][4]
        require(unit["uid"] == 18 and unit["unit_id"] == 18 and unit["cooldown"] == cooldown, f"save {i} unit")
        require(unit["cooldown_reason"] == (3 if pending else 0), f"save {i} cooldown reason")
        if i == 4:
            require(unit.get("upgrades") == [2, 6], "installed upgrade ids")
        else:
            require("upgrades" not in unit, f"save {i} upgrades must be absent")
        wanted = {}
        for slot, ident, cost in modules[:len(pending)]:
            for field, value in (("id", ident), ("turns", cooldown), ("cost", cost), ("cancelable", turn == 11)):
                wanted[f"pending_{slot}_{field}"] = value
        actual = {k: v for k, v in unit.items() if k.startswith("pending_")}
        require(actual == wanted, f"save {i} pending fields")
        require(all(type(v) is bool for k, v in actual.items() if k.endswith("_cancelable")), f"save {i} cancelable type")
