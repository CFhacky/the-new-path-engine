"""GURPS 4e power modifiers (Basic Set: Characters pp. B101-B117) applied to attacks.

The Codex's ``terms_and_affixes`` rows for GURPS 4e are the Basic Set's
enhancements and limitations. A row converts when its modifier changes an
attack in the fight turn the way its entry says: gcs_gurps.apply_power_modifiers
holds the rules (Takes Extra Time, Increased Range, Reduced Range, Costs
Fatigue, Reduced Fatigue Cost, Takes Recharge, Unreliable, Melee Attack,
Armor Divisor: the attack's armor_divisor, abilities DR_BYPASS). A
sheet applies them to a GCS trait with an attack:

    "Fire Breath": {"gurps_trait": "Innate Attack (Burning)",
                    "params": {"level": 3, "attack": 5,
                               "modifiers": [{"name": "Takes Extra Time", "level": 1},
                                             {"name": "Costs Fatigue", "fp": 2}]}}

The receipt of each row is the sha256 of its recovered full text, committed in
codex_recovered_other's table (data/codex_recovered_other/rules.json); no book
text is committed here. The other modifiers keep the gap codex_recovered_other
records (gcs_gurps.POWER_MODIFIER_GAPS names what each would need).

    python scripts/importers/gurps_power_modifiers.py   # converted rows
"""

import sys
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import codex_recovered_other, gcs_gurps
else:  # pragma: no cover - script use
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
    import codex_recovered_other
    import gcs_gurps

NAME = "gurps_power_modifiers"
EDITION = "gurps4"
FAMILY = "terms_and_affixes"
# A sample use of each modifier, compiled on the GCS Basic Set Innate Attack
# (Burning) to prove the row runs.
SAMPLE_TRAIT = "Innate Attack (Burning)"
# Armor Divisor acts on DR, which the Burning attack's typed packet skips.
SAMPLE_TRAITS = {"Armor Divisor": "Innate Attack (Impaling)"}
SAMPLES = {
    "Takes Extra Time": dict(level=1),
    "Increased Range": dict(level=1),
    "Reduced Range": dict(level=1),
    "Costs Fatigue": dict(fp=1),
    "Reduced Fatigue Cost": dict(level=1),
    "Takes Recharge": dict(level=1),
    "Unreliable": dict(activation=11),
    "Melee Attack": dict(reach="C"),
    "Armor Divisor": dict(divisor=2),
}


def receipts(book, name):
    """sha256 receipts of the row's recovered text (one per duplicate row)."""
    found = codex_recovered_other.entries(FAMILY, book, name)
    return [e["sha256"] for _, e in found if e.get("edition") == EDITION and e.get("sha256")]


def sample(name):
    """The sample attack rule with this modifier applied."""
    mods = [dict(SAMPLES[name], name=name)]
    if name == "Reduced Fatigue Cost":
        mods.insert(0, dict(name="Costs Fatigue", fp=2))
    trait = SAMPLE_TRAITS.get(name, SAMPLE_TRAIT)
    rules, receipt = gcs_gurps.compile_trait(trait, level=1, attack=5, modifiers=mods)
    return rules, receipt


@lru_cache(maxsize=None)
def _converted(book, name):
    if name not in gcs_gurps.POWER_MODIFIERS or not receipts(book, name):
        return False
    sample(name)
    return True


def codex_converted(edition, family, book, name):
    return edition == EDITION and family == FAMILY and _converted(book, name)


def main():
    rows = sorted({(k.split("|", 2)[1], k.split("|", 2)[2].split("#")[0])
                   for k, e in codex_recovered_other.table_cache().items()
                   if k.startswith(FAMILY + "|") and e.get("edition") == EDITION})
    done = [(b, n) for b, n in rows if _converted(b, n)]
    for b, n in done:
        print(f"{n} ({b})")
    print(f"{len(done)} of {len(rows)} GURPS 4e power modifier rows converted")


if __name__ == "__main__":
    main()
