"""Historical fragments only. Minimal cards expose exactly what each excerpt needs.

Each fragment runs on the kernel turn by default (``kernel_bridge.default_step``),
failing closed without a kernel executable and raising
``kernel_bridge.Unsupported`` where the kernel does not cover the fragment.
``--python`` (``step=roster.step``) is the explicit rollback to the Python
roster resolver.
"""

from pathlib import Path
import argparse, sys, json

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import roster, abilities, sheets, kernel_bridge


def card(name, hp, maximum=None, **extra):
    raw = dict(
        name=name,
        system="35",
        reviewed=True,
        scope="Historical excerpt only",
        hp=hp,
        max_hp=maximum or hp,
        ac=10,
        dr=0,
        defense=0,
        bab=0,
        initiative=0,
        abilities={"wait": dict(time="main", effects=[dict(op="heal", value=0)])},
    )
    raw.update(extra)
    return abilities.validate(sheets.compile_sheet(raw))


def volley(step=None):
    effects = [
        dict(
            op="profile",
            ranged=True,
            max_range=160,
            accuracy=b,
            deceptive=-8,
            dice="8d6",
            bonus=11,
            riders=[dict(kind="electricity", value="6d6")],
        )
        for b in (22, 20, 20)
    ]
    reports = [
        card("Arik", 270),
        card("Retsu", 211, 295, ac=22, dodge=12),
        card("Aspect", 270, abilities={"Arsenal": dict(time="main", effects=effects)}),
    ]
    # Relative coordinates preserve the recorded five-foot step and final distance.
    actors = [
        dict(id="Arik", team="shared", position=[5, 0, 0]),
        dict(id="Retsu", team="opposition", position=[10, 0, 0]),
        dict(id="Aspect", team="shared", position=[0, 0, 0], speed=5, shared_hp="Arik"),
    ]
    state = roster.start(reports, actors, 0, True)
    state.update(
        order=[0, 1, 2],
        index=26,
        tape=json.loads(Path(__file__).with_name("round9.json").read_text()),
    )
    final, log = (step or kernel_bridge.default_step)(
        state, dict(move=[0, 5, 0], target="Retsu", main="Arsenal"))
    hits = [e["damage_dealt"] for e in log["events"] if "damage_dealt" in e]
    hp = [u["native"]["hp"] for u in final["units"]]
    if hits != [62, 98, 53] or hp != [270, -2, 270] or final["cursor"] != len(state["tape"]):
        raise ValueError("retained volley mismatch")
    return dict(
        excerpt="Independent Retsu rehearsal, round nine",
        dice=final["cursor"],
        damage=hits,
        hp=hp,
        log=log,
    )


def withdrawal(step=None):
    origin = [1.4151353070226982, 508.3111705492873, 50.80068676914135]
    dest = [1.4151353070226982, 608.3111705492872, 50.80068676914135]
    people = [
        dict(id="Arik", team="Arik", position=[0, 0, 0]),
        dict(id="Force", team="Force", position=[0, 0, 0]),
        dict(id="Arauthator", team="Arauthator", arrival=7, position=origin, fly=100, exit=dest),
    ]
    state = roster.start(
        [card("Arik", 196), card("Force", 1, 877), card("Arauthator", 313)], people, 0, True
    )
    state.update(order=[0, 1, 2], index=38)
    state["units"][1]["native"]["hp"] = -12
    final, log = (step or kernel_bridge.default_step)(state, dict(move=dest, exit=True))
    if final["escaped"] != ["Arauthator"] or final["winner"] != "Arik":
        raise ValueError("withdrawal mismatch")
    return dict(
        excerpt="Intervention, final paid flight after fog",
        escaped=final["escaped"],
        remaining_team=final["winner"],
        log=log,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--python", action="store_true",
                   help="rollback: run the Python roster resolver instead of the kernel turn")
    args = p.parse_args(argv)
    if args.python:
        fragments = [volley(roster.step), withdrawal(roster.step)]
    else:
        with kernel_bridge.session("replay"):
            fragments = [volley(), withdrawal()]
    print(json.dumps(fragments, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
