# Hobgoblin duel: refused declarations, Parry and injury (control fixtures, seed 0)

Verify by replaying the retained dice:

```
python scripts/combat_log.py verify migration/combat_log/duel-0.trace.json
```

Trace format `new-path-combat-trace/2`. Opening state `56999c673f86`, 29 retained dice, final state `f98b6e4e08a4`. Each line opens to its breakdown; `#n` is the die's position on the tape.

<details><summary><b>Rejected</b> H1: <code>{"main": "Javelin"}</code>: illegal main action Javelin (unavailable)</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

<details><summary><b>Rejected</b> H1: <code>{"power_attack": 1}</code>: requires qualified Power Attack</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

### Round 1: H1

Declared scripted default; dice #0 to #0

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H1 → H2: attack — 2+2=4 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=2 (#0)
- To hit: d20 2 +2 = 4 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

<details><summary><b>Rejected</b> H2: <code>{"target": "H2"}</code>: target unavailable</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 1)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

### Round 1: H2

Declared scripted default; dice #1 to #5

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 14+2=16 vs AC 15: hit; Parry 16 vs 10: failed; 2 damage (H1 4 HP)</summary>

- Dice drawn since the previous line: d20=14 (#1), d6=6 (#2), d6=5 (#3), d6=5 (#4), d8=1 (#5)
- To hit: d20 14 +2 = 16 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 16 (6+5+5) vs target 10 -> FAILED
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×1 = 2
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 6 → 4; H1.parries 0 → 1; score [0, 0] → [0, 1]

</details>

### Round 2: H1

Declared scripted default; dice #6 to #9

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 17+2=19 vs AC 15: hit; Parry 8 vs 10: defended</summary>

- Dice drawn since the previous line: d20=17 (#6), d6=2 (#7), d6=5 (#8), d6=1 (#9)
- To hit: d20 17 +2 = 19 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 8 (2+5+1) vs target 10 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.parries 0 → 1

</details>

### Round 2: H2

Declared scripted default; dice #10 to #10

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 5+2=7 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=5 (#10)
- To hit: d20 5 +2 = 7 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 3: H1

Declared scripted default; dice #11 to #11

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H1 → H2: attack — 5+2=7 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=5 (#11)
- To hit: d20 5 +2 = 7 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

### Round 3: H2

Declared scripted default; dice #12 to #12

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 9+2=11 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=9 (#12)
- To hit: d20 9 +2 = 11 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 4: H1

Declared scripted default; dice #13 to #16

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H1 → H2: attack — 15+2=17 vs AC 15: hit; Parry 6 vs 10: defended</summary>

- Dice drawn since the previous line: d20=15 (#13), d6=2 (#14), d6=1 (#15), d6=3 (#16)
- To hit: d20 15 +2 = 17 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 6 (2+1+3) vs target 10 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.parries 0 → 1

</details>

### Round 4: H2

Declared scripted default; dice #17 to #21

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 15+2=17 vs AC 15: hit; Parry 14 vs 10: failed; 2 damage (H1 2 HP)</summary>

- Dice drawn since the previous line: d20=15 (#17), d6=4 (#18), d6=5 (#19), d6=5 (#20), d8=1 (#21)
- To hit: d20 15 +2 = 17 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 14 (4+5+5) vs target 10 -> FAILED
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×1 = 2
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 4 → 2; H1.parries 0 → 1; score [0, 1] → [0, 2]

</details>

### Round 5: H1

Declared scripted default; dice #22 to #28

<details><summary>H1 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 13+2=15 vs AC 15: hit; Parry 12 vs 10: failed; 7 damage (H2 -1 HP)</summary>

- Dice drawn since the previous line: d20=13 (#22), d6=3 (#23), d6=5 (#24), d6=4 (#25), d8=6 (#26), d10=10 (#27), d6=5 (#28)
- To hit: d20 13 +2 = 15 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 12 (3+5+4) vs target 10 -> FAILED
- Damage: dice [6] = 6, flat +1 → 7 before DR; DR 0 leaves 7; ×1 = 7
- Critical table: `{"consequence": {"effect": "crippled", "limb": "Leg", "note": "packet 7 >= half max HP 3: crippled leg \u2014 half speed; no run, charge or withdraw; a flier cannot launch from the ground", "threshold": 3}, "location": "Leg", "location_d10": 10, "location_rolls_d10": [10], "severity": "Critical \u2014 apply the location consequence", "severity_d6": 5, "severity_total": 5, "strike_to_injure_bonus": 0}`
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.hp 6 → -1; H2.crippled [] → ['Leg']; H2.parries 0 → 1; score [0, 2] → [1, 2]; winner None → a

</details>

