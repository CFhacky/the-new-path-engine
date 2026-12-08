# Open rulings for certification

No decision here changes a sheet. Check current ratifications before escalating any surviving conflict.

The owner answered every open item on 7 December 2026 (sections below). The owner ruled on 8 December 2026 that Assertion, storm Balor and storm Wave come from the body ([below](#body-sourced-storm-abilities-8-december-2026)).

Opened 8 December 2026: what the roster turn should do with the fused_round declarations it refuses ([below](#legacy-combat-runners-on-the-roster-8-december-2026)).

Still open, unchanged:

* What precision does each sense permit? Separate awareness from exact targeting. The published SRD 3.5 hearing table and the blindsight, blindsense, tremorsense and scent rules now run ([independent sensing](CONTROL_FIXTURES.md#independent-sensing)).
  * **Retsu, historical replay.** It keeps the recorded state: she knows another body exists and lacks its location.
  * **Campaign-specific senses.** Any other such sense needs a source stating what it determines.

* What fused d20 values does a standalone GURPS 4e sheet take in an encounter? Rilvyr's native GURPS sheet compiles, but it is refused for play until a reviewed overlay supplies fused HP, max HP, AC, DR, initiative, BAB, saves and an executable main action, and maps or excludes Rapid Strike (`repeat`). Its attributes give only candidate d20 ranges. The [translation test](../tests/test_native_translation.py) runs the path with labelled test-only values. Those values are not a conversion.

These questions do not block scheduler work. Label affected runs provisional.

## Ratified 8 December 2026

### Older combat runners on the roster and kernel turn (8 December 2026)

Owner ruling, 8 December 2026, as passed to this work (the owner's verbatim words are still to be recorded here): the older combat runners go through the shared roster and the kernel turn; no combat path stays on Python-only orchestration.

Implementation notes for the two-actor loop of `scripts/characters.py` (start, step, run). These are implementation choices, not owner rulings ([CHARACTERS.md](../CHARACTERS.md#first-run)):

* It builds the pair with `roster.start` and steps it on the kernel turn by default, with `--python` as the explicit rollback to the Python roster reference.
* The pair is placed 5 ft apart: one square, the space and natural reach of a Medium creature (PH 3.5 p.149, Table 8-4), as in the control duel.
* Duel-resolver behaviour the roster lacks is refused, not approximated: the score goal (`--goal`), a fixed duel distance (`distance_ft`) and checkpoints written by the duel resolver.
* A mutual knockout now scores as a draw (pending ruling, below). `characters.py run` flags each one: `mutual_knockouts` counts them and `pending_ruling` names the open question; `run_surface.py` adds a "mutual knockouts (pending ruling)" column to summary.csv.

Still with the owner:

* **Mutual knockout.** When both sides go down in one turn, the duel resolver gave the fight to the second sheet; the roster records a draw. `characters.py run` now records the draw and flags it as above. Confirm the draw, or rule otherwise for both.
* **Score goal.** Should the roster gain the duel's score goal (a side concedes once the other has scored the goal), or does `--goal` stay refused?

### encounter.py and fused_round on the roster and kernel turn (8 December 2026)

Owner ruling, 8 December 2026: the older combat runners are routed through the shared roster and the kernel turn, so no combat path stays on Python-only orchestration. `scripts/encounter.py` and the `scripts/fused_round.py` command line now run each declared turn as a two-actor roster scene (`roster.start`) on the kernel turn by default, with `--python` (`python=True`) as the explicit rollback to `roster.step`. On the dice the kernel turn consumed, `fused_round.resolve_round` reproduces every strike and record ([tests](../tests/test_encounter_kernel.py)). No rule value changed, no book text is involved, and no committed trace or fixture was regenerated.

Seed compatibility: seeds recorded before this change do not reproduce under the roster runner. Each turn now seeds a roster scene from the first 48 bits of SHA-256 over `"{seed}/{index}"`; the earlier encounter.py drew from `random.Random("{seed}/{index}")` and `fused_round.py --seed N` from `seeded(N)`. `--python` is the roster rollback, not the earlier stream. Replaying or resuming an earlier archive needs the encounter.py and fused_round.py of the commit it was recorded at. The output carries no stream-version field, so a cross-version resume is not refused automatically; whether to add one is for the owner.

Still open. Each is refused with a named `kernel_bridge.Unsupported` reason until the owner decides whether, and from what source, the roster turn gains it:

* **Stance declaration.** The kernel carries and unwinds a fused stance (`stance`, `stance_defense_delta`) but nothing declares one. Only All-Out's +4 to-hit and loss of active defenses is in SKILL.md; the Aggressive and Defensive numbers in `fused_round.STANCES` are the script's own unsourced spread. A turn declaring any stance but Guarded is refused.
* **Strike talents.** Strike Mighty Blow, Strike to Injure and Blood-Rite Fury have no roster profile field (the kernel hardcodes `strike_to_injure_bonus` 0).
* **Targeted strikes** (vitals, neck, limb) and **`ignores_armor` weapons.** The roster profile has no hit-location declaration, and skips DR only for typed energy and rays.
* **Several struck participants in one turn** (Whirlwind with a strike per target) and **mixed Deceptive Attack spends** within one routine. The roster turn strikes one opponent with one spend per profile.
* **Block.** The roster selects only Dodge or Parry ([MECHANICS_INVENTORY](MECHANICS_INVENTORY.md)).
* **Mob morale.** `fused_round.check_morale` (2d6 against 7, −2 with the leader down; the script's own ruling, not a sourced test) has no roster or kernel step. A turn whose listed targets include a mob with a due test is refused; a mob below every threshold runs.
* **A participant already down, and strikes after it drops.** The roster ends the encounter when a side is down, so a turn by or against a participant at 0 HP or below (or unconscious) is refused, and an iterative routine stops once the struck participant drops. fused_round kept striking and rolled the crit table for each below-zero hit.
* **A staggered actor.** The roster lets a staggered actor (nonlethal damage equal to current hit points; 3.5e PH p. 146) take one standard action, and the declaration compiles a full-attack routine, so the turn is refused. fused_round resolved the whole routine. Whether the roster turn should instead strike once as a standard action is for the owner. A staggered participant can still be struck.
* **StrikeHooks.** Python callbacks cannot run in the kernel turn; `encounter.resolve_encounter` refuses them. They stay on the reference `fused_round.resolve_round`.
* **Retsu rehearsal playback.** `examples/roster/rehearsal.py` subclasses `roster.Turn` and replaces each carrier ability's effect with a journal event bundle, which `scripts/replay_journal.py` resolves through `fused_round.resolve_round` with its `Rules` hooks; `scripts/combat_log.py` (`retsu`) records it. The playback is journal code and stays in Python. Routing it through the kernel needs a bundle op: a sheet effect naming a bundle in the static `bundles` state key (the kernel already treats it as static), whose kernel step replays each retained declaration (strike, dice, check, save, automatic) against the tape, with the `Rules` hooks (favored rolls, natural limits, 50% miss chances, precision and energy riders after DR, damage immunity) expressed as declaration data rather than Python. Whether to build it is for the owner.

## Ratified 7 December 2026

The owner's words are quoted. No book text is involved, and no SHA-256 receipt changes.

### Milestone 6 policy inputs (7 December 2026)

Owner ruling: "M6 as suggested, 10 none", on the Milestone 6 proposal's sixteen questions (personality, familiarity, skill level, opponent modelling). Answers 2, 12 and 13 fall away with the options not taken.

* **Personality (1, 3, 4, 5).** Combat caution settings, not the personality engine. They live per fighter in the fight setup, like `reserve_save` and `adaptive`. Arik is neutral, as before. Overconfidence and Stubbornness lower Rilvyr's caution slightly. "Slightly" is one step (`caution: -1`): under the cautious ranking he no longer takes the guard stance only because he has not yet seen Arik idle. Half health and pressure still put him on guard. The reason is recorded as "press before seeing the opponent idle (lower caution)".
* **Heal cut-off (6).** A third of maximum HP replaces the fixed 22. With Arik's 232 HP that is 77. It shipped in the Python and Rust rankings together (#161). Arik may heal only at a quarter of his maximum (58), so the hold no longer fires for him.
* **Combat Familiarity (7).** Once per bout, unchanged.
* **What Rilvyr can see (8).** Opening eligibility no longer reads the opponent's sheet `contests`. When the opponent has no entry for the opening, the attempt spends the once-per-bout check without a roll, and the window chooses again.
* **Familiarity (9, 10).** Knowledge of the specific opponent, set per fighter (`familiar`). It counts as already having inspected that opponent. Arik and Rilvyr have no prior contact, so the default is none.
* **Skill level (11).** Tiers set per fighter (`skill`): novice plays sheet order, middle the plain ranking (revision 1), veteran the cautious ranking (revision 2). Both fighters are veteran. A novice's trace records "sheet order (novice tier)".
* **Opponent modelling (14).** Deferred until Milestones 2 and 3 close.
* **Training (15).** Rilvyr-only training evidence is enough.
* **Int and Wis (16).** They do not feed choices yet.

The paired comparisons are in `migration/owner_settings.py`. They run seeds 5000–5023 with values fixed before the run, compare the first differing decision on each seed with its recorded reasons, and give win rates with a 95% Wilson interval. The Rust ranking (`native/src/turn.rs`, `select`) applies caution and per-fighter tiers as the Python ranking does, and whole bouts using them replay identically on the kernel. Familiarity needs no port, because the kernel already reads `assessed`.

### Death Throes scene terms (7 December 2026)

Owner ruling: "1 as suggested". Arik's Death Throes resolves as a Reflex save by every creature in the 30-foot burst that passes the presence, plane, distance and path checks, allies included and Arik excluded, against DC 10 + half Arik's Hit Dice + his Con modifier. A success halves the damage (Evasion and Improved Evasion apply), and the odd point goes to fire. The owner then ruled the Con to use: 22, the bound card's ("26"). With HD 20 (monk 11, rogue 7, warlock 2) the DC is 26 on every pit card.

This is the pit's default binding (`pit.ratified_death_throes`). The roster accepts `targets: "burst"`, and the kernel resolves the trigger. `--omit-death-throes` restores the old omission for comparison; `--death-throes PRIVATE_JSON` still overrides. See [DEATH_THROES.md](DEATH_THROES.md).

Measured pit, adaptive revision 2, seeds 5000–5249, all 7 December rulings applied: Arik 222, Rilvyr 28, no pending bouts; Death Throes fires in 49 (at DC 23 it was 221–29). With `--omit-death-throes`: Arik 201, 49 pending. Before the rulings: Arik 164, 86 pending.

### Precise Shot (7 December 2026)

Owner ruling: "3 yes, Lightning Arsenal no". Arik has Precise Shot. It binds to Eldritch Blast, a ranged touch attack profile (`shoot_into_melee`), and removes exactly the −4 for firing into melee; the event cites the feat receipt. Lightning Arsenal takes the −4 and Precise Shot does not remove it (`precise_shot: false`). Both engines resolve it.

### Native unarmed Parry (7 December 2026)

Owner ruling: "derive it from his unarmed skill", by the standard GURPS formula skill/2 + 3, rounded down. The owner then supplied the skill ("26 skill"): Arik's unarmed skill is 26, so his native unarmed Parry is 16. This owner-supplied value, ruled 7 December 2026, is its receipt; the owner then named the skill ("karate 26"). The monk form's Parry is now derived from it (`surface.ARIK_UNARMED_SKILL`, `surface.unarmed_parry`), up from the former fixed 14. The configuration's former unreceipted Karate 22 is replaced by the ruled Karate 26. The ruling does not cover Rilvyr ("no"): his empty-hand Parry stays unsourced. Measured regression with Parry 16: Arik 222, Rilvyr 28, no pending bouts.

### Patient Defense (7 December 2026)

Owner ruling: "7 AC". The +4 goes to d20 AC only, the current default. `--native-patient` stays as a comparison and is never the default; the two never both apply.

### Insightful Strike (7 December 2026)

Owner rulings: Punishing Stance's +1d6 "exclude", and substituted damage on a critical "no". Punishing adds nothing to Insightful Strike's replacement damage. A confirmed critical on substituted damage still skips the defense and uses the injury table, but the packet applies once (`confirmed crit x1`). The kernel no longer refuses Punishing. `--single-check` now changes no outcome. See [RILVYR_REPERTOIRE.md](RILVYR_REPERTOIRE.md).

### Storm Form through disarm (7 December 2026)

Owner ruling: "yes". The body form persists while Tempest drops: the pit maps `storm` disarmed to `storm talons`, blade routines stop, and retrieval returns to `storm`. The owner named the source ("stormform is from the stormheart node"). The dated sheet lists Storm Form under the Stormheart Node as a free toggle, "Sustained at will, no Fatigue cost" (receipt: "Arik level-20 sheet: Storm Form sustained at will", sha256 `4c944102258ef3e77cfba043549bbfd63d83769e6bd9d7ffd792d4c40a79520b`, the exact UTF-8 claim text), so it has no duration: it lasts until Arik ends it, impairment or the end of the encounter, as the engine already models. The owner then ruled that the surface fixture follows the pit ("1 yes"): its Storm Form now drops to `storm talons` on a disarm instead of monk, with the same Talon routines, Perfect Parry, response and Sovereign as touch attacks carrying Storm Form's +6d6 lightning (`tests/test_surface.py`, `test_storm_form_persists_through_disarm`). Settled on 8 December 2026: Assertion, storm Balor and storm Wave come from the body ([below](#body-sourced-storm-abilities-8-december-2026)).

### Body-sourced storm abilities (8 December 2026)

Owner ruling, 8 December 2026, answering "Do Assertion, storm Balor and storm Wave come from Arik's body or the blade?": "1 yes body" (relayed to this work by the coordinating session). They come from Arik's body, not the blade. A disarm or the loss of Tempest must not remove them.

Implementation (`examples/characters/surface.py`, `examples/characters/pit.py`). These are implementation choices under the ruling, not further owner rulings:

* **Assertion.** It runs in `storm talons`, the Storm Form left by a disarm. The pit's layered Assertion and the surface `command` fixture's Cosmic Assertion add `storm talons` to their forms. The pit's measured and bound Assertion already had no form gate.
* **storm Balor and storm Wave.** No blade is in hand after a disarm, so `storm talons Balor` and `storm talons Wave (one action)` keep each ability's cost, requirement and attack count and swing the Talons. These are the Talon packets of the `storm talons` routine, response and Sovereign of the 7 December disarm ruling: touch attacks with Storm Form's +6d6 lightning and the Talons' Stunning Fist declaration. As with `storm Wave` and `tempest Wave`, the pit does not mark the Wave `bypass_electric`. `storm Balor` and `storm Wave (one action)` remain the blade-form versions.
* The kernel turn reads these from the cards, so no Rust change was needed. `tests/test_body_storm.py` checks the gating, and checks that the reference and kernel turns resolve the Talon Balor and Wave identically on the same dice. `tests/test_arik_abilities_live.py` adds a legal and a rejected live case for each, and `migration/ARIK_ABILITIES.md` is regenerated.
* No other rule changed. Abyssal Sovereignty and Dream Knowledge stay gated to `storm` and `tempest`. A Dream Knowledge effect set before the disarm still meets the Talon Balor's requirement.
* The committed trace `migration/combat_log/pit-5001` is re-recorded (same 74 dice): the card now lists the two new rules, which changes its opening state.

Still with the owner (the form graph predates this ruling):

* **A disarm outside Storm Form.** A disarm in `tempest` (or `narrow`) leaves `monk`, not `storm talons`. The layered pit Assertion and the surface `command` fixture's Cosmic Assertion are gated to Arik's storm and tempest forms, so that disarm still removes them until he is back in Storm Form. Should Assertion run in every form, or only while Storm Form is up?
* **Raising Storm Form without the blade.** `storm` carries Tempest as its item, so after a disarm outside Storm Form, Arik cannot enter Storm Form (and reach `storm talons`) until he retrieves the blade. The 7 December ruling calls Storm Form a free toggle of the Stormheart Node. Should `monk` and `talons` offer `storm talons` directly?

### Ready (7 December 2026)

Owner ruling: "consumed". A readied action is consumed when it fires, even if the action is then interrupted; a trigger that cannot fire does not consume it. Equipment bonuses change at the moment an item changes hands. Both engines already behave this way.

### Off-turn stun duration (7 December 2026)

Owner ruling: "lasts through the targets next turn". A stun applied during the target's own turn now lasts through the target's following turn. `next_target_end` is the default in the reference and on the kernel; `current` remains an opt-in comparison. It extends both the skip and the AC −2 of Stunning Fist, the only stun source today. The critical injury turn-loss rule is independent. See [the paired duration trial](STUN_DURATION.md).

### Retsu spiritual sense, fresh runs (7 December 2026)

Owner ruling: "presence plus direction". She knows something is there and its direction, but not its exact location, and cannot target it precisely. The historical replay is unchanged. The owner's follow-up answers: range 60 ft, not blocked by walls, and no targeted attack against the Aspect from this sense alone. Implemented as an unpublished sense with `determines: "direction"` and no line-of-effect test (`examples/roster/retsu_fresh.py`); `RetsuFreshSense` in `tests/test_sensing.py` covers direction without a pinpoint, the refused attack, the range and a wall. A fresh run still needs a Retsu sheet or scene; the repository has only the journal playback.

### Talon Power Attack category (7 December 2026)

Owner ruling: "talons are magical and certainly not natural". Every Talon swing takes one-handed Power Attack (1:1). The shared claw profile carries `power_category: "one_hand"`, so all 23 Talon locations inherit it. The trip touch attack is not a Talon swing and stays unclassified. This supersedes the dated Multiattack ruling that treated the Talons as natural for that prerequisite, and the owner dropped Multiattack from Arik ("drop"). No code or sheet value carried it.

### Hybrid Dodge for converted 3.5 creatures (7 December 2026)

Converted 3.5 sheets, including the control hobgoblin and evoker, declare a GURPS Parry (`defense`) but no Dodge. The resolver treats a missing `dodge` as 0, so these creatures automatically fail active defense against ranged attacks and rays (combat log sample `interrupt-7`, Ray of Frost: "Dodge 8 vs target 0"). Owner direction, 7 December 2026: import the source sheet, mark a missing hybrid Dodge unresolved, and require a sourced value, the existing native derivation with sufficient inputs, or a labelled fixture override where Dodge is needed. No general 3.5-to-GURPS Dodge conversion is approved. The owner confirmed this approach ("ok"). This is implemented; see [CONTROL_FIXTURES.md](CONTROL_FIXTURES.md#hybrid-dodge-basis). Still open: Dodge values for any converted creature that needs one in a historical scenario. Those scenarios stay unresolved until a value is supplied.
