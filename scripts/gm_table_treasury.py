"""Reconcile a sourced treasury without filing or paying anything."""

from .gm_table_evidence import (evidence_digest, integer, object_fields, require,
                                source_reference, text, validate_context)


RESERVES = ("pledged", "committed", "held")
FUNDS = ("free", *RESERVES)
TRANSFERS = {
    "pledge": {"free"},
    "commit": {"free", "pledged"},
    "hold": {"free", "committed"},
    "spend": {"free", "committed", "held"},
    "release": set(RESERVES),
    "credit": {"outside"},
}
DESTINATIONS = {"pledge": "pledged", "commit": "committed", "hold": "held"}


def _opening(raw):
    object_fields(raw, {"cash", "obligations", "source"})
    require(integer(raw["cash"]) and isinstance(raw["obligations"], dict), "invalid opening treasury")
    result = {}
    for key, balances in raw["obligations"].items():
        require(text(key), "opening obligation needs a stable ID")
        object_fields(balances, set(), RESERVES)
        require(all(integer(amount) for amount in balances.values()), "invalid opening obligation balance")
        result[key] = {bucket: balances.get(bucket, 0) for bucket in RESERVES}
    return raw["cash"], result


def _entries(rows, start, cutoff):
    require(isinstance(rows, list), "entries must be a list")
    by_id, positions, duplicates = {}, set(), set()
    for row in rows:
        object_fields(row, {"id", "at", "order", "kind", "from", "amount", "source"}, {"obligation"})
        key, at, order, kind, origin, amount = (row[name] for name in ("id", "at", "order", "kind", "from", "amount"))
        require(text(key) and integer(at) and integer(order) and integer(amount, 1), "invalid treasury entry ID, time, or amount")
        require(isinstance(kind, str) and kind in TRANSFERS and isinstance(origin, str) and origin in TRANSFERS[kind],
                "entry transfers from an inapplicable treasury bucket")
        uses_obligation = kind in DESTINATIONS or origin in RESERVES
        require((text(row.get("obligation")) if uses_obligation else "obligation" not in row),
                "supply one obligation ID for each reservation or disposition of a reservation")
        require(at > start, "the opening balance already covers entries at or before its tick")
        if at > cutoff:
            continue
        if key in by_id:
            require(by_id[key] == row, f"conflicting duplicate entry {key}")
            duplicates.add(key)
            continue
        require((at, order) not in positions, "entries at the same tick need distinct recorded order")
        positions.add((at, order))
        by_id[key] = row
    return sorted(by_id.values(), key=lambda row: (row["at"], row["order"])), sorted(duplicates)


def _totals(cash, obligations):
    reserved = {bucket: sum(row[bucket] for row in obligations.values()) for bucket in RESERVES}
    free = cash - reserved["committed"] - reserved["held"]
    return {**reserved, "cash_on_hand": cash, "available": max(free, 0), "shortfall": max(-free, 0)}


def _post(row, cash, obligations):
    kind, origin, amount = row["kind"], row["from"], row["amount"]
    if kind == "credit":
        return cash + amount
    if kind == "spend":
        allowed = cash if origin != "free" else _totals(cash, obligations)["available"]
        require(amount <= allowed, "the recorded payment exceeds cash available to its bucket")
    if "obligation" in row:
        balance = obligations.setdefault(row["obligation"], dict.fromkeys(RESERVES, 0))
        if origin in RESERVES:
            require(amount <= balance[origin], f"the obligation lacks {amount} in its {origin} balance")
            balance[origin] -= amount
        if kind in DESTINATIONS:
            balance[DESTINATIONS[kind]] += amount
    return cash - amount if kind == "spend" else cash


def audit_treasury_commitments(request: dict) -> dict:
    """Reconcile an account in one currency from its opening balance and ledger entries.

    Supply context, account, currency, clock, start, at, sources, opening and
    entries. Verified totals require coverage attesting the whole interval.
    Entries move an obligation between buckets, credit cash, or pay exactly once.
    """
    try:
        object_fields(request, {"context", "account", "currency", "clock", "start", "at",
                                "sources", "opening", "entries"}, {"coverage"})
        context = validate_context(request["context"])
        account, currency, clock = (request[name] for name in ("account", "currency", "clock"))
        start, at, sources = request["start"], request["at"], request["sources"]
        require(all(text(value) for value in (account, currency, clock)) and integer(start) and integer(at, start),
                "exact account, currency and ordered clock ticks required")
        cash, obligations = _opening(request["opening"])
        opening_source = source_reference(sources, request["opening"]["source"], context, require_context=True)
        entries, duplicates = _entries(request["entries"], start, at)
        evidence = [(row, source_reference(sources, row["source"], context, require_context=True)) for row in entries]
        result = {"context": context, "account": account, "currency": currency, "clock": clock,
                  "opening_tick": start, "as_of": at, "opening_source": opening_source,
                  "duplicate_entries": duplicates, "totals": None, "writes": 0}
        coverage = request.get("coverage")
        if coverage is not None:
            object_fields(coverage, {"account", "currency", "clock", "start", "through", "complete", "source"})
            ref = source_reference(sources, coverage["source"], context, require_context=True)
            require((coverage["account"], coverage["currency"], coverage["clock"]) == (account, currency, clock)
                    and integer(coverage["start"]) and integer(coverage["through"], coverage["start"])
                    and isinstance(coverage["complete"], bool), "coverage does not identify this ledger")
            if coverage["complete"] and coverage["start"] <= start and coverage["through"] >= at:
                result["coverage_source"] = ref
        if "coverage_source" not in result:
            result.update(status="unverified", reason="the full ledger interval is not attested",
                          recorded_entries=[row["id"] for row in entries])
        else:
            spent, credits, posted = 0, 0, []
            for row, receipt in evidence:
                try:
                    cash = _post(row, cash, obligations)
                except ValueError as exc:
                    result.update(status="needs_reconciliation", reason=str(exc), blocked_entry=row["id"],
                                  entry_source=receipt, entries=posted)
                    break
                spent += row["amount"] if row["kind"] == "spend" else 0
                credits += row["amount"] if row["kind"] == "credit" else 0
                posted.append({**row, "source": receipt})
            else:
                result.update(status="verified", totals={**_totals(cash, obligations), "spent_in_window": spent,
                                                           "credited_in_window": credits},
                              outstanding={key: balances for key, balances in sorted(obligations.items())
                                           if any(balances.values())}, entries=posted)
        return {**result, "receipt_sha256": evidence_digest(result)}
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_request", "reason": str(exc), "writes": 0}
