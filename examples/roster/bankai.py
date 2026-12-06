"""Continuous HP reconstruction for the corrected historical branch."""

import json, sys, gzip, base64
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import replay_journal as journal
from replay_journal import check
from verify_archived_fights import JOURNAL_SHA


def run(path):
    report = journal.replay(path)
    check(
        report["sha256"] == JOURNAL_SHA and not report["errors"], "corrected Bankai record required"
    )
    amounts = {e["id"]: e.get("amount") for e in report["events"]}
    raw = path.read_bytes()
    if path.suffix == ".b64":
        raw = gzip.decompress(base64.b64decode(raw))
    rows = list(map(json.loads, raw.splitlines()))
    recovery = next(x for x in rows if x["record_type"] == "recovered_original_receipt")
    rows.insert(
        next(i for i, x in enumerate(rows) if x["event_id"] == recovery["logical_order_before"]),
        recovery["original_result"],
    )
    hp = dict(Arik=270, Retsu=224)
    history = []
    ticks = set()
    # The journal combines some turns in one automatic receipt. Place the two clocks separately.
    arik = {
        "return-volley",
        "ready-pursuit",
        "cure-refund-pursuit",
        "transfer-and-return",
        "heal-and-return",
        "ready-and-aim",
        "refund-and-return",
        "pursuit-draw-return",
        "sphere-and-return",
        "return-and-two-transfers",
        "arik-sovereign-close",
        "arik-start",
        "readied-shunpo-defeats-sovereign-strike",
    }
    for row in rows:
        if row["record_type"] != "resolved":
            continue
        key = row["event_id"]
        d = row["declaration"]
        if d["kind"] == "strike":
            target = d["input"]["targets"][0]
            name = "Arik" if target["name"] == "Aspect" else target["name"]
            check(hp[name] == target["hp"], key + " incoming HP")
            hp[name] -= amounts[key]
        elif d["kind"] == "automatic":
            _, r, action = key.split("-", 2)
            n = int(r[1:])
            if n > 3 and (
                action.startswith("start")
                or action in ("retsu-air-walk", "retsu-start", "ruling-and-start")
            ):
                check(n not in ticks, "duplicate Bankai healing")
                ticks.add(n)
                hp["Retsu"] = min(295, hp["Retsu"] + 20)
            if action in arik:
                hp["Arik"] = min(270, hp["Arik"] + 5)
            if action in ("heal-pursue-return", "heal-and-return"):
                hp["Retsu"] = min(295, hp["Retsu"] + 150)
            if action in ("refund-and-return", "cure-refund-pursuit"):
                hp["Retsu"] = min(295, hp["Retsu"] + amounts[f"b-r{n}-cure-critical"])
            if action.startswith("hit") and action.endswith("-aggregate"):
                hp["Retsu"] -= amounts["b-r36-overflow" + action[3]]
            for name, value in hp.items():
                recorded = row["result"]["state_after"].get(name + "HP")
                check(
                    recorded is None or value == recorded,
                    f"{key} {name} computed {value}, archived {recorded}",
                )
        history.append(dict(id=key, **hp))
    check(ticks == set(range(4, 37)) and hp == dict(Arik=157, Retsu=-23), "endpoint")
    return dict(hp=hp, dice=report["counts"]["dice_faces"], events=history)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
