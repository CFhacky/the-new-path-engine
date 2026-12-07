# New Path Engine milestone checklist

This checklist restores the original engineering plan supplied by the project owner. The [eight-phase roadmap](ROADMAP.md) specifies implementation order. [Status](STATUS.md) gives the current checkpoint. A checked box covers only the stated evidence. A merged PR closes an implementation change. A milestone closes when its acceptance test passes.

## Current acceptance gate

**Milestone 3, universal ability engine. Roadmap Phase 4, character compilation.**

- [ ] Build Rilvyr's complete martial repertoire from data, including alternative preparations, without character-specific Rust functions.
- [ ] Account for every sourced Arik and Rilvyr grant, item, resource, modifier and timing rule. Record unresolved authority separately.
- [ ] Provide a linked legal-use and rejected-use test for each executable entry. Feature presence, one observed use and scheduler agreement are distinct evidence.

Use the [character inventory](CHARACTER_INVENTORY.md), [preparation evidence](PREPARATION_COVERAGE.md) and [mechanical coverage](MECHANICS_COVERAGE.md) to check off each entry.

- [x] Iron Heart Surge removes a declared eligible group, preserves the others, rejects unavailable choices and expires its +2 attack modifier at the end of Rilvyr's next turn. [Live resolver tests](../tests/test_qualification_tactics.py)
- [x] Quicksilver Motion can spend the extra move on a pickup while preserving the normal opportunity and full attack. [Live resolver test](../tests/test_quicksilver_equipment.py)
- [x] General armed disarm has live tests for Rilvyr’s qualified Improved Disarm, opposed modifiers, the ordinary opportunity, retaliation and the dropped weapon transition. [Resolver evidence](../tests/test_weapon_disarm.py)
- [x] The dated pit can opt into general Improved Disarm. Rilvyr’s primary longsword and Arik’s held forms use explicit attack and grip profiles. Seeds 0 and 1 verify a failed and successful attempt independently of Combat Familiarity. [Pit tests](../tests/test_pit.py)
- [x] Rilvyr can draw his reserve and make one standard attack after primary weapon loss. The fixture checks reserve Parry 13 and rejects a full attack on the draw turn. [Pit tests](../tests/test_pit.py)
- [x] Rilvyr’s voluntary lethal unarmed strike runs after both weapons are lost. Hit, miss, Dodge 12, feat exemption, wrong-form rejection and primary recovery are verified. [Pit tests](../tests/test_pit.py)
- [x] The opt-in pit policy can use a restrained unarmed strike and an armed-equivalent opportunity when both swords are unavailable. Explicit lethal selection, feat rejection, staggered action limits and a nonlethal knockout pass live tests. Native unarmed Parry still lacks a source. [Pit tests](../tests/test_pit.py)
- [x] Rilvyr's seven known maneuvers and two stances load from sheet data (`rilvyr-training.json` ledger, `rilvyr-preparation.json` selection) through the shared compiler. All 70 four-maneuver preparations under both stances compile, reload and hold only their readied maneuvers in the live resolver. Ten rejected preparations and eleven illegal acquisition ledgers fail by entry. The Rust validator matches the Python reference in Windows CI. [Repertoire tests](../tests/test_repertoire.py) · [PR 89](https://github.com/CFhacky/the-new-path-engine/pull/89)
- [x] Each of Rilvyr's seven maneuvers and both stances has a linked legal and rejected live case on his compiled sheet. Rejections assert the reason and unchanged state. [Coverage table](RILVYR_REPERTOIRE.md)
- [x] Arik's renewing resource clocks have sourced cadences. Fourteen new receipts hash exact claims on the dated level-20 page, an `encounter` cadence was added, and the binder rejects conflicts. Live tests show encounter pools don't refill. `souls` is recorded as a stock, not a cadence. [Reset audit](RESOURCE_RESETS.md) · [Tests](../tests/test_arik_resets.py)
- [x] Each of the 67 rules compiled for Arik (63 measured, plus four bound-only) has a linked legal and rejected live case on his compiled card. Legal cases assert the effect and the pools spent. Rejections assert the reason and unchanged state. A completeness test fails on any unregistered rule, and the table is regenerated and checked. No compiled rule lacks a source. [Coverage table](ARIK_ABILITIES.md) · [Tests](../tests/test_arik_abilities_live.py)
- [x] Arik's linked item pages are reconciled against the dated sheet. The Dodecahedron is added with receipts. The forward-branch glove core and the XP cup are recorded and kept out of encounter state, and older conflicting location pages are resolved toward the dated sheet. `souls` is bound to "3 souls/day", so every Arik pool now has a sourced cadence. [Carried items](CARRIED_ITEMS.md#linked-page-reconciliation-7-december-2026) · [Reset audit](RESOURCE_RESETS.md)
- [x] Combat feedback (owner-approved acceptance requirement, 7 December 2026). One recorded execution yields a readable Markdown combat log, with one line per action and a collapsible breakdown, and a replayable structured trace. Replay from the retained dice reports the first divergent event, its path and its dice cursor. The pit sample covers attacks, Dodge and Parry, a pool-spending reaction, state changes, and two rejected declarations that consume no tape dice and leave the committed state unchanged. The private Retsu playback replays locally (112 records, 230 dice). [Combat log](COMBAT_LOG.md) · [Sample](combat_log/pit-5001.md) · [Tests](../tests/test_combat_log.py)
- [ ] Owner rulings that block the remaining Phase 4 entries are in the [ruling register](GM_RULINGS_REQUIRED.md): the Death Throes scene terms, the Talon Power Attack category, Precise Shot and native unarmed Parry.
- [x] Spell interruption runs on the independent control sheets with ordinary abilities. It covers the opportunity attack on casting, the readied attack against a named spell (Retsu round seven), Concentration at DC 10 + damage + spell level, a lost spell and slot, and a critical that stops the casting before it begins. [Controls](CONTROL_FIXTURES.md#spell-interruption-retsu-round-seven-mechanic-on-independent-sheets) · [Log](combat_log/interrupt-7.md)
- [x] A readied action against movement fires where the mover first comes within range, including partway along a straight segment. A mover disabled by it stops there. Verified on the control sheets. [Controls](CONTROL_FIXTURES.md#movement-trigger) · [Log](combat_log/passing-0.md)
- [x] Independent sensing from the DMG 3.5 Invisibility rules. A creature hit in melee by an unseen attacker pinpoints it until it moves. With longer reach or at range, it learns only that the attacker exists. A declared attack on a pinpointed creature rolls the 50% total-concealment miss chance. The two rules are receipt-pinned. Special senses and Retsu's perception of the Aspect stay unresolved. [Controls](CONTROL_FIXTURES.md#independent-sensing)
- [x] Shared hearing and special senses from the published SRD 3.5 tables. A Listen check records its row, Move Silently result, distance and obstacle modifiers, roll and result. Awareness, direction, pinpointed position and sight stay distinct. Sight-only actions refuse a pinpoint. Blindsight, blindsense, tremorsense and scent apply only to creatures that have them. Retsu's recorded replay keeps its declared knowledge, and a fresh run needs a source for her spiritual sense. [Controls](CONTROL_FIXTURES.md#hearing-and-special-senses-srd-35) · [Tests](../tests/test_sensing.py)
- [ ] **Next executable item.** Return to the remaining milestone criteria: Milestone 2 shared Rust combat execution and Milestone 6 tactical validation. Open finding from the logs: flat-footedness before a creature's first turn is still a declaration. A missing hybrid Dodge is now tracked as unresolved and never read as zero ([Dodge basis](CONTROL_FIXTURES.md#hybrid-dodge-basis)).


The existing Codex is the source for repertoire entries. The compiler can [bind it directly](../CHARACTERS.md#bind-a-sheets-existing-features-from-the-codex). Outside-corpus maneuvers and optional tactical experiments do not close the current character gate. Carry those items under their own milestones.

## Before implementation and Milestone 0 — Engineering specification

- [x] Record repository modules, data and initial scenario fixtures. [Inventory](INVENTORY.md)
- [x] Record architecture, input and ability schemas, provenance and migration boundaries. [Architecture](ARCHITECTURE.md) · [Schema](SCHEMA.md) · [Authority](../AUTHORITY.md)
- [x] Record acceptance criteria, baseline benchmarks, validation evidence and unresolved rulings. [Roadmap](ROADMAP.md) · [Benchmarks](BENCHMARKS.md) · [Validation](VALIDATION.md) · [Rulings](GM_RULINGS_REQUIRED.md)
- [ ] Complete the inventory across campaign mechanics, hardcoded behavior, external data dependencies and bottlenecks. It must cover hybrid actions, defenses, anatomy and critical injuries, transformations, shared bodies, persistence, equipment, reactions, sentient items, summons, travel and concealed knowledge.
- [x] Complete the representative fixture set. Arik, Rilvyr, Retsu, the adult force dragon and Arauthator have scoped fixtures or historical evidence. The ordinary hobgoblin, constructed evoker and Summon Monster I dire rat have sheet-to-fight acceptance tests in the shared roster. [Controls](CONTROL_FIXTURES.md)

## Milestone 1 — Rust foundation

- [x] Native clock, recorded dice, checkpoint serialization, Python interoperability and GitHub checks verified for the paired runners.
- [x] Same checkpoint and retained dice reproduce the scoped histories across the paired schedulers.
- [ ] Verify native ownership of the complete encounter state, actor identity, random generation and resume contracts through the release boundary. [Validation](VALIDATION.md)

## Milestone 2 — Combat kernel

- [x] Verify native scheduler and scoped defense, injury and critical-expiry transitions against independent examples.
- [ ] Demonstrate full ordinary combat and hybrid injury outcomes on the target kernel. Verify action expenditure, attacks, active defenses, saves, typed damage, conditions, interruptions, death and incapacitation. Python still owns substantial combat orchestration. [Architecture](ARCHITECTURE.md)
  - Progress (7 December 2026): attack rolls (natural limits, threat), confirmation, saves and spell resistance, DR with the multiplier, and typed damage after resistance are now kernel transitions. They join the scheduler, dice tape, defense selection and contest, critical location, injury packets and conditions. With Rust answering every transition, ordinary duels match the Python reference event for event, the committed combat-log traces replay, and 55 control, spell, sensing, Dodge and replay tests pass. [Parity test](../tests/test_native_combat.py). Since then the kernel also owns action expenditure (swift and reaction windows, the move/main trade), turn and round upkeep, effect expiry, effect save outcomes (including evasion), halving, healing and pool restoration, and reaction-window selection (legal and rejected abilities, illegal explicit choices, the primary and additional hurt reactions). Still open: the turn loop sequence and each ability's eligibility predicates read Python state.
  - Progress (7 December 2026, kernel-owned turn): for the hobgoblin duel slice, Rust now runs the whole turn from the compiled state, declaration and retained dice: declaration checks, round and turn upkeep, target choice and eligibility, window choices, the strike with its Parry window, injury and the critical table, Critical turn suppression and its expiry, and the end of turn. Python only supplies the state and renders the log. Over 12 seeds, accepted turns match the reference in events, dice, costs, next state and cursor. Twelve refused declarations give the reference reason, draw no dice and leave state and cursor unchanged. The `duel-0` combat log is recorded from the kernel's own events and replays on it. A state or declaration outside the slice raises an explicit unsupported reason; nothing falls back to Python. [Turn test](../tests/test_native_turn.py), [duel log](combat_log/duel-0.md). Still open: spell interruption, movement and opportunity attacks, and rules beyond ordinary melee profiles on the kernel turn path.
  - Progress (7 December 2026, spell interruption on the kernel turn): the kernel turn now also runs the evoker control casting Magic Missile next to a threatening hobgoblin. It owns the attack of opportunity on casting, the Concentration check (DC 10 + damage + spell level), the slot kept when the attack disables the caster, lost on a failed check and spent when the spell resolves, resource pools with their upkeep, availability and cost, and the energy effect (spell resistance, packets, typed damage). Over 40 seeds, with and without traced choices, accepted turns match the reference in events, dice, costs, next state and cursor across all four outcomes. Refused casts give the reference reason with no dice. The new `opportunity-7` log is recorded from the kernel's events and replays on it. Ready-based interruption, movement, summoning, the ranged-touch ray and an energy drop to zero HP stay explicitly unsupported. [Turn test](../tests/test_native_turn.py), [opportunity log](combat_log/opportunity-7.md).

## Milestone 3 — Universal ability engine

- [x] Compile scoped sheet grants and shared definitions. Import existing Codex records. Run controlled legal and rejected examples.
- [ ] Meet the active repertoire and character completeness gate above. Prefer data definitions and existing operations. Add shared engine operations only where the listed mechanic needs one. [Character inventory](CHARACTER_INVENTORY.md)

## Milestone 4 — Advanced encounters

- [x] Exercise scoped spatial terrain, visibility, equipment, forms, Ready and interrupts.
- [ ] Verify shared-body ownership, sustained effects, summons and independent participants across the required fixtures. Summon Monster I arrival, order, duration, failure and expiry are verified on the control fixtures ([controls](CONTROL_FIXTURES.md)). Summons in the campaign fixtures, templates and dismissal remain open.
- [ ] Reproduce the full Retsu and dragon encounters using the shared resolver without their historical controllers. The existing four archived replays provide evidence of bounded reproduction. [Replays](../REPLAYS.md)

## Milestone 5 — Character translation

- [x] Import scoped native hybrid and 3.5 sheets, GURPS data, shared catalogs and named Codex features. Report unresolved mechanics.
- [ ] Verify complete input-to-first-turn paths and translated sheets, executable definitions, conversion reports and readiness. Sequence the work through native hybrid, D&D 3.5e, GURPS 4e, Pathfinder 1e, D&D 5e, then other editions and Pathfinder 2e.
- [ ] Locate and test the existing D&D 4e and Pathfinder transcriptions. No separately labelled entries were found in the inspected Windows export. A 7 December 2026 search of the local drives found no structured 4e or Pathfinder transcription. 4e exists only as unstructured page-order text under `I:\Sourcebooks\_text` (Dragon Magazine #364–#417 and the Neverwinter Campaign Setting). No Pathfinder rulebook text was found. Preserve any entries found elsewhere. [Sources](SOURCES.md)

## Milestone 6 — Tactical intelligence

- [x] Exercise scoped adaptive policies, hidden information and recorded reasons for selecting or declining an action.
- [ ] Validate independent Arik and Rilvyr choices without fixed action sequences. Include training, intelligence, personality, familiarity and different skill levels. Verify opportunity counts, decisions and effect outcomes. Evaluate opponent modelling after foundational mechanics pass. [Ability and tactics](ABILITY_AND_TACTICS.md)

## Milestone 7 — Campaign integration

- [x] Record separate simulation and campaign authority controls. Verify scoped Windows execution.
- [ ] Verify persistent progression, injuries, equipment and resource handoff with encounter reports, GM interventions and journaling. Keep actual play authority distinct.
- [ ] Meet performance, memory, rollback and platform acceptance criteria before promoting a release. [Benchmarks](BENCHMARKS.md)
