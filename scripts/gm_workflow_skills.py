"""Load the active campaign skill and the routed specialists for a GM workflow."""

import hashlib


SURFACE_MASTER = "surface-campaign-master-gm"
SURFACE_ARCS = {"arik-north", "shivan-waterdeep"}

# The campaign master owns scene procedure, the fused resolver, and the choice
# of specialists. The support skills below implement the routes in its §5.
# An empty tuple means the master and session protocol already own the task.
WORKFLOW_SKILLS = {
    "encounter": (),
    "resume": (),
    "npc_scene": ("world-lore-reference", "world-texture-engine"),
    "investigation": ("hybrid-information-gathering",),
    "dispatch": (),
    "delegation": ("organizational-operations",),
    "downtime": ("world-texture-engine",),
    "logistics": ("organizational-operations", "world-texture-engine"),
    "treasury": ("empire-operations-engine",),
    "project": ("organizational-operations",),
    "ruling": (),
    "handoff": (),
}

# A specialty selects a complete route for the workflow. Veil work and personal
# inquiries, for example, use separate procedures and should not be combined.
SPECIALTY_SKILLS = {
    ("encounter", "prose"): ("military-fantasy-prose",),
    ("npc_scene", "prose"): ("world-lore-reference", "world-texture-engine", "military-fantasy-prose"),
    ("investigation", "intelligence"): ("hybrid-intelligence-ops",),
    ("dispatch", "intelligence"): ("hybrid-intelligence-ops",),
    ("delegation", "business"): ("empire-operations-engine", "organizational-operations"),
    ("delegation", "military"): ("organizational-operations", "hybrid-military-ops"),
    ("delegation", "intelligence"): ("organizational-operations", "hybrid-intelligence-ops"),
    ("downtime", "business"): ("empire-operations-engine", "world-texture-engine", "hybrid-business-ops",
                              "gurps-business-mechanics"),
    ("downtime", "construction"): ("empire-operations-engine", "world-texture-engine"),
    ("downtime", "crossing"): ("world-texture-engine",),
    ("downtime", "faction"): ("world-texture-engine",),
    ("downtime", "training"): ("world-texture-engine", "hybrid-downtime-training"),
    ("logistics", "military"): ("organizational-operations", "hybrid-military-ops", "world-texture-engine"),
    ("logistics", "transport"): ("organizational-operations", "world-texture-engine"),
    ("treasury", "business"): ("empire-operations-engine", "hybrid-business-ops", "gurps-business-mechanics"),
    ("treasury", "esamt"): ("esamt-financial-system",),
    ("project", "construction"): ("empire-operations-engine", "organizational-operations"),
    ("project", "research"): ("hybrid-research-invention",),
    ("project", "magic"): ("hybrid-magic-research",),
    ("ruling", "conversion"): ("hybrid-35e-conversion",),
}

# Paths must exist at the exact revision in the GM skill catalog. The pinned
# Vault master, for example, embeds fused combat in §3 of SKILL.md.
SPECIALTY_REFERENCES = {
    ("downtime", "business", "empire-operations-engine"): (
        "references/empire-turn.md", "references/neglect-mechanics.md",
    ),
    ("downtime", "construction", "empire-operations-engine"): (
        "references/empire-turn.md", "references/construction-sub-routine.md",
    ),
    ("downtime", "crossing", "world-texture-engine"): (
        "references/social-texture.md", "references/travel-communication.md",
    ),
    ("downtime", "faction", "world-texture-engine"): ("references/antagonist-advancement.md",),
    ("treasury", "esamt", "esamt-financial-system"): ("references/dashboard-template.md",),
    ("project", "construction", "empire-operations-engine"): ("references/construction-sub-routine.md",),
}
WORKFLOW_REFERENCES = {
    ("npc_scene", "world-texture-engine"): ("references/social-texture.md",),
    ("logistics", "world-texture-engine"): ("references/travel-communication.md",),
}


def load_workflow_skills(workflow, master, arc, options, load_skill):
    """Use the existing catalog loader to read a routed, ordered GM skill bundle."""
    result = {"complete": False, "skills": [], "errors": []}
    if not isinstance(workflow, str) or workflow not in WORKFLOW_SKILLS:
        result["errors"].append({"reason": "Unknown GM workflow"})
        return result
    if master != SURFACE_MASTER or not isinstance(arc, str) or arc not in SURFACE_ARCS:
        result["errors"].append({"reason": "This workflow requires an explicitly routed surface master and arc"})
        return result
    if options is not None and not isinstance(options, dict):
        result["errors"].append({"reason": "Workflow options must be an object"})
        return result

    specialty = (options or {}).get("specialty")
    specialists = WORKFLOW_SKILLS[workflow]
    if specialty is not None:
        if not isinstance(specialty, str) or (workflow, specialty) not in SPECIALTY_SKILLS:
            result["errors"].append({"reason": "Specialty is not registered for this workflow"})
            return result
        specialists = SPECIALTY_SKILLS[(workflow, specialty)]

    for name in ("campaign-dispatch", master, "campaign-session-protocol", *specialists):
        kwargs = {"skill": name}
        if name == master:
            kwargs["arc"] = arc
        references = SPECIALTY_REFERENCES.get((workflow, specialty, name),
                                             WORKFLOW_REFERENCES.get((workflow, name)))
        if references:
            kwargs["references"] = {name: list(references)}
        receipt = load_skill(**kwargs)
        result["skills"].append(receipt)
        files = receipt.get("files", []) if isinstance(receipt, dict) else []
        valid_files = bool(files) and all(
            isinstance(file, dict) and isinstance(file.get("content"), str) and file["content"].strip()
            and file.get("path") and file.get("url")
            and file.get("sha256") == hashlib.sha256(file["content"].encode()).hexdigest()
            for file in files
        )
        if not isinstance(receipt, dict) or not receipt.get("complete") or not valid_files:
            result["errors"].append({
                "skill": name,
                "reason": "The catalog did not return a complete verified file receipt",
                "errors": (receipt.get("errors") or receipt.get("error")) if isinstance(receipt, dict) else None,
            })
            return result

    result["complete"] = True
    return result
