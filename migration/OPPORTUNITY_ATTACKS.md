# Phase 4 opportunity attacks

The roster now has a source-bound opportunity budget independent of its hybrid active-defense reactions. Every creature starts with one attack of opportunity per round. A passing Combat Reflexes receipt adds the positive Dexterity modifier and permits attacks while flat-footed. Arik and Rilvyr each have Dexterity 24 in the selected fixtures, so each receives eight total attacks of opportunity per round.

An encounter actor supplies one ordinary melee profile or a form-to-profile map through `opportunity`. The loader rejects unknown rules, paid rules, ranged profiles and multi-effect rules. A movement action longer than five feet provokes once from each visible enemy that threatened the square being left. A route through several threatened squares remains one opportunity for that enemy. Five-foot movement does not provoke. Standing up, picking up a dropped item, sheathing a held weapon and explicitly declared combat abilities use the same resolver. Every declaration must match a true entry in the Player’s Handbook action table. Each event records that exact label and source. The attack resolves before the provoking state change or ability effect. A dropped or disabled actor cannot complete it.

Rilvyr’s three drow abilities declare `use spell-like ability`: Drow darkness at equivalent spell level 2, Dancing Lights at level 0 and Faerie Fire at level 1. Their scene binding must supply Concentration +31. Each damaging opportunity requires DC 10 + damage + equivalent spell level. Failure consumes the limited-use charge and cancels the effect; success continues. The action table, spell transcriptions and proposed Concentration value remain separate receipts. Their once-per-day cadence now comes from the independently pinned 3.5e drow racial record.

An ability may declare a feat exemption without assuming that the actor owns it. A passing receipt suppresses the trigger and is recorded in the event stream. Arik’s pure Monk attacks use the Improved Unarmed Strike exemption; Grasp uses Improved Grapple against the action table’s conditional grapple entry. Removing the relevant receipt restores the normal trigger. This does not generalize the exemption to mixed or undeclared profiles.

The controlled tests prove the following cases.

- Combat Reflexes produces an eight-attack budget from Dexterity 24.
- A flat-footed qualified attacker can use the opportunity.
- The same enemy receives only one attack during a multi-segment movement action.
- Removing the feat restores a one-attack budget and blocks use while flat-footed.
- Five-foot movement does not provoke.
- An exhausted budget blocks the attack and resets at the next round boundary.
- A qualified mover receives Mobility’s +4 dodge AC against the opportunity.
- Removing Mobility removes four AC, and an implemented Dexterity-denial condition suppresses it.
- Standing resolves the attack while the target is still prone, then removes prone.
- Recovering a dropped item provokes before the item returns to the hand.
- Sheathing Narrow Measure provokes before the Talon form transition.
- A Quick Draw from the unarmed form does not provoke.
- Each of Rilvyr’s three declared drow spell-like abilities carries the sourced trigger.
- A damaging opportunity can fail Concentration, consume Darkness and prevent its field; a passing check creates it.
- Omitting required Concentration data rejects the encounter before play.
- A constructed ranged-attack declaration triggers the same resolver without requiring magical Concentration data.
- Withdrawal permits up to double movement and protects only the square where movement begins; leaving a later threatened square still provokes.
- A declared Tumble check uses DC 15 plus 2 per additional enemy, PH p.85, and half-speed full-round movement. Each eligible opponent is checked separately at departure waypoints.
- Improved Unarmed Strike suppresses the declared trigger on Arik’s pure Monk actions; removing its receipt restores it.
- Improved Grapple suppresses Grasp’s grapple-start trigger; removing its receipt restores it.

This implementation covers movement out of a threatened square, withdrawal, the basic half-speed Tumble case, standing, recovering a dropped item, sheathing a weapon, declared unarmed and grapple-start actions, explicitly declared ranged attacks and Rilvyr’s three sourced spell-like abilities. It does not infer an activation category for Arik’s Lightning Arsenal or other unclassified powers. Arik now uses the dated +14 total. Rilvyr uses the proposed equipped +19. Mixed unarmed/natural routines, moving occupied spaces, armor or encumbrance restrictions, ordinary spellcasting, other grapple operations, disarm, sunder, other item manipulation, cover, concealment and reach changes remain incomplete. Opportunity profiles are encounter inputs because the current sheets contain several weapon forms. This creates no campaign event or approval.

### General weapon disarm

The spatial resolver accepts a named main action with the effect `{"op":"disarm","target":"other"}`. Each participant supplies an explicit `disarm_size` and a `disarm_profiles` entry for the currently held form. A profile declares the ordinary attack bonus, `light`, `one_hand` or `two_hand` grip, and optional `locked` gauntlet. Each form must identify the held item and its disarmed fallback. Larger size and grip modify the opposed roll. The locked gauntlet modifies resistance to disarm only.

A qualified Improved Disarm receipt adds +4, prevents the target's pre-attempt opportunity and prevents a retaliatory disarm. An ordinary attempt stops if the target's opportunity deals damage. An ordinary failure can give a defender with `counter_disarm: true` one immediate opposed attempt. Successful attempts record and drop the tracked weapon through the existing equipment transition. Combat Familiarity stays a separate scenario opening.

This scope covers an explicitly bound armed attempt against a tracked melee weapon. Move-and-attack plans require the usual spatial action declaration. In-iterative substitution, unarmed capture, grabs of held objects and further roll modifier combinations remain open. Default pit actors receive no new weapon bindings or choices.

Rules references are [Disarm](https://www.d20srd.org/srd/combat/specialAttacks.htm#disarm) and [Improved Disarm](https://www.d20srd.org/srd/feats.htm#improvedDisarm).

### Dated pit loadout and selection

Add `--weapon-disarm` to a fresh output directory.

    python examples/characters/pit.py /tmp/weapon-pit --weapon-disarm --adaptive-v2 --seed 5000 --count 250 --cases measured:default:5

The opt-in fixture binds the proposed Widow’s Allowance longsword at its existing +30 attack and one-handed damage profile. Arik’s held sword forms use the attack totals and grip categories of their compiled single attacks. The test fixture treats both combatants as the same size. The test policy tries one general disarm when Rilvyr can reach Arik and see a registered held weapon. Other actions retain the existing order. No private character sheet changes.

Seeds 0 and 1 exercise failure and success. A dropped primary disables its dependent attacks and Wall of Blades. The reserve and unarmed transitions remain open. Batch output separates general attempts and successes from the scenario opening and retains the Death Throes omission accounting.

The measured 250-bout run on seeds 5000–5249 logged 250 general attempts and 150 successes. It returned 206 scoped Arik outcomes and 44 pending lethal resolutions. Those are outcomes under the declared test policy and omissions. The corresponding 30 paired scheduler bouts matched across 3,401 checkpoints.

### Reserve after primary loss

The opt-in pit fixture can now draw the proposed reserve, The Second Solicitor, after the primary is lost. It uses the documented +27 attack, 1d6+7 damage and provisional reserve Parry 13. The reserve starts accessible for this fixture. Drawing takes the normal move and does not provoke. The draw turn permits the single standard attack. The full reserve routine is available on a subsequent stationary turn. A dropped primary remains on the ground. The fixture uses Dodge while no sourced parry profile is available.

The controlled test begins with Rilvyr disarmed and verifies the standard attack, the rejected full attack on the draw turn, and the restored held-weapon state. Unarmed damage and unarmed active defense require distinct sourced bindings.
