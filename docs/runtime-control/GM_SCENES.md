# On-demand GM decisions

For a paid hire, see [Receipts for an accepted NPC service](GM_SERVICE_RECEIPTS.md). The existing local market procedure can compare a proposed receipt against what the player accepted.

For spoken evidence or a written statement a player can carry away, see [When a civilian gives evidence](GM_WITNESS.md). The tool checks the wording against that signer's dated evidence and names clauses it cannot support.

Use the existing GM stdio server. The same scene tool names with hyphens are CLI commands. The Rust executable evaluates decisions. A Python adapter owns the local SQLite journal and MCP transport.

## Start and verify

From the repository root, build the release binaries with `cargo build --release --locked --manifest-path native/Cargo.toml`. For MCP, install the Python `mcp` package and register `python` with arguments `["<absolute path>/scripts/gm_tools.py","serve"]` in the GM client. The CLI does not require the MCP package. The existing planning and Notion tools use the settings in [GM_TOOLS.md](GM_TOOLS.md). The scene tools work offline with local records.

`python scripts/gm_tools.py scene-tool-index` takes an empty JSON object on stdin. It lists all twelve triggers with synthetic input examples. For example, from PowerShell:

```powershell
'{}' | python scripts/gm_tools.py scene-tool-index
$area = Get-Content examples/gm_tools/wharf_area.json -Raw | ConvertFrom-Json
@{lane='test/days';subject='pier-4/shop-1';at=0;role='chandler';area=$area} |
  ConvertTo-Json -Depth 24 | python scripts/gm_tools.py engage-npc
```

Use a stable subject ID such as a shop slot, site key or encounter ID. Include universe, lane and clock in the lane key. Ticks in one lane must share one unit and origin. A staged clock discontinuity or another universe needs its own key. Substitute actual sourced facts and area material for the fixtures. The program never writes the fixtures into a live campaign. Configure `GM_SCENE_JOURNAL` to a persistent SQLite path shared by sessions using this local GM writer. The default is `~/.new-path/gm-scene.sqlite3`. `GM_SCENE_BIN` can select a built executable.

## An NPC from first contact to return

For places that recur, configure `GM_SCENE_AREAS` as the path to a JSON map of area keys. An entry such as `{"dock-ward":{"file":"areas/dock-ward.json"}}` loads a pack relative to that map. An entry with `notion_page` in place of `file` reads one complete structured pack from a registered Notion page using the GM server credential. The block URL is retained as its source. Pass `area_key` and `role` on first contact. An established person reloads from local memory even if the area source is offline. The included wharf is a demonstration, and is never chosen as a default for a real district.

1. Call `engage_npc(lane,subject,at,role,area)` when the player singles someone out. An established record wins. Otherwise the supplied area's role pools generate a stable name, activity, values and obligations, along with authored beliefs, limits, contacts and options. The same lane, slot, role and area material yield the same profile. To use an existing named character, record their sourced profile directly. A generation preview alone does not establish the person.
2. Pass the returned `proposed_event` to `remember_scene` when this becomes the person actually played. Use a stable event ID. Resubmit with the returned confirmation to save it. Changing any detail or intervening history invalidates the confirmation. Same-ID retries with identical content have no further effect.
3. Call `decide_npc` on a request, a genuine change of circumstances, or a need belonging to the NPC. Use trade, favor, or request. For a request outside the authored list, the GM can pass the player's words as the topic. Complete the deliberation below in the same turn and narrate only what the PC could perceive.
4. Record what actually happened. The NPC's observation records actor, domain, basis, observer, voluntary choice, cost and whether it helped. Distinguish firsthand, hearsay and inference. A belief can change when new evidence arrives. No actor inherits another person's memories. Sampling the future or previewing an option writes nothing.
5. End the decision after an offer, refusal or intended approach. Sending a runner, arrival, acceptance, payment and any later consequences each need their own evidence. The NPC does not run continuously. For an NPC who has a due delivery, the scene caller supplies the delivery event. No wall-clock scheduler is installed.

### Three supported decisions

| Input kind | Expected evidence | Output |
| --- | --- | --- |
| trade | buyer, good, quantity, cash or credit, dated inventory with stock / reserved / source. Optional witnessed signed guarantee by a known guarantor | uncommitted stock, personal credit, arrears, supplier inquiry and terms. A supplier inquiry never creates stock. A played invoice or payment is a separate event. |
| favor | open need, own resources, job, deadline and current routes keyed by contact with reachability / minutes / via | choose a feasible known contact. An NPC who values reciprocity can prioritize someone they personally saw take voluntary trouble in the same domain. A shorter deadline can change the choice. |
| request | concrete topic matching the person's authored options | exclude alternatives contradicted by the NPC's beliefs, mark missing evidence, compare the feasible actions by supported values and obligations. Ties stay open for a ruling. |
| request | any other topic | returns the person's private decision brief. The GM proposes plausible responses in a second call. The engine returns its assessment and supporting evidence. |

### An unanticipated request

The GM interprets what is being asked. Keep the first call's lane, subject, time and topic for the follow-up. Build the choices from this person's current work, beliefs, means, and obligations. Include a limited answer or a practical counteroffer when plausible. Each option names an action, its required facts and their basis, the exact profile motives it serves or conflicts with, and its cost to this person. Use the same standard of specificity and cost across options. Store a witnessed development separately after it occurs.

For example, the GM might offer to name a porter only if the NPC personally saw the porter change a tally. Use a separate option for repeating what somebody else reported, attributed as hearsay. If the NPC only saw a torn tag, the limited answer can describe that tag. A request from a PC supplies no evidence of who changed it.

For open requests the default decision convention excludes an action that breaks a listed obligation or lacks its required evidence. Each distinct supported motive adds one, each opposing value subtracts one, and cost subtracts zero, one or two for none, minor or substantial. An equal ranking remains visible to the GM. This weighting is a tool default. A binding campaign ruling or character sheet governs play. Reviewing alternatives never records an event.

The [wharf fixture](../../examples/gm_tools/wharf_area.json) includes an ordinary chandler and a yard porter. This is a structured decision model. It does not infer arbitrary biographies, local stock, or contacts from prose.

## DMG procedures and recall

`run_gm_procedure(procedure,lane,subject,at,facts)` evaluates the corresponding [example input](../../examples/gm_tools/scene_procedures.json). All twelve require a source. Results and the index are GM-only. For first contact, show only the relevant observer's entry in `views`. For divination and item discovery, disclose only the `player` result. Never forward a whole GM response as player narration.

| Procedure | How to use its output |
| --- | --- |
| first_contact | Supply physical cues for each observer and any outstanding checks. Keep pinpointing separate from identity. Set opening_rule to dmg35_surprise only when the core surprise procedure governs. Update the encounter roster with the resolved observations. |
| divination | Supply the declared effect, answering source, reach and ward rulings, and only the answer the effect permits. Missing evidence stays unknown. |
| exposure | Use local ticks, the first exposure boundary, interval, and half-open protection windows. Use the source's schedule for interrupted or cumulative exposure. Roll separately or supply the translated respiratory profile below. Remember a resolved check as an effect keyed by the returned key. Leaving the area stops future checks. |
| pursuit | Supply a current lead, elapsed ticks, and movement in consistent units during uninterrupted pursuit. Loss of contact opens a search with the last known position. Do not infer which branch the quarry took. |
| planar_arrival | For a forced crossing, use the existing roster displacement ruling. Entry and destination traits are evaluated separately. Only supplied traits and known return routes can be used. |
| unusual_action | Establish feasibility, intent, cause of uncertainty, rule, difficulty, failure stakes and retries before calling the roller. |
| site_feature | Distinguish discover, bypass, trigger, disable and reset. Confirm proposed events to preserve the keyed feature and per-observer discovery. A responder must have received the alarm and had time to arrive. |
| encounter_review | Prep flags a solo participant, numerical disadvantage and supplied resource depletion. Played review deduplicates award recommendations per encounter, objective and participant. Supply amounts from the adopted award rule. Commit canon awards with the established recorder, then retain the scene receipt. |
| item_conflict | Supply the ratified item triggers and actual disagreement, perception, tests and duration. Reuse any still-binding outcome. Compare Tempest's own Charisma/Ego procedure with an ordinary draw. |
| local_market | Supply current stock, commitments, dated supply leads and buyer funds. A solvent buyer and an available lot are independent conditions. |
| item_work | Reveal only clues and this holder's identifications. Review maker, funding, prerequisites, work and completion separately when commissioning. |
| social_advancement | Forward the concrete ask, risk and loyalties to the NPC decision or brief. Training checks apply only when adopted. Eligibility does not grant advancement. |

For respiratory hazards, use second ticks and supply `facts.respiratory` with
the compiled actor `card`, the `gear` label in that card, the exposure
`route`, `system` (`3.5e` or `GURPS`), and `target` (Fortitude DC or
effective HT before gear). In 3.5e supply the actor's Fortitude bonus as `base`.
Set `worn_from` and, if removed, `worn_until`. Use `prior_use_seconds` for
the same gear's accumulated use before this interval. The default quality is
`common`. `poor`, `good` and `best` apply only the changes in that source profile.

Give a rebreather's available `spares` before any replacements in this interval
and each played reload's start tick in `reload_starts`. The result gives the
protection windows, completion ticks, and remaining supply. Underwater, supply
`rated_depth` when the source specifies a depth limit.

For a played fight, call `fight.configure_rebreather` with the compiled report,
its worn gear label, system, quality, available spares, and air remaining in
seconds before building the roster. Declare the returned `Replace Canister`
action on the wearer's turn. A completed reload consumes one spare and
restores the source capacity. For exposure checks, use the actual start tick
from the encounter and the scene's worn interval.

The preview gives due check keys, bonuses, and reroll eligibility. For a played
check supply its `resolve_key`. Set `use_reroll: false` to decline a mask's retry.
Rolls are shown in `resolved_check.attempts`. Apply downstream hazard effects
using the source rule, then record the checked key to prevent replay.

Bionic respiratory systems use the same procedure. Use `respiratory_failure`
for failure of the wearer's breathing and `armour_air_failure` for failure
of the sealed suit's air. Deathwatch's source grade is `exceptional`. For
poor lungs on a skill check, call `noncombat.check` with
`bionic_lungs_quality="poor"` and declare `strenuous=True` where applicable.

For a Planescape elemental homunculus, add `facts.elemental_homunculus` to
the exposure procedure. Give the compiled `card` and its full `gear` label,
the hazard's `route` and `medium`, and `active_from` on the exposure clock.
Set `active_until` to the first tick when the item is no longer alive or in
use. Omit it when the observed use continues through the preview tick.
The Ash Breather selector `tr-homunculus-elemental-breather` protects
`route="breathing", medium="ash"` while held near the mouth. The fire Skin
selector `tr-homunculus-elemental-skin` protects
`route="elemental_damage", medium="fire"` while worn. These are wearer
exposure windows in either target system. Track damage to the Skin and any
outer armour with the encounter rules.

Played memory lives in the local journal. It has no authority to rewrite sources, read secrets into a civilian's head, post to Notion, spend resources or change XP. Promote campaign-level consequences through the existing change recorder. Run `python -m unittest discover -s tests -p "test_gm*.py" -v` for the integration suite, including a real MCP client restart when the SDK is installed.
