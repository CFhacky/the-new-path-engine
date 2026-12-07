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
- A declared Tumble check uses DC 15 plus 2 per additional enemy, PH p.85, and half-speed full-round movement. Success suppresses movement opportunities; failure does not.
- Improved Unarmed Strike suppresses the declared trigger on Arik’s pure Monk actions; removing its receipt restores it.
- Improved Grapple suppresses Grasp’s grapple-start trigger; removing its receipt restores it.

This implementation covers movement out of a threatened square, withdrawal, the basic half-speed Tumble case, standing, recovering a dropped item, sheathing a weapon, declared unarmed and grapple-start actions, explicitly declared ranged attacks and Rilvyr’s three sourced spell-like abilities. It does not infer an activation category for Arik’s Lightning Arsenal or other unclassified powers. Neither selected sheet supplies a verified Tumble total, so character use remains unbound. Mixed unarmed/natural routines, tumbling through occupied squares, armor or encumbrance restrictions, ordinary spellcasting, other grapple operations, disarm, sunder, other item manipulation, cover, concealment and reach changes remain incomplete. Opportunity profiles are encounter inputs because the current sheets contain several weapon forms. This creates no campaign event or approval.
