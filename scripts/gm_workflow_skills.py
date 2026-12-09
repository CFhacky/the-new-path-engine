"""Load the active campaign skill and the routed specialists for a GM workflow."""

import re

from .gm_catalog import norm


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

COMBAT_REFERENCE = "references/continuation-discipline.md"
HOSTED_REFERENCES = {
    "compare_combat_parity": {"run-source-backed-combat": (COMBAT_REFERENCE,)},
    "inspect_adventure_itinerary": {"world-texture-engine": ("references/travel-communication.md",)},
}
HOSTED_INTELLIGENCE_INSPECTIONS = {
    "inspect_attribution", "preview_debrief_delivery", "replay_npc_belief_corrections",
}
HOSTED_SKILL_SCOPE = {
    "campaign-dispatch": "campaign_selection",
    SURFACE_MASTER: "active_arc_procedure",
    "campaign-session-protocol": "session_close_reference",
}


def load_workflow_skills(workflow, master, arc, options, load_skill):
    """Use the existing catalog loader to read a routed, ordered GM skill bundle."""
    return _load_bundle(workflow, master, arc, options, load_skill)


def load_hosted_inspection_skills(inspection, workflow, master, arc, load_skill, request=None):
    """Open the exact applicable pinned procedures for a read-only inspection.

    The selected operation controls the base bundle. An explicit specialty in
    the original wording can refine it. The bundle guides evidence inspection
    without authorizing any skill's turn, reroll, or session-close actions.
    """
    wording = norm(request) if isinstance(request, str) else ""
    extras = HOSTED_REFERENCES.get(inspection, {})
    options = {}
    if inspection == "inspect_ability_bindings":
        translation = re.search(r"\b(?:out of combat|outside (?:of )?combat|"
                                r"(?:3 5e|gurps) (?:to|into) (?:3 5e|gurps))\b", wording)
        exact_turn = re.search(r"\b(?:active combat|current encounter|current turn|combat replay|"
                               r"recorded dice|fused (?:round|resolver)|turn budget)\b", wording)
        if translation and not exact_turn:
            extras = {"hybrid-35e-conversion": ()}
        else:
            extras = {"run-source-backed-combat": (COMBAT_REFERENCE,)}
    elif inspection == "inspect_advancement" and re.search(r"\b(?:training|study hours|apprenticeship)\b", wording):
        extras = {"hybrid-downtime-training": ()}
    elif inspection == "inspect_expedition_site" and re.search(r"\b(?:dungeon|cleared rooms?)\b", wording):
        extras = {"dungeon-crawl-engine": ()}
    elif (inspection in HOSTED_INTELLIGENCE_INSPECTIONS
          and re.search(r"\b(?:veils? (?:operation|operatives?|intelligence|network|briefing)|"
                        r"counter ?intelligence)\b", wording)):
        options = {"specialty": "intelligence"}
    elif (inspection in {"inspect_npc_substitutions", "inspect_atlas_geometry"}
          and re.search(r"\b(?:(?:military|garrison|legion) (?:watch|duty|deployment|logistics))\b", wording)):
        options = {"specialty": "military"}
    return _load_bundle(workflow, master, arc, options, load_skill, extras=extras)


def _load_bundle(workflow, master, arc, options, load_skill, *, extras=None):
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

    extra_references = extras or {}
    package_names = ("campaign-dispatch", master, "campaign-session-protocol", *specialists, *extra_references)
    for name in dict.fromkeys(package_names):
        kwargs = {"skill": name}
        if name == master:
            kwargs["arc"] = arc
        references = SPECIALTY_REFERENCES.get((workflow, specialty, name),
                                             WORKFLOW_REFERENCES.get((workflow, name), ()))
        references = dict.fromkeys((*references, *extra_references.get(name, ())))
        if references:
            kwargs["references"] = {name: list(references)}
        receipt = load_skill(**kwargs)
        if extras is not None and isinstance(receipt, dict):
            receipt = receipt | {"skill_scope": HOSTED_SKILL_SCOPE.get(name, "inspection_reference")}
        result["skills"].append(receipt)
        if not isinstance(receipt, dict) or not receipt.get("complete") or not receipt.get("files"):
            result["errors"].append({
                "skill": name,
                "reason": "The catalog did not return a complete verified file receipt",
                "errors": (receipt.get("errors") or receipt.get("error")) if isinstance(receipt, dict) else None,
            })
            return result

    result["complete"] = True
    return result
