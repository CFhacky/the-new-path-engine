# Rilvyr repertoire coverage

Each case runs in the live resolver on Rilvyr's compiled sheet. `pit.prepare` builds that sheet from `rilvyr.json`, `rilvyr-native.json`, the `rilvyr-training.json` ledger and the `rilvyr-preparation.json` selection, through `qualification.prepare_repertoire`. Generic fixture tests, such as `test_wall_and_pearl.py`, don't count toward this table.

Each rejection asserts its reason. It also asserts that Rilvyr's unit state (reactions, spent list, modifiers, pools), the open window and both hit-point totals are unchanged.

| Entry | Window and expenditure | Legal live case | Rejected live case (reason) |
|---|---|---|---|
| Wall of Blades | `before`, would-hit only. Spends one reaction. Prepared, spent until recovered | [test_wall_of_blades](../tests/test_rilvyr_repertoire_live.py): AC becomes max(current, 1d20+30) | Spent (`spent or cooling down`), no incoming hit, Dexterity denied, no reactions |
| Iron Heart Focus | `save`, after a failed save. One reaction. Prepared | [test_iron_heart_focus](../tests/test_rilvyr_repertoire_live.py): a failed 1 is rerolled to 20 and the save passes | Spent (a later failure stands), no reactions |
| Moment of Perfect Mind | `pre_save`, Will only. One reaction. Prepared | [test_moment_of_perfect_mind](../tests/test_rilvyr_repertoire_live.py): Concentration +31 replaces the Will bonus | Fortitude (`not Will`), and an automatic Fortitude save leaves it unspent |
| Iron Heart Surge | `main`. Purges one declared group, +2 attack until the end of the next turn. Prepared | [test_surge_can_remove_a_declared_condition_without_removing_the_others](../tests/test_qualification_tactics.py) | No qualifying condition, unsupported group, second use and auto main ([test_surge_condition_and_recovery_gate](../tests/test_qualification_tactics.py), same test as the legal case) |
| Quicksilver Motion | `swift` stride. Pays an extra move. Prepared, manual | [test_mobile_preparation_pays_for_extra_movement](../tests/test_qualification_tactics.py), [test_live_resolver_accepts_readied_and_rejects_unreadied](../tests/test_repertoire.py) | Unreadied in 35 preparations, and Quicksilver plus a swift Recover in the same turn |
| Insightful Strike | `main`. Damage is 1d20+31 and replaces weapon damage. Prepared | [test_insightful_strike](../tests/test_rilvyr_repertoire_live.py): raw damage equals the d20 roll plus 31, with no Punishing rider | Spent, recovery lock |
| Greater Insightful Strike | `main`. Damage is twice (1d20+31). Prepared | [test_greater_insightful_strike](../tests/test_rilvyr_repertoire_live.py) | Spent, recovery lock |
| Pearl of Black Doubt | `miss`, free. +2 AC per melee miss within reach, stacking until the start of his next turn | [test_pearl_of_black_doubt](../tests/test_rilvyr_repertoire_live.py): two misses give +4 with no reaction spent | No melee contact, Punishing active (`effect already active`) |
| Punishing Stance | `initial` or entered with a swift action. −2 AC, +1d6 physical on ordinary melee | [test_punishing_stance](../tests/test_rilvyr_repertoire_live.py): AC drops by 2, and a landed Ordinary hit carries a 1–6 physical rider that is absent under Pearl. [test_stances](../tests/test_qualification_tactics.py) covers the swift entry and exit | Entering when already active (`effect already active`). Pearl while pressing |

Resolver fix: a rejected `fire` used to add `manual: False` to the open window. The window is now restored exactly.

Ratified 7 December 2026 ([GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md#insightful-strike-7-december-2026)): Punishing's +1d6 does not add to Insightful replacement damage, and substituted damage applies once on a confirmed critical ([test_insightful_critical_applies_once](../tests/test_rilvyr_repertoire_live.py)). The kernel resolves both.
