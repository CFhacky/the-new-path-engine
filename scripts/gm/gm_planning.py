"""Source-linked adventure, continuity, NPC and information planning. Read-only."""

import json
import os
import subprocess
from pathlib import Path


EXAMPLE = Path(__file__).resolve().parents[2] / "examples/gm_tools/candlekeep.json"


def material(model):
    if model is None or isinstance(model, (str, Path)):
        location = str(model) if model is not None else os.getenv("GM_TOOLS_PLANNING_MODEL")
        if location and location.startswith("https://"):
            from .gm_evidence import notion_id
            from .gm_notion import page_text
            from .gm_tools import notion_call

            identifier = notion_id(location)
            if not identifier:
                raise ValueError("The planning model URL must identify a Notion page")
            _, _, blocks, complete = page_text(notion_call, identifier)
            models = []
            for block in blocks:
                try:
                    value = json.loads(block["text"])
                except ValueError:
                    continue
                if isinstance(value, dict) and "sources" in value and "scope" in value:
                    models.append(value)
            if not complete or len(models) != 1:
                raise ValueError("The Notion planning page needs exactly one complete JSON model block")
            model = models[0]
        else:
            model = json.loads(Path(location or EXAMPLE).read_text(encoding="utf-8-sig"))
    if not isinstance(model, dict) or not model.get("scope") or not model.get("sources"):
        raise ValueError("A model needs a scope and a source map")
    return model


def citation(model, key):
    entry = model["sources"].get(key)
    if not isinstance(entry, dict) or not entry.get("url") or not entry.get("locator"):
        raise ValueError(f"Missing source and locator for {key}")
    return entry


def evidence(model, assumptions):
    known = {}
    for key, record in model.get("facts", {}).items():
        citation(model, record["source"])
        if (record["value"] is not None and type(record["value"]) is not bool) or record["status"] not in (
            "confirmed", "locked_prep", "proposed", "unknown"
        ):
            raise ValueError(f"Invalid fact {key}")
        # A fixed scene premise can be evaluated in prep. A proposal needs explicit adoption.
        known[key] = record["value"] if record["status"] in {"confirmed", "locked_prep"} else None
    for key, value in (assumptions or {}).items():
        if key not in known or type(value) is not bool:
            raise ValueError(f"Use a declared fact and a boolean for {key}")
        known[key] = value
    return known


def conditions(required, known):
    failed, missing = [], []
    for key, expected in required.items():
        if key not in known or type(expected) is not bool:
            raise ValueError(f"Unknown or invalid condition {key}")
        if known[key] is None:
            missing.append(key)
        elif known[key] != expected:
            failed.append(key)
    return sorted(failed), sorted(missing)


def native_plan(facts, scenes, completed):
    backend = os.getenv("GM_TOOLS_PLANNING_BACKEND", "auto")
    if backend not in {"auto", "rust", "python"}:
        raise ValueError("GM_TOOLS_PLANNING_BACKEND must be auto, rust or python")
    if backend == "python":
        return None
    override = os.getenv("GM_TOOLS_PLANNING_BIN")
    name = "gm-plan.exe" if os.name == "nt" else "gm-plan"
    executable = Path(override) if override else EXAMPLE.parents[2] / "native/target/release" / name
    if not executable.is_file():
        if override or backend == "rust":
            raise ValueError(f"Configured Rust planning executable is unavailable: {executable}")
        return None
    request = {"version": 1, "scope": "preview", "facts": facts, "scenes": scenes,
               "completed": sorted(completed)}
    reply = subprocess.run([str(executable.resolve())], input=json.dumps(request) + "\n", capture_output=True,
                           text=True, encoding="utf-8", timeout=20, check=True)
    data = json.loads(reply.stdout)
    if "error" in data:
        raise ValueError(data["error"])
    if data.get("version") != 1 or set(data["scenes"]) != set(scenes):
        raise ValueError("Unexpected Rust planning reply")
    return data["scenes"]


def check_adventure_branch(assumptions: dict | None = None, completed_scenes: list[str] | None = None,
                           model: dict | None = None, lane: str | None = None, location: str | None = None,
                           clock: dict | None = None, route_facts: dict | None = None,
                           source_reads: dict | None = None, gate_reviews: dict | None = None,
                           load_skills: bool = True) -> dict:
    """Route a destination using lane, location and clock, or evaluate an explicit authored planning model."""
    if any(x is not None for x in (lane, location, clock, route_facts, source_reads, gate_reviews)):
        from .gm_catalog import adventure_lane, route
        from .gm_tools import load_gm_skill, SURFACE_SKILL
        if any(x is not None for x in (model, assumptions, completed_scenes)):
            raise ValueError("Use route_facts for an indexed destination or supply a separate authored model")
        ans = route(lane, location, clock, route_facts, source_reads, gate_reviews)
        if "matches" in ans and load_skills:
            _, lane_family = adventure_lane(lane)
            selected = ans["next_skills"]
            if not selected and not ans["matches"] and lane_family in {"arik", "shivan"}:
                selected = ["world-texture-engine"]
            ans["skills_opened"] = {}
            for name in selected:
                if name == SURFACE_SKILL:
                    receipt = load_gm_skill(skill=name, arc="shivan-waterdeep" if lane_family == "shivan" else "arik-north")
                elif name == "empire-operations-engine":
                    from .gm_tools import TASK_REFERENCES
                    receipt = load_gm_skill(skill=name, references={name:list(TASK_REFERENCES[("domain",name)])})
                elif name == "world-texture-engine":
                    receipt = load_gm_skill(skill=name, references={name:["references/social-texture.md","references/travel-communication.md"]})
                else:
                    receipt = load_gm_skill(skill=name)
                ans["skills_opened"][name] = receipt
        return ans
    if model is None and assumptions is None and completed_scenes is None and not os.getenv("GM_TOOLS_PLANNING_MODEL"):
        bin_path = os.getenv("GM_TOOLS_PLANNING_BIN")
        if os.getenv("GM_TOOLS_PLANNING_BACKEND") == "rust" and bin_path and not Path(bin_path).is_file():
            raise ValueError(f"Configured Rust planning executable is unavailable: {bin_path}")
        return {"status":"destination_required","required":["lane","location","clock"],
                "hint":"Use an explicit model for a scenario-only preview."}
    model = material(model)
    facts = evidence(model, assumptions)
    scenes = model["scenes"]
    completed = set(completed_scenes or [])
    if completed - scenes.keys():
        raise ValueError("Unknown completed scene")
    results, visiting = {}, set()

    def inspect(key):
        if key in results:
            return results[key]
        if key in visiting or key not in scenes:
            raise ValueError(f"Missing scene or circular dependency at {key}")
        visiting.add(key)
        scene = scenes[key]
        failed, missing = conditions(scene.get("requires", {}), facts)
        parents = {parent: inspect(parent)["status"] for parent in scene.get("after", [])}
        if key in completed:
            status = "assumed_complete"
        elif failed or "blocked" in parents.values():
            status = "blocked"
        elif missing or "needs_evidence" in parents.values():
            status = "needs_evidence"
        elif any(value != "assumed_complete" for value in parents.values()):
            status = "reachable_after_predecessors"
        else:
            status = "available"
        visiting.remove(key)
        results[key] = {
            "status": status, "scene": scene["name"], "actors": scene.get("actors", []),
            "authorship": scene["status"], "source": citation(model, scene["source"]),
            "failed": failed, "unverified": missing, "predecessors": parents,
        }
        return results[key]

    native = native_plan(facts, scenes, completed)
    for key, scene in scenes.items():
        if native is None:
            inspect(key)
        else:
            results[key] = native[key] | {"scene": scene["name"], "actors": scene.get("actors", []),
                                          "authorship": scene["status"], "source": citation(model, scene["source"])}
    for key, row in results.items():
        if row["status"] == "blocked":
            row["alternatives"] = {other: results[other]["status"] for other in scenes[key].get("alternatives", [])}
            row["gm_decision"] = scenes[key].get("decision") if not any(
                value in {"available", "reachable_after_predecessors"} for value in row["alternatives"].values()
            ) else None
    return {"scope": model["scope"], "mode": "preview", "backend": "rust" if native is not None else "python",
            "assumptions": assumptions or {}, "scenes": results,
            "fact_sources": {key: record | {"citation": citation(model, record["source"])}
                             for key, record in model.get("facts", {}).items()}}


def check_continuity(entity: str, place: str, start: int, end: int, clock: str, lane: str,
                     custodian: str | None = None, model: dict | None = None,
                     assignment: str | None = None) -> dict:
    """Check a proposed use against dated commitments, custody, commissioning and travel."""
    model = material(model)
    if type(start) is not int or type(end) is not int or start >= end or not all((place, clock, lane, entity)):
        raise ValueError("Supply an entity, place, lane and a nonempty half-open interval on a named clock")
    rows = model.get("continuity", [])
    related = [row for row in rows if row["entity"].casefold() == entity.casefold()]
    conflicts, unknown, support = [], [], []
    custody = []
    for row in related:
        detail = {"record": row, "source": citation(model, row["source"])}
        if row["clock"] != clock or row.get("status") not in {"confirmed", "locked_prep"}:
            unknown.append(detail | {"reason": "Different clock or unconfirmed record"})
            continue
        kind = row["kind"]
        if kind == "commission":
            (conflicts if start < row["start"] else support).append(detail | {"reason": "Commissioning date"})
        elif kind == "custody" and row["start"] <= start:
            custody.append((row["start"], row, detail))
        elif kind == "custody" and start < row["start"] < end and custodian:
            (conflicts if custodian != row["holder"] else support).append(detail | {"reason": "Transfer during interval"})
        elif kind in {"assignment", "presence"}:
            a, b = row["start"], row["end"]
            if b <= a:
                raise ValueError("Invalid recorded interval")
            if start < b and a < end:
                if assignment and row.get("assignment") and row["assignment"] != assignment and row.get("exclusive", True):
                    conflicts.append(detail | {"reason": "Overlapping exclusive assignments"})
                else:
                    (support if row["place"] == place else conflicts).append(detail | {"reason": "Overlapping location"})
            elif row["place"] != place:
                origin, dest, gap = (row["place"], place, start-b) if b <= start else (place, row["place"], a-end)
                routes = [r for r in model.get("routes", []) if r["from"] == origin and r["to"] == dest
                          and r["clock"] == clock and r.get("status") in {"confirmed", "locked_prep"}]
                if not routes:
                    unknown.append(detail | {"reason": "No sourced travel time", "from": origin, "to": dest})
                else:
                    shortest = min(routes, key=lambda r: r["minimum"])
                    if shortest["minimum"] < 0:
                        raise ValueError("Invalid travel time")
                    if gap < shortest["minimum"]:
                        conflicts.append(detail | {"reason": "Insufficient travel time", "time_available": gap,
                                                   "minimum": shortest["minimum"], "route": citation(model, shortest["source"])})
    if custodian:
        latest = max((time for time, _, _ in custody), default=None)
        last = [(r, d) for time, r, d in custody if time == latest]
        if not last or len({r["holder"] for r, _ in last}) > 1 or any(
            r.get("end") is not None and r["end"] < end for r, _ in last
        ):
            unknown.append({"reason": "Current custody unresolved", "records": [d for _, d in last]})
        else:
            for r, detail in last:
                (support if r["holder"] == custodian else conflicts).append(detail | {"reason": "Latest recorded custody"})
    dated = [row for row in related if row["clock"] == clock and row.get("status") == "confirmed"
             and row["start"] <= start]
    latest = max((row["start"] for row in dated), default=None)
    return {"scope": model["scope"], "entity": entity, "lane": lane, "clock": clock,
            "last_confirmed": [row | {"citation": citation(model, row["source"])}
                               for row in dated if row["start"] == latest],
            "status": "conflict" if conflicts else ("unverified" if unknown or not related else "no_conflict_found"),
            "conflicts": conflicts, "unknown": unknown, "support": support,
            "coverage": "Only commitments and routes in the supplied source model"}


def npc_decision_brief(
    actor: str | None = None,
    assumptions: dict | None = None,
    model: dict | str | None = None,
    npc: str | None = None,
    name: str | None = None,
) -> dict:
    """Rank plausible moves against the actor's constraints, knowledge and available means."""
    actor = actor or npc or name
    if not actor:
        raise ValueError("Provide an actor name (actor, npc, or name)")
    model = material(model)
    actors = model["npcs"]
    if actor not in actors:
        return {"status": "no_profile", "available": list(actors)}
    profile = actors[actor]
    known = evidence(model, assumptions)
    # Beliefs may be false in the world. Evaluate them on the actor's own record.
    beliefs = {}
    for key, row in profile.get("beliefs", {}).items():
        citation(model, row["source"])
        beliefs[key] = row["value"]
    options = []
    for move in profile["moves"]:
        failed, missing = conditions(move.get("requires", {}), known)
        wrong, unlearned = conditions(move.get("believes", {}), beliefs)
        state = "blocked" if failed or wrong else ("conditional" if missing or unlearned else "available")
        options.append({"move": move["move"], "status": state, "priority": move["priority"],
                        "cost": move["cost"], "abandon_if": move["abandon_if"], "basis": move["basis"],
                        "failed": failed + wrong, "unverified": missing + unlearned,
                        "source": citation(model, move["source"])})
    options.sort(key=lambda move: move["priority"])
    return {"scope": model["scope"], "actor": actor, "mode": "GM proposal",
            "constraints": {key: value | {"citation": citation(model, value["source"])} if value else None
                            for key, value in profile["constraints"].items()},
            "beliefs": {key: row | {"citation": citation(model, row["source"])}
                        for key, row in profile.get("beliefs", {}).items()},
            "recommended": next((opt for opt in options if opt["status"] == "available"), None),
            "options": options}


def trace_information(fact: str, witnesses: list[str], at: int, clock: str,
                      assumptions: dict | None = None, horizon: int | None = None,
                      model: dict | None = None) -> dict:
    """Trace conditional reports, preserving each channel, earliest arrival and distortion."""
    model = material(model)
    if not fact.strip() or not witnesses or type(at) is not int or (horizon is not None and horizon < at):
        raise ValueError("Supply a fact, witnesses, and a valid time horizon")
    known = evidence(model, assumptions)
    frontier = [(who, at, [who], [], []) for who in dict.fromkeys(witnesses)]
    paths, waiting = [], []
    truncated = False
    while frontier:
        who, time, actors, chain, distortions = frontier.pop(0)
        for edge in model.get("channels", []):
            if edge["from"] != who or edge["to"] in actors or fact not in edge["facts"] and "*" not in edge["facts"]:
                continue
            failed, missing = conditions(edge.get("requires", {}), known)
            hop = {"from": who, "to": edge["to"], "channel": edge["channel"],
                   "source": citation(model, edge["source"])}
            if failed or missing or edge["clock"] != clock:
                waiting.append(hop | {"failed": failed, "unverified": missing,
                                      "clock_mismatch": edge["clock"] != clock, "path": actors})
                continue
            delay = edge.get("minimum_delay")
            if delay is not None and (type(delay) is not int or delay < 0):
                raise ValueError("Invalid transmission delay")
            arrival = None if time is None or delay is None else time + delay
            if horizon is not None and arrival is not None and arrival > horizon:
                waiting.append(hop | {"reason": "After horizon", "earliest": arrival})
                continue
            next_chain = chain + [hop]
            next_actors = actors + [edge["to"]]
            changes = distortions + ([edge["distortion"]] if edge.get("distortion") else [])
            paths.append({"recipient": edge["to"], "earliest_possible": arrival, "chain": next_chain,
                          "distortions": changes, "status": "possible_report", "actors": next_actors})
            if len(paths) >= 256:
                truncated = True
                break
            frontier.append((edge["to"], arrival, next_actors, next_chain, changes))
        if truncated:
            break
    return {"scope": model["scope"], "fact": fact, "witnesses_assumed": list(dict.fromkeys(witnesses)),
            "clock": clock, "possible_reports": paths, "waiting": waiting, "complete": not truncated}
