# Readied attack against movement that passes within reach (control fixtures, seed 0)

Verify by replaying the retained dice:

```
python scripts/combat_log.py verify migration/combat_log/passing-0.trace.json
```

Trace format `new-path-combat-trace/2`. Opening state `153a7a1e174e`, 5 retained dice, final state `8fd6099c885e`. Each line opens to its breakdown; `#n` is the die's position on the tape.

### Round 1: Hob

Declared <code>{"ready": {"against": "Evoker", "when": "@move", "action": "Longsword", "within": 5}}</code>; no dice

<details><summary>Hob readies {"against": "Evoker", "when": "@move", "action": "Longsword", "within": 5}</summary>

- Record: `{"actor": 1, "ready": {"action": "Longsword", "against": "Evoker", "when": "@move", "within": 5}}`
- State: timeline.order None → ['Hob', 'Evoker']; timeline.pending None → ['Hob', 'Evoker']; timeline.round None → 1; timeline.opened None → True; held.Hob.against None → Evoker; held.Hob.when None → @move; held.Hob.action None → Longsword; held.Hob.within None → 5

</details>

<details><summary>End of turn</summary>

- State: timeline.pending ['Hob', 'Evoker'] → ['Evoker']; timeline.opened True → False; timeline.ready.Hob None → @move

</details>

### Round 1: Evoker

Declared <code>{"move": [20, 4, 0]}</code>; dice #0 to #4

<details><summary>Hob's readied action interrupts Evoker (trigger: movement)</summary>

- Record: `{"interrupt": {"actor": "Hob", "before": "Evoker", "event": "@move", "ordinary": false}}`
- State: Evoker.position [0, 4, 0] → [7.0, 4.0, 0.0]; timeline.ready.Hob @move → None; timeline.opened False → True

</details>

<details><summary>Hob uses Longsword (main action)</summary>

- Window: main; cost: none
- State: held.Hob.against Evoker → None; held.Hob.when @move → None; held.Hob.action Longsword → None; held.Hob.within 5 → None

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 14+2=16 vs AC 12: hit; Parry 16 vs 10: failed; 2 damage (Evoker 58 HP)</summary>

- Dice drawn since the previous line: d20=14 (#0), d6=6 (#1), d6=5 (#2), d6=5 (#3), d8=1 (#4)
- To hit: d20 14 +2 = 16 against AC 12
- Active defense: Parry 16 (6+5+5) vs target 10 -> FAILED
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×1 = 2
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: Evoker.hp 60 → 58; Evoker.parries 0 → 1; score [0, 0] → [0, 1]

</details>

<details><summary>Evoker moves [0, 4, 0] → [20, 4, 0] (20.0 ft)</summary>

- Record: `{"actor": 0, "feet": 20.0, "move": [20, 4, 0], "origin": [0, 4, 0], "spent_main": true, "tumbled": false, "withdrawal": false}`
- State: Evoker.position [7.0, 4.0, 0.0] → [20, 4, 0]

</details>

<details><summary>End of turn</summary>

- State: timeline.pending ['Evoker'] → ['Hob', 'Evoker']; timeline.round 1 → 2; timeline.opened True → False

</details>

