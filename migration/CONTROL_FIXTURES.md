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
- The pinned SRD Summon Monster I text carries no creature table. The fixture therefore declares the dire rat. The MM1 celestial and fiendish templates now apply through `scripts/creature_templates.py` (see [Creature templates](#creature-templates)); which template goes with which creature is still declared by the encounter.
- Filth fever's incubation falls outside the encounter.
- Directing the creature and the spell's range limit on placement are not modelled. Dismissal is; see [Dismissal](#dismissal).

## Creature templates

`scripts/creature_templates.py` applies the MM1 inherited templates from data in `examples/characters/templates`. Each file pins a SHA-256 of its "Creating a ... creature" span in the local MM1 extraction (Celestial p.31, Fiendish p.107). No book text is committed. The template compiles as an overlay on the base sheet through the shared compiler, so the change history lists every field it set.

- **Applied.** Spell resistance HD + 5 (maximum 25), energy resistance by Hit Dice band (celestial acid, cold and electricity, fiendish cold and fire), darkvision 60 ft as an actor option. Where the base creature already has a better value, it is kept. Attacks, saves, AC and hit points are not recalculated.
- **Checked.** The fiendish dire rat equals MM1's sample Fiendish Dire Rat (p.107): AC 15, touch 14, 5 hp, SR 6, cold and fire 5, darkvision 60, the same saves and the same bite. The sample's combat span is pinned too.
- **Refused.** Bases outside the template's types or alignments, and Hit Dice 4 and up, because damage reduction "n/magic" has no bypass on a card.
- **Recorded, not run.** Smite Good and Smite Evil, because no actor carries an alignment. The type change and minimum Intelligence go into the card notes.
- **Live.** The evoker summons the fiendish rat, and a second evoker casts at it. Over 40 seeds, rays and missiles roll against SR 6 and cold resistance 5 reduces each cold packet. The kernel turn matches on the reference dice for 8 seeds. [Tests](../tests/test_creature_templates.py)

## Summons in the campaign pit

The control evoker joins Rilvyr's side of the dated pit, Arik against Rilvyr, in the measured, open and bound modes. It summons the fiendish dire rat on its first turn. The pit's cards, positions and controllers are unchanged. Neither creature has a sourced hybrid Dodge, so each carries a labelled `dodge_override`.

- **Order and duration.** The rat acts immediately after its caster. It arrives on round 2 and is gone from round 5, unless it falls first.
- **Participation.** The rat attacks Arik, and Arik takes the caster as a target. In the open and bound modes, Arik disables the caster before the casting completes, so the summons fails. Both the completed and the failed outcome are reached.
- **Kernel.** The kernel turn matches the Python roster turn by turn on the reference dice in all three modes. [Tests](../tests/test_campaign_summons.py)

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
- Being flat-footed before a creature's first turn can now be derived: `roster.start(..., opening="initiative")` makes every creature flat-footed until its first regular turn (PH p.137, pinned in `scripts/opening_pins.json`). Combat Reflexes and a recorded `dex_denial_loss` of 0 (Uncanny Dodge) keep their exceptions. `opening="declared"`, the default, keeps the per-actor `flat_footed` declaration, so committed fixtures are unchanged. [Tests](../tests/test_flat_footed_opening.py)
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

`roster.awareness(state, id)` reports `located`, `pinpointed`, `direction` and `unlocated` creatures (see below). `Sensing` in [the control tests](../tests/test_control_fixtures.py) covers hits and misses, the concealment roll, the fix ending on movement, and reach. `SensingReceipts` re-derives the pins where the local extraction exists, and is skipped otherwise.

### Hearing and special senses (SRD 3.5)

The shared sensing rules are in `scripts/sensing.py`. Their source is the published SRD 3.5 "Special Abilities and Conditions" page: Invisibility with its Listen table, Blindsight and Blindsense, Tremorsense and Scent. The mirror used was `https://srd.dndtools.org/srd/basic/abilitiesAndConditions.html`, because d20srd.org refuses automated fetches. SHA-256 receipts of the four spans are in `scripts/srd_sensing_pins.json`. The SRD table resolves the rows that the private DMG extraction garbled: a door is +5, not the OCR's +4, and the full-speed row is the Move Silently result −4.

Four levels of knowledge stay distinct in `roster.awareness`:
- **Aware** (`unlocated`): the observer knows the creature exists.
- **Direction** (`direction`, a bearing): heard or smelled "over there somewhere" since the observer's last turn.
- **Pinpointed** (`pinpointed`): the square is known. Actions that can legally use it may target it, and an unseen creature keeps total concealment (a 50% miss chance). Pinpointed creatures are never chosen automatically. A fix from a hit or a Listen check ends when the creature moves.
- **Located** (`located`): seen. Sight, or blindsight in range, overcomes concealment.

An action that needs sight is refused against a creature that is only pinpointed ("requires sight of the target"). Magic Missile is one: the SRD lets it strike unerringly except against total concealment. The cone spells are the other, since they aim at a visible anchor. Attack rolls such as the quarterstaff may use the pinpoint.

**Hearing.** When the scene sets `hearing`, each creature makes a free Listen check at the start of its turn against every enemy it neither sees nor locates by a sense. It hears only enemies that made sound since its last turn. The event records:
- the table row;
- the Move Silently roll, bonus and total, where the row uses it;
- the base DC, the distance modifier (+1 per 10 ft) and the obstacle modifier (each `door` zone crossed +5, each `stone wall` zone +15), and the resulting DC;
- the Listen roll, bonus and total;
- the result: `not heard`, `detected` (awareness and direction) or `pinpointed` (beats the DC by 20).

Rules and interpretations:
- **Totals.** Listen and Move Silently come from the sheet's `skills` totals. A missing total records `unresolved` and rolls no dice. The SRD's untrained Dexterity-check fallback needs the sheet's armor check penalty, which no control sheet carries.
- **Activity rows.**
  - A creature that used an ability is "in combat" (DC 0).
  - Movement up to half its speed uses the Move Silently result; more than half uses the result −4. The table's movement modifiers are used as the speed penalty, so the Move Silently skill's own speed penalties are not added again.
  - The roster has no run or charge action, so the −20 row is never produced.
  - A creature that held still has no table row and makes no sound.
  - An actor with `audible: false` is never heard.
- **Off by default.** Hearing is off unless the scene enables it, so recorded replays draw no extra dice.

**Special senses** apply only when the sheet's or scene actor's `senses` names them, with a range from the creature's description:
- Blindsight in range sees. This matches Temple+ (`CanSeeWithBlindsight`): no line-of-effect test and no concealment miss chance.
- Blindsense in range with line of effect pinpoints, and an unseen target still has total concealment. Temple+ (`CanSenseWithBlindsense`) agrees on targeting and concealment. It omits the SRD's line-of-effect condition, which is kept here.
- Tremorsense pinpoints creatures within range that are on the ground and acted or moved since its last turn, while the sensing creature is itself on the ground.
- Scent within range gives awareness. Declaring `note_scent` (a move action, so no movement that turn) gives the direction. Scent within 5 ft pinpoints.
- Wind and strong odours are not modelled, so scent uses its 30 ft base.

The dire rat control now carries scent from its MM1 stat block. The control sheets' Listen and Move Silently totals come from their MM1 Skills lines (receipts in each `source`). The evoker's totals are labelled constructed values.

**Unpublished senses.** Any other sense must state its `source` and what it `determines`: presence, direction, location or sight. Without them the sheet or scene is rejected ("unsourced sense").

Tests: [`tests/test_sensing.py`](../tests/test_sensing.py). They cover:
- every part of a Listen check, including its dice;
- detection without a position, and pinpointing on combat noise;
- a stale fix after movement;
- obstacles and the movement rows;
- an unresolved skill, and hearing off by default;
- a Magic Missile refused against a pinpoint while an attack roll proceeds;
- each published sense, and the sourcing rule for unpublished ones.

`Receipts` re-derives the pins from a saved copy of the page when `NEW_PATH_SRD_PAGE` names it. The DMG struck/pinpointed receipts in `scripts/sensing_pins.json` are unchanged.

### Retsu

- **Historical replay.** The rehearsal keeps its recorded state. Retsu knows another body exists and lacks its location. The scene enables no hearing and declares no senses (`RetsuRecordedState`, run with the private journal).
- **Fresh run.** By [owner ruling](GM_RULINGS_REQUIRED.md#retsu-spiritual-sense-fresh-runs-7-december-2026) (7 December 2026) her spiritual sense gives presence and direction within 60 ft, walls do not block it, and it allows no targeted attack on its own. `examples/roster/retsu_fresh.py` declares it (`determines: "direction"`) and refuses the historical replay state; `RetsuFreshSense` in `tests/test_sensing.py` covers it. Hearing applies to the Aspect only on turns when it makes sound; mark it `audible: false` if the source says it is silent.

**Temple+ comparison.** Temple+ (GrognardsFromHell/TemplePlus `critter.cpp`, `combat.cpp`) is the existing 3.5 implementation checked for these mechanics. It has no Listen detection of invisible creatures, no tremorsense and no scent, so those come from the SRD tables with nothing to reuse. Temple+ excludes ethereal targets; here, ethereal actors are already on another plane. Its range test is strict (`<`). The SRD's "out to a range" is read here as inclusive (`<=`).

Not implemented:
- Spot-based noticing (DC 20 within 30 ft, +20 to pinpoint).
- Groping into two squares.
- Attacking an unpinpointed square.
- Wind and strong odours for scent.

## Dismissal

A sheet ability with transcription `Dismiss Summon Monster I` and params `level` and `rule` compiles through `combat_spells.compile_dismissal` from the pinned SRD spell text. The spell's Duration line must end "(D)". Its Close range (25 ft + 5 ft per two caster levels, so 30 ft at caster level 3) limits how far the caster may stand from the creature. Its verbal component makes the dismissal verbal. `scripts/summon_receipt.py` pins two PH spans of the local extraction: the "(D) Dismissible" paragraph (p.176) and the Summon Monster 1st-level list (p.287), which names the fiendish dire rat. No book text is committed.

- **Rule.** A standard action (`main`) that does not provoke, has no cost and refunds nothing. It is manual, so the automatic controller never chooses it.
- **Effect.** It ends the caster's first active creature, in summons order, from the named rule that is within range. The record becomes `dismissed` with `until` set to the current round, and the creature is absent from then on.
- **Refused.** A dismissal naming no summoning rule is refused at start. Rejected with state unchanged: no active creature (before the casting, or after expiry), and a creature out of range.
- **Kernel.** Since #181 the kernel turn resolves `dismiss`. Each Live scene and each rejection matches the Python reference turn by turn on the same dice. [Tests](../tests/test_summon_dismissal.py)
