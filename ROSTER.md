# Multi-actor encounters

Run from the engine root with Python 3.11 or newer. The existing duel commands remain available.

    python scripts/roster.py examples/roster/scene.json --scoped --seed 0 -o result.json
    python examples/roster/replay.py
    python -m unittest discover -s tests

Choose a new output filename. The first command demonstrates a linked pair and a third actor using synthetic sheets. The second runs two historical excerpts through the shared resolver.

## Historical checks

**Retsu, independent rehearsal, round nine.** The [retained journal](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor/reviews/AGENT_REHEARSAL_RAW_2026-09-08.jsonl) supplies the three Aspect events and the corrected Dodge label. The checkpoint begins on the Aspect's turn. Relative coordinates preserve the five-foot step and final separation. The first-roll modifier is supplied by the historical declaration. All 56 die sizes and faces are consumed in order. Damage is 62, 98 and 53. Retsu goes from 211 to 149, 51 and −2. Shared HP remains 270. This is separate from the 36-round Bankai rehearsal. No recognition, death or campaign consequence is inferred.

**Arauthator, intervention, round thirteen.** The [retained intervention](https://github.com/CFhacky/campaign-development-vault/tree/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/archived/combat-records/force-dragon-intervention) supplies the surviving actors, exact last flight coordinates and remaining 100-foot allowance. The checkpoint begins after fog. Arauthator reaches the exit alive with 313 HP, leaving Arik as the remaining team. Only the final movement is reconstructed. See PRECEDENTS.md for the full frozen referee checks.

## Bring your own cast

Copy the example manifest. Give every actor an id, team, sheet path relative to the manifest and position in feet as [x,y,z]. Use compiled JSON cards for translated characters. Each actor gets separate initiative, turns, defenses, status, forms and reactions. Specify shared_hp with the owner ID when two bodies have the same current and maximum HP. Map each shared_pools entry to the relevant owner. Matching definitions are required. Only the owner refreshes a linked pool. Other resources remain separate. Dream counts against a target are bounded across linked bodies. Personal precision and counter suppression stay with the caller.

Arrival defaults to round one. Future opponents keep the encounter open but cannot be selected before entry. For each round, plans maps actor IDs to optional target, move, exit, form, swift and main declarations. The default policy chooses the nearest present opponent and uses sheet priority. Movement is straight-line Euclidean distance. Supply speed for ground movement and fly for any segment above ground. A step up to five feet preserves the main action. Longer moves consume it in this first implementation. Exit requires ending at the declared exit point. Escaped IDs and the remaining team are reported separately. A null winner at the round limit means unresolved.

Set reach in feet and supply ranges by ability name for other distance-limited effects. Top-level profiles default to five feet unless an explicit range applies. Unspecified non-profile effects have no automatic range limit. For interactive play call scripts.roster.step(state, plan) and retain the returned state and log. A rejected declaration leaves the input checkpoint intact. The resolved state contains private character data.

## Remaining work

Controllers see the whole board. There is no independent knowledge filter, terrain, collision, line-of-sight, readied interruption or autonomous pursuit. The runner selects one opponent per turn. It does not yet separate a move plus standard action from full-round commitments. Shared health does not automatically share injuries, healing triggers, fatigue or every item. Choose linked pools explicitly. The next acceptance test is the complete Retsu round nine from before initiative actions, including information available to each body and the timing of the change from Ready.
