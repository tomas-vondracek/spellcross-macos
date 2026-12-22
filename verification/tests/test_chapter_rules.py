import copy
import unittest

from verification.chapter_rules import check_transfer


ZERO_FORCE = {"light": 0, "heavy": 0, "air": 0, "commanders": 0}


def chapter_3_fixtures():
    before = {
        "level_def": "temp/COMMON/LEVEL_03.DEF",
        "turn": 8,
        "owned_territories": [3],
        "resources": [{"remaining": 2, "total": 5}],
        "territories": [{"launches": 4}],
        "available_commanders": [7],
        "commander_generation": {"window_start_turn": 6, "generated_in_window": 2},
        "money": 100,
        "difficulty": 1,
        "game_mode": True,
        "research_state": {"progress": {"104": 3}},
        "player": {"rank": 2},
        "hierarchy": [{"slot": "battalion_1_unit_1", "unit_uid": 10}],
        "player_commanders": [{"uid": 8}],
        "statistics": {
            "level_alliance": {"light": 2, "heavy": 1, "air": 0, "commanders": 1},
            "level_enemy": {"light": 4, "heavy": 3, "air": 2, "commanders": 1},
            "missions_completed": 6,
        },
        "units": [
            {"uid": 10, "unit_id": 1, "temporary": False, "health": 80},
            {"uid": 11, "unit_id": 9, "temporary": True, "health": 40},
        ],
    }
    after = copy.deepcopy(before)
    after.update({
        "level_def": "temp/COMMON/LEVEL_04.DEF",
        "turn": 1,
        "owned_territories": [1, 2],
        "resources": [{"remaining": 5, "total": 5}],
        "territories": [{"launches": 0}],
        "available_commanders": [],
        "commander_generation": {"window_start_turn": 1, "generated_in_window": 0},
    })
    after["statistics"]["level_alliance"] = dict(ZERO_FORCE)
    after["statistics"]["level_enemy"] = dict(ZERO_FORCE)
    after["units"] = [copy.deepcopy(before["units"][0])] + [
        {"uid": uid, "unit_id": unit_id, "level": level, "temporary": True, "health": 100}
        for uid, (unit_id, level) in enumerate([(1, 3), (0, 4), (0, 4), (2, 2)], 20)
    ]
    return before, after


class ChapterRulesTest(unittest.TestCase):
    def test_valid_chapter_3_transfer(self):
        before, after = chapter_3_fixtures()
        self.assertIsNone(check_transfer(before, after))

    def test_invalid_transfers(self):
        cases = [
            ("wrong destination", lambda a: a.update(level_def="temp/COMMON/LEVEL_05.DEF")),
            ("stale resources", lambda a: a["resources"][0].update(remaining=4)),
            ("stale level losses", lambda a: a["statistics"]["level_enemy"].update(light=4)),
            ("duplicate UID", lambda a: a["units"][1].update(uid=10)),
            ("retired UID", lambda a: a["units"][1].update(uid=11)),
            ("formation loss", lambda a: a["hierarchy"].clear()),
            ("wrong experience level", lambda a: a["units"][1].update(level=1)),
            ("loss of permanent progress", lambda a: a["units"][0].update(health=79)),
        ]
        for name, mutate in cases:
            with self.subTest(name=name):
                before, after = chapter_3_fixtures()
                mutate(after)
                with self.assertRaises(ValueError):
                    check_transfer(before, after)


if __name__ == "__main__":
    unittest.main()
