# Independent control fixtures

Roadmap Phase 6 asks for ordinary, caster and summon controls that catch scenario-specific assumptions. Each control compiles from its own sheet in `examples/characters/controls` through `characters.compile_files`. Each then fights in the shared roster with no Arik, Rilvyr, Retsu or dragon code. Tests are in [test_control_fixtures.py](../tests/test_control_fixtures.py).

| Control | Sheet and source | Verified live |
|---|---|---|
| Ordinary | `hobgoblin-warrior.json`, MM1 p.154 | Forty seeded hobgoblin duels all end, and both sides win some. Each turn makes exactly one +2 longsword attack against AC 15. Every hit deals 1d8+1, doubled on a confirmed 19–20, plus any recorded hybrid Fury bonus |
| Caster | `evoker.json`, constructed 3rd-level wizard | Magic Missile spends one slot and fires two 1d4+1 force missiles, the correct count at caster level 3. Exhausted slots reject without changing state. Ray of Frost uses its cantrip pool, a +3 ranged touch attack and its 30 ft range at caster level 3; 31 ft is rejected |
| Summon | `dire-rat.json`, MM1 p.65, through Summon Monster I | The casting spends a slot and provokes like any casting. The creature appears at the start of the caster's next turn and acts immediately after the caster. It stays for exactly caster-level rounds (3), then leaves. The encounter ends once a side has nobody left present. A disabled caster loses the casting. Each damage packet the caster takes before completion calls for a Concentration check against DC 10 + damage + spell level; a failure loses the spell and the slot. Rejected: movement with the full-round casting, casting with no declared creature or a second casting after it is used, a summoner without a summoning rule, and a summoner on another team |

The hobgoblin and dire rat sheets store a SHA-256 of the "Hit Dice" to "Saves" span of the local MM1 extraction, plus book and page. No stat-block text is committed. `StatBlockReceipts` re-derives the hashes with `scripts/statblock_receipt.py` where the extraction exists. CI has no extraction, so it skips that one test.

Engine additions:
- `summon` effect operation.
- `full_round` rule flag.
- `summoned_by` actor option. It places the creature immediately after its caster in the order.
- Summon state in the encounter record: pending, casting, active, failed.
- `roster.step` now settles the winner when a summons expires at a round boundary.

Open, recorded on the sheets:
- The pinned SRD Summon Monster I text carries no creature table. The fixture therefore declares the dire rat but does not apply the celestial or fiendish template.
- Filth fever's incubation falls outside the encounter.
- Dismissal, directing the creature and the spell's range limit on placement are not modelled.

## Spell interruption (Retsu round-seven mechanic on independent sheets)

The Retsu rehearsal's round-seven exchange is a readied attack against a casting, followed by a Concentration check. It now runs on the evoker and the hobgoblin with ordinary roster abilities, without scenario bundles. `Interruption` in [the control tests](../tests/test_control_fixtures.py) checks each case below over forty seeds, and each test reaches all of its outcomes.

- **Casting in a threatened square.** The hobgoblin makes its attack of opportunity with its longsword. A hit calls for Concentration against DC 10 + damage + spell level.
  - On a failure the spell and its slot are lost, and no missile fires.
  - On a success, or with no damage, both missiles fire and the slot is spent.
  - A hybrid critical that incapacitates the caster stops the casting before it begins, and the slot is kept.
- **Flat-footed or no declared profile.** If the threatening creature is declared flat-footed, or declares no opportunity profile, the casting is not provoked.
- **Readied attack.** The hobgoblin readies its longsword against Magic Missile within 5 ft. The evoker takes a five-foot step and casts. The interrupt fires before the spell, the held action is spent, and a hit calls for the same Concentration check.

New actor option `opportunity: "auto"`. A creature with exactly one ordinary melee profile, and no forms, makes its attacks of opportunity with that profile. Anything else must still name its profile, and `auto` is rejected. The option is explicit rather than a default because existing spell fixtures cast while adjacent and never declared an opportunity profile.

The [combat log sample](combat_log/interrupt-7.md) shows the readied interrupt, the failed check (11 against DC 18) and a rejected over-long move on seed 7.

Found through the log, still open:
- Being flat-footed before a creature's first turn is a scenario declaration (`flat_footed`), not automatic.
- The control sheets declare a Parry (`defense`) but no `dodge`. The resolver used to default a missing Dodge to 0. It now keeps it unresolved; see below.

## Hybrid Dodge basis

The owner's direction (7 December 2026): import the 3.5 source sheet and mark a missing hybrid Dodge unresolved. No general 3.5-to-GURPS Dodge conversion is approved.

- **Compiler.** `derived.dodge_basis` records where each sheet's Dodge comes from:
  - `sheet`: declared on the sheet, including an explicit 0.
  - `native derivation`: the existing GURPS rule, Basic Speed + 3 + Combat Reflexes, used when speed or DX and HT are present.
  - `unresolved`: no Dodge, with a note on the report.
  - The hobgoblin and the evoker are `unresolved`.
- **Resolver.** A missing Dodge is never read as zero.
  - When Parry is available, Parry answers alone and the strike records `dodge: "unresolved"`.
  - When Dodge is the defense needed, for example against a ray, the declaration is rejected with "hybrid Dodge unresolved for …" and the committed state is unchanged.
  - An explicit 0 resolves as 0.
  - A defense suppressed by combat state (a confirmed critical, critical suppression, unconsciousness, all-out) still rolls no defense, so it needs no Dodge.
- **Fixture override.** The actor option `dodge_override: {"value": n, "label": "…"}` supplies a labelled fixture assumption. It is used only where no sheet value exists. The strike records `dodge_basis: "fixture override: …"`. An unlabelled or negative override is rejected. The spell-damage tests in `test_combat_spells.py` use one ("spell fixture: target has no Dodge"), because their generic target sheet has no Dodge and the tests isolate damage and resistance.

Tests: [`tests/test_hybrid_dodge.py`](../tests/test_hybrid_dodge.py).

## Movement trigger

Ready against movement (`when: "@move"`, optionally `within`) used to be checked only at waypoints. A mover whose straight segment passed within the holder's range, but ended outside it, never triggered the readied action. The roster now finds the earliest point on each segment where the mover comes within range and fires the Ready there (`roster.range_entry`, `Turn.ready_crossing`). A mover that starts in range triggers as it begins to move. The held action is spent once. If the readied attack disables the mover, movement stops at the point where it was struck; otherwise it continues to its destination.

`MovementTrigger` in [the control tests](../tests/test_control_fixtures.py) runs the hobgoblin's readied longsword against the evoker's 20 ft move, which ends 10.8 ft away and crosses 5 ft at x = 7:
- One interrupt and one attack occur on every seed.
- A path whose closest approach is 6 ft does not trigger.
- A dropped mover stays at [7, 4, 0].

The [passing-0 log](combat_log/passing-0.md) shows the position change at the interrupt. The existing waypoint test (`tests/test_scene.py`) and the Retsu rehearsal replay are unchanged.

## Independent sensing

Before this change, an unseen creature could be targeted only if the referee edited the observer's `known` list. The roster now derives two sourced facts from the DMG 3.5 Invisibility rules (p. 296). Only SHA-256 receipts of the two spans are committed (`scripts/sensing_pins.json`, recomputed by `scripts/sensing_receipt.py`):

- **Struck by an unseen attacker.** If an attacker the defender cannot see hits it in melee with reach of 5 ft or less, the defender records the attacker's position (`state["fixes"]`). The event reads `{actor, pinpointed, position, source}`. With longer reach or at range, the defender learns only that the attacker exists (`{actor, sensed, located: false}`). A miss or a defended hit gives no fix. The fix lasts until the attacker moves.
- **Attacking a pinpointed creature.** The defender may declare the pinpointed creature as its target. The attack then has total concealment, a 50% miss chance rolled only after the attack roll hits. The pinpointed creature is never chosen automatically. Once it moves, the declaration is rejected with "target unavailable".

`roster.awareness(state, id)` reports `located`, `pinpointed` and `unlocated` creatures. `Sensing` in [the control tests](../tests/test_control_fixtures.py) covers hits and misses, the concealment roll, the fix ending on movement, and reach. `SensingReceipts` re-derives the pins where the local extraction exists, and is skipped otherwise.

Not implemented:
- **Listen DCs for locating by sound.** The extraction's Listen table is OCR-damaged: the movement rows and the door modifier are illegible. Those rules are not pinned or run.
- **Special senses** (blindsense, tremorsense, scent and campaign senses). Their precision still needs a [ruling](GM_RULINGS_REQUIRED.md).
- **Retsu.** Whether her senses pinpoint the Aspect in the historical scenario stays unresolved. The rehearsal keeps its declared knowledge ("knows another body exists but lacks a location").

