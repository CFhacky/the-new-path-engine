"""Pinned racial traits that own executable resource cadence."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path


PINS = {
    "drow": "3afc652ddbfc6178c213054788b22771d44e1cbc938d32e0504301898dd7cd41",
}


@lru_cache(maxsize=1)
def records():
    rows = json.loads(Path(__file__).with_name("races_srd35.json").read_text(encoding="utf8"))
    if set(rows) != set(PINS):
        raise ValueError("changed racial source roster")
    for race, row in rows.items():
        digest = hashlib.sha256(row["text"].encode()).hexdigest()
        if digest != PINS[race]:
            raise ValueError("changed racial source " + race)
        if row["system"] != "D&D 3.5e" or not row["source"].startswith("https://"):
            raise ValueError("invalid racial source " + race)
        if not isinstance(row["abilities"], list) or not row["abilities"]:
            raise ValueError("missing racial abilities " + race)
    return rows


def daily_pool(race, ability):
    row = records()[race.casefold()]
    if ability not in row["abilities"]:
        raise ValueError("unsupported racial ability " + ability)
    return {
        "max": 1,
        "reset": "day",
        "reset_source": {
            "name": "Drow spell-like abilities once per day",
            "sha256": PINS[race.casefold()],
        },
    }
