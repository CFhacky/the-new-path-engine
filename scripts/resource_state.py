"""Portable external resource balances for compiled character sheets."""

from copy import deepcopy


SCHEMA = "new-path-resource-state/v1"
ENCOUNTER_CADENCES = {"round", "turn", "encounter"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def definition(pool):
    return {key: deepcopy(value) for key, value in pool.items() if key != "current"}


def export(report, unit):
    """Export only balances whose reset is owned outside the encounter."""
    require(isinstance(report, dict) and report.get("ready"), "unresolved sheet")
    require(isinstance(unit, dict) and isinstance(unit.get("left"), dict), "invalid unit state")
    card = report["card"]
    pools = {}
    for name, spec in sorted(card.get("pools", {}).items()):
        if spec.get("reset", "manual") in ENCOUNTER_CADENCES:
            continue
        require(name in unit["left"], "missing live pool " + name)
        current = unit["left"][name]
        require(type(current) is int and 0 <= current <= spec["max"], "invalid live pool " + name)
        pools[name] = {**definition(spec), "current": current}
    return {"schema": SCHEMA, "actor": card["name"], "pools": pools}


def apply(card, snapshot):
    """Apply a checked balance snapshot to a source sheet before compilation."""
    require(isinstance(card, dict), "invalid source sheet")
    require(
        isinstance(snapshot, dict)
        and set(snapshot) == {"schema", "actor", "pools"}
        and snapshot["schema"] == SCHEMA
        and snapshot["actor"] == card.get("name")
        and isinstance(snapshot["pools"], dict),
        "invalid resource snapshot",
    )
    out = deepcopy(card)
    pools = out.setdefault("pools", {})
    for name, saved in snapshot["pools"].items():
        require(isinstance(saved, dict) and "current" in saved, "invalid saved pool " + name)
        expected = definition(saved)
        require(expected.get("reset", "manual") not in ENCOUNTER_CADENCES, "local pool exported")
        current = saved["current"]
        require(
            type(current) is int and type(expected.get("max")) is int and 0 <= current <= expected["max"],
            "invalid saved balance " + name,
        )
        if name in pools:
            require(definition(pools[name]) == expected, "changed pool definition " + name)
        else:
            pools[name] = expected
        pools[name]["current"] = current
    return out
