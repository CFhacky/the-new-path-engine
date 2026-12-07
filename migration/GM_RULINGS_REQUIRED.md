# Open rulings for certification

No decision here changes a sheet. Check current ratifications before escalating any surviving conflict.

The owner answered every open item on 7 December 2026 (sections below). Still with the owner: whether Assertion, storm Balor and storm Wave come from the body or the blade ([below](#storm-form-through-disarm-7-december-2026)).

Still open, unchanged:

* What precision does each sense permit? Separate awareness from exact targeting. The published SRD 3.5 hearing table and the blindsight, blindsense, tremorsense and scent rules now run ([independent sensing](CONTROL_FIXTURES.md#independent-sensing)).
  * **Retsu, historical replay.** It keeps the recorded state: she knows another body exists and lacks its location.
  * **Campaign-specific senses.** Any other such sense needs a source stating what it determines.

* What fused d20 values does a standalone GURPS 4e sheet take in an encounter? Rilvyr's native GURPS sheet compiles, but it is refused for play until a reviewed overlay supplies fused HP, max HP, AC, DR, initiative, BAB, saves and an executable main action, and maps or excludes Rapid Strike (`repeat`). Its attributes give only candidate d20 ranges. The [translation test](../tests/test_native_translation.py) runs the path with labelled test-only values. Those values are not a conversion.

* What do personality, familiarity and skill level mean for a combat policy, and where does each value come from? Milestone 6 asks for them for Arik and Rilvyr. No sheet, source or ruling defines them.
  * Personality: the policy could read the bands in `scripts/personality_roll.py` (Baseline, Pressured, Breaking) and the Notion axis state. It could instead take named tactical traits such as caution or aggression.
  * Familiarity: this could be prior knowledge of a specific opponent, carried from earlier encounters or journals. It could instead be familiarity with a style of fighting.
  * Skill level: this could be tiers of tactical competence, for example a novice who takes the first legal option and a veteran who uses the full revision 2 ranking. It could instead follow the character's own sheet skills.
  The independent-choices audit (`migration/independent_choices.py`) will measure whichever is chosen. Until then, the engine leaves these inputs out and adds no numbers for them.

These questions do not block scheduler work. Label affected runs provisional.

## Ratified 7 December 2026

The owner's words are quoted. No book text is involved, and no SHA-256 receipt changes.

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

Owner ruling: "yes". The body form persists while Tempest drops: the pit maps `storm` disarmed to `storm talons`, blade routines stop, and retrieval returns to `storm`. The owner named the source ("stormform is from the stormheart node"). The dated sheet lists Storm Form under the Stormheart Node as a free toggle, "Sustained at will, no Fatigue cost" (receipt: "Arik level-20 sheet: Storm Form sustained at will", sha256 `4c944102258ef3e77cfba043549bbfd63d83769e6bd9d7ffd792d4c40a79520b`, the exact UTF-8 claim text), so it has no duration: it lasts until Arik ends it, impairment or the end of the encounter, as the engine already models. The owner then ruled that the surface fixture follows the pit ("1 yes"): its Storm Form now drops to `storm talons` on a disarm instead of monk, with the same Talon routines, Perfect Parry, response and Sovereign as touch attacks carrying Storm Form's +6d6 lightning (`tests/test_surface.py`, `test_storm_form_persists_through_disarm`). Not yet settled: whether Assertion, storm Balor and storm Wave come from the body or the blade.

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
