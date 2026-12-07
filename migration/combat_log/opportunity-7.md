# Attack of opportunity breaks a spell (control fixtures, seed 7)

Verify by replaying the retained dice:

```
python scripts/combat_log.py verify migration/combat_log/opportunity-7.trace.json
```

Trace format `new-path-combat-trace/2`. Opening state `a22f311a5610`, 40 retained dice, final state `d3882ad2b2b8`. Each line opens to its breakdown; `#n` is the die's position on the tape.

### Round 1: Hob

Declared <code>{"main": "pass"}</code>; no dice

<details><summary><b>Rejected</b> Evoker: <code>{"main": "Fireball"}</code>: illegal main action Fireball (unavailable)</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

<details><summary><b>Rejected</b> Evoker: <code>{"main": "Magic Missile", "target": "Evoker"}</code>: target unavailable</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

<details><summary><b>Rejected</b> Evoker: <code>{"power_attack": 1}</code>: requires qualified Power Attack</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 0)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

### Round 1: Evoker

Declared <code>{"main": "Magic Missile"}</code>; dice #0 to #5

<details><summary>Hob takes an attack of opportunity with Longsword (Evoker: cast a spell (1 action casting time))</summary>

- Record: `{"action_source": "PH p.133-160", "actor": 1, "opportunity_attack": "Longsword", "origin": [0, 0, 0], "provoked_by": "Evoker", "provoked_by_action": "cast a spell (1 action casting time)", "remaining": 0, "source": null}`
- Legal at this window: Magic Missile, Ray of Frost, Summon Monster I, Quarterstaff
- State: Hob.opportunity_left 1 → 0

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 16+2=18 vs AC 12: hit; Parry 13 vs 10: failed; 7 damage (Evoker 53 HP)</summary>

- Dice drawn since the previous line: d20=16 (#0), d6=4 (#1), d6=3 (#2), d6=6 (#3), d8=6 (#4)
- To hit: d20 16 +2 = 18 against AC 12
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 13 (4+3+6) vs target 10 -> FAILED
- Damage: dice [6] = 6, flat +1 → 7 before DR; DR 0 leaves 7; ×1 = 7
- State: Evoker.hp 60 → 53; Evoker.parries 0 → 1

</details>

<details><summary>Evoker Concentration 11 vs DC 18: loses Magic Missile</summary>

- Dice drawn since the previous line: d20=7 (#5)
- Record: `{"actor": 0, "concentration": 11, "dc": 18, "interrupted": "Magic Missile"}`
- State: score [0, 0] → [0, 1]

</details>

<details><summary>Evoker's Magic Missile is lost (concentration)</summary>

- Record: `{"actor": 0, "cancelled": "Magic Missile", "reason": "concentration"}`
- State: Evoker.left.slot1 3 → 2

</details>

### Round 2: Hob

Declared scripted default; dice #6 to #9

<details><summary>Hob uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: Hob.opportunity_left 0 → 1

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 11+2=13 vs AC 12: hit; Parry 9 vs 10: defended</summary>

- Dice drawn since the previous line: d20=11 (#6), d6=3 (#7), d6=4 (#8), d6=2 (#9)
- To hit: d20 11 +2 = 13 against AC 12
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 1}
- Active defense: Parry 9 (3+4+2) vs target 10 -> DEFENDED
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: Evoker.parries 1 → 2

</details>

### Round 2: Evoker

Declared <code>{"main": "Magic Missile"}</code>; dice #10 to #18

<details><summary>Hob takes an attack of opportunity with Longsword (Evoker: cast a spell (1 action casting time))</summary>

- Record: `{"action_source": "PH p.133-160", "actor": 1, "opportunity_attack": "Longsword", "origin": [0, 0, 0], "provoked_by": "Evoker", "provoked_by_action": "cast a spell (1 action casting time)", "remaining": 0, "source": null}`
- Legal at this window: Magic Missile, Ray of Frost, Summon Monster I, Quarterstaff
- State: Evoker.parries 2 → 0; Hob.opportunity_left 1 → 0

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 19+2=21 vs AC 12: hit; critical; 6 damage (Evoker 47 HP)</summary>

- Dice drawn since the previous line: d20=19 (#10), d20=20 (#11), d8=2 (#12), d10=4 (#13), d6=3 (#14)
- To hit: d20 19 +2 = 21 against AC 12; threat, confirmation 20+2 = 22
- Damage: dice [2] = 2, flat +1 → 3 before DR; DR 0 leaves 3; ×2 (confirmed crit x2) = 6
- Critical table: `{"consequence": {"effect": "wound", "note": "no Critical result"}, "location": "Neck", "location_d10": 4, "location_rolls_d10": [4], "severity": "Serious \u2014 bleeding/penalty, GM narrates the wound", "severity_d6": 3, "severity_total": 3, "strike_to_injure_bonus": 0}`
- State: Evoker.hp 53 → 47

</details>

<details><summary>Evoker Concentration 22 vs DC 17: keeps Magic Missile</summary>

- Dice drawn since the previous line: d20=18 (#15)
- Record: `{"actor": 0, "concentration": 22, "dc": 17, "interrupted": "Magic Missile"}`
- State: score [0, 1] → [0, 2]

</details>

<details><summary>Evoker uses Magic Missile (main action; spends slot1 1)</summary>

- Window: main; cost: slot1 1
- State: Evoker.left.slot1 2 → 1

</details>

<details><summary>Spell resistance 0: caster level check 15+3</summary>

- Dice drawn since the previous line: d20=15 (#16)
- Record: `{"cl": 3, "roll": 15, "sr": 0}`

</details>

<details><summary>Evoker → Hob: energy 3</summary>

- Dice drawn since the previous line: d4=2 (#17)
- Record: `{"actor": 0, "effect": "energy", "target": 1, "value": 3}`
- State: score [0, 2] → [1, 2]; Hob.hp 60 → 57

</details>

<details><summary>Evoker → Hob: energy 4</summary>

- Dice drawn since the previous line: d4=3 (#18)
- Record: `{"actor": 0, "effect": "energy", "target": 1, "value": 4}`
- State: score [1, 2] → [2, 2]; Hob.hp 57 → 53

</details>

### Round 3: Hob

Declared scripted default; dice #19 to #23

<details><summary>Hob uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: Hob.opportunity_left 0 → 1

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 12+2=14 vs AC 12: hit; Parry 12 vs 10: failed; 4 damage (Evoker 43 HP)</summary>

- Dice drawn since the previous line: d20=12 (#19), d6=2 (#20), d6=4 (#21), d6=6 (#22), d8=3 (#23)
- To hit: d20 12 +2 = 14 against AC 12
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 12 (2+4+6) vs target 10 -> FAILED
- Damage: dice [3] = 3, flat +1 → 4 before DR; DR 0 leaves 4; ×1 = 4
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: Evoker.hp 47 → 43; Evoker.parries 0 → 1; score [2, 2] → [2, 3]

</details>

### Round 3: Evoker

Declared <code>{"main": "Magic Missile"}</code>; dice #24 to #30

<details><summary>Hob takes an attack of opportunity with Longsword (Evoker: cast a spell (1 action casting time))</summary>

- Record: `{"action_source": "PH p.133-160", "actor": 1, "opportunity_attack": "Longsword", "origin": [0, 0, 0], "provoked_by": "Evoker", "provoked_by_action": "cast a spell (1 action casting time)", "remaining": 0, "source": null}`
- Legal at this window: Magic Missile, Ray of Frost, Summon Monster I, Quarterstaff
- State: Evoker.parries 1 → 0; Hob.opportunity_left 1 → 0

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 12+2=14 vs AC 12: hit; Parry 6 vs 10: defended</summary>

- Dice drawn since the previous line: d20=12 (#24), d6=1 (#25), d6=2 (#26), d6=3 (#27)
- To hit: d20 12 +2 = 14 against AC 12
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 6 (1+2+3) vs target 10 -> DEFENDED
- State: Evoker.parries 0 → 1

</details>

<details><summary>Evoker uses Magic Missile (main action; spends slot1 1)</summary>

- Window: main; cost: slot1 1
- State: Evoker.left.slot1 1 → 0

</details>

<details><summary>Spell resistance 0: caster level check 20+3</summary>

- Dice drawn since the previous line: d20=20 (#28)
- Record: `{"cl": 3, "roll": 20, "sr": 0}`

</details>

<details><summary>Evoker → Hob: energy 5</summary>

- Dice drawn since the previous line: d4=4 (#29)
- Record: `{"actor": 0, "effect": "energy", "target": 1, "value": 5}`
- State: score [2, 3] → [3, 3]; Hob.hp 53 → 48

</details>

<details><summary>Evoker → Hob: energy 5</summary>

- Dice drawn since the previous line: d4=4 (#30)
- Record: `{"actor": 0, "effect": "energy", "target": 1, "value": 5}`
- State: score [3, 3] → [4, 3]; Hob.hp 48 → 43

</details>

### Round 4: Hob

Declared scripted default; dice #31 to #34

<details><summary>Hob uses Longsword (main action)</summary>

- Window: main; cost: none
- Legal at this window: Longsword
- State: Hob.opportunity_left 0 → 1

</details>

<details><summary>Hobgoblin Warrior → Evoker: attack — 10+2=12 vs AC 12: hit; Parry 10 vs 10: defended</summary>

- Dice drawn since the previous line: d20=10 (#31), d6=2 (#32), d6=2 (#33), d6=6 (#34)
- To hit: d20 10 +2 = 12 against AC 12
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 1}
- Active defense: Parry 10 (2+2+6) vs target 10 -> DEFENDED
- Record: `{"actor": 1, "effect": "profile", "target": 1, "value": 0}`
- State: Evoker.parries 1 → 2

</details>

<details><summary><b>Rejected</b> Evoker: <code>{"main": "Magic Missile"}</code>: illegal main action Magic Missile (insufficient resources)</summary>

- Dice drawn in the discarded copy: none
- Dice consumed from the tape: 0 (cursor stays at 35)
- Resources and hit points changed in the discarded copy: none
- Committed state unchanged: True

</details>

### Round 4: Evoker

Declared scripted default; dice #35 to #39

<details><summary>Evoker uses Quarterstaff (main action)</summary>

- Window: main; cost: none
- Legal at this window: Quarterstaff
- Not available: Magic Missile (insufficient resources); Ray of Frost (manual only); Summon Monster I (insufficient resources)
- State: Evoker.parries 2 → 0

</details>

<details><summary>Evoker → Hobgoblin Warrior: attack — 17+1=18 vs AC 15: hit; Parry 13 vs 10: failed; 2 damage (Hobgoblin Warrior 41 HP)</summary>

- Dice drawn since the previous line: d20=17 (#35), d6=6 (#36), d6=4 (#37), d6=3 (#38), d6=2 (#39)
- To hit: d20 17 +1 = 18 against AC 15
- Defenses available: {'dodge': 'unresolved', 'parry': 10, 'prior_parries': 0}
- Active defense: Parry 13 (6+4+3) vs target 10 -> FAILED
- Damage: dice [2] = 2, flat +0 → 2 before DR; DR 0 leaves 2; ×1 = 2
- Record: `{"actor": 0, "effect": "profile", "target": 0, "value": 0}`
- State: Hob.hp 43 → 41; Hob.parries 0 → 1; score [4, 3] → [5, 3]

</details>

