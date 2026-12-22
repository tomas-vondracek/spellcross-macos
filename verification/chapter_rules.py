"""Strict save-game invariants for original retail chapter transfers."""

from .trace import require


ZERO_FORCE = {"light": 0, "heavy": 0, "air": 0, "commanders": 0}
TRANSFERS = {
    # Starting sectors and (unit type, experience level) in authored order.
    3: ([1, 3], [(1, 1), (1, 1), (0, 1)]),
    4: ([1, 2], [(1, 3), (0, 4), (0, 4), (2, 2)]),
    5: ([1, 2, 3], [(1, 3), (0, 4)]),
    6: ([2], [(14, 4), (21, 4), (2, 6), (2, 6)]),
    7: ([2], [(10, 3), (2, 7), (2, 7), (20, 5)]),
    8: ([1], [(14, 7), (20, 7), (3, 7), (3, 7), (29, 8)]),
    9: ([1], []),
    10: ([1], []),
}
UNCHANGED_FIELDS = (
    "money", "difficulty", "game_mode", "research_state", "player",
    "hierarchy", "player_commanders",
)


def check_transfer(before, after):
    """Check a completed chapter N save against chapter N+1 after its intro."""
    source = next((n for n in range(2, 10)
                   if before["level_def"] == f"temp/COMMON/LEVEL_{n:02d}.DEF"), None)
    require(source is not None, "unsupported source chapter")
    destination = source + 1
    owned, introduced_ids = TRANSFERS[destination]

    require(after["level_def"] == f"temp/COMMON/LEVEL_{destination:02d}.DEF",
            "wrong destination level_def")
    require(after["turn"] == 1, "destination turn is not 1")
    require(after["owned_territories"] == owned, "wrong owned territories")
    require(after["resources"] and all(r["remaining"] == r["total"] for r in after["resources"]),
            "resources are not fresh")
    require(after["territories"] and all(t["launches"] == 0 for t in after["territories"]),
            "territory launch counter was not reset")
    require(after["available_commanders"] == [], "available commanders carried over")
    require(after["commander_generation"] ==
            {"window_start_turn": 1, "generated_in_window": 0},
            "commander generation was not reset")

    for field in UNCHANGED_FIELDS:
        require(after[field] == before[field], f"{field} changed during transfer")

    expected_statistics = dict(before["statistics"])
    expected_statistics["level_alliance"] = ZERO_FORCE
    expected_statistics["level_enemy"] = ZERO_FORCE
    require(after["statistics"] == expected_statistics,
            "statistics changed beyond level force resets")

    survivors = [u for u in before["units"] if not u["temporary"]]
    old_temporary_uids = {u["uid"] for u in before["units"] if u["temporary"]}
    before_uids = {u["uid"] for u in before["units"]}
    after_units = after["units"]
    introduced = after_units[len(survivors):]

    require(len(after_units) == len(survivors) + len(introduced_ids) and
            after_units[:len(survivors)] == survivors,
            "non-temporary units did not survive exactly in order")
    require(not old_temporary_uids.intersection(u["uid"] for u in after_units),
            "an old temporary unit survived")
    require([(u["unit_id"], u["level"]) for u in introduced] == introduced_ids and
            all(u["temporary"] and u["health"] == 100 for u in introduced),
            "wrong introductory temporary companies")
    after_uids = [u["uid"] for u in after_units]
    require(all(type(uid) is int and uid > 0 for uid in after_uids) and
            len(after_uids) == len(set(after_uids)) and
            all(u["uid"] not in before_uids for u in introduced),
            "unit UIDs are not unique and fresh")
