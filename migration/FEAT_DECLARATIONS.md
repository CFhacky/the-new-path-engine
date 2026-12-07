# Phase 4 feat declarations

Use the existing turn plan in the roster or two-character resolver. Both declarations are optional, default to zero, require a passing named feat receipt and record its source hash. Recompile older sheets to obtain the new profile metadata. The automatic controller does not choose amounts yet.

## Arik

The [dated character rule](DATED_SHEETS.md) overrides the generic BAB ceiling. Declare individual swing values up to five. The generic profile exchange remains available to qualified sheets without this override. Light profiles receive no extra damage. Unarmed, natural and one-handed profiles receive the amount spent. Two-handed profiles receive twice that amount. Ranged profiles ignore the exchange. An unknown melee category rejects a nonzero exchange. Recompile older pit exports before use.

## Rilvyr

Supply `{"main":"Ordinary","expertise":3}`. Ordinary, Single and Reserve are explicitly marked melee attack actions. Prepared strikes do not automatically qualify. Activation follows Ready interruption checks. The ceiling is the lesser of five and BAB. The attack penalty and AC dodge bonus have equal magnitude. The bonus is suppressed during the implemented stun and learned Dexterity denial conditions. It does not raise native Dodge.

The source says the exchange lasts until the next action. The optional hybrid implementation uses the next own turn boundary, including intervening reactions in the current exchange. This interpretation requires review. Other sources of Dexterity denial and special opposed contests need separate coverage.

See [inventory](CHARACTER_INVENTORY.md) and tests/test_qualification_tactics.py. No character grant or encounter outcome changes campaign history.

## Cleave and Great Cleave

A qualified roster actor can follow a damaging melee drop with one attack using the same profile and attack bonus. The current roster treats nonpositive HP after survival effects as a drop. The actor stays in place. Eligible enemies must be present, perceived, within reach and unobstructed. Nearest wins, with initiative order breaking ties. Put actor IDs in scenario decline_cleave to opt out. A second follow-up in the round requires Great Cleave. Extra slots, Flurry slot labels and paid slots do not repeat.

Special contact, touch, scaled and once-only profiles need an independently identified ordinary follow-up. The resolver records that limitation. Non-HP incapacitation, discretionary target selection and reallocating remaining routine attacks remain open.

The four-actor test uses fragile synthetic opponents. It checks the same attack modifier on three successive rolls, ordinary versus repeated follow-ups, range, barriers, visibility, refusal and survival. Eleven checkpoints matched with the native kernel. No campaign outcomes follow from this fixture.

## Quick Draw and equipment actions

A form can declare a held item and its draw or stow action. Costs apply only when the held item changes. Grip changes and transformations between forms using the same item do not draw or stow it. A passing Quick Draw receipt converts an explicitly tagged move-action draw to a free action and is recorded in the event log. It does not waive a stow action.

The controlled Arik test enters Tempest from the unarmed form and completes the full Tempest routine. Removing the Quick Draw receipt makes that draw consume movement. A standard single attack remains legal and the full routine rejects transactionally. A separate measured-form test stows Narrow Measure before Talon use and confirms that Quick Draw does not erase the stow cost. The engine does not infer timing for forms that lack explicit equipment tags.

## Combat Reflexes

The live roster derives a separate attack-of-opportunity budget from the passing feat receipt and the sheet’s Dexterity. The movement trigger resolves one ordinary melee profile before the mover leaves a threatened square. Five-foot movement does not provoke. A qualified actor can use the budget while flat-footed. See [the controlled evidence and remaining triggers](OPPORTUNITY_ATTACKS.md).

Mobility uses its own passing receipt on the moving target. It adds four dodge AC only to the opportunity strike. The implemented stun and Dexterity-denial states suppress the bonus.

The shared source action table also drives standing, picking up a dropped item and sheathing a weapon. These trigger before the state change. Quick Draw itself remains non-provoking. Other listed provoking actions require their own live declarations before the resolver can call them.

Ability rules can carry a validated provoking-action declaration. Rilvyr’s three drow spell-like transcriptions use it and require scene-level spell-equivalent level and Concentration data. Failed disruption spends the declared pool. A constructed ranged declaration proves the reusable nonmagical path without classifying Arik’s Lightning Arsenal.

Feat exemptions are declarations rather than global inference. Arik’s pure Monk actions name Improved Unarmed Strike; Grasp names Improved Grapple. A passing qualification receipt records the exemption and prevents the opportunity. Removing that receipt from the compiled report restores the source-table trigger. Mixed Kicks and Talons remains outside this proof.

An explicitly tagged ranged profile checks whether its target is threatened in melee by the shooter’s team. Without Precise Shot it applies the sourced -4 attack penalty. A passing receipt removes exactly four points and is recorded on the attack. By owner ruling (7 December 2026) Eldritch Blast carries the tag and Precise Shot removes its penalty. Lightning Arsenal carries the tag with `precise_shot: false`, so it keeps the −4.

## Controlled coverage

The [preparation audit](PREPARATION_COVERAGE.md) counts automatic decisions. Separate tests in tests/test_qualification_tactics.py enter explicit action windows. The expanded form matrix checks 38 measured, 38 open and 40 bound profile or guard cases. It rejects a wrong form, activates Dream Knowledge where required, verifies execution and checks resource spending. This proves access under constructed conditions. It does not independently verify every numeric modifier or prove that automatic play will choose the action.

Additional cases exercise Rilvyr’s movement resource, Surge exclusions, escape contest, alternate attacks, initial speed and stance effects, racial light and expiry. Arik cases include healing depletion, Afterimage expiry and terrain-dependent Detonation.
