"""Manual land deployment during a generated defence and an occupied-sector retry."""

import json

from . import army, resume
from .player import check_contacts, check_view
from .trace import require, snapshots as tactical_snapshots


def verify(exe, args, out, snapshots, check_strategy, placement, check_placement):
    slot = resume.saved_slot(out / "resume-attack/rest")
    for answer in ("yes", "no"):
        folder = out / ("generated-" + answer)
        orders = (
            "observe", "end_turn", answer, "company 1", "company 2",
            *placement, "finish", "confirm_retreat",
        )
        commands = ("\n".join(orders) + "\n").encode()
        rows = [json.loads(row) for row in resume.run(exe, args, folder, commands, slot)]
        require(len(rows) == 21, f"{answer}: expected 21 replies")
        check_placement(rows[5:19], placement)
        army.check_prompt(rows[1]["state"], "území 2")
        for i in (0, 1, 2, 3, 4, 19, 20):
            require(rows[i]["ok"] is True and (i == 0 or orders[i] in rows[i-1]["state"]["actions"]),
                    f"{answer}: unexpected order or rejection at {i}")

        saves = snapshots(folder)
        require(len(saves) == 6, f"{answer}: expected 6 saves")
        require(saves[0] == saves[1], f"{answer}: first two saves differ")
        for i, save in zip((0, 2, 3, 4, 20), saves[1:], strict=True):
            check_strategy(rows[i]["state"], save)
        army.check_force(saves[2], answer == "no")
        army.check_force(saves[-1], True)

        final = saves[-1]
        money = 120 if answer == "yes" else 100
        require(final["money"] == money and final["statistics"]["missions_failed"] == 1 and
                final["player"]["experience"] == 40 and rows[-1]["state"]["lastBattle"] == "defeat",
                f"{answer}: incorrect retreat result or rewards")
        require([u["uid"] for u in final["units"]] == [2, 3, 5] and final["units"] == [
            dict(u, cooldown=1, cooldown_reason=1) if u["uid"] in (2, 3) else u for u in saves[-2]["units"]
        ], f"{answer}: wrong survivors or cooldowns")

        view = rows[19]["state"]
        check_view(view, "M02_02")
        check_contacts(view, json.loads(resume.contacts(folder)))
        friends = [u for u in view["units"] if u["side"] == "friendly"]
        require(sorted((u["x"], u["y"], u["ap"]) for u in friends) == [(10, 18, 70), (10, 19, 56)] and
                all(u["retreatLoss"] is False for u in friends), f"{answer}: wrong deployment or retreat warning")

        lines = (folder / "scratch/replay.txt").read_text().splitlines()
        boundaries = [i for i, line in enumerate(lines) if line == "boundary=17857"]
        require(len(boundaries) == 2 and boundaries[0] == 2 and lines[1] == "resume=17857" and
                lines[-1] == "result=mission_end ticks=17857" and not any(line.startswith("tick=") for line in lines),
                f"{answer}: expected two synchronous boundaries at the resume tick")
        parts = (
            lines[boundaries[0] + 1:boundaries[1]],
            lines[boundaries[1] + 1:-1],
        )
        for part, pending in zip(parts, ("0", "1"), strict=True):
            snap, = tactical_snapshots(part)
            units = list(snap["units"].values())
            enemies = [u for u in units if u["enemy"] == "1"]
            friendly = [u for u in units if u["enemy"] == "0"]
            require(
                sorted(int(u["type"]) for u in enemies) == army.FORCE,
                f"{answer}: wrong tactical enemy force",
            )
            require(
                sorted(
                    (int(u["uid"]), int(u["type"]), int(u["x"]), int(u["y"]))
                    for u in friendly
                ) == [(2, 0, 10, 19), (3, 2, 10, 18)],
                f"{answer}: wrong tactical friendly units",
            )
            require(
                snap["state"]["mission_pending"] == pending and snap["state"]["mission_success"] == "0",
                f"{answer}: wrong mission_pending value",
            )
