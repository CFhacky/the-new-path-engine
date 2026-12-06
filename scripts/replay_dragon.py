"""Run a trusted frozen dragon referee with New Path resolving its strikes."""

import sys, json
from pathlib import Path
from dataclasses import asdict
import fused_round as live


class Historical:
    natural_limits = defense_limits = defer_injury = fury = True
    favored = immune_base = False
    confirm = 0
    rating = None

    def before(self, x, target):
        return x

    def phase_miss(self):
        return False

    def damage(self, total, rolls):
        return total, rolls


def main(root):
    if not __debug__:
        raise RuntimeError("archive verification requires assertions")
    sys.path.insert(0, str(root.resolve()))
    import run_record, engine

    parent = engine.parent
    count = 0

    def packet(attacker, defender, strike, stance):
        nonlocal count
        ns = parent.namespace
        hooks = Historical()
        hooks.halve_defense = ns["HALVE_DEFENSE"]
        target = live.Defender(
            **{k: v for k, v in asdict(defender).items() if k in live.Defender.__dataclass_fields__}
        )

        def draw(n):
            return ns["roll_d20"]() if n == 20 else ns["roll_die"](n)

        with live.using_dice(draw):
            result = live.resolve_strike(attacker, target, strike, stance, hooks=hooks)
        defender.hp = target.hp
        result.pop("initial_d20", None)
        result.pop("confirm_modifier", None)
        result["critical_immune"] = target.critical_immune
        count += 1
        return result

    parent.packet_resolver = packet
    sys.argv = ["run_record.py", "replay"]
    run_record.main()
    if not count:
        raise ValueError("no shared strikes")
    print(json.dumps(dict(shared_strikes=count)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
