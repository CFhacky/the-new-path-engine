# Phase 4 opportunity attacks

The roster now has a source-bound opportunity budget independent of its hybrid active-defense reactions. Every creature starts with one attack of opportunity per round. A passing Combat Reflexes receipt adds the positive Dexterity modifier and permits attacks while flat-footed. Arik and Rilvyr each have Dexterity 24 in the selected fixtures, so each receives eight total attacks of opportunity per round.

An encounter actor supplies one ordinary melee profile or a form-to-profile map through `opportunity`. The loader rejects unknown rules, paid rules, ranged profiles and multi-effect rules. A movement action longer than five feet provokes once from each visible enemy that threatened the square being left. A route through several threatened squares remains one opportunity for that enemy. Five-foot movement does not provoke. Standing up, picking up a dropped item and sheathing a held weapon now use the same resolver. Each event records the exact action label and the Player’s Handbook action-table source. The attack resolves before the provoking state change. A dropped or disabled actor cannot complete it.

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

This implementation covers movement out of a threatened square, standing, recovering a dropped item and sheathing a weapon. It does not yet cover spellcasting, ranged attacks, unarmed attacks, grapple, disarm, sunder, other item manipulation, withdrawal, Tumble, cover, concealment or reach changes. Those triggers require their own sourced declarations and tests. Opportunity profiles are encounter inputs because the current sheets contain several weapon forms. This creates no campaign event or approval.
