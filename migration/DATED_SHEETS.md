# Phase 4 source reconciliation

## Arik, surface level 20

The [character record](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) as of December 6, 2026 and its [mastery ruling](https://app.notion.com/p/42ee821484b081bab0b3d0dddeb16aff) govern this fixture. The selected sheet has Monk 11, Rogue 7 and Warlock 2. Its +20 BAB is exceptional. That ruling does not increase Monk level. Earlier campaign dates require their own sheets.

| Field | Selected value | Scope |
|---|---:|---|
| HP | 232 | The 312 carrier is a separate conditional profile |
| AC and touch | 33 and 32 | Ordinary surface state |
| Initiative and grapple | +11 and +28 | Before situational modifiers |
| Fortitude, Reflex, Will | +14, +19, +15 | Additional context modifiers must be tagged |
| CP | 921 | Three unspent. The complete construction remains unitemized |
| Unarmed Parry | 14 | Before conditions and repeat penalties |

The sheet grants Power Attack by individual swing. In a pit plan, use an array such as `"power_attack":[5,0,3,1]`. The engine consumes one entry per attempted melee swing, including reactions until the next own turn. Missing entries mean zero. A scalar repeats the same choice. The cap is five. A Cleave continuation inherits the original exchange. Two-handed Tempest and Storm sword profiles receive twice the expenditure as damage. Talon swings take the declared amount 1:1: the owner ruled on 7 December 2026 that the Talons are magical, not natural, weapons. That supersedes the dated note granting natural status for Multiattack, and the owner dropped Multiattack from Arik.

To use Narrow Measure in both hands, declare `{"form":"Narrow both","main":"Narrow both routine"}`. Its base damage bonus rises from seven to nine. Parry changes from 13U to 14. Both grips refer to the same item. Losing it blocks either grip until recovery. Switching grip at an own-action boundary does not draw or stow the item.

The pit now marks Narrow Measure and Tempest as held items with independent ownership and action receipts. The dated sheet establishes that Narrow Measure is always carried and that Tempest is a real held weapon. Bundled 3.5e receipts establish the move-action draw and stow costs. A qualified Quick Draw receipt makes only the draw free. It does not waive stowing another weapon. A same-item transition such as Tempest to Storm does not draw or stow anything. An explicit deliberate drop uses the sourced free action, leaves the item on the actor's square and blocks every alias form until retrieval. Forms without explicit timing retain their earlier behavior because the archive does not establish their equipment operation. These rules cover own-turn transitions. Provoking stows can be interrupted before the form changes; undeclared equipment operations remain open. See [the provenance audit](EQUIPMENT_TRANSITIONS.md).

The pure Monk routine and single attack now declare the normal unarmed opportunity trigger and suppress it only through Arik’s passing Improved Unarmed Strike receipt. Grasp likewise declares its conditional grapple-start trigger and suppresses it through Improved Grapple. Removing either receipt restores the trigger in controlled tests. Mixed Kicks and Talons is not classified by this ruling.

Slow Fall reduces effective height by up to 50 feet when an enabled actor loses flight in a scenario zone tagged `wall_contact`. Use that tag only when the scenario establishes a usable adjacent surface throughout the descent. The map does not infer contact from nearby scenery.

## Rilvyr, proposed reconstruction

The [native ledger](../examples/characters/rilvyr-native.json) reproduces the December pit dossier. Its 765 native points plus 75 purchases total 840. Combat Reflexes is charged once. Removing the proposed Skill Focus would give 830 and reduce Concentration by three. Charging both Reflexes purchases separately would give 850. The compiler verifies the arithmetic. It cannot establish campaign approval of package prices.

DX 17 and HT 15 give Basic Speed 8. With Combat Reflexes, unencumbered Dodge is 12. Broadsword 23, Combat Reflexes and Enhanced Parry give Parry 16. With the proposed repeat penalty of two, the third comparison ties Dodge at 12. The controller favors Dodge on ties. Native HP 20 is separate from hybrid HP 228.

### Conditional defenses

The proposed dossier folded several conditional bonuses into the duel totals. The measured fixture now starts at AC 34, touch 22 and Reflex +17. Designating Arik adds one AC against him. Speed adds one AC and one Reflex while active. Battle Clarity adds three Reflex while eligible. The normal opening is therefore AC 36, touch 24 and Reflex +21. Native Dodge remains 12.

Use actor dodge_target for an opening designation or a visible enemy ID in an own-turn plan to change it. A qualifying stun removes seven Dexterity points, suppresses the designated bonus and the implemented dodge bonuses, and applies the existing two-point stun penalty. In the ordinary opening this gives AC 25. Critical turn suppression alone does not remove Dexterity. Other loss conditions still need review.

Tome of Battle, Warblade class features, pp. 22–24, distinguishes Battle Cunning from generic loss of Dexterity. The proposed fixture follows the published flat-footed or flanked trigger. Explicit opening flat_footed lasts until that actor’s turn. To adjudicate a flank for the acting character this turn, supply flanking with the affected enemy ID. No automatic geometry inference is made. The +3 melee damage excludes ranged and replacement-damage profiles. The generic flanking attack modifier and complete surprise rules remain outside this scoped feature. Battle Clarity is suppressed while flat-footed. Insight stacking against future overlapping sources still needs review.

Alternate equipment, additional conditional grants and proposed package prices remain open. Earlier exported sheets retain their original assumptions. Recompile from the updated pit inputs to use the new treatment.

## Feat acquisition

Recompile older exports to include selection evidence. The pit fixture records the proficiency choices separately so a prerequisite for one choice cannot qualify another. The checks add no second bonus to existing totals. Rilvyr’s proposed Fighter-first history checks all seven slots against the assumed starting attributes and proficiencies and only previously acquired selections. This demonstrates a possible progression under those assumptions. It grants no campaign approval.

## Level-20 movement skills

On 7 December 2026 the [character page](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) contained two learned-skills tables. The Training and advancement table following the level-20 ledger gives Tumble +14 and Balance +14. The older Core Statistics section gives +13 for each. The level-20 fixture uses the former totals directly, with no further Dexterity addition. GURPS Acrobatics 13 is a separate value.

The spatial resolver reads explicit Tumble totals from 3.5 and hybrid sheets. A scene override, including zero, takes precedence for that scene. Events preserve the sheet value, applied bonus, source and die. Balance is recorded only. The proposed Rilvyr calculation follows below. No automatic tactical preference or campaign change follows.

## Proposed Rilvyr movement totals

The private December pit dossier Rilvyr.md (SHA-256 0cc85a4ad9d034eaef185f35c7df4353a728c1ad3c5158d469cb8b2e8e3e0cdf) supplies proposed ranks and equipment. These are regression inputs only.

For the equipped fixture, Tumble and Balance each have 10 ranks and Dexterity 24 contributes +7. The 15 Jump ranks give Tumble +2. The 10 Tumble ranks give Balance +2. The mithral shirt reduces the ordinary chain shirt check penalty to zero. Both totals are therefore +19. This assumes the stated loadout and unrestricted movement. Recalculate after gear or load changes. The maximum Dexterity allowance for AC does not cap either skill. Native Acrobatics remains separate.

Rules used include [Jump](https://www.d20srd.org/srd/skills/jump.htm), [Tumble](https://www.d20srd.org/srd/skills/tumble.htm), [armor](https://www.d20srd.org/srd/equipment/armor.htm) and [mithral](https://www.d20srd.org/srd/specialMaterials.htm).

## Importing ranks separately from check totals

A 3.5 or hybrid text sheet can include these fields.

    system: 35
    skill_ranks.Ride: 1
    skill_ranks.Martial Lore: 8
    skills.Tumble: 14

JSON accepts the corresponding nested mappings. The same text reader handles DOCX paragraphs. Whole and half ranks are accepted. Duplicate case variants, negative values and booleans fail validation. Missing ranks remain unknown. Explicit zero fails a positive minimum. Check totals and native GURPS values cannot satisfy a rank prerequisite.

The current SRD index supplies rank clauses for Mounted Combat, Mounted Archery, Ride-By Attack, Spirited Charge and Trample. The audit propagates unresolved and failed dependencies through chains. This checks current prerequisites only. It neither validates acquisition dates nor implements those feats in combat.

Rilvyr's proposed dossier allocates 75 Fighter and 56 Warblade points. The nine rank entries preserve those allocations, including the combined Intimidate investment. The fixture gains no mounted feat. Arik has explicit movement totals without inferred purchased ranks.
