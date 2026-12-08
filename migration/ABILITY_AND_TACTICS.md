# Arik and Rilvyr — qualification, decisions and limits

These are unplayed tests of the level-20 surface fixture and proposed opponent. The carrier is a separate conditional configuration. No campaign resources, Wishes, grants or outcomes change.

## What the experiments support

Keep the original ordered policy as the default. The alternatives make decisions inspectable and let the DM express different priorities. Neither consistently improves the acting character's win rate. Never select a policy because it manufactures the desired disarm.

Each cell gives Arik wins in 250 measured bouts. Rilvyr won the remainder. Each column reuses the same starting seeds across rows. Decisions can change the subsequent dice consumed.

| Actors using adaptive choices | First policy, seeds 0–249 | First policy, seeds 5000–5249 | Cautious policy, seeds 5000–5249 |
|---|---:|---:|---:|
| Neither |111|137|137|
| Arik |109|136|138|
| Rilvyr |123|145|136|
| Both |121|136|135|

These policy experiments predate the explicit draw/stow, non-movement opportunity and Immortal Essence corrections. The current Phase 4 regression is 164 Arik wins and 86 Rilvyr wins on seeds 5000–5249; Immortal Essence fired 125 times. Death Throes now has a sourced executable spatial contract, but the pit lacks an approved save category, DC and target binding, so its explicit omission fired 86 times without changing outcomes. [The generated decision audit](DECISIONS_IN_PLAY.md) predates those survival additions. No optional policy comparison was run while character compilation remains incomplete.

The first experiment exposed a cost to Rilvyr's stance changes. With only Rilvyr adaptive he entered Punishing 176 times and lost 12 more bouts than under fixed choices. Several decisions changed together, so the experiment cannot assign every reversal to the stance. The second policy waits for a turn without incoming attacks before pressing. It also makes Arik less willing to spend a main action healing under pressure. I chose those changes before testing seeds 5000–5249. On those seeds, changing both actors to the cautious policy reversed ten outcomes, four in Arik's favour and six in Rilvyr's. That difference is too small to justify a new default.

The open and bound comparisons each gave Arik 250 wins in all four first-policy configurations. Those scenarios start with different capabilities available. They do not establish an unconditional probability of victory.

## What happened inside the cautious fights

Rilvyr checked for an opening 216 times. He recognized 142 opportunities, made 76 disarm contests and completed 36 disarms. One encounter can supply at most one recognition attempt under this proposed rule.

Arik made 1,225 Dodge rolls and succeeded 587 times. He parried 752 of 857 times. His 1,822 additional Flurry attacks dealt damage 229 times. These counts exclude ordinary attacks.

Of 1,181 Stunning Fist declarations, 1,084 never reached a save. Rilvyr saved 91 times and suffered six applications. An application can overlap an existing impairment. The generated audit records the current failure paths without treating these hypothetical bouts as campaign events.

See [the per-ability audit](DECISIONS_IN_PLAY.md), including zero-use options. See [first trials](tactical_results.jsonl) and [independent comparison](tactical_holdout.jsonl) for the aggregate machine-readable evidence.

## Reproduce from the repository root

    python migration/tactical_trials.py --count 250
    python migration/tactical_trials.py --count 250 --start 5000 --modes measured --revision 2
    python migration/tactical_trials.py --count 250 --start 5000 --modes measured --revision 1
    python migration/tactical_trials.py --trace 5026 --modes measured --revision 2
    python migration/decision_audit.py

In a roster manifest, set adaptive to a list of actor IDs, tactics_revision to 1 or 2, and trace_choices to true. Leave adaptive absent to retain ordered choices. A trace records candidates, the first exclusion per rejected option, the preferred choice and the actual resolution separately. A Ready interrupt can prevent a preferred action. Manual restrictions are scenario policy. Private inspection results and referee traces must stay out of player narration.

The controller considers its own condition, recent pressure, resources, observed immunity and information gained by inspection. It ranks available actions and uses sheet order for ties. It does not search future turns. The pit movement driver supports the simple arena and qualifying shadow movement. It is unsuitable for general hidden-opponent pursuit. Explicit GM declarations remain available.

## Independent choices audit

    python migration/independent_choices.py --count 24 --start 5000

This runs both actors adaptive (revision 2) with the choice trace on. For each actor it reports the plans the pit driver supplied, legal and refused options with their reasons, declined options, overrides of sheet order, distinct choice sequences and choices that rely on observed information. It follows each preferred choice to the ability that resolved it, counts Rilvyr's opening opportunities and their effect on Arik's form and next decision, and checks each Wall of Blades replacement against the guarded attack. Use `--gap 40` to include the approach, where the driver supplies routes only. Use `--school` to compare preparations. [The tests](../tests/test_independent_choices.py) pin the findings recorded in the checklist. The audit changes no sheet, policy or rule.

## Per-fighter policy settings

The owner's 7 December 2026 rulings ([recorded here](GM_RULINGS_REQUIRED.md#milestone-6-policy-inputs-7-december-2026)) add three per-fighter settings to the fight setup. `roster` reads them from the request, and `pit.setup` and `pit.fight` take them as keywords:

* `caution`: maps an actor ID to 0 (neutral) or -1 (slightly lower). At -1 the cautious ranking drops the guard it takes only because the opponent has not yet been seen idle.
* `skill`: maps every actor ID to `novice` (sheet order), `middle` (revision 1) or `veteran` (revision 2). It writes `adaptive` and a per-actor `tactics_revision`. `tactics_revision` also accepts a mapping of actor IDs directly.
* `familiar`: maps an actor ID to the opponents it already knows. It pre-fills what an inspection would have revealed.

The ruled setup (`owner_settings.RULED`) is both fighters veteran, Rilvyr at -1 and no familiarity. Absent settings leave play unchanged. The kernel refuses `caution` and per-actor tiers until they are ported.

    python migration/owner_settings.py --count 24 --start 5000

This runs each pre-registered comparison on the same seeds with one setting changed. For each seed it reports the first differing decision with both runs' reasons, and each side's win rate with a 95% Wilson interval. [The tests](../tests/test_owner_settings.py) pin them.

## Import and qualification

The source adapters are reusable in the Engine. Use the [first release guide](EXECUTABLE_TRANSCRIPTIONS.md) for the original recipe format.

* The SRD audit has 110 exact feat records with bundled text. Set audit_feats to the relevant acquired names including supporting feats. It checks current attributes, BAB and named dependencies transitively. Unrecognized clauses and missing records require review. The list is an acquisition claim supplied by the sheet. Passing this check does not grant an executable effect or prove historical qualification. Class exceptions must use their specific grant path. Precise Shot’s four-point effect is executable for declared profiles. By owner ruling (7 December 2026) it binds to Arik’s Eldritch Blast; Lightning Arsenal fires into melee at −4 without it.
* The pit checks 18 Arik and 15 Rilvyr feat qualifications. Monk bonus grants for Stunning Fist and Deflect Arrows use separate rules. Improved Unarmed Strike and Improved Grapple now suppress only their explicitly declared opportunity triggers. Quivering Palm remains unavailable at Monk 11 without a separate grant.
* Set training to a chronological list like [Rilvyr's proposed ledger](../examples/characters/rilvyr-training.json). The supported progression is Fighter first, then Warblade 1–8. It checks initiator level, discipline support, first stance, acquisition limits, exchanges and preparation membership. Missing history leaves explicit grants unverified. At Warblade 8 Rilvyr exchanges Sapphire Nightmare Blade and retains four Diamond Mind sources against three required for Quicksilver Motion. His final pool has seven manoeuvres, two stances and four prepared slots.
* Set passive_feats to a map such as {"Improved Initiative":"included","Iron Will":"add"}. Included preserves a precomputed total. Add requires supplied base totals. The adapter reads 15 paired skill bonuses, three save feats and Improved Initiative from the pinned SRD wording. Missing or ambiguous totals stop conversion. This changes d20 totals only. GURPS CP and native defenses remain separate.
* A field spell uses the same explicit ability syntax, for example {"transcription":"Silence","params":{"level":11}}. The roster attaches spatial effects when loading compiled sheets. A field needs the roster environment. The five supported SRD entries are Silence, Darkness, Dancing Lights, Faerie Fire and Pass without Trace. Spell receipts record text hashes and duration. These are scoped effects.
* Resource pools now distinguish an executable cadence from its evidence. `round` and `turn` reset in combat; a sourced `day` cadence must be restored by external campaign state and never refills inside an encounter. The [resource audit](RESOURCE_RESETS.md) records six verified Arik clocks, three declared but unproven clocks, twelve unresolved Arik pools and three verified Rilvyr racial clocks. No cadence is inferred from a pool name.
* [Equipment-transition provenance](EQUIPMENT_TRANSITIONS.md) now separates possession from action timing. Narrow Measure and Tempest ownership bind to dated character-page claims; their draw and stow costs bind independently to the bundled Quick Draw and PH action records. Live transition events retain both receipts. Same-item grip/form changes still pay no item action.
* Deliberate drop is an explicit sourced free action, not a controller preference. The roster leaves the held item on the actor's square, blocks all forms sharing it and uses the existing provoking retrieval path to recover it.

## Character coverage

[Arik's dated sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) and [Tempest](https://app.notion.com/p/2fbe821484b081c68673f5d9c16da7c2) govern the selected campaign interpretation.

Arik gains executable inspection, explicit projectile deflection, poison immunity for tagged effects, targeted Pale Rebuke, shared Luck for saves or disarm, a ranged touch Blast, verbal Pact Command halt, field magic and timed flight grants. The Node pays Patient Defense. Rebuke uses Reflex 16, range 60 and caster level 2. Stunning Fist derives DC 24 or conditional DC 26. Quick Draw waives an explicitly tagged draw action and leaves stowing costs intact. Combat Reflexes supplies eight opportunities per round at Dexterity 24 and remains separate from hybrid active-defense reactions. The worn Dimensional Anchor Pendant blocks forced planar relocation, permits voluntary self-transit and admits only its explicit Dark Prince Mass Teleport bypass. The separate Mask of Varn overlay source-binds worn Charisma 22 while preserving the carried Charisma 20 default. Immortal Essence and Death Throes now execute in source order; Death Throes remains unavailable in any scene lacking an explicit save category, DC and target list. Movement and several sourced action triggers are live; Arik’s unclassified power activations are not inferred. The original reaction, equipment, Dream and form paths remain available within their scenario limits.

Rilvyr can change stances as a swift action. Leaving Pearl clears its accumulated bonus. Punishing applies its AC cost and additional physical packet on eligible ordinary profiles. Recovery excludes stance changes and prepared actions. Surge removes one supported ongoing group. Quicksilver pays for movement through the roster. Combat Reflexes gives him the same eight-opportunity movement budget at Dexterity 24. His three racial spell-like abilities have separate source-bound once-per-day pools; campaign state owns their cross-encounter restoration. Iron Will and Arik's Improved Initiative are already included.

## Remaining boundaries

* Rilvyr's progression, CP reconstruction and equipment remain proposed. The pit assumes Undercommon comprehension, living participants and racial caster level 20. See [conditional defenses](DATED_SHEETS.md) for designation and class modifiers. Equipment contingencies and social choices remain incomplete. The racial cadence receipt establishes uses per day only; it does not approve the proposed wider build.
* The pit treats wing activation as a standard action pending confirmation. Clear vertical landings use an explicit scenario policy. Deflection requires an explicitly eligible projectile, awareness and a free hand. Only the Monk form asserts that hand by default. Luck does not yet cover every possible roll. Equipment timing covers tagged own-turn draws and stows. Opportunity attacks cover movement, withdrawal, a generic Tumble check, standing, dropped-item recovery, sheathing, declared pure unarmed and grapple-start actions, declared ranged attacks and Rilvyr’s sourced drow spell-like abilities. Neither sheet currently binds a Tumble total. Mixed Kicks and Talons, Lightning Arsenal, Eldritch Blast and other Arik power categories remain unclassified rather than inferred. Deliberate drops and other provoking actions remain incomplete.
* Darkness and light use stationary areas. Silence is a stationary point effect. Faerie Fire handles a selected visible subject. Pass without Trace records the tracking state. Moving light sources, full dispelling, area targeting, investigations and tracking contests need additional resolution. Shadow Arts darkness retains the earlier 110-round scenario duration. Blind-Fight covers the implemented melee concealment check.
* Planar relocation records only actor plane and position. Plane-specific terrain, portals, planar traits, return routes, cross-plane senses and non-planar teleport protections remain open. The pendant supplies no inferred radius, action, caster level or spell equivalent.
* The Mask overlay changes the raw Charisma score and verifies its +1 d20 modifier delta. Precomputed totals without declared Charisma dependencies remain unchanged; there is no inferred don/doff action or exact worn slot.
* Reflection handles tagged single-target charm, fear or command modifiers once, consuming a reaction. Command implements halt only. Protection from Evil, other command choices, full invisibility and concentration, magic investigation, summons, Aspect autonomy, artifact exceptions and strategic natural-language powers remain incomplete.
* Tempest confirms the trained Will 22 fear cone and ally exclusion. The retrieved text does not specify the exact HD-gap bands or complete duration table. Those outcomes remain unassigned. Name the Truth and Planar Override require scene-specific adjudication. Later Evening’s Edge installations stay in their own dated branch.
* The engine can resolve additional manual choices that neither automatic policy pursues. There is no claim of complete autonomous character coverage. The separate fourth-edition D&D and Pathfinder compilations remain unverified.

## Phase 4 mixed routines

Arik can declare Power Attack on the classified opening kicks of Kicks and Talons and leave later swings at zero. A positive exchange on an unclassified direct profile now excludes that routine before selection. A manual request identifies the effect and swing. The preview shares iterative expansion with execution, skips ranged profiles and unavailable limbs, and counts a shared paid slot only while its pool lasts. It consumes no rolls or resources.

The live regression exercises rejection and successful execution into the later profiles. A second test checks shared slots and ranged exclusion. This supplies no missing category or new character grant. The preview assumes uninterrupted direct effects and current resources. Conditional follow-ups and intervening state changes still require runtime checks. Next, inspect those paths and preserve declaration alignment when a profile ends early.

## Phase 4 movement checks

The [3.5 Tumble rule](https://www.d20srd.org/srd/skills/tumble.htm) and the repository PH p.85 table govern half-speed avoidance. At each supplied departure point, the roster checks each eligible opponent once per move, starting at DC 15 and adding two per subsequent opponent. A success protects against that opponent alone. A failure permits the ordinary opportunity response. An unthreatened departure consumes no check.

Use `tumble_order` with actor IDs to choose between simultaneous threats. Listed IDs take priority within a tie. Remaining ties follow encounter iteration order. Each event records opponent, departure, die, total, DC and result. Earlier single-check tapes may diverge.

The three-actor regression uses synthetic skill totals. Seed 8 avoids Second and gives Rilvyr the sole opportunity. Seed 54 checks repeated exposure and later entry. The synthetic examples are independent of the dated Arik +14 binding. Supply waypoints at threatened departures. See the crossing and passage rules below.

### Speed and surfaces

Set both `tumble` and `accelerated_tumble` to true to move up to full speed with a −10 check penalty. This uses the same [3.5 skill entry](https://www.d20srd.org/srd/skills/tumble.htm). The engine retains its existing full-round action cost pending reconciliation with the SRD normal-movement wording.

Destination zone tags `lightly_obstructed`, `severely_obstructed`, `lightly_slippery`, `severely_slippery` and `sloped` use the existing PH table. Events show the applied modifiers separately from the speed penalty. For overlapping tags the implementation takes the greater severity within a family and adds different families. This combination policy is a simulation assumption. A segment intersecting `deep_bog` rejects tumbling. The general `rough` travel tag alone supplies no skill modifier.

Give a waypoint for each relevant surface and threatened departure. Tests cover crossing a bog between endpoints, overlapping tags, moving past a surface, the full-speed cap and a live check on ice.

### Threats crossed between waypoints

A segment starting and ending outside a stationary opponent's reach can cross the entire threatened region. The resolver now finds the exit from the existing three-dimensional reach sphere. It checks opponents in exit order, applies tie priority at equal exits and evaluates visibility and local surface at the crossing. A tangent alone does not count. Withdrawal protects the starting departure only. Ordinary movement and Tumble share the same geometry.

The live interruption fixture starts Rilvyr at 1 HP. His declared destination is 25 feet along the route. The opportunity resolves at 19 feet and incapacitates him there. The final position stays at 19. A separate two-opponent test verifies local slope and check order.

This extends the existing waypoint departure model. It does not model moving threat centers during the same segment, or continuous Ready triggers. Explicit waypoints still matter for those movement boundaries.

### Passage through an occupied enemy space

An actor may declare `occupied_half: [2.5, 2.5, 2.5]` in feet for a centered five-foot box. Use actual scene dimensions. Omission preserves point movement. Reach remains independent. No fixture acquires an assumed size.

For a stationary declared enemy box the mover's center must pass through its interior to trigger the [occupied-space Tumble rule](https://www.d20srd.org/srd/skills/tumble.htm). A tangent does not enter. Passage replaces ordinary avoidance against that enemy and uses DC 25, plus two per earlier opponent checked and applicable surface modifiers. Failure stops at the entry boundary, spends movement and offers the blocker its ordinary opportunity if eligible. Success permits continuation. A depleted response budget does not waive the passage check.

Tests cover entry at 12.5 feet, both outcomes, boundary contact, illegal endpoints and a DC 27 second opponent. This model assumes stationary boxes and a point mover. It rejects repeated entry, overlapping starts and ordinary passage without Tumble. Allied occupancy, alternate passage permissions, moving blockers and finite mover dimensions remain open.

### Perfect Parry and an active Power Attack exchange

The guard applies its +4 AC before the incoming attack resolves. When that attack misses, the resolver checks the riposte against the remaining Power Attack declaration. If a positive exchange reaches an unclassified profile, the log records the skipped reply and the declaration stays available. A zero exchange allows the ordinary reply. A classified reply uses the normal exchange. The engine assigns no category to Arik's Sovereign Talons from this change.

A successful Trip also keeps its prone result if a positive exchange blocks the conditional follow-up. A movement opportunity with an unsupported exchange is skipped before it spends the opportunity budget. Neither path consumes the exchange for a skipped attack. The audit still reports unclassified profiles separately.
