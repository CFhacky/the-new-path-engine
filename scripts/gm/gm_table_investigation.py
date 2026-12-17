"""Track competing explanations and source-backed access to evidence."""

from .gm_table_evidence import (evidence_digest, integer, object_fields, require,
                                source_reference, text, unique_text_list, validate_context)


BASES = {"observation", "document", "report", "inference"}
EFFECTS = {"supports", "undermines", "context_only"}


def _index(rows, required, optional=()):
    require(isinstance(rows, list), "investigation rows must be a list")
    by_id = {}
    for row in rows:
        object_fields(row, required, optional)
        key = row["id"]
        require(text(key), "investigation rows need a stable ID")
        require(key not in by_id or row == by_id[key], f"conflicting investigation row {key}")
        by_id[key] = row
    return by_id


def _access(raw, viewer, clock, established, at, context, sources):
    require(isinstance(raw, list), "access receipts must be a list")
    received = []
    for row in raw:
        object_fields(row, {"actor", "at", "clock", "source"})
        require(text(row["actor"]) and integer(row["at"]) and row["clock"] == clock,
                "access receipts need an actor and tick on the board clock")
        if row["actor"] == viewer and established <= row["at"] <= at:
            ref = source_reference(sources, row["source"], context, require_context=True)
            received.append((row["at"], ref["id"]))
    return min(received) if received else None


def _evaluate(hypothesis, links):
    supporting, opposing, context_only = [], [], []
    destinations = {"supports": supporting, "undermines": opposing, "context_only": context_only}
    for link in links:
        destinations[link["effect"]].append(link["id"])
    if supporting and opposing:
        status = "mixed_evidence"
    elif supporting or opposing:
        status = "support_only" if supporting else "counterevidence_only"
    else:
        status = "unassessed"
    return {"hypothesis": hypothesis, "status": status, "supports": supporting,
            "undermines": opposing, "context_only": context_only,
            "independent_origin_ids": sorted({link["origin"] for link in links})}


def _build_board(request, context, at):
    evidence = _index(request["evidence"], {"id", "statement", "basis", "origin", "at", "source"},
                      {"access", "informant"})
    hypotheses = _index(request["hypotheses"], {"id", "statement", "source"}, {"access"})
    links = _index(request["links"], {"id", "evidence", "hypothesis", "effect", "reason", "source"}, {"access"})
    leads = _index(request.get("discriminators", []), {"id", "statement", "hypotheses", "source"}, {"access"})
    clock, viewer, sources = request["clock"], request["viewer"], request["sources"]
    gm = {"hypotheses": [], "evidence": [], "links": [], "discriminators": []}
    visible = {key: {} for key in gm}
    player = {key: [] for key in gm}

    def add(kind, entry, fields):
        ref = source_reference(sources, entry["source"], context, require_context=True)
        gm[kind].append({key: entry[key] for key in fields} | {"source": ref})
        access = _access(entry.get("access", []), viewer, clock, entry.get("at", 0), at, context, sources)
        if access:
            visible[kind][entry["id"]] = access[0]
            player[kind].append({key: entry[key] for key in fields} | {"known_at": access[0]})

    for hypothesis in hypotheses.values():
        require(text(hypothesis["statement"]), "each hypothesis needs exact wording")
        add("hypotheses", hypothesis, ("id", "statement"))
    for item in evidence.values():
        basis = item["basis"]
        require(text(item["statement"]) and text(item["origin"]) and integer(item["at"])
                and isinstance(basis, str) and basis in BASES, "invalid evidence basis, origin, text or clock tick")
        require(text(item.get("informant")) if basis == "report" else "informant" not in item,
                "reported evidence requires an informant")
        if item["at"] <= at:
            fields = ("id", "statement", "basis", "origin", "at")
            add("evidence", item, (*fields, "informant") if basis == "report" else fields)
    for link in links.values():
        proof, theory, effect = link["evidence"], link["hypothesis"], link["effect"]
        require(text(proof) and proof in evidence and text(theory) and theory in hypotheses
                and isinstance(effect, str) and effect in EFFECTS and text(link["reason"]),
                "each link must cite a supplied hypothesis, evidence and assessment rationale")
        if evidence[proof]["at"] <= at:
            add("links", {**link, "origin": evidence[proof]["origin"]},
                ("id", "evidence", "hypothesis", "effect", "reason", "origin"))
    for lead in leads.values():
        choices = lead["hypotheses"]
        require(text(lead["statement"]) and unique_text_list(choices) and len(choices) >= 2
                and all(key in hypotheses for key in choices), "a test must distinguish at least two supplied hypotheses")
        add("discriminators", lead, ("id", "statement", "hypotheses"))

    player["links"] = [link | {"known_at": max(link["known_at"], visible["evidence"][link["evidence"]],
                                            visible["hypotheses"][link["hypothesis"]])}
                       for link in player["links"] if link["evidence"] in visible["evidence"]
                       and link["hypothesis"] in visible["hypotheses"]]
    player["discriminators"] = [lead | {"known_at": max(lead["known_at"], *(visible["hypotheses"][key]
                                                                          for key in lead["hypotheses"]))}
                                for lead in player["discriminators"]
                                if set(lead["hypotheses"]) <= visible["hypotheses"].keys()]
    for board in (gm, player):
        by_hypothesis = {row["id"]: [] for row in board["hypotheses"]}
        for link in board["links"]:
            by_hypothesis[link["hypothesis"]].append(link)
        board["assessment"] = [_evaluate(key, related) for key, related in by_hypothesis.items()]
    return gm, player


def build_investigation_evidence_board(request: dict) -> dict:
    """Return supplied explanations, evidence for and against them, and separating tests.

    Supply context, clock, at, viewer, sources, hypotheses, evidence and links.
    Discriminators are sourced optional tests. Player-view rows require separate
    receipts of access, and reports stay attributed to their recorded informant.
    """
    try:
        object_fields(request, {"context", "clock", "at", "viewer", "sources", "hypotheses", "evidence", "links"},
                      {"discriminators"})
        context = validate_context(request["context"])
        at = request["at"]
        require(text(request["clock"]) and text(request["viewer"]) and integer(at),
                "investigation needs a named clock, viewpoint and as-of tick")
        gm, player = _build_board(request, context, at)
        result = {"status": "assembled", "context": context, "clock": request["clock"], "as_of": at,
                  "viewer": request["viewer"], "gm_board": gm, "player_board": player, "writes": 0}
        return {**result, "receipt_sha256": evidence_digest(result)}
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_request", "reason": str(exc), "writes": 0}
