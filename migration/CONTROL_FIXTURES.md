# Independent control fixtures

Roadmap Phase 6 asks for ordinary, caster and summon controls that catch scenario-specific assumptions. Each control compiles from its own sheet in `examples/characters/controls` through `characters.compile_files`. Each then fights in the shared roster with no Arik, Rilvyr, Retsu or dragon code. Tests are in [test_control_fixtures.py](../tests/test_control_fixtures.py).

| Control | Sheet and source | Verified live |
|---|---|---|
| Ordinary | `hobgoblin-warrior.json`, MM1 p.154 | Forty seeded hobgoblin duels all end, and both sides win some. Each turn makes exactly one +2 longsword attack against AC 15. Every hit deals 1d8+1, doubled on a confirmed 19–20, plus any recorded hybrid Fury bonus |
| Caster | `evoker.json`, constructed 3rd-level wizard | Magic Missile spends one slot and fires two 1d4+1 force missiles, the correct count at caster level 3. Exhausted slots reject without changing state. Ray of Frost uses its cantrip pool, a +3 ranged touch attack and its 30 ft range at caster level 3; 31 ft is rejected |
| Summon | `dire-rat.json`, MM1 p.65, through Summon Monster I | The casting spends a slot and provokes like any casting. The creature appears at the start of the caster's next turn and acts immediately after the caster. It stays for exactly caster-level rounds (3), then leaves. The encounter ends once a side has nobody left present. A disabled caster loses the casting. Rejected: movement with the full-round casting, casting with no declared creature or a second casting after it is used, a summoner without a summoning rule, and a summoner on another team |

The hobgoblin and dire rat sheets store a SHA-256 of the "Hit Dice" to "Saves" span of the local MM1 extraction, plus book and page. No stat-block text is committed. `StatBlockReceipts` re-derives the hashes with `scripts/statblock_receipt.py` where the extraction exists. CI has no extraction, so it skips that one test.

Engine additions:
- `summon` effect operation.
- `full_round` rule flag.
- `summoned_by` actor option. It places the creature immediately after its caster in the order.
- Summon state in the encounter record: pending, casting, active, failed.
- `roster.step` now settles the winner when a summons expires at a round boundary.

Open, recorded on the sheets:
- The pinned SRD Summon Monster I text carries no creature table. The fixture therefore declares the dire rat but does not apply the celestial or fiendish template.
- Filth fever's incubation falls outside the encounter.
- Interrupting the casting before completion is modelled only as the caster being absent or disabled at its next turn. Concentration checks for damage taken during the casting are not modelled.
- Dismissal, directing the creature and the spell's range limit on placement are not modelled.
