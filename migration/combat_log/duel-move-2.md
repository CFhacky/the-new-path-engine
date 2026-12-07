# Hobgoblin duel: refused moves, attack of opportunity on retreat (control fixtures, seed 2)

Verify by replaying the retained dice:

```
python scripts/combat_log.py verify migration/combat_log/duel-move-2.trace.json
```

Trace format `new-path-combat-trace/2`. Opening state `130aae8bb838`, 20 retained dice, final state `c016ab0101e6`. Each line opens to its breakdown; `#n` is the die's position on the tape.

<details><summary><b>Rejected</b> H2: <code>{"move": [5, 0, 5]}</code>: unavailable movement</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

<details><summary><b>Rejected</b> H2: <code>{"move": [25, 0, 0], "main": "Longsword"}</code>: action requires stationary turn</summary>

- Dice drawn in the discarded copy: d20=17, d6=4, d6=6, d6=4, d8=1
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: {'H2.hp': [6, 4]}
- Committed state unchanged: True

</details>

### Round 1: H2

Declared <code>{"move": [25, 0, 0]}</code>; dice #0 to #4

<details><summary>H1 takes an attack of opportunity with Longsword (H2: move more than 5 feet)</summary>

- Record: `{"action_source": "PH p.133-160", "actor": 0, "opportunity_attack": "Longsword", "origin": [5, 0, 0], "provoked_by": "H2", "provoked_by_action": "move more than 5 feet", "remaining": 0, "source": null}`
- State: H1.opportunity_left 1 → 0

</details>

<details><summary>Hobgoblin Warrior → Hobgoblin Warrior: attack — 17+2=19 vs AC 15: hit; Parry 14 vs 10: failed; 2 damage (Hobgoblin Warrior 4 HP)</summary>

- Dice drawn since the previous line: d20=17 (#0), d6=4 (#1), d6=6 (#2), d6=4 (#3), d8=1 (#4)
- To hit: d20 17 +2 = 19 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 14 (4+6+4) vs target 10 -> FAILED
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×1 = 2
- State: H2.hp 6 → 4; H2.parries 0 → 1

</details>

<details><summary>H2 moves [5, 0, 0] → [25, 0, 0] (20.0 ft)</summary>

- Record: `{"actor": 1, "feet": 20.0, "move": [25, 0, 0], "origin": [5, 0, 0], "spent_main": true, "tumbled": false, "withdrawal": false}`
- State: H2.position [5, 0, 0] → [25, 0, 0]; score [0, 0] → [1, 0]

</details>

### Round 1: H1

Declared <code>{"move": [20, 0, 0]}</code>; no dice

<details><summary>H1 moves [0, 0, 0] → [20, 0, 0] (20.0 ft)</summary>

- Record: `{"actor": 0, "feet": 20.0, "move": [20, 0, 0], "origin": [0, 0, 0], "spent_main": true, "tumbled": false, "withdrawal": false}`
- State: H1.position [0, 0, 0] → [20, 0, 0]

</details>

### Round 2: H2

Declared scripted default; dice #5 to #8

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H1.opportunity_left 0 → 1; H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 18+2=20 vs AC 15: hit; Parry 10 vs 10: defended</summary>

- Dice drawn since the previous line: d20=18 (#5), d6=4 (#6), d6=1 (#7), d6=5 (#8)
- To hit: d20 18 +2 = 20 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 10 (4+1+5) vs target 10 -> DEFENDED
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.parries 0 → 1

</details>

### Round 2: H1

Declared scripted default; dice #9 to #9

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 5+2=7 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=5 (#9)
- To hit: d20 5 +2 = 7 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

### Round 3: H2

Declared scripted default; dice #10 to #10

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 9+2=11 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=9 (#10)
- To hit: d20 9 +2 = 11 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 3: H1

Declared scripted default; dice #11 to #11

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H1 → H2: attack — 9+2=11 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=9 (#11)
- To hit: d20 9 +2 = 11 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

### Round 4: H2

Declared scripted default; dice #12 to #12

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 7+2=9 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=7 (#12)
- To hit: d20 7 +2 = 9 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 4: H1

Declared scripted default; dice #13 to #19

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H1 → H2: attack — 13+2=15 vs AC 15: hit; Parry 12 vs 10: failed; 7 damage (H2 -3 HP)</summary>

- Dice drawn since the previous line: d20=13 (#13), d6=6 (#14), d6=2 (#15), d6=4 (#16), d8=6 (#17), d10=9 (#18), d6=2 (#19)
- To hit: d20 13 +2 = 15 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 12 (6+2+4) vs target 10 -> FAILED
- Damage: dice [6] = 6, flat +1 → 7 before DR; DR 0 leaves 7; ×1 = 7
- Critical table: `{"consequence": {"effect": "wound", "note": "no Critical result"}, "location": "Leg", "location_d10": 9, "location_rolls_d10": [9], "severity": "Light \u2014 no lasting effect, GM narrates the graze", "severity_d6": 2, "severity_total": 2, "strike_to_injure_bonus": 0}`
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.hp 4 → -3; H2.parries 0 → 1; score [1, 0] → [2, 0]; winner None → a

</details>

