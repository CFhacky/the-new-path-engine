"""Ordered turns and resumable state for Talent Catalog 37ce821484b081d3ab92fb245a10f9a1.
The caller supplies decisions. No live session state is stored in the repository.
"""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import json
import random
import secrets

if __package__:
    from . import fused_round as combat, skill_check
else:
    import fused_round as combat
    import skill_check


def resolve_encounter(data, *, hooks=None):
    """One deterministic stream per turn. Resume by passing state, seed and offset."""
    seed = data.get("seed")
    if seed is None:
        seed = secrets.randbits(53)
    offset = data.get("offset", 0)
    roster = {}
    for item in data["state"]:
        unit = combat.Defender(**item)
        if unit.name in roster:
            raise ValueError("Duplicate participant: " + unit.name)
        roster[unit.name] = asdict(unit)
    events = []
    for index, turn in enumerate(data["turns"], offset):
        actor = turn["attacker"]["name"]
        names = turn["targets"]
        if not names or len(set(names)) != len(names) or actor in names:
            raise ValueError("Supply distinct targets separate from the actor")
        if "seed" in turn or "attacker_state" in turn:
            raise ValueError("Seed and participant state belong to the encounter")
        request = dict(turn, attacker_state=roster[actor],
                       targets=[roster[name] for name in names])
        rng = random.Random(f"{seed}/{index}")
        dice = []
        def roll(sides):
            value = rng.randint(1, sides)
            dice.append([sides, value])
            return value
        with ExitStack() as stack:
            stack.enter_context(combat.using_dice(roll))
            stack.enter_context(skill_check.using_dice(roll))
            event = combat.resolve_round(request, hooks=hooks)
        roster[actor] = event["attacker_state"]
        roster.update(event["defenders"])
        events.append(dict(event, index=index, dice=dice))
    return dict(seed=seed, offset=offset+len(events), state=list(roster.values()), events=events)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    with open(parser.parse_args().path, encoding="utf8") as source:
        print(json.dumps(resolve_encounter(json.load(source)), indent=2))
