# Open rulings for certification

No decision here changes a sheet. Check current ratifications before escalating any surviving conflict.

* Does Patient Defense modify AC only or also affect native Dodge? Keep the alternatives separate to detect double counting.
* Does substituted Insightful damage multiply on a critical? Report both interpretations with matched starting conditions.
* Does Storm Form persist through disarm? Track form and held equipment independently until settled.
* Which transitions consume Ready and when do equipment bonuses change? Test interruption before and after payment.
* What precision does each sense permit? Separate awareness from exact targeting. The published SRD 3.5 hearing table and the blindsight, blindsense, tremorsense and scent rules now run ([independent sensing](CONTROL_FIXTURES.md#independent-sensing)). Still open:
  * **Retsu, fresh run.** A source must state what her spiritual sense determines about the Aspect: presence, direction, location or sight. Hearing applies to the Aspect only when it makes sound.
  * **Retsu, historical replay.** It keeps the recorded state: she knows another body exists and lacks its location.
  * **Campaign-specific senses.** Any other such sense needs the same source.

These questions do not block scheduler work. Label affected runs provisional.

* How long should a stun inflicted during the target’s own turn last? See [the paired duration trial](STUN_DURATION.md). The critical injury turn-loss rule is independent.

* For the measured Death Throes pit, the scene still needs an authoritative save type, DC, success effect, odd-point assignment and affected targets. The default batch identifies the affected bouts as pending lethal resolution. See [the binding contract](DEATH_THROES.md).

* Does Punishing Stance's extra 1d6 add to Insightful Strike's replacement damage? The engine currently excludes it, and [the repertoire coverage](RILVYR_REPERTOIRE.md) pins that behaviour. The result is provisional until ratified.

* Which Power Attack category applies to Arik's Sovereign Talons? Twenty-four Talon profiles are listed under "Unclassified melee profiles" in the [character inventory](CHARACTER_INVENTORY.md). The dated Multiattack ruling makes the Talons natural only for that prerequisite. Until a ruling, Talon Power Attack entries must stay zero.

* Arik's Precise Shot profile and a native unarmed Parry value both lack source evidence on the dated sheet. Supply the category and value, or confirm that they are absent.

* What fused d20 values does a standalone GURPS 4e sheet take in an encounter? Rilvyr's native GURPS sheet compiles, but it is refused for play until a reviewed overlay supplies fused HP, max HP, AC, DR, initiative, BAB, saves and an executable main action, and maps or excludes Rapid Strike (`repeat`). Its attributes give only candidate d20 ranges. The [translation test](../tests/test_native_translation.py) runs the path with labelled test-only values. Those values are not a conversion.

## Hybrid Dodge for converted 3.5 creatures (7 December 2026)

Converted 3.5 sheets, including the control hobgoblin and evoker, declare a GURPS Parry (`defense`) but no Dodge. The resolver treats a missing `dodge` as 0, so these creatures automatically fail active defense against ranged attacks and rays (combat log sample `interrupt-7`, Ray of Frost: "Dodge 8 vs target 0"). Owner direction, 7 December 2026: import the source sheet, mark a missing hybrid Dodge unresolved, and require a sourced value, the existing native derivation with sufficient inputs, or a labelled fixture override where Dodge is needed. No general 3.5-to-GURPS Dodge conversion is approved. This is implemented; see [CONTROL_FIXTURES.md](CONTROL_FIXTURES.md#hybrid-dodge-basis). Still open: Dodge values for any converted creature that needs one in a historical scenario. Those scenarios stay unresolved until a value is supplied.
