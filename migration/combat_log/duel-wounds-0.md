# Hobgoblin duel: modifiers expire, a guard form recovers, a subduing blade knocks out (control fixtures, seed 0)

Verify by replaying the retained dice:

```
python scripts/combat_log.py verify migration/combat_log/duel-wounds-0.trace.json
```

Trace format `new-path-combat-trace/2`. Opening state `c01c7b41aaf6`, 94 retained dice, final state `1c842a3d2ed4`. Each line opens to its breakdown; `#n` is the die's position on the tape.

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

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 1 → 0

</details>

<details><summary>H1 → H2: attack — 2+3=5 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=2 (#0)
- To hit: d20 2 +3 = 5 against AC 15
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

<details><summary>H2 → H1: attack — 14+2=16 vs AC 15: hit; Parry 16 vs 11: failed; 2 damage (H1 18 HP)</summary>

- Dice drawn since the previous line: d20=14 (#1), d6=6 (#2), d6=5 (#3), d6=5 (#4), d8=1 (#5)
- To hit: d20 14 +2 = 16 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 11, 'prior_parries': 0}
- Active defense: Parry 16 (6+5+5) vs target 11 -> FAILED
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×1 = 2
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 20 → 18; H1.parries 0 → 1; score [0, 0] → [0, 1]

</details>

### Round 2: H1

Declared scripted default; dice #6 to #9

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 18 → 20

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0; H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 17+3=20 vs AC 15: hit; Parry 8 vs 9: defended</summary>

- Dice drawn since the previous line: d20=17 (#6), d6=2 (#7), d6=5 (#8), d6=1 (#9)
- To hit: d20 17 +3 = 20 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 8 (2+5+1) vs target 9 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.parries 0 → 1

</details>

<details><summary>End of turn</summary>

- State: H1.mods.test.aim accuracy +1 until=end expiry=2 → None; H1.mods None → []

</details>

### Round 2: H2

Declared scripted default; dice #10 to #10

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.mods.test.shaken defense -1 until=start expiry=2 → None; H2.parries 1 → 0; H2.mods None → []

</details>

<details><summary>H2 → H1: attack — 5+2=7 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=5 (#10)
- To hit: d20 5 +2 = 7 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 3: H1

Declared scripted default; dice #11 to #11

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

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

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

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

<details><summary>H2 → H1: attack — 15+2=17 vs AC 15: hit; Parry 14 vs 11: failed; 2 damage (H1 18 HP)</summary>

- Dice drawn since the previous line: d20=15 (#17), d6=4 (#18), d6=5 (#19), d6=5 (#20), d8=1 (#21)
- To hit: d20 15 +2 = 17 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 11, 'prior_parries': 0}
- Active defense: Parry 14 (4+5+5) vs target 11 -> FAILED
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×1 = 2
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 20 → 18; H1.parries 0 → 1; score [0, 1] → [0, 2]

</details>

### Round 5: H1

Declared scripted default; dice #22 to #26

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 18 → 20

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0; H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 13+2=15 vs AC 15: hit; Parry 12 vs 10: failed; 7 damage (7 nonlethal; H2 20 HP)</summary>

- Dice drawn since the previous line: d20=13 (#22), d6=3 (#23), d6=5 (#24), d6=4 (#25), d8=6 (#26)
- To hit: d20 13 +2 = 15 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 12 (3+5+4) vs target 10 -> FAILED
- Damage: dice [6] = 6, flat +1 → 7 before DR; DR 0 leaves 7; ×1 = 7
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.nonlethal 0 → 7; H2.parries 0 → 1; score [0, 2] → [1, 2]

</details>

### Round 5: H2

Declared scripted default; dice #27 to #31

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 19+2=21 vs AC 15: hit; critical; 4 damage (H1 16 HP)</summary>

- Dice drawn since the previous line: d20=19 (#27), d20=18 (#28), d8=1 (#29), d10=2 (#30), d6=5 (#31)
- To hit: d20 19 +2 = 21 against AC 15; threat, confirmation 18+2 = 20
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×2 (confirmed crit x2) = 4
- Critical table: `{"consequence": {"effect": "incapacitated", "note": "Critical head \u2014 loses next own turn; no active defenses until it ends"}, "location": "Head", "location_d10": 2, "location_rolls_d10": [2], "severity": "Critical \u2014 apply the location consequence", "severity_d6": 5, "severity_total": 5, "strike_to_injure_bonus": 0}`
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 20 → 16; H1.incapacitated False → True; H1.critical_expires_after_own_turn None → 6; score [1, 2] → [1, 3]

</details>

### Round 6: H1

Declared scripted default; no dice

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 16 → 18

</details>

<details><summary>H1: turn_suppression ['incapacitated']</summary>

- Record: `{"actor": 0, "turn_suppression": ["incapacitated"]}`
- State: H1.left.grit 0 → 1

</details>

<details><summary>End of turn</summary>

- State: H1.incapacitated True → False; H1.critical_expires_after_own_turn 6 → None

</details>

### Round 6: H2

Declared scripted default; dice #32 to #32

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 10+2=12 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=10 (#32)
- To hit: d20 10 +2 = 12 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 7: H1

Declared scripted default; dice #33 to #36

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 18 → 20

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 1 → 0

</details>

<details><summary>H1 → H2: attack — 18+2=20 vs AC 15: hit; Parry 10 vs 10: defended</summary>

- Dice drawn since the previous line: d20=18 (#33), d6=4 (#34), d6=5 (#35), d6=1 (#36)
- To hit: d20 18 +2 = 20 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 10 (4+5+1) vs target 10 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.parries 0 → 1

</details>

### Round 7: H2

Declared scripted default; dice #37 to #37

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 11+2=13 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=11 (#37)
- To hit: d20 11 +2 = 13 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 8: H1

Declared scripted default; dice #38 to #41

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

</details>

<details><summary>H1 → H2: attack — 15+2=17 vs AC 15: hit; Parry 8 vs 10: defended</summary>

- Dice drawn since the previous line: d20=15 (#38), d6=1 (#39), d6=6 (#40), d6=1 (#41)
- To hit: d20 15 +2 = 17 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 8 (1+6+1) vs target 10 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.parries 0 → 1

</details>

### Round 8: H2

Declared scripted default; dice #42 to #46

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 17+2=19 vs AC 15: hit; Parry 12 vs 11: failed; 3 damage (H1 17 HP)</summary>

- Dice drawn since the previous line: d20=17 (#42), d6=4 (#43), d6=3 (#44), d6=5 (#45), d8=2 (#46)
- To hit: d20 17 +2 = 19 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 11, 'prior_parries': 0}
- Active defense: Parry 12 (4+3+5) vs target 11 -> FAILED
- Damage: dice [2] = 2, flat +1 → 3 before DR; DR 0 leaves 3; ×1 = 3
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 20 → 17; H1.parries 0 → 1; score [1, 3] → [1, 4]

</details>

### Round 9: H1

Declared scripted default; dice #47 to #50

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 17 → 19

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0; H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 13+2=15 vs AC 15: hit; Parry 9 vs 10: defended</summary>

- Dice drawn since the previous line: d20=13 (#47), d6=3 (#48), d6=2 (#49), d6=4 (#50)
- To hit: d20 13 +2 = 15 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 9 (3+2+4) vs target 10 -> DEFENDED
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.parries 0 → 1

</details>

### Round 9: H2

Declared scripted default; dice #51 to #54

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 13+2=15 vs AC 15: hit; Parry 7 vs 11: defended</summary>

- Dice drawn since the previous line: d20=13 (#51), d6=4 (#52), d6=1 (#53), d6=2 (#54)
- To hit: d20 13 +2 = 15 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 11, 'prior_parries': 0}
- Active defense: Parry 7 (4+1+2) vs target 11 -> DEFENDED
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.parries 0 → 1

</details>

### Round 10: H1

Declared scripted default; dice #55 to #59

<details><summary>H1: recovery 1</summary>

- Record: `{"actor": 0, "recovery": 1}`
- State: H1.hp 19 → 20

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0; H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 20+2=22 vs AC 15: hit; critical; 4 damage (4 nonlethal; H2 20 HP)</summary>

- Dice drawn since the previous line: d20=20 (#55), d20=17 (#56), d8=1 (#57), d10=3 (#58), d6=4 (#59)
- To hit: d20 20 +2 = 22 against AC 15; threat, confirmation 17+2 = 19
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×2 (confirmed crit x2) = 4
- Critical table: `{"consequence": {"effect": "wound", "note": "no Critical result"}, "location": "Neck", "location_d10": 3, "location_rolls_d10": [3], "severity": "Serious \u2014 bleeding/penalty, GM narrates the wound", "severity_d6": 4, "severity_total": 4, "strike_to_injure_bonus": 0}`
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.nonlethal 7 → 11; score [1, 4] → [2, 4]

</details>

### Round 10: H2

Declared scripted default; dice #60 to #64

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 19+2=21 vs AC 15: hit; Parry 10 vs 11: defended</summary>

- Dice drawn since the previous line: d20=19 (#60), d20=3 (#61), d6=3 (#62), d6=3 (#63), d6=4 (#64)
- To hit: d20 19 +2 = 21 against AC 15; threat, confirmation 3+2 = 5
- Defenses available: {'dodge': 'unresolved', 'parry': 11, 'prior_parries': 0}
- Active defense: Parry 10 (3+3+4) vs target 11 -> DEFENDED
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.parries 0 → 1

</details>

### Round 11: H1

Declared scripted default; dice #65 to #65

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0; H1.parries 1 → 0

</details>

<details><summary>H1 → H2: attack — 11+2=13 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=11 (#65)
- To hit: d20 11 +2 = 13 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

### Round 11: H2

Declared scripted default; dice #66 to #70

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 20+2=22 vs AC 15: hit; critical; 8 damage (H1 12 HP)</summary>

- Dice drawn since the previous line: d20=20 (#66), d20=20 (#67), d8=3 (#68), d10=2 (#69), d6=5 (#70)
- To hit: d20 20 +2 = 22 against AC 15; threat, confirmation 20+2 = 22
- Damage: dice [3] = 3, flat +1 → 4 before DR; DR 0 leaves 4; ×2 (confirmed crit x2) = 8
- Critical table: `{"consequence": {"effect": "incapacitated", "note": "Critical head \u2014 loses next own turn; no active defenses until it ends"}, "location": "Head", "location_d10": 2, "location_rolls_d10": [2], "severity": "Critical \u2014 apply the location consequence", "severity_d6": 5, "severity_total": 5, "strike_to_injure_bonus": 0}`
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: H1.hp 20 → 12; H1.incapacitated False → True; H1.critical_expires_after_own_turn None → 12; score [2, 4] → [2, 5]

</details>

### Round 12: H1

Declared scripted default; no dice

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 12 → 14

</details>

<details><summary>H1: turn_suppression ['incapacitated']</summary>

- Record: `{"actor": 0, "turn_suppression": ["incapacitated"]}`
- State: H1.left.grit 0 → 1

</details>

<details><summary>End of turn</summary>

- State: H1.incapacitated True → False; H1.critical_expires_after_own_turn 12 → None

</details>

### Round 12: H2

Declared scripted default; dice #71 to #71

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 11+2=13 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=11 (#71)
- To hit: d20 11 +2 = 13 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 13: H1

Declared scripted default; dice #72 to #72

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 14 → 16

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 1 → 0

</details>

<details><summary>H1 → H2: attack — 5+2=7 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=5 (#72)
- To hit: d20 5 +2 = 7 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

### Round 13: H2

Declared scripted default; dice #73 to #73

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 3+2=5 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=3 (#73)
- To hit: d20 3 +2 = 5 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 14: H1

Declared scripted default; dice #74 to #78

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 16 → 18

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

</details>

<details><summary>H1 → H2: attack — 20+2=22 vs AC 15: hit; critical; 4 damage (4 nonlethal; H2 20 HP)</summary>

- Dice drawn since the previous line: d20=20 (#74), d20=15 (#75), d8=1 (#76), d10=1 (#77), d6=3 (#78)
- To hit: d20 20 +2 = 22 against AC 15; threat, confirmation 15+2 = 17
- Damage: dice [1] = 1, flat +1 → 2 before DR; DR 0 leaves 2; ×2 (confirmed crit x2) = 4
- Critical table: `{"consequence": {"effect": "wound", "note": "no Critical result"}, "location": "Head", "location_d10": 1, "location_rolls_d10": [1], "severity": "Serious \u2014 bleeding/penalty, GM narrates the wound", "severity_d6": 3, "severity_total": 3, "strike_to_injure_bonus": 0}`
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.nonlethal 11 → 15; score [2, 5] → [3, 5]

</details>

### Round 14: H2

Declared scripted default; dice #79 to #79

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 10+2=12 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=10 (#79)
- To hit: d20 10 +2 = 12 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 15: H1

Declared scripted default; dice #80 to #80

<details><summary>H1: recovery 2</summary>

- Record: `{"actor": 0, "recovery": 2}`
- State: H1.hp 18 → 20

</details>

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

</details>

<details><summary>H1 → H2: attack — 12+2=14 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=12 (#80)
- To hit: d20 12 +2 = 14 against AC 15
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`

</details>

### Round 15: H2

Declared scripted default; dice #81 to #81

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword

</details>

<details><summary>H2 → H1: attack — 11+2=13 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=11 (#81)
- To hit: d20 11 +2 = 13 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 16: H1

Declared scripted default; dice #82 to #87

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

</details>

<details><summary>H1 → H2: attack — 20+2=22 vs AC 15: hit; Parry 13 vs 10: failed; 4 damage (4 nonlethal; H2 20 HP)</summary>

- Dice drawn since the previous line: d20=20 (#82), d20=10 (#83), d6=2 (#84), d6=5 (#85), d6=6 (#86), d8=3 (#87)
- To hit: d20 20 +2 = 22 against AC 15; threat, confirmation 10+2 = 12
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 13 (2+5+6) vs target 10 -> FAILED
- Damage: dice [3] = 3, flat +1 → 4 before DR; DR 0 leaves 4; ×1 = 4
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.nonlethal 15 → 19; H2.parries 0 → 1; score [3, 5] → [4, 5]

</details>

### Round 16: H2

Declared scripted default; dice #88 to #88

<details><summary>H2 uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: H2.parries 1 → 0

</details>

<details><summary>H2 → H1: attack — 3+2=5 vs AC 15: miss</summary>

- Dice drawn since the previous line: d20=3 (#88)
- To hit: d20 3 +2 = 5 against AC 15
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`

</details>

### Round 17: H1

Declared scripted default; dice #89 to #93

<details><summary>H1 uses Longsword (main action; spends grit 1)</summary>

- Window: main; cost: grit 1
- Legal at this window: Longsword
- State: H1.left.grit 0 → 0

</details>

<details><summary>H1 → H2: attack — 18+2=20 vs AC 15: hit; Parry 11 vs 10: failed; 3 damage (3 nonlethal; H2 20 HP)</summary>

- Dice drawn since the previous line: d20=18 (#89), d6=3 (#90), d6=4 (#91), d6=4 (#92), d8=2 (#93)
- To hit: d20 18 +2 = 20 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 11 (3+4+4) vs target 10 -> FAILED
- Damage: dice [2] = 2, flat +1 → 3 before DR; DR 0 leaves 3; ×1 = 3
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: H2.nonlethal 19 → 22; H2.parries 0 → 1; score [4, 5] → [5, 5]; winner None → a

</details>

