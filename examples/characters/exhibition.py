"""Generate optional rehearsal inputs beside a copy of the original two-card manifest."""

import argparse, json
from pathlib import Path
from copy import deepcopy


def configure(arik, rilvyr, mode):
    a, r = deepcopy(arik), deepcopy(rilvyr)
    for c in (a, r):
        c["scope"] = (
            "Proposed public exhibition / "
            + mode
            + ". Restricted preparations and reactions. No movement, identity decision or full magic."
        )
    a["save_context"] = {
        "spell_or_effect": {"ref": 5},
        "spell_or_sla": {"will": 2},
        "enchantment": {"will": 2},
    }
    a["resistance"] = {"electricity": "immune"}
    a["contests"] = {"disarmed": {"attention": 11, "defense": 31}}
    if mode in ("luck", "monk"):
        a["pools"]["luck"] = {"max": 1}
        a["contests"]["disarmed"]["reroll_pool"] = "luck"
    a["omitted"] = [
        "Other forms and equipment",
        "Dream and Pact options",
        "Other Luck uses",
        "Movement and control",
        "Additional riders",
        "Alternative reactions",
        "Social disclosure",
    ]
    a["notes"] = [
        "BAB 20 from mastery. Ordinary +31 and fallback +24 are rehearsal inputs before the active speed modifier. Dodge 10 is provisional. One renewable defensive ki token. Assume 60 turns of Haste. Fallback remains available voluntarily. No reacquisition or reveal. Both Wishes untouched."
    ]
    rules = a["abilities"]
    del rules["Greater Flurry"]
    for name in ("Ordinary", "Retaliate", "Sovereign slot"):
        rule = rules[name]
        rule["blocked_status"] = "disarmed"
        rule["effects"][0]["requires_limb"] = "Arm/Weapon Hand"
        backup = deepcopy(rule)
        del backup["blocked_status"]
        backup["effects"] = [dict(op="profile", accuracy=24, dice="1d10", bonus=4, critical=20)]
        if name == "Ordinary":
            rule["effects"][0]["paid_slot"] = "sovereign"
            backup["effects"][0].update(offsets="iterative", extra_slots=2, paid_slot="sovereign")
        rules["Monk " + name] = backup
    if mode == "monk":
        a["pools"].update(stun_daily={"max": 13}, stun_round={"max": 1, "reset": "round"})
        for name, rule in rules.items():
            if name.startswith("Monk "):
                rule["effects"][0]["declare"] = dict(
                    name="Stunning Fist",
                    cost={"stun_daily": 1, "stun_round": 1},
                    save="fort",
                    dc=24,
                    effects=[
                        dict(
                            op="mod",
                            target="other",
                            stat=stat,
                            value=value,
                            until="end",
                            group="stun." + stat,
                        )
                        for stat, value in (("skip", 1), ("ac", -2))
                    ],
                )
    a["policy"] = list(rules)
    if mode != "control":
        rr = r["abilities"]
        attempt = deepcopy(rr["Ordinary"])
        attempt["opening"] = dict(status="disarmed", dc=20, notice=12, contest=34, after_rounds=1)
        rr["Combat Familiarity"] = attempt
        r["policy"] = ["Combat Familiarity"] + [k for k in rr if k != "Combat Familiarity"]
        r["omitted"].remove("Combat Familiarity")
    return a, r


def write(folder, mode):
    source = json.loads((folder / "party.json").read_text())
    entries = source["characters"]
    cards = [
        json.loads((folder / item.get("overlay", item["sources"][0])).read_text())
        for item in entries
    ]
    outputs = {}
    for item, card in zip(entries, configure(*cards, mode)):
        name = item["id"] + "-" + mode + ".json"
        if "overlay" in item:
            item["overlay"] = name
        else:
            item["sources"][0] = name
        outputs[name] = card
    outputs["party-" + mode + ".json"] = source
    if any((folder / name).exists() for name in outputs):
        raise ValueError("use a fresh copy of the example directory")
    for name, data in outputs.items():
        (folder / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("mode", choices=["control", "hold", "luck", "monk"])
    args = p.parse_args()
    write(args.folder, args.mode)
