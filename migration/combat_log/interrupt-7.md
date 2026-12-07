# Readied attack interrupts a spell (control fixtures, seed 7)

Verify by replaying the retained dice:

```
python scripts/combat_log.py verify migration/combat_log/interrupt-7.trace.json
```

Trace format `new-path-combat-trace/2`. Opening state `61e3578f4514`, 14 retained dice, final state `82d618eff401`. Each line opens to its breakdown; `#n` is the die's position on the tape.

### Round 1: Hob

Declared <code>{"ready": {"against": "Evoker", "when": "Magic Missile", "action": "Longsword", "within": 5}}</code>; no dice

<details><summary>Hob readies {"against": "Evoker", "when": "Magic Missile", "action": "Longsword", "within": 5}</summary>

- Record: `{"actor": 1, "ready": {"action": "Longsword", "against": "Evoker", "when": "Magic Missile", "within": 5}}`
- State: timeline.order None → ['Hob', 'Evoker']; timeline.pending None → ['Hob', 'Evoker']; timeline.round None → 1; timeline.opened None → True; held.Hob.against None → Evoker; held.Hob.when None → Magic Missile; held.Hob.action None → Longsword; held.Hob.within None → 5

</details>

<details><summary>End of turn</summary>

- State: timeline.pending ['Hob', 'Evoker'] → ['Evoker']; timeline.opened True → False; timeline.ready.Hob None → Magic Missile

</details>

<details><summary><b>Rejected</b> Evoker: <code>{"main": "Magic Missile", "move": [60, 0, 0]}</code>: movement exceeds speed</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

### Round 1: Evoker

Declared <code>{"main": "Magic Missile", "move": [5, 0, 0]}</code>; dice #0 to #5

<details><summary>Evoker moves [0, 0, 0] → [5, 0, 0] (5.0 ft)</summary>

- Record: `{"actor": 0, "feet": 5.0, "move": [5, 0, 0], "origin": [0, 0, 0], "spent_main": false, "tumbled": false, "withdrawal": false}`
- State: Evoker.position [0, 0, 0] → [5, 0, 0]; timeline.opened False → True

</details>

<details><summary>Hob interrupts: readied {"actor": "Hob", "before": "Evoker", "event": "Magic Missile", "ordinary": false}</summary>

- Record: `{"interrupt": {"actor": "Hob", "before": "Evoker", "event": "Magic Missile", "ordinary": false}}`
- State: timeline.ready.Hob Magic Missile → None

</details>

<details><summary>Hob uses Longsword (main action)</summary>

- Window: main; cost: none
- State: held.Hob.against Evoker → None; held.Hob.when Magic Missile → None; held.Hob.action Longsword → None; held.Hob.within 5 → None

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 16+2=18 vs AC 12: hit; Parry 13 vs 10: failed; 7 damage (Evoker 53 HP)</summary>

- Dice drawn since the previous line: d20=16 (#0), d6=4 (#1), d6=3 (#2), d6=6 (#3), d8=6 (#4)
- To hit: d20 16 +2 = 18 against AC 12
- Active defense: Parry 13 (4+3+6) vs target 10 -> FAILED
- Damage: dice [6] = 6, flat +1 → 7 before DR; DR 0 leaves 7; ×1 = 7
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: Evoker.hp 60 → 53; Evoker.parries 0 → 1; score [0, 0] → [0, 1]

</details>

<details><summary>Evoker Concentration 11 vs DC 18: loses Magic Missile</summary>

- Dice drawn since the previous line: d20=7 (#5)
- Record: `{"actor": 0, "concentration": 11, "dc": 18, "interrupted": "Magic Missile"}`

</details>

<details><summary>Evoker's Magic Missile is lost (concentration)</summary>

- Record: `{"actor": 0, "cancelled": "Magic Missile", "reason": "concentration"}`
- State: Evoker.left.slot1 3 → 2

</details>

<details><summary>End of turn</summary>

- State: timeline.pending ['Evoker'] → ['Hob', 'Evoker']; timeline.round 1 → 2; timeline.opened True → False

</details>

### Round 2: Hob

Declared scripted default; dice #6 to #9

<details><summary>Hob uses Longsword (main action)</summary>

- Window: main; cost: none
- State: timeline.opened False → True

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 11+2=13 vs AC 12: hit; Parry 9 vs 10: defended</summary>

- Dice drawn since the previous line: d20=11 (#6), d6=3 (#7), d6=4 (#8), d6=2 (#9)
- To hit: d20 11 +2 = 13 against AC 12
- Active defense: Parry 9 (3+4+2) vs target 10 -> DEFENDED
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: Evoker.parries 1 → 2

</details>

<details><summary>End of turn</summary>

- State: timeline.pending ['Hob', 'Evoker'] → ['Evoker']; timeline.opened True → False

</details>

<details><summary><b>Rejected</b> Evoker: <code>{"main": "Ray of Frost"}</code>: hybrid Dodge unresolved for Hobgoblin Warrior</summary>

- Dice drawn in the discarded copy: d20=19
- Dice consumed from the tape: 0 (cursor stays at 10)
- Resources and hit points changed in the discarded copy: {'Evoker.left.cantrip': [4, 3]}
- Committed state unchanged: True

</details>

### Round 2: Evoker

Declared <code>{"main": "Quarterstaff"}</code>; dice #10 to #13

<details><summary>Evoker uses Quarterstaff (main action)</summary>

- Window: main; cost: none
- State: timeline.opened False → True; Evoker.parries 2 → 0

</details>

<details><summary>Evoker → Hobgoblin Warrior: attack — 19+1=20 vs AC 15: hit; Parry 8 vs 10: defended</summary>

- Dice drawn since the previous line: d20=19 (#10), d6=5 (#11), d6=1 (#12), d6=2 (#13)
- To hit: d20 19 +1 = 20 against AC 15
- Active defense: Parry 8 (5+1+2) vs target 10 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: Hob.parries 0 → 1

</details>

<details><summary>End of turn</summary>

- State: timeline.pending ['Evoker'] → ['Hob', 'Evoker']; timeline.round 2 → 3; timeline.opened True → False

</details>

