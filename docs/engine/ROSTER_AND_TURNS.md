# Multi-actor encounters

Run from the engine root with Python 3.11 or newer. The existing duel commands remain available.

    python scripts/roster.py examples/roster/scene.json --scoped --seed 0 -o result.json
    python examples/roster/replay.py
    python -m unittest discover -s tests

Choose a new output filename. The first command demonstrates a linked pair and a third actor using synthetic sheets. The second runs two historical excerpts through the shared resolver.

Both commands run every turn on the Rust kernel turn, the default step. They look for the release kernel (`cd native && cargo build --locked --release`) or the executable named by `NEW_PATH_KERNEL`, and fail closed when there is none: nothing falls back to Python. A state the kernel does not cover (zones, for example) raises `kernel_bridge.Unsupported`. `--python` is the explicit rollback to the Python roster resolver, which stays the reference.

## Historical checks

**Retsu, independent rehearsal, round nine.** The [retained journal](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor/reviews/AGENT_REHEARSAL_RAW_2026-09-08.jsonl) supplies the three Aspect events and the corrected Dodge label. The checkpoint begins on the Aspect's turn. Relative coordinates preserve the five-foot step and final separation. The first-roll modifier is supplied by the historical declaration. All 56 die sizes and faces are consumed in order. Damage is 62, 98 and 53. Retsu goes from 211 to 149, 51 and −2. Shared HP remains 270. This is separate from the 36-round Bankai rehearsal. No recognition, death or campaign consequence is inferred.

**Arauthator, intervention, round thirteen.** The [retained intervention](https://github.com/CFhacky/campaign-development-vault/tree/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/archived/combat-records/force-dragon-intervention) supplies the surviving actors, exact last flight coordinates and remaining 100-foot allowance. The checkpoint begins after fog. Arauthator reaches the exit alive with 313 HP, leaving Arik as the remaining team. Only the final movement is reconstructed. See PRECEDENTS.md for the full frozen referee checks.

## Bring your own cast

Copy the example manifest. Give every actor an id, team, sheet path relative to the manifest and position in feet as [x,y,z]. Use compiled JSON cards for translated characters. Each actor gets separate initiative, turns, defenses, status, forms and reactions. Specify shared_hp with the owner ID when two bodies have the same current and maximum HP. Map each shared_pools entry to the relevant owner. Matching definitions are required. Only the owner refreshes a linked pool. Other resources remain separate. Dream counts against a target are bounded across linked bodies. Personal precision and counter suppression stay with the caller.

Arrival defaults to round one. Future opponents keep the encounter open but cannot be selected before entry. For each round, plans maps actor IDs to optional target, move, exit, form, swift and main declarations. The default policy chooses the nearest present opponent and uses sheet priority. Movement is straight-line Euclidean distance. Supply speed for ground movement and fly for any segment above ground. A step up to five feet preserves the main action. For longer moves, list legal standard main ability names on each actor, for example `"standard":["pulse"]`. The runner checks range from the destination and charges normal costs. Unlisted main actions remain stationary or five-foot-step only. Without a list, longer moves consume main as before. Classify separate single and full routines individually. The engine never truncates a full routine automatically. Exit requires ending at the declared exit point. Escaped IDs and the remaining team are reported separately. A null winner at the round limit means unresolved.

Scene-bound lethal bursts use `"lethal_bindings":{"Trigger":{"save":"ref","dc":24,"targets":["id"]}}` on the affected actor. The card supplies the trigger's sourced mechanics; the scene supplies only the unresolved save and exact target declaration. Range, plane and barriers are checked when it fires. To measure a deliberately incomplete scenario, use `"omitted_lethal_triggers":{"Trigger":"reason"}`. Omission is recorded in the event stream and never consumes the trigger pool.

Set reach in feet and supply ranges by ability name for other distance-limited effects. Top-level profiles default to five feet unless an explicit range applies. Unspecified non-profile effects have no automatic range limit. For interactive play call scripts.roster.step(state, plan) and retain the returned state and log. A rejected declaration leaves the input checkpoint intact. The resolved state contains private character data.

## Remaining work

Use `observation(state, actor_id)` for a copy of currently perceived positions. Set each actor’s `perceived` list independently. An empty list hides everyone else. Omission preserves open play. Update lists in the referee checkpoint when awareness changes. Hidden enemies still count for victory. The filter gates opponent selection and paired ability eligibility, including reactions. It does not model blind targeting, independent self actions without an opponent, memory or surprise modifiers. Keep raw state and logs private.

See [scene rules](SCENES.md) for terrain, sight, navigation, ongoing effects and limitations. The runner selects one opponent per turn. Shared health does not automatically share injuries, healing triggers, fatigue or every item. Choose linked pools explicitly. See [historical replay results](REPLAYS.md) for the scripted round-nine test.

## Ready timing in the independent rehearsal

The [GM record](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor/ARIK_RETSU_AGENT_REHEARSAL_GM_RECORD.md) distinguishes knowing the Aspect exists from locating it. Omit the Aspect from Retsu’s perceived positions while she lacks a fix. The archive leaves active searching untested.

The roster now calls the initiative scheduler during live resolution. Include a declaration like this in the ordinary turn plan.

    {"ready":{"against":"Retsu","when":"Cast","action":"Narrow","within":5}}

Use exact actor and ability IDs. List Narrow among the actor’s standard actions. Ready takes the main slot. The optional distance is in feet. A visible ally can also trigger a declared action. The response is directed at the triggering actor. At trigger time the runner checks perception, distance, availability and ordinary ability costs. An unavailable response stays held until another opportunity or expiry at the next ordinary turn. A successful interrupt runs before the named main or swift action pays its costs. The original action resumes if still legal. If cancelled, its unspent cost remains available. Simultaneous responders are considered in initiative order.

The interrupt grants no ordinary turn, healing tick or refresh. It moves the responder immediately before the triggering actor in future order and removes any pending ordinary turn that round. Save the whole state, including timeline and held. Use Turn(state).i and .round when resuming. Index counts processed slots and can no longer identify the current actor by itself.

This implementation covers named ability declarations. Movement checks fire at declared waypoints. Named casts can opt into a concentration check. Arbitrary environmental triggers, interrupt chains and alternative spell expenditure rules still need separate handling. The referee supplies perception changes. A shared HP pool conveys no sensory information.
