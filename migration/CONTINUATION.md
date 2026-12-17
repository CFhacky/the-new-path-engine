# New Path Engine continuing work

The [original milestone checklist](MILESTONE_CHECKLIST.md) records the acceptance gate. The active gate is Milestone 3 and Phase 4.

Follow [phase status](STATUS.md) and [original acceptance criteria](ROADMAP.md) first. Earlier next-step notes below are historical. Update phase status on every pass.

## Phase 4 Arik inventory reconciliation

The linked item pages were read against the dated level-20 sheet. The Dodecahedron is added to `arik.json` with two receipts. `souls` is bound to "Dream Knowledge (3 souls/day)" in `arik-reset-sources.json`. The XP cup, the forward-branch glove core and the conflicting older pages are recorded in [CARRIED_ITEMS.md](CARRIED_ITEMS.md#linked-page-reconciliation-7-december-2026). The Phase 4 items still open need owner rulings, now listed in the ruling register. Next is the Retsu portability work.

## Phase 6 independent controls

[CONTROL_FIXTURES.md](CONTROL_FIXTURES.md) adds the ordinary, caster and summon controls. The roster gains Summon Monster I: a `summon` operation, `summoned_by` actors and expiry that settles the winner. Arik's linked-page scan found items to reconcile next: the Dodecahedron in the Cloak pocket, the cup state, Tempest's 54 souls, and the glove core at 26/26, which is dated on the forward equipment branch rather than the level-20 lane. Next is that reconciliation, then the Retsu and dragon replays without their historical controllers.

## Phase 4 Arik per-ability coverage

[ARIK_ABILITIES.md](ARIK_ABILITIES.md) is generated from `REGISTRY` in `tests/test_arik_abilities_live.py`. Run `python scripts/arik_ability_table.py --write` after changing it. All 67 compiled rules have a legal case, which asserts the effect and pools spent, and a rejected case, which asserts the reason and unchanged state. The form families are generated per form. `Completeness` fails on any unregistered rule or stale table. No resolver change was needed.

Findings:
- Shadow Arts and the Darkness invocation compile without a use limit, so their rejection is the general turn suppression.
- `Turn.fire` does not itself enforce whose turn a `main` or reaction window belongs to; the roster step does.

The 4e and Pathfinder search is recorded in [SOURCES.md](SOURCES.md). Next are Arik's equipment receipts.

## Phase 4 Arik resource cadences

Fourteen Arik pools now carry SHA-256 receipts of exact claims from the dated level-20 Notion page ([arik-reset-sources.json](../examples/characters/arik-reset-sources.json)). The schema gains an encounter-local `encounter` cadence. `surface.bind_resets` attaches the table and fails on a conflicting declaration. The `souls` stock is the only open pool. Outcomes are unchanged: 164–86 on seeds 5000–5249, and the preparation audit is identical. Next is the Arik per-ability legal and rejected table.

## Phase 4 repertoire live coverage

[RILVYR_REPERTOIRE.md](RILVYR_REPERTOIRE.md) links a legal and a rejected live case to each of Rilvyr's nine compiled repertoire entries. The new cases are in `tests/test_rilvyr_repertoire_live.py`. The existing pit-card tests cover Surge, Quicksilver and the stance swaps. A rejected `fire` no longer leaves `manual: False` in the open window. Punishing's interaction with Insightful damage is in the ruling register. Next is Arik's per-ability completeness table.

## Phase 4 repertoire compilation

The archived repertoire patch was applied to main 2ebccbd and finished in PR 89. The native validator needed explicit map types to fix the E0282 failure. A ledger entry without a source record now reports `no source record for <name>` instead of a bare `KeyError`. Compile with `python scripts/characters.py compile examples/characters/rilvyr.json examples/characters/rilvyr-native.json examples/characters/rilvyr-training.json examples/characters/rilvyr-preparation.json -o rilvyr.ready.json`. The preparation audit is unchanged from main. The committed report had been stale since PRs 85–88 and has been regenerated. Next link a legal and a rejected live test to each compiled maneuver and stance, then continue the Arik grant and item audit.

## Phase 4 restraint and equipment loss

The proposed pit chooses a restrained strike after both swords become unavailable. A deliberate lethal strike remains available. The restraint fixture routes base damage and Fury to the nonlethal total and leaves damage riders on their own track. This choice is a simulation assumption. The Rust kernel and Python reference apply the combat registry’s positive-HP stagger and unconsciousness thresholds. A knockout on an opportunity stops movement and leaves lethal triggers untouched. Rebuild and run `python migration/compare_pits.py native/target/debug/new-path-kernel --count 10 --weapon-disarm` for both controlled knockouts and the paired bouts. Next compile the complete proposed preparation ledger through the shared import path.

## Earlier Phase 4 restraint implementation

The Rust ability availability transition rejects spent or cooling-down actions, insufficient balances and recovery reaction shortages in the existing order. Activation through the live resolver commits all declared pool debits, prepared expenditure and cooldown expiry using the same backend. Both implementations test the exact cooldown and resource boundaries, including rejection without a partial debit. The Rust backend now resolves disarm from the two recorded faces, weapon grips, size difference, accuracy, locked grip and feat, and applies mixed injury packets atomically. Python still orchestrates eligibility and chooses actions. The shared strike resolver accepts explicit base and Fury damage modes and retains separate lethal riders after damage reduction. The controlled strike regression exercises both Fury modes. Neither mode establishes a campaign ruling. Continue in the same implementation PR with roster health thresholds, turn restrictions, opportunity eligibility and dated pit restraint tests. Keep the checklist item open until the whole sequence passes.

## Rilvyr unarmed fallback

The opt-in dated pit accepts a declared lethal unarmed strike in the empty equipment state. The proposed character has BAB +20, Strength modifier +5 and Improved Unarmed Strike. The [3.5e combat action rules](https://www.d20srd.org/srd/combat/actionsInCombat.htm#unarmedAttacks) supply the Medium 1d3 base and the feat’s lethal option. The resolver uses Dodge 12 and verifies pickup while both weapons are on the ground. A full bout starting from empty checks that the reserve draw is selected without attempting the primary-only disarm on subsequent turns. No native unarmed Parry value is sourced. Nonlethal accounting, opportunistic strikes and automatic fallback selection are open.

## Rilvyr reserve transition

The opt-in pit now draws the proposed reserve with a move and tests the standard attack and restored parry profile. Next verify the unarmed fallback and its eligibility when neither sword is available.

## Dated pit weapon disarm

The opt-in measured fixture attempts one general disarm against Arik’s visible equipped weapon. It keeps the prior policy and the Combat Familiarity opening separate. Next bind Rilvyr’s reserve equipment after primary loss and verify timing and lost-weapon defenses. See OPPORTUNITY_ATTACKS.md for the command.

## General armed disarm

The scoped resolver now tests Rilvyr’s feat separately from Combat Familiarity. Dated weapon and tactical bindings on the pit sheets remain the next acceptance item. See MILESTONE_CHECKLIST.md and OPPORTUNITY_ATTACKS.md.

## Milestone 3 acceptance checklist

Rilvyr’s Iron Heart Surge now selects one active eligible effect, rejects absent or disallowed groups, and verifies bonus expiry. The original acceptance checklist is linked from STATUS.md. Next audit Rilvyr’s general Improved Disarm mechanics independently from Combat Familiarity.

## Quicksilver equipment recovery

Quicksilver Motion can spend its extra move on pickup. This preserves the ordinary opportunity before equipment changes and leaves the full attack available. Next expose the legal Iron Heart Surge purge group choice and recheck the actual effect boundary.

## Existing weapon counter and stance

Wall of Blades now respects tracked weapon availability and Dexterity denial. Pearl of Black Doubt recognizes melee reach and keeps its distinct dodge modifier. The measured 250-bout audit remains 164 scoped Arik outcomes and 86 pending lethal resolutions. Next audit the original Codex timing and effect limits of the remaining metadata-backed maneuvers, especially Iron Heart Surge and Quicksilver Motion.

## Original Codex dodge and Concentration damage

Zephyr Dance joins the direct binding list. Insightful Strike and Greater Insightful Strike preserve their authored replacement damage under ordinary buffs. Next audit the remaining historical counter mappings against the existing source. Do not assign additional maneuvers to Rilvyr or Arik without sheet authority.

## Existing Codex weapon strikes

Emerald Razor and three Nightmare Blades share the existing weapon profiles, Concentration checks, preparation and strike resolution. Their four source hashes match the original Windows Codex. Next compare the older Insightful Strike damage path against the adjacent source entries, preserving explicit hybrid critical rulings.

## Direct Codex binding

The compiler can bind explicit features in a sheet or party manifest against the existing Windows export and registered executable adapters. Existing custom rules retain precedence. See CHARACTERS.md for the normal intake. Next group reported missing operations by effect family and reuse known executable catalogs before writing additional adapters.

## OCR-verified save counters

Three Diamond Mind counters now compile from reviewed Windows OCR and pinned metadata. See EXECUTABLE_TRANSCRIPTIONS.md. Continue the counter batch with the ten OCR-backed historical mappings and implement the verified constraints without expanding either pit sheet.

## Windows OCR available

Use the Windows build documented in SOURCES.md for full-text validation. Compare the ten mapped Tome of Battle entries against its OCR first. Use verified source groups to expand executable coverage. Keep raw book text on the source machine.

## Batch spell coverage

The registry and Codex export share a batch coverage command. Eight pinned spells now compile and run in the roster. Single-target Magic Missile adds a reusable packet volley. Burning Hands and Cone of Cold add a shared creature cone contract. Next extend to caster-aimed point bursts and line geometry for further families. See EXECUTABLE_TRANSCRIPTIONS.md for counts, source gaps and live scopes.

## Phase 4 conditional ripostes

Perfect Parry now resolves its guard even when a positive exchange blocks an unclassified riposte. The live regression covers skipped, zero-exchange and classified replies. Trip retains prone when its follow-up is blocked. Movement proceeds past a blocked opportunity without spending its budget. Next inspect any remaining conditional attack paths and reconcile resource cadence evidence. Sovereign Talon category authority remains open.

## Resume after PR 70

The current checkpoint is in STATUS.md. The following entries are chronological notes with the newest first. Their next steps and counts can be superseded. Fetch main and check open work before choosing a task.

The generated inventory identifies every unclassified melee profile by compiled path. These are 29 locations, including repeated references and profiles on a character without Power Attack. They are not 29 missing grants. The Multiattack ruling is purpose-specific. Next inspect the linked Talon and ranged item records for independent categories and implement any supported binding. Keep ambiguous profiles explicit. The remaining resource clocks are independent work.

## Phase 4 pit intake

The pit accepts a private Death Throes declaration. Default measured seeds 5000–5249 yield 164 Arik outcomes and 86 pending resolutions. See DEATH_THROES.md for the command, ability counts and limitations. Continue independent nested reaction work while scene authority remains open.

## Phase 4 rank evidence

The compiler separates purchased ranks from skill totals. See DATED_SHEETS.md and the refreshed character inventory. The dated Multiattack ruling limits its natural classification to that prerequisite. It cannot establish the Power Attack category for nested Talon replies. Next audit conditional replies under active exchanges, preserving defense and exposing unresolved effects. No new campaign ruling.

## Phase 4 occupied passage

Explicit enemy boxes now support one passage per opponent. No default box is inferred. Four pinned histories and 30 paired pits still match. Next return to character compilation and trace the remaining unclassified nested profiles to their dated sources. Preserve unresolved categories where evidence is missing. The movement action cost and load restrictions remain open.

## Phase 4 interior crossings

Stationary reach crossings now resolve inside long moves. The interruption regression preserves the exit position. All four private histories and 30 paired pits passed (3160 checkpoints). Next implement explicit occupied footprints, DC 25 passage and failure before entry. Keep ordinary reach separate from occupancy. No character completeness claim.

## Phase 4 speed and surfaces

Accelerated movement and tagged surfaces are tested. Next resolve threatened departures inside long segments, preserving actual interruption positions, then occupied-space checks. Full-round movement cost remains the existing engine convention pending authority reconciliation.

## Historical verification after PR 63

All four pinned histories ran successfully through migration/check_histories.py. See REPLAYS.md for counts and dependencies. Phase 4 remains first. Continue movement coverage and recalculate totals on equipment changes.

## Phase 4 movement and mixed routines

PR 62 added direct exchange validation. Movement now checks each eligible opponent once at threatened departures. See ABILITY_AND_TACTICS.md for the route contract. Arik now uses +14 from the level-20 ledger. Rilvyr uses the proposed equipped +19. Next independent work is detecting threats between supplied waypoints and handling occupied spaces. Preserve separate checks, movement costs and interruption on failure.

## Phase 4 Rilvyr racial cadence

Rilvyr's three racial spell-like pools now bind to the pinned 3.5e drow rule: Dancing Lights, Darkness and Faerie Fire are each once per day. The reusable racial adapter verifies the short source record's system, URL, ability roster and exact digest before producing a daily pool receipt. Unsupported abilities fail closed. This resolves all three previously unknown Rilvyr pool cadences without changing their separately sourced activations or effects.

Daily resources remain external and do not refill in combat. The measured adaptive-both regression remains 164–86 on seeds 5000–5249. Local verification discovers 242 tests, with 239 passing and three environment skips; the 18,352-row reference audit remains clean. Phase 4 remains active. Next continue the current Arik grant/item and quantitative-dependency audit; his three declared unreceipted cadences and twelve unresolved pools remain explicit.

## Phase 4 Death Throes

Historical implementation, superseded by [shared burst resolution](DEATH_THROES.md). Death Throes is now a sourced automatic base-card trigger backed by its own daily pool. Immortal Essence retains first priority. If Arik later reaches 0 HP with that pool spent, the spatial resolver can apply the recorded 30-foot burst as 5d6 fire plus 5d6 negative energy, then stabilize him at 1 HP. Each typed packet uses the ordinary resistance, immunity, survival and hybrid-injury paths. The trigger source remains in the event record.

The source does not state a saving-throw category or DC and cannot establish a universal target list. A scene must supply all three. Missing or partial authority rejects resolution; explicit targets are rechecked for presence, plane, range and burst path. One supplied save applies to both packets, including existing Reflex Evasion behavior. The controlled four-actor case proves ordering, range exclusion, one save per target, split damage, one daily use and no third survival. The non-spatial calibration and Arik–Rilvyr pit carry explicit omission reasons instead of inferred values. The adaptive-both 250-fight regression remains 164–86; Immortal Essence fired 125 times and Death Throes was transparently omitted 86 times. Phase 4 remains active. Next inspect the next source-complete current grant or quantitative dependency; do not resume optional tactics while base-card gaps remain.

## Phase 4 Immortal Essence

Immortal Essence is now a sourced base-card survival pool with a verified daily cadence. The pit's carrier-only unsourced injection was removed. Live damage resolution consumes it on the first packet that would leave Arik at 0 HP or below, records the source receipt and leaves him at 1 HP; a second lethal packet does not fire it again. Existing survival timing places it before defeated/critical processing, preserving the source's priority before Death Throes.

The measured adaptive-both regression changed from 125–125 to 164 Arik wins and 86 Rilvyr wins on seeds 5000–5249; Immortal Essence fired in 125 bouts. This is evidence that an omitted sourced mechanic materially affected the fixture, not a certified win rate. Phase 4 remains active. Next bind Death Throes' recorded trigger, radius, split damage and daily limit while requiring the GM-supplied save DC at scene configuration; do not invent that DC or a campaign activation.

## Phase 4 conditional attribute import

The source-bound Mask of Varn overlay preserves Arik's default carried state and Charisma 20, then imports the separately stated worn state as Charisma 22 with a verified +1 d20 modifier delta. A reusable validator requires the item to be equipped and checks the base, bonus, effective score, modifier delta and source receipt. No handling action or precise slot is inferred.

Only the raw score is applied. The selected card does not identify every precomputed Charisma-keyed total, so its supplied saves and rules remain unchanged rather than receiving an indiscriminate +1. The generated Phase 4 inventory records that boundary. Next promote the already-injected Immortal Essence survival mechanic onto the sourced base card with its dated once-per-day cadence, while preserving its stated ordering before Death Throes and leaving the latter's unstated save DC unresolved.

## Phase 4 planar-displacement protection

The roster now executes source-bound cross-plane relocation and passive displacement protection. Arik's worn Dimensional Anchor Pendant blocks involuntary planar relocation, allows voluntary self-transit and admits the exact Dark Prince Mass Teleport bypass. The card fails closed if the pendant is not worn. No radius, action, caster level, spell equivalent or general teleport immunity is inferred.

The live controlled case compiles Arik, blocks an ordinary hostile transit, allows the tagged bypass and separately proves voluntary travel under the same generic protection contract. Successful relocation changes both position and plane; ordinary visibility and distance stop crossing plane boundaries. Plane-specific terrain, portals, traits and senses remain outside scope. Phase 4 remains active. Next bind the Mask of Varn's conditional +2 Charisma through a worn dated overlay while preserving the default carried state and Cha 20; do not invent a don/doff action or retroactively modify precomputed totals.

## Phase 4 dated inventory overlays

The sheet compiler's existing recursive overlay path now has a real dated inventory case. `arik-unohana-inventory.json` represents the approved 7 September 2026 Unohana withdrawal by moving the full six-dagger brace from its default heir-reserve vault state to a belt roll. Compilation preserves the sourced `6/6` quantity while the base Arik card remains unchanged.

The overlay creates no dagger attack, returning-weapon behavior or encounter resource. Controlled tests compile default and dated cards side by side and enforce that boundary. This establishes a reusable sheet-to-simulation import pattern for operation-specific equipment without backdating it into the default card. Phase 4 remains active. Next reconcile another item/grant with executable source text; the Dimensional Anchor Pendant is a stronger candidate than the underspecified temporal boots because its default worn state and forced-displacement protection are explicit, although the Dark Prince bypass and voluntary-transit exception must remain intact.

## Phase 4 stored and packed property

Arik's dated sheet now records six additional non-executable possession states: the Dimensional Anchor Pendant worn at the throat, six soul-enhanced daggers stored in the heir-reserve vault, the Medallion from Between Planes packed in a carried pouch, Arik's Linked Bag on his body, the Boots of Temporal Displacement as a packed alternate and the Mask of Varn carried at an unspecified slot. The dagger brace retains an external `quantity 6/6` counter which never becomes ammunition or an encounter pool. The linked artifact record resolves the apparent bag conflict: Selene received Selarial's half, while Arik retained his own.

The default card deliberately excludes the later-horizon Last Door assembly, the unequipped Second Landing / Open Wing prototypes with no recorded default storage location, and Nightwind / the original Blast Scepter after their transfers. A bounded source search found no present Arik ammunition or consumable quantity/location claim: nearby potion, scroll and ammunition references belong to historical scenes, unit logistics or another assignee. Controlled tests enforce the six states, count, unchanged Charisma, non-executable boundary and three exclusions. Phase 4 remains active. Next inspect the remaining linked item and dated-operation records for any current stored property or consumable state; do not treat a past scene loadout as present availability.

## Phase 4 default armor and integrated systems

The inventory schema now admits an explicit `integrated` state. Arik's dated sheet records the Original Pauldrons / Sabatons as his default armor pieces, Stormheart as an integrated personal system rather than a removable stone and Lambda as a second skin rather than armor. The compiled inventory preserves those distinctions and deliberately excludes the Stride articulated torso, which the same source calls an alternate frame rather than default kit.

No listed resistance, movement, command, kick, Raiton, Haste, Form, Mana-Edge or concealment effect is granted by these possession records. Controlled compilation verifies the three states and the Stride exclusion; the generated inventory exposes them as non-executable. The full 235-test suite still passes with three environment skips, the 18,352-row reference audit reports zero errors and the adaptive-both regression remains 125–125 on seeds 5000–5249. Linux CI exposed that the Dancing Lights cost/expiry test still stood inside Arik's threat and could nondeterministically enter the already-tested spell-like disruption path; the fixture now uses ten feet and leaves that branch to its dedicated test. Phase 4 remains active. Next continue the dated item audit with stored property, ammunition and consumables, keeping possession distinct from availability and expenditure.

## Phase 4 carried-item state and protected counters

The compiler now validates a sourced `inventory` object independently from executable equipment, held-weapon forms and combat pools. Each record requires an explicit state, location and source receipt. Optional finite counters retain current, maximum and protection state but are never copied into encounter balances. Unknown activation fields, malformed receipts and out-of-range counters fail closed.

Arik's dated level-20 sheet now binds the Luck Blade as carried at his belt with two protected Wishes. Good Fortune moved from pit-only injection onto the base card with its sourced once-per-day cadence; the supplied saving-throw totals remain unchanged to avoid double counting. The worn Cloak of Wandering Thunder and its four anchors carried in fitted cases are also recorded. None of these possession records creates a form, persona shift, Wish use, portal activation or item action.

Controlled tests prove exact JSON round trips, rejection of invented activation fields, a live Good Fortune rule, no `wishes` encounter balance and exclusion of Wishes from the external resource-state snapshot. Local verification discovered 235 tests: 232 passed and three environment-dependent tests skipped. The reference audit resolved 18,352 rows with zero errors. The measured adaptive-both regression remains 125–125 on seeds 5000–5249. See [CARRIED_ITEMS.md](CARRIED_ITEMS.md). Phase 4 remains active. Next reconcile the remaining dated equipment item by item, beginning with default armor pieces versus integrated systems while keeping alternate Stride equipment out of the default loadout.

## Phase 4 external resource round trip

The new resource-state adapter exports only externally owned balances and can apply them to a source sheet before compilation. Daily, manual and unresolved pools persist; round and turn clocks stay encounter-local. Actor identity and the complete pool definition, including cadence receipts, must match. Controlled tests carry depleted daily and unresolved balances through export, import, recompilation and live-unit initialization while rejecting a changed maximum and a different actor.

Repository search confirms that Arik's renewable defensive ki token is explicitly a test assumption. No selected repository text establishes the `return` or `sovereign` cadences. They remain declared/source-open rather than receiving fabricated receipts. Phase 4 remains active. Next reconcile source ownership for Narrow Measure and Tempest form transitions, then continue other item/grant gaps.

## Phase 4 resource reset provenance

Pools can now declare a `day` cadence without receiving an in-encounter refill. An optional source receipt binds a cadence to an exact rule hash; malformed or source-only declarations fail compilation. The generated inventory separates verified cadences, unsupported declarations and wholly unresolved pools. A controlled runtime test carries a depleted daily balance across multiple turn and round boundaries.

Arik now has three verified clocks: Deflect Arrows per round, Stunning Fist per day and the Stunning Fist once-per-round limiter. His `ki`, `return` and `sovereign` clocks remain declared without receipts, and thirteen other pools remain unresolved. Rilvyr's three racial spell pools remain unresolved because no selected repository source pins their daily use. The measured revision-2 regression remains 125–125 for the adaptive-both configuration on seeds 5000–5249. Phase 4 remains active. Next trace the three declared Arik cadences to dated sheet or item evidence, then continue remaining item/grant reconciliation without inventing rest recovery.

## Phase 4 Precise Shot resolver and binding blocker

Ranged profiles can now explicitly opt into the firing-into-melee rule. The roster detects a target threatened by the shooter’s team, applies the standard -4 and records the condition. A passing Precise Shot receipt removes exactly four points; removing the receipt restores them. A target outside melee receives neither the penalty nor the feat adjustment. The controlled test uses Arik’s existing ranged-touch profile only as a constructed carrier for the declaration.

No selected source in the repository classifies Eldritch Blast or Lightning Arsenal as the character profile to bind. Point Blank Shot and a ranged flag do not independently establish the required weaponlike activation category. The fixture therefore remains unchanged and the Arik binding is explicitly blocked pending pinned category evidence. Phase 4 remains active. Next independent work is resource reset provenance and other item/grant reconciliation; source discovery should continue in parallel without inferring the missing category.

## Phase 4 unarmed and grapple feat effects

Ability declarations can now name a feat that suppresses a sourced opportunity trigger. Arik’s Monk routine and single attack declare the normal unarmed trigger and Improved Unarmed Strike exemption. Grasp declares the conditional grapple-start trigger and Improved Grapple exemption. Each exemption resolves only from a passing feat receipt and records its source hash in the event stream. Removing either receipt restores the opportunity attack in controlled tests.

The measured 250-bout fixture remains 125–125; these specific actions are not selected by the cautious policy in the measured preparation. Mixed Kicks and Talons, other grapple operations, unarmed damage choice and Rilvyr’s unavailable unarmed profiles remain open. Phase 4 remains active. Later sections record subsequent work.

## Phase 4 withdrawal and Tumble

The movement declaration now accepts explicit withdrawal or Tumble. Withdrawal is a full-round action with up to double speed: only the starting square is protected, so a later threatened square still produces an opportunity. Tumble is a full-round half-speed move using the existing PH p.85 DC 15 table and +2 per additional enemy. A pass suppresses movement opportunities; a failure preserves them. Impaired legs reject both modes.

Controlled tests cover starting-square withdrawal, a later threatened square, Tumble success and failure, the PH receipt and the half-speed limit. No Tumble score is bound to Arik or Rilvyr because neither selected sheet supplies one. Phase 4 remains active. Next verify character action categories and remaining grants/items before expanding occupied-square Tumble or optional tactics.

## Phase 4 declared ranged and spell-like actions

Compiled abilities can now carry an exact `provokes` declaration validated against the existing Player’s Handbook action table. Rilvyr’s Drow darkness, Dancing Lights and Faerie Fire transcriptions declare spell-like activation and equivalent spell levels. The encounter must supply his sourced Concentration +31. A damaging opportunity makes one DC 10 + damage + spell-level check per hit; failure spends the limited-use charge and cancels the effect. Controlled tests cover failure, success, missing concentration data and a constructed ordinary ranged declaration. The reset cadence is not established by this activation receipt.

The measured 250-bout fixture remains 125–125 because the cautious automatic policy does not choose the three manual drow abilities. Arik’s Lightning Arsenal was used only as a constructed ranged regression: its actual extraordinary, supernatural or spell-like category is not verified and the fixture does not claim one. Phase 4 remains active. Later sections record subsequent work.

## Phase 4 provoking actions

Standing, picking up a dropped item and sheathing a weapon now call the Combat Reflexes opportunity resolver before changing state. Every call must match a true entry in the existing Player’s Handbook action table and records that source. Controlled cases prove prone timing, retrieval order, a Narrow-to-Talon stow, lethal interruption and the non-provoking Quick Draw case. Opportunity resolution restores the prior target binding after an interrupt.

The measured 250-bout fixture is now 125–125 because Rilvyr can strike while Arik stows Narrow Measure before extending the Talons. This is a regression outcome, not a certified win rate. Phase 4 remains active. Later sections record subsequent work. Other item actions remain open.

## Phase 4 Mobility

Mobility now adds its sourced four-point dodge AC to a movement opportunity and records the receipt on the attack. Removing the receipt removes exactly four AC under the controlled seed. Implemented stun and Dexterity denial suppress the bonus. The opportunity attack carries an internal context flag rather than a permanent attack-profile change.

Phase 4 remains active. Next cover other sourced provoking actions and explicit withdrawal or Tumble movement. Equipment interruption remains open.

## Phase 4 Combat Reflexes

The roster now derives one base attack of opportunity plus the Dexterity modifier from a passing Combat Reflexes receipt. Arik and Rilvyr each receive eight in the selected fixtures. The pool resets by round and is independent of hybrid defense reactions. Explicit ordinary melee profiles resolve before movement leaves a threatened square. Five-foot movement is exempt. Controlled tests cover flat-footed permission, an absent feat, budget exhaustion, reset and one opportunity across a multi-segment route. The 250 measured bouts remain 138–112 because their movement did not create a new trigger.

Phase 4 remains active. Next implement Mobility against movement opportunities, then cover other sourced provoking actions and equipment interruption. The current opportunity implementation is limited to movement.

## Phase 4 equipment actions

Quick Draw now operates in live resolution from its qualification receipt. Narrow Measure and Tempest carry explicit draw and stow costs. Same-item transformations and grip changes do not pay them. Controlled tests prove a qualified free draw, an ordinary move-action draw, a move-action stow, a legal standard attack after one move cost and transactional rejection of a full attack. The measured 250-bout result changed from 135–115 to 138–112 because Arik can make a standard single attack after stowing Narrow instead of losing the entire main action.

Phase 4 remains active. Next reconcile other equipment operations, Combat Reflexes and opportunity triggers. Interrupted equipment changes and deliberate drops remain open. Do not treat the measured result as a certified win rate.

## Phase 4 feat acquisition

The compiler checks 33 qualifications and reconstructs seven proposed Fighter bonus slots. Next reconcile remaining class grants and test Quick Draw and equipment timing in live turns. Complete character coverage remains open.

## Phase 4 conditional defenses

DATED_SHEETS.md now records Rilvyr’s AC components and Warblade conditions. The regenerated decision and duration reports supersede earlier counts below. The measured winners remain 135 and 115. One subsequent turn was suppressed solely by stun under the default timing. In seed 5220 the corrected AC let the encounter end before the next turn. Local verification covered 208 passing tests, one private corpus skip, 90 matching pit pairs and the private rehearsal.

Next extend same-proficiency prerequisite checks for Focus, Specialization and Improved Critical. Reconcile other dated grants and equipment transitions. Phase 4 remains open.

## Phase 4 dated corrections

Read DATED_SHEETS.md first. The dated Arik override supersedes the initial generic Power Attack treatment. Recompile pit sheets. Rilvyr now includes a checked proposed 840 CP ledger. The preparation audit reloaded 420 sheets and exercised all 210 configurations. The form matrix covers 116 cases. Local suite passed 203 with one private corpus skip. Thirty paired fights matched. Phase 4 remains open.

Next verify conditional class bonuses, equipment timing and remaining feat grants. Keep the 921 Arik total separate from its incomplete itemization. Do not extend the Talon Multiattack ruling to other feats without evidence.

## Phase 4 preparation and trigger checks

Run migration/preparation_audit.py to regenerate PREPARATION_COVERAGE.md. Automatic execution reached 21 of 63 Arik rules and 11 of 21 Rilvyr rules across 210 configurations. These counts include passive rules in the denominator. See FEAT_DECLARATIONS.md for the separate controlled matrix, Cleave tests and limitations. Local suite passed 199 with one private corpus skip.

Phase 4 remains active. Next reconcile missing source grants and quantitative modifiers against dated evidence. Continue implementing remaining feats and testing unobserved powers. Prioritize actual effects, resources and legal exclusions. Do not equate an execution event with complete coverage.

## Phase 4 in progress

Regenerate CHARACTER_INVENTORY.md with python migration/sheet_audit.py. It lists measured rules, resources, form transitions, feat checks and 25 seeded decision traces. See FEAT_DECLARATIONS.md for two newly executable choices and their limits. Local suite passed 188 with one private corpus skip. Thirty default pairs matched, plus 40 event checkpoints across explicit feat declarations. Phase 4 remains open. Next add controlled positive and negative tests for unobserved abilities and source-backed multi-target feat triggers. Expand the inventory beyond the measured preparation.

## Phase 3 transitions and Phase 4 entry

Rebuild the optional kernel with cargo build --locked --release --manifest-path native/Cargo.toml. The [protocol](SCHEMA.md) lists the new transitions. Identical independent boundary expectations run against both implementations. An unavailable primary defense no longer inflates the displayed spare rating to the Dodge value. Selection still favors Dodge on ties. Local suite passed 185 with one private corpus skip. The 90 pit pairs and Retsu rehearsal matched at 10,026 checkpoints. No throughput claim or default change.

Proceed to Phase 4. Inventory character grants, resources, transitions and conditional values. Separate source proof, qualification, binding, observed use and positive and negative tests. Keep unresolved character material explicit.

## Phase 2 comparison evidence and Phase 3 entry

Both paired runners now capture initial state, turn inputs, emitted events, live defender and resource state, dice positions and exceptions. Private mismatch files include both histories and code fingerprints. Local comparisons matched 9,894 checkpoints over 90 pit pairs and 132 checkpoints over 230 Retsu dice. Injected transient differences and failures on both sides produced evidence. Local suite passed 183 with one private corpus skip.

Tracing is opt-in. It observes event emission and turn boundaries, not individual assignments. Exceptions outside a turn retain the last recorded checkpoint. Future historical adapters must use the same checks. Next port critical expiry and defense transitions, with independent expected outcomes.

## Earlier phase 2 work

Phase 1 passed the Windows release build, scheduler and Ready checks and 30 paired fights in PR 31. Linux also reproduced the private 230-face rehearsal. Phase 2 now stores private temporary JSON when returned pit or rehearsal histories disagree. It contains the first differing field, both histories, replay parameters, revision, script hashes, binary hash and logged dice count before that turn. Keep private traces out of Git. The count is not an exact event cursor. Exceptions before both runs return still need capture.

Next add event-level checkpoints and exact cursor positions, test injected mismatches and exceptions, then extend the same evidence to remaining runners. Update STATUS.md with phase evidence. Local suite passed 181 with one private corpus skip. The revised comparators matched 30 pit pairs and the 230-face rehearsal.

## Rilvyr’s reaction choice

In seeds 5208 and 5220 Wall of Blades spent the last reaction before a failed save. Run python migration/compare_save.py for the [independent comparison](SAVE_RESERVE.md). Set reserve_save to adaptive actor IDs in roster JSON or pass reserve_save=True to pit.fight for adaptive Rilvyr. The option defers paid before-attack reactions while a paid reroll is available and only one reaction remains. Manual choices remain legal. Default unchanged.

Reserving won 25 previously lost seeds and lost 21 previously won seeds. Iron Heart Focus fired just twice. Different decisions alter subsequent dice consumption. There is insufficient evidence to recommend blanket reservation. Local tests passed 179 with one private corpus skip and 32 matching native traces.

Next prioritize source conversion and outstanding sheet coverage. Check the separate Codex and dated scenario archives, implement additional sourced mechanics and verify use in live fights. The policy comparisons above are complete for these fixtures. Keep unverified grants separate.

## Turn suppression and Rilvyr’s saves

The [decision audit](DECISIONS_IN_PLAY.md) now separates failed saves, unavailable Iron Heart Focus reactions, applications and subsequent suppressed turns. In this sample three failures occurred during critical suppression, two with no reaction and one during recovery. Only two subsequent turns were suppressed solely by stun under the existing duration. The [duration comparison](STUN_DURATION.md) isolates an optional scenario interpretation. Set stun_duration to next_target_end in roster JSON or pit.fight to test it. Default remains current. No campaign ruling changed.

Reproduce with python migration/stun_duration.py. All twelve affected seed and policy combinations matched native traces. Local suite passed 178 with one private corpus skip. Next examine reaction spending before the two no-reaction saves, verify recovery legality and test whether reserving a reaction improves outcomes without giving Rilvyr access to future rolls. Continue the source and character coverage work below.

## Stunning Fist timing

Run python migration/stun_timing.py for the [paired trial](STUN_TIMING.md). Scenario JSON accepts delay_stun as actor IDs. In live state these become roster indices. In pit.fight use delay_stun=True for Arik. The policy waits within one attack sequence until an observed Parry roll or the last comparable attack bonus. It never inspects future dice. Withholding costs nothing. A declaration still spends both resources before the roll.

Waiting forced 113 saves versus 65 at identical expenditure. Applications rose from two to four. Only two winners changed, both against Arik. This sample gives little reason to change the default. Later random draws can diverge after an extra save. Compare independently seeded batches before drawing stronger conclusions. Local verification passed 176 tests with one private corpus skip and 30 matching delayed-policy native traces.

Next audit Rilvyr’s recovery, counters and reaction competition. Trace every failed save through reroll availability and actual consequences. Continue the sheet and source work below.

## Monk eligibility and actual outcomes

Run python migration/decision_audit.py to reproduce [250 measured bouts](DECISIONS_IN_PLAY.md). The validator reports three Monk thresholds independently of executable bindings. This is diagnostic only. Separate grants and alternative implementations still require evidence. All 1,083 declarations that did not trigger now have recorded reasons. Of those, 594 were parried. The timing experiment above follows this finding. Keep the declaration before the roll and avoid private defender information. Continue the feature audit for both sheets.

Local verification passed 175 tests with one private corpus skip. All 90 paired comparisons matched. The measured scenario remains scoped.

## Flight and form transitions

Roster movement takes the fastest independent flight speed. Losing the last source at expiry or on form change checks altitude immediately. A legal move to ground before expiry avoids the fall. Scenario JSON accepts preserve_concealment actor IDs and an optional fall_policy. For clear vertical paths to zero elevation, physical_d6 uses one die per full ten feet capped at twenty, through existing physical mitigation. Safe descent uses safe. These are simulation choices. Neither is a campaign ruling. A damaging drop without a policy or a blocked descent rejects the turn transactionally. Elevated surfaces, special slow descents and automatic advance planning remain open.

Local verification covered 173 passing tests, one private corpus skip, 230 replay faces and 90 paired pit comparisons. Independent concealment survives spell expiry. Next audit actual tactical selections and eligibility against both sheets.

## Visibility and interrupted actions

Use sheet transcription `Invisibility` or `Invisibility, Greater` with caster level in `params.level`. These recipes cover self only. Ordinary concealment ends on hostile action before resolution. Greater persists. True sight, outlining, expiry and loss of a readied target are tested. Pit pursuit respects loss of sight. Set roster state `preserve_concealment` to a list of actor IDs to suppress automatic actions that would reveal them. Explicit orders override it. Default reactions may reveal the actor.

The Arik fixture borrows the spell for testing only. Verify actual activation, concentration and duration separately before binding character powers. Those follow-up tests are now included. Keep outstanding work below open. Local checks passed 167 tests with one private corpus skip, 230 replay faces and 30 paired pit comparisons. These comparisons measure implementation agreement only.


Start from current main. Check open branches and PRs before changing files. Continue unfinished work without asking for routine approval. Update this record with tested changes, failures, remaining work and the next executable test. A merged PR is a checkpoint. Keep working while independent tasks remain.

## Phase 4 deliberate drop and recovery

An own-turn form transition can now declare `drop_item: true`. The current held item is released using the pinned PH `drop an item` free-action row instead of paying or provoking for a stow. The roster records the item on the actor's exact square, blocks every form sharing that item and requires the existing move-action, provoking pickup before reuse. Retrieval no longer assumes that every dropped item came from a disarm condition.

The controlled Arik case drops Narrow Measure, enters Talons, executes the full Talon routine, proves no opportunity attack arose from the drop, rejects reuse through the Narrow alias, and then recovers the blade through the ordinary pickup path. The controller never chooses the drop automatically. Phase 4 remains active. Next reconcile the Luck Blade and other carried-item state without inventing combat forms, activations or resource recovery.

## Phase 4 equipment-transition provenance

Narrow Measure and Tempest now carry independent ownership, draw-action and stow-action receipts. The ownership digests bind only the selected dated claims from Arik's private level-20 page; no private page body is copied into the repository. Draw timing recalculates against the bundled SRD Quick Draw record. Stow timing recalculates against the pinned PH action-table row. Changed internal receipts fail compilation.

Live Quick Draw and paid transition events retain both the item and action receipts. Same-item transitions continue to avoid item actions. Controlled tests cover receipt preservation, a changed hash, qualified free draw, paid draw, paid stow and lethal interruption before a form change. Local verification discovered 231 tests: 228 passed and three environment-dependent tests skipped. The reference audit resolved 18,352 rows with zero errors. The measured adaptive-both regression remains 125–125 on seeds 5000–5249. See [EQUIPMENT_TRANSITIONS.md](EQUIPMENT_TRANSITIONS.md). Phase 4 remains active. Next implement the sourced deliberate-drop action and reconcile Luck Blade/other carried-item state without treating possession as permission to activate or inventing a new form.

## Combat log checkpoint (7 December 2026)

The owner approved BG2-style combat feedback as an acceptance requirement for the live resolver. `scripts/combat_log.py` builds on `event_trace.capture()` and the retained-dice tape. It records each declaration with its dice, events and state changes, renders a Markdown combat log, and replays the structured trace event by event. The committed sample ([COMBAT_LOG.md](COMBAT_LOG.md)) is six turns of the measured adaptive pit at seed 5001, with two rejected Rend declarations before Arik's first turn. Verify with `python scripts/combat_log.py verify migration/combat_log/pit-5001.trace.json`. `pit.fight` was split into `pit.setup` and `pit.choose` without behavior changes, and `rehearsal.run` into `rehearsal.setup` and `rehearsal.declare`. The private Retsu playback replays locally, but its log is not committed. No dragon segment exists yet, because the frozen checkout is not available locally. Next: port Retsu-scenario mechanics into reusable abilities, beginning with spell interruption, movement triggers and independent sensing. Use the combat log to inspect each new mechanic.

## Last verified state

PR 21 added qualification checks, optional tactical choices and paired trials. See [coverage](ABILITY_AND_TACTICS.md) and [actual decisions](DECISIONS_IN_PLAY.md). PR 22 moved pit field definitions into reproducible sheet inputs. Both characters now retain field definitions and spell receipts after reload. A regression casts Silence through the roster after removing redundant actor metadata. Regenerate older pit exports from their original scenario inputs. Missing source recipes cannot be recovered from an old placeholder effect alone.

The following pass moved composed ability source hashes into sheet inputs and checks reconstructed evidence, training, fields and spell receipts on reload. Regenerate older exports if they fail the stronger stale-file check. Local verification covered 280 sheet round trips across both dated profiles, both stances and all 35 preparations, plus 30 Python/native comparisons. The suite discovered 166 tests, with 165 passing and one private corpus skip. Keep Rust on PATH for differential tests. No campaign outcomes changed.

## Next executable work

The [corpus translation continuation](CORPUS_TRANSLATION.md) records the
seven saved worklists, recoverable conversion records, and source verification
for the batch conversion work.

1. Basic visibility and flight expiry now work in roster combat. Check the dated activation and concentration sources for Cloak of Shadows and One with Shadows. Independently test target loss, movement, expiry, true sight, Faerie Fire and Ready interruption with generic fixtures. Extend landing to elevated surfaces and automatic descent planning. Preserve source uncertainty.
2. Audit every feature against dated sheets. Track grant, compilation, prerequisites, legal windows, actual use and effect independently. Make missing mechanics explicit in generated reports. Test manual options in constructed scenarios. Never enable a power merely to raise its use count.
3. Expand the tactical environment. Test caster movement, expiring flight, awareness, sustained effects and resource sharing. Compare alternative policies on fresh seeds. Preserve private observations. Reproduce decision counts and investigate every unexplained divergence.
4. Extend source adapters and Rust resolution according to ROADMAP.md. Keep Python defaults until parity and timing justify promotion. Test the Retsu and dragon archives when accessible. Record skips explicitly.
5. Continue locating the separate fourth-edition and Pathfinder transcriptions. Check actual edition labels and local Codex exports before writing duplicate material. Preserve original source authority. Keep private book text outside Git.

Unresolved campaign judgments must remain explicit. See GM_RULINGS_REQUIRED.md and the limitations in ABILITY_AND_TACTICS.md. Work around individual uncertainties. Never mark the full project complete while an executable requirement remains untested.
