# GURPS 4e Codex converter

`scripts/importers/codex_gurps4.py` makes executable the GURPS 4e Codex rows that the GCS converter ([IMPORT_gcs_gurps.md](IMPORT_gcs_gurps.md)) leaves out. It covers six families: `gurps_creature`, `gurps_spell`, `gurps_trait`, `gurps_gear`, `gurps_technique` and `gurps_skill`. It is a plug-in of `scripts/importers/` (NAME `codex_gurps4`). For any row `gcs_gurps` already converts, `codex_converted` returns False and `codex_gap` returns None, so the GCS rule stays the one in use.

## What you can run

Every converted statblock is a fight card named `<slug>-g4`. Where the same name occurs in more than one book, the slug also carries the book. `fight.py` finds these cards after its other creature lookups:

    python fight.py dog-g4 vs giant-spider-g4 --seed 3
    python fight.py hobgoblin vs hydras-g4 --count 10
    python fight.py --list                       # prints the GURPS 4e Codex creatures too
    python scripts/importers/codex_gurps4.py fight bronze-spider-g4 vs hydras-g4

A sheet opts into a translated prose row with its parameters and pastes the returned rules into `abilities`:

    rules, receipt = codex_gurps4.compile_spell("Major Healing", level=13, energy=3)
    rules, receipt = codex_gurps4.compile_spell("Explosive Fireball", level=14, energy=6, magery=2, attack=4)
    rules, receipt = codex_gurps4.compile_trait("Teeth", st=20, attack=5)
    rules, receipt = codex_gurps4.compile_technique("Arm or Wrist Lock", base=14, points=2)

Each call checks the row's limits (for example, Major Healing costs 1 to 4 energy) and validates the rule with `scripts/abilities.py` before returning it. The receipt names the Codex row, the sha256 of its full text, the parameters, and what the rule leaves out.

## Where the rules come from

The source is the owner's private full-text Codex export (`engine_data.json`, read through `scripts/rule_sources.py`). None of its text is committed. `scripts/importers/data/codex_gurps4/` holds only engine data:

* `creatures.json`: one fight card per statblock, plus the sha256 of that row's full text.
* `rules.json`: one rule template per hand-translated row, with its parameters, a sample, limits, the omitted parts and the sha256 receipt.
* `gaps.json`: a named reason for every other row of the six families.

Creatures go through one deterministic parser (`codex_gurps4_lib/statblock.py`). It takes the statblock whose ST, DX and HT match the row's own fields, and reads:

* HP, or ST when HP is not printed (B16);
* Dodge;
* the best Parry, used as the hybrid `defense`;
* DR;
* one attack profile per attack line, with dice, adds, damage type, armor divisor, and range for ranged innate attacks.

Burning and corrosive damage map to fire and acid. An attack the parser cannot read, an affliction, or an area attack is left out and listed under `omitted`. Wounding multipliers, trait modifiers and the GURPS attributes are listed the same way. When a creature has no attack lines, its natural-weapon traits (Teeth, Claws, Strikers) are compiled with `gcs_gurps.compile_trait` at its ST, using its Brawling or DX skill. Extra Attack becomes a first ability that swings the best melee attack N+1 times. The d20 values (AC, touch, initiative, saves and attack bonus) are the `gcs_gurps` labelled fixture, the same one GCS creatures use. That fixture is not a ruling ([GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md)).

Prose rows are hand translations (`codex_gurps4_lib/translations.py`) into `abilities.py` rules:

| Kind | Rows | Engine rule |
|---|---|---|
| missile and melee spells (Concussion, Explosive Fireball, Explosive Lightning, Winged Knife, Burning Touch, Shocking Touch) | 6 | `native_check` against the spell skill; success fires a `profile`; energy paid as rule `fatigue` |
| healing spells (Minor Healing, Major Healing, Lend Vitality, Stop Bleeding) | 4 | `native_check`, then `heal` |
| one-second buffs (Shield, Reflexes, Flaming Armor, Shuriken Leaf) | 4 | `native_check`, then an encounter `mod` |
| pre-cast buffs (Flaming, Icy and Lightning Weapon or Missiles, Sharpen, Invisibility, Haste, Flight, Hawk Flight) | 11 | `initial` fixed self `mod` |
| traits (Teeth, Vampiric Bite, Invisibility, Flight, Enhanced Defenses) | 5 | `profile` at the wielder's ST, or encounter `mod` |
| gear (Shield Bash, Dueling Polearm) | 2 | `profile` |
| techniques (Arm or Wrist Lock, Lower-Body Head Lock, the Combination and Retain Weapon rows) | 7 | `native_check` at default + points, capped (Combinations pay one extra point per attack before the first level) |
| skill (Enthrallment) | 1 | `native_check` at Will |

A row counts as converted only when its rule, compiled at its sample parameters, validates in `abilities.py`.

## Counts

Converted rows of the whole GURPS 4e Codex, as reported by `scripts/corpus_coverage.py` with the export. "Before" counts only `gcs_gurps`. "After" adds this converter.

| Codex family | Rows | Converted before | Converted after |
|---|---:|---:|---:|
| gurps_creature | 472 | 20 | 386 |
| gurps_spell | 557 | 12 | 38 |
| gurps_trait | 474 | 7 | 13 |
| gurps_gear | 204 | 151 | 153 |
| gurps_technique | 112 | 102 | 109 |
| gurps_skill | 263 | 262 | 263 |

The tables below come from `python scripts/importers/codex_gurps4.py --markdown`. They cover only the rows that are this converter's to handle, meaning the rows GCS leaves out.

| Codex family | Rows here | Converted |
|---|---:|---:|
| gurps_trait | 462 | 6 |
| gurps_spell | 541 | 45 |
| gurps_creature | 452 | 376 |
| gurps_skill | 1 | 1 |
| gurps_technique | 10 | 7 |
| gurps_gear | 53 | 35 |

| Gap | Rows |
|---|---:|
| no fight-turn effect (social, sensory, background or self-control trait) | 132 |
| no fight-turn effect (utility spell) | 48 |
| no fight-turn effect: Information spell | 39 |
| needs primitive: GURPS skill modifier (the d20 skill modifier names D35E skills; GURPS native checks read no modifier) | 8 |
| source: statblock states no attack | 8 |
| needs primitive: situational modifier | 6 |
| needs primitive: split DR (the Ultra-Tech armor table's 12/4: the lower value against crushing; flexible, marked *) | 6 |
| needs primitive: reaction modifier | 5 |
| needs primitive: split DR (the Ultra-Tech armor table's 18/6: the lower value against crushing; flexible, marked *) | 5 |
| needs primitive: split DR (the Ultra-Tech armor table's 24/8: the lower value against crushing; flexible, marked *) | 5 |
| no fight-turn effect: item enchantment | 5 |
| needs primitive: telekinesis or mental attack | 4 |
| no fight-turn effect: affects inanimate objects only | 4 |
| source: statblock states no attack (basic Thrust and Swing only, no weapon) | 4 |
| needs primitive: grapple then contest damage (Constriction Attack) | 3 |
| needs primitive: regeneration and healing rate | 3 |
| needs primitive: GURPS HP, consciousness or death-check modifier | 2 |
| needs primitive: GURPS hit-location attack (a Targeted Attack buys off the hit location penalty; the engine has no GURPS hit locations) | 2 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (sees invisible beings) | 2 |
| needs primitive: blinding attack resisted by HT (face hit: blind 1 second per energy, then -3 to combat skills for 1d seconds) and knockback (1d per energy) | 2 |
| needs primitive: burning damage that armor protects against (1 per second per energy of base cost, 1 to 5; 1 to 5 seconds to cast) | 2 |
| needs primitive: per-weapon damage modifier | 2 |
| needs primitive: reroll of any roll | 2 |
| no fight-turn effect: -1 on long tasks | 2 |
| no fight-turn effect: immune to seduction | 2 |
| no fight-turn effect: reaction modifiers only | 2 |
| needs primitive: Accuracy from Aim (+1 per level, Aiming for seconds equal to the bonus) | 1 |
| needs primitive: Aim bonus without an Aim maneuver (full Acc with one-handed single shots, half Acc two-handed or automatic; guns and beams only) | 1 |
| needs primitive: Aim maneuver (+1 Accuracy per level after aiming that many seconds) | 1 |
| needs primitive: Block-only bonus (+1 to +3 to Block from an enchanted shield) | 1 |
| needs primitive: DR and HP loss on an object (1 each per minute; 5 seconds per pound to cast) | 1 |
| needs primitive: DR and Magic Resistance against attackers of one ethical alignment (+1 DR and +2 MR per energy, up to 5) | 1 |
| needs primitive: DR-ignoring damage to Zombie-animated beings only (1d in the area) and a 1-in-6 flight per zombie; 4 seconds to cast | 1 |
| needs primitive: FP drained to the caster from a willing or helpless subject (1 minute per 3 FP) | 1 |
| needs primitive: FP pool (the engine counts fatigue without a pool) (FP lent to another wizard's spell) | 1 |
| needs primitive: FP pool (the engine counts fatigue without a pool) (the caster's energy becomes the subject's FP) | 1 |
| needs primitive: GURPS attribute modifier (+1 DX per 4 energy, up to +5: DX-based skills and Basic Speed) | 1 |
| needs primitive: GURPS attribute modifier (+1 HT per 2 energy, up to +5: Basic Speed, FP, resistance) | 1 |
| needs primitive: GURPS attribute modifier (+1 IQ per 4 energy, up to +5; skills, not spells) | 1 |
| needs primitive: GURPS attribute modifier (+1 ST per 2 energy, up to +5: damage, HP and encumbrance) | 1 |
| needs primitive: GURPS attribute modifier (+1 Will per energy, up to +5) | 1 |
| needs primitive: GURPS attribute modifier (-1 DX in combat and hand-eye tasks, -3 on ranged attacks unless Aiming) | 1 |
| needs primitive: GURPS attribute modifier (-1 DX in ill-fitting armor unless it is made to fit); -1 reactions, -3 Disguise or Shadowing | 1 |
| needs primitive: GURPS attribute modifier (Heroic Feats: +1d to ST, DX or HT for 3d seconds, once per session); visions and reactions otherwise | 1 |
| needs primitive: GURPS attribute modifier (ST for lifting and steady pressure such as grappling and choking, not damage or HP) | 1 |
| needs primitive: GURPS attribute modifier (as One Eye: -1 DX in combat, -3 on ranged attacks unless Aiming) | 1 |
| needs primitive: GURPS bleeding roll (+1 per level to HT rolls against bleeding; the deathlike trance is out of combat) | 1 |
| needs primitive: GURPS blindness (-6 to combat skills, -10 if newly blind; no hit-location targeting) | 1 |
| needs primitive: GURPS darkness penalty to combat (double the usual penalty, at least -3; blind at -5 or worse) | 1 |
| needs primitive: GURPS darkness penalty to combat (pitch darkness in the area: attacks into it are penalized, attacks out of it are not, B394; Dark Vision sees through) | 1 |
| needs primitive: GURPS darkness penalty to combat (torchlight to total darkness by base cost; light sources still work; lasts 2d days) | 1 |
| needs primitive: GURPS darkness penalty to combat (total darkness in the area, B394; engine clouds are d20 concealment) | 1 |
| needs primitive: GURPS grapple, takedown and pin by animated roots (DX 13, ST 4 x tree SM) each turn in the area | 1 |
| needs primitive: GURPS injury tolerance (Diffuse, Homogenous, No Blood, No Brain, No Vitals or Unliving: wound and crippling rules, p. 380) | 1 |
| needs primitive: GURPS mental stun (a free-action Quick Contest of Public Speaking vs. Will) | 1 |
| needs primitive: GURPS mental stun (an IQ roll to recover) | 1 |
| needs primitive: GURPS poison to remove (30 seconds to cast) | 1 |
| needs primitive: GURPS skill modifier (+1 per 2 energy, up to +5, to rolls to avoid or break grapples and to resist Glue, Levitation or Paralysis) | 1 |
| needs primitive: GURPS skill modifier (+1 to +3 weapon skill from an enchanted weapon) | 1 |
| needs primitive: GURPS skill modifier (+3 to Climbing, Escape and Erotic Art and to break free in close combat; ignores up to -3 close-quarters penalties) | 1 |
| needs primitive: GURPS skill modifier (+5 to Climbing, Erotic Art and Escape and to break free of grapples; ignores up to -5 close-quarters penalties) | 1 |
| needs primitive: GURPS skill modifier (-2 per level, up to 3, to melee weapon use, climbing and catching) | 1 |
| needs primitive: GURPS skill modifier (-2 to combat for the wallwalker and his foe) and wall movement | 1 |
| needs primitive: GURPS skill modifier (-2 to melee, double range for ranged attacks; -3 DX in close combat when farsighted) | 1 |
| needs primitive: GURPS skill modifier on everyone in an area (-1 to skill, including combat and spellcasting; -2 at double cost) and a visibility penalty to missiles by distance | 1 |
| needs primitive: GURPS survival or consciousness roll modifier (+1 per level to HT rolls to avoid unconsciousness) | 1 |
| needs primitive: GURPS survival or consciousness roll modifier (+1 per level to HT rolls to survive at -HP or below; the user collapses apparently dead when it saves him) | 1 |
| needs primitive: GURPS survival or consciousness roll modifier (+1 to all HT rolls: consciousness, death, disease, poison) and FP recovered at twice the rate | 1 |
| needs primitive: GURPS survival or consciousness roll modifier (-1 per level to HT rolls to survive at -HP or below, HT 3 minimum) | 1 |
| needs primitive: GURPS vision penalty in an area (-2 per yard of storm) and blinding resisted by HT each second; Windstorm by reference | 1 |
| needs primitive: GURPS vision penalty in an area and temperature-control aura | 1 |
| needs primitive: HP drained to the caster from a willing or helpless subject (1 minute per 3 HP) | 1 |
| needs primitive: HP transfer from caster to subject (1 second per HP) | 1 |
| needs primitive: HT roll after an attack or defense roll of 17 or 18, with DX and IQ penalties on a failure | 1 |
| needs primitive: HT roll under stress against a seizure that costs 1d minutes and 1d FP | 1 |
| needs primitive: HT-roll penalty against disease or poison | 1 |
| needs primitive: Ham-Fisted penalty on hand-eye-coordination tasks (one level, unless the task takes twice as long) | 1 |
| needs primitive: Magic Resistance (Magic Susceptibility added to the caster's skill and subtracted from resistance rolls, except Missile spells) | 1 |
| needs primitive: Magic Resistance (subtracted from the caster's skill and added to resistance rolls, except Missile spells) | 1 |
| needs primitive: Quick Contest a mind-reading or thought-control ability must win before the subject's own resistance roll | 1 |
| needs primitive: Sense roll modifier (+1 per 2 energy, up to +5) | 1 |
| needs primitive: Sense roll modifier (+1 per energy, up to +5) | 1 |
| needs primitive: a Quick Contest against each blade attacker's DX that turns the hit to crushing damage and unreadies the weapon | 1 |
| needs primitive: a bonus to one defense roll or against one attack (Blocking: +1 DB per energy, up to 5, for one defense roll; not cumulative with Shield) | 1 |
| needs primitive: a bonus to one defense roll or against one attack (Blocking: +1 DR per energy, up to 5, against one attack; not cumulative with Armor) | 1 |
| needs primitive: a bonus to one defense roll or against one attack (Blocking: DR 3 per energy, 1 to 3, from plants within 2 yards) | 1 |
| needs primitive: a daily pain bout (frequency roll) with DX and IQ penalties | 1 |
| needs primitive: a lightning strike on one random victim in an area each turn, inside a Windstorm (knockdown and DX penalties) | 1 |
| needs primitive: a morning self-control roll whose failure costs 1 FP and, on 17 or 18, -1 to all skill and Perception rolls for the day | 1 |
| needs primitive: a once-per-session roll of an unlearned skill at its attribute | 1 |
| needs primitive: a reflector's burning damage every 10 seconds (1 per yard of radius, in sunlight, at the GM's option) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (Infravision; does not reveal invisible beings) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (Night Vision 9; blind in utter darkness) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (Scanning Sense (Sonar)) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (Scanning Sense: ignores darkness penalties in combat) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (Vibration Sense: locates objects and foes by a Sense roll) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (ignores -1 of darkness penalty per level, up to 9; none in total darkness) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (no darkness penalty against heat-emitting targets; +2 to spot them) | 1 |
| needs primitive: a sense granted by a rule (the engine's sight senses are card fields) (no vision or combat penalties in any light; Infravision in total darkness); +3 Vision, search and Tracking | 1 |
| needs primitive: a slam at jumping Move (and jump distance x2 per level) | 1 |
| needs primitive: a spell stored in an arrow (Spell Arrow), whose arming time this halves | 1 |
| needs primitive: a target's speed in the ranged speed/range modifier (top speed on straight courses only; no effect on Move or Dodge) | 1 |
| needs primitive: a targetable wound (-7 to hit; wounding multiplier 1.5) | 1 |
| needs primitive: a turn only every second second | 1 |
| needs primitive: affliction (Finger of Doom: Will-resisted malediction that paralyzes) and possession | 1 |
| needs primitive: affliction (Petty Curse of Protection: Will-resisted malediction that dazes) and possession | 1 |
| needs primitive: affliction (Stunning Venom: Daze, resisted by HT-2) and a constriction attack whose damage the statblock does not print | 1 |
| needs primitive: affliction (daze and stun emanation) | 1 |
| needs primitive: affliction (ranged, Acc 3, 1/2D 10, Max 100; HT+1-level resisted, +DR; stun by default) | 1 |
| needs primitive: affliction (sleep aura resisted by HT); its Digest corrosion hits sleeping victims only | 1 |
| needs primitive: affliction (stunning emanation resisted by HT, fish only) | 1 |
| needs primitive: affliction (stunning, hearing-based); Staff damage not printed | 1 |
| needs primitive: affliction and aura damage on contact (Consume: Affliction 1, Corrosion Attack 1d; Aura) | 1 |
| needs primitive: affliction and toxic aura (Radiation: Affliction 3, Toxic Attack 1d; Aura) | 1 |
| needs primitive: affliction trap (a plant's vapor resisted by HT; 1 minute to cast) | 1 |
| needs primitive: alternate form | 1 |
| needs primitive: alternate form (10 seconds of concentration to change; HP and FP losses scale to the new form) | 1 |
| needs primitive: alternate form (Morph) | 1 |
| needs primitive: alternate form (animal form; the row holds the Permanent variant, 1 minute to cast) | 1 |
| needs primitive: alternate form (another race's physical traits) | 1 |
| needs primitive: alternate form (any living racial template within Morph's point limit) | 1 |
| needs primitive: alternate form (switches to another racial template) | 1 |
| needs primitive: alternate form (two-dimensional shadow: half damage from physical attacks, +50% from light; no physical attacks) | 1 |
| needs primitive: ambient temperature (-1 Basic Speed and DX per 10 degrees below the threshold after 30 minutes of cold; HT roll or 1 HP below freezing); +2 HT against temperature | 1 |
| needs primitive: an IQ-8 roll before any action that is not an order or routine | 1 |
| needs primitive: an extra mental maneuver each turn (concentrate on a spell while attacking) | 1 |
| needs primitive: area damage only while moving (1d-3 cutting per second of movement; 10 seconds to cast) | 1 |
| needs primitive: area in which no one hears and spoken spells fail | 1 |
| needs primitive: area innate attack (Sandstorm: 2d cutting emanation, 2-yard area, only while its Control is active) | 1 |
| needs primitive: area penalty to IQ-based skills and spellcasting (-3 or distraction, the GM's choice) | 1 |
| needs primitive: area protection limited to one kind of animal (DB +3 and DR 5; 1 minute to cast) | 1 |
| needs primitive: area that blocks vision (one yard of fog blocks sight) and takes 1 damage per yard from a crossing Fireball | 1 |
| needs primitive: area that blocks vision and incapacitates on a failed HT roll (tear gas: cough and weep) | 1 |
| needs primitive: area that expels animals of one kind (Quick Contest of the caster's skill against the animal's ST each second) | 1 |
| needs primitive: area that expels hybrids (Quick Contest of the caster's skill against the beast's ST each second) | 1 |
| needs primitive: area that expels spirits and insubstantial beings (Regular Contest of Will against the caster's skill) | 1 |
| needs primitive: area where fires will not ignite and guns do not work (5 minutes to cast) | 1 |
| needs primitive: a spell cast on the next damage spell (armor divisor 2 to 10 or ignoring DR, on a spell's damage packet) | 1 |
| needs primitive: armor divisor (Bite 1d+1 cut, armor at half DR, with a 1d corrosion follow-up) and a three-shots-a-day pool on a creature card (2d corrosion spit, 10 yards, after a second priming the gland) | 1 |
| needs primitive: attack usable only in direct sunlight (Sun Beam) and affliction (Glare) | 1 |
| needs primitive: attacker skill modifier | 1 |
| needs primitive: attacker skill modifier (-1 per energy to attacks on the subject, at most -5) | 1 |
| needs primitive: aura damage on contact (Burning Attack 3d; Area Effect 2 yards; Aura) | 1 |
| needs primitive: aura damage on contact (Corrosion Attack 2d; Aura; Melee Attack) | 1 |
| needs primitive: aura damage on contact (Heat: Burning Attack 1d; Always On; Aura) | 1 |
| needs primitive: automatic HT death checks while a hidden object survives (immunity to disease, poison and aging) | 1 |
| needs primitive: barrier (4 yards high, 2 energy per yard of length; physical forces and missile spells cannot cross) | 1 |
| needs primitive: barrier (Force Dome and Pentagram combined) | 1 |
| needs primitive: barrier (a wall of water that stops fire attacks and Fireballs) | 1 |
| needs primitive: barrier (no spirit or insubstantial being may cross) | 1 |
| needs primitive: barrier (repels physical force and missile spells) | 1 |
| needs primitive: berserk state (self-control roll on losing 1/4 HP in a second; All-Out Attack each turn, immune to stun and shock, +4 HT to stay conscious) | 1 |
| needs primitive: binding attack (Area: Binding 15, Environmental, Persistent; from the ground only foot parries or Dodge-3; 4 seconds to cast) | 1 |
| needs primitive: binding attack (Binding 10; Aura) and aura damage on contact | 1 |
| needs primitive: binding attack (Binding 12, then 1d+2 cr per second to the grappled) | 1 |
| needs primitive: binding attack (Binding 20; Aura) | 1 |
| needs primitive: binding attack (Ensnare: Binding 10 jet) and aura damage on contact (Weed Bed: 2d corrosion) | 1 |
| needs primitive: binding attack (Entangle: Binding 13, melee) | 1 |
| needs primitive: binding attack (Entangling Ground: ST 15 binding, 8-yard radius), affliction (Mental Mirages) and possession | 1 |
| needs primitive: binding attack (a rope or chain ties up the subject, resisted by DX) | 1 |
| needs primitive: binding attack (ranged; grappled and rooted, -4 DX; ST equals level; Quick Contest of ST or Escape to break free) | 1 |
| needs primitive: blade hits turned to crushing damage and the weapon unreadied (cost 1; combined with a normal defense) | 1 |
| needs primitive: bleeding (an untreated wound bleeds its original damage every minute; impaling torso wounds bleed internally) | 1 |
| needs primitive: blinding attack (DX-4 or Innate Attack, face at -5: -4 to combat skills next turn, -1 for the rest of the combat; only in darkness of -5 or worse) | 1 |
| needs primitive: blinding attack resisted by HT (a trap released when the object is cracked) | 1 |
| needs primitive: blinding attack resisted by HT (blindness and -3 DX by distance) | 1 |
| needs primitive: blinding attack resisted by HT (face hit: blind 1 second per energy, then -3 to combat skills for 1d seconds; no injury) | 1 |
| needs primitive: blocking spell limited to energy attacks (beams, Fireball, Lightning; cost 1; counts as a parry) | 1 |
| needs primitive: burning damage that armor protects against (1d-1 per second in the area, 2d-2 at double cost; one minute to cast) | 1 |
| needs primitive: catastrophic wound effects (Brittle limbs break off, Combustible, Explosive, Flammable or Unnatural by type) | 1 |
| needs primitive: close-combat Bulk penalty for ranged weapons (the technique buys it off) | 1 |
| needs primitive: compelled movement away from a substance within a radius (helpless if it cannot) | 1 |
| needs primitive: conditional resistance bonus (+3 Will against mind control only when failure would betray the cause) | 1 |
| needs primitive: cone attack (Acid Spray 1d corrosion, 1-yard cone) and binding attack (Binding 10, Engulfing) | 1 |
| needs primitive: contact damage and DR that rise as it nears water (1d-3 burning and +1 DR up to 2d and +6) and a gaze Quick Contest of Will that mentally stuns | 1 |
| needs primitive: control of the subject's actions (Concentrate and touch, Quick Contest of IQ against Will, +5 if the victim is fighting you; mentally stunned 1d seconds on a loss) | 1 |
| needs primitive: control of the subject's actions (Concentrate, Quick Contest of IQ against Will at range penalties; obeyed while concentrating) | 1 |
| needs primitive: control of the subject's actions by the caster (Mind Control, hearing-based) | 1 |
| needs primitive: damage on a failed HT roll (1d-2; 2d to Body of Air beings) | 1 |
| needs primitive: damage only to flaming creatures (1 point) | 1 |
| needs primitive: damage resisted by an HT roll (Cutting Attack 1 HP; Contact Agent; Resist HT) | 1 |
| needs primitive: damage to a foe's weapon (2d to wooden weapons, Striking at Weapons) | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Quills); Quillshot range not printed | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Quills, a defensive spine) | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Spines, a defensive spine) | 1 |
| needs primitive: damage to an attacker that strikes or grapples it (Spines, scales 1d-3 cut) and affliction (Spray: Bad Smell, resisted by HT) | 1 |
| needs primitive: damage-type immunity granted by a rule (resistance is a card field) (immune to acid) | 1 |
| needs primitive: damage-type immunity granted by a rule (resistance is a card field) (immune to cold, not falling ice or ice spears) | 1 |
| needs primitive: damage-type immunity granted by a rule (resistance is a card field) (immune to dampness; DR 2 against acid spills only) | 1 |
| needs primitive: damage-type immunity granted by a rule (resistance is a card field) (immune to heat and fire, not electricity) | 1 |
| needs primitive: damage-type immunity granted by a rule (resistance is a card field) (immune to lightning and electricity) | 1 |
| needs primitive: damage-type immunity granted by a rule (resistance is a card field) (immune to sound: deafening, sonic damage, Sound Jet stun) | 1 |
| needs primitive: deafness resisted by HT (everyone within 3 yards, 6 indoors) | 1 |
| needs primitive: die-roll modifier (+1 to +3 to all the subject's rolls) that ends when it averts one serious danger, at the GM's choice | 1 |
| needs primitive: die-roll modifier (-1 to -3 to all the subject's rolls) that ends after one notable success, at the GM's choice (2, 4 or 6 seconds to cast) | 1 |
| needs primitive: drain (1 HP per second per level from a grappled, pinned or helpless victim; heals 1 HP per 3 drained) | 1 |
| needs primitive: element control (an unarmed touch and IQ roll, or Concentrate and IQ roll, to shape and move matter or energy; 10 x level squared lb. or a radius of level yards) | 1 |
| needs primitive: element creation (Concentrate and IQ roll, 2 FP per attempt; 10 x level squared lb. of solid or liquid, or gas or energy around the user) | 1 |
| needs primitive: emanation that spares the attacker (Heat Pulse: Burning Attack 4d; Area Effect 12 yards; Costs 4 FP) | 1 |
| needs primitive: ending stun and waking sleepers (HT roll at the caster's margin) | 1 |
| needs primitive: ends a seizure from any source | 1 |
| needs primitive: ends paralysis from any source (a resistance roll against an ongoing spell) | 1 |
| needs primitive: extra limb attacks (each arm can strike for thrust-1 crushing; extra arms in one combat maneuver; shield and weapon together) | 1 |
| needs primitive: extra maneuver per turn (one level of Altered Time Rate for 10 seconds; the subject loses 5 FP at the end) | 1 |
| needs primitive: extra maneuver per turn (one per level) | 1 |
| needs primitive: facing (attacks from the sides and rear) (360-degree Vision) | 1 |
| needs primitive: facing (attacks from the sides and rear) (a narrower arc: side hexes become back hexes, or only the front hexes are seen) | 1 |
| needs primitive: facing (attacks from the sides and rear) (melee into side hexes; no defense penalty from the sides, -2 from the rear) | 1 |
| needs primitive: facing (attacks from the sides and rear) (no defense penalty from the sides or rear; -2 to hit there) | 1 |
| needs primitive: fatigue damage (Heat Leech: Fatigue Attack 1d) and temperature-control aura | 1 |
| needs primitive: fatigue damage (Ice Stream: Fatigue Attack 1d jet, resisted by HT, 8/day) | 1 |
| needs primitive: fatigue damage (Siphon: Fatigue Attack 1d-1, cyclic) and affliction (Numb follow-up) | 1 |
| needs primitive: fire damage +1 per die inside an area | 1 |
| needs primitive: fire damage reduced by a fraction, and Slow on fire beings | 1 |
| needs primitive: forced movement away from a point (as Pull, which the row does not hold; 1 energy per 2 ST; 5 seconds to cast) | 1 |
| needs primitive: forced movement toward a point (ST twice the energy, -1 per yard, resisted by a Quick Contest of ST each second) | 1 |
| needs primitive: fragmentation damage from a shattered object (p. B414; 1d per 2 energy) | 1 |
| needs primitive: freeze roll when harm is imminent (HT roll, 13 or less, or mentally stunned; HT roll each second at a cumulative +1 to recover) and -2 to Fright Checks | 1 |
| needs primitive: fright check | 1 |
| needs primitive: fright check (+1 Will per level to Fright Checks and to resist Intimidation and fear powers; -1 per level to Intimidation against you) | 1 |
| needs primitive: fright check (-1 Will per level to Fright Checks and to resist Intimidation and fear powers; +1 per level to Intimidation against you) | 1 |
| needs primitive: fright check (Disturbing voices may force one) and a Will roll against Diabolical voices' orders, both at the GM's discretion | 1 |
| needs primitive: fright check (Terror, hearing-based) | 1 |
| needs primitive: fright check (a bonus to Fright Checks against strange creatures) and a self-control roll on meeting them | 1 |
| needs primitive: fright check on entering and a defense modifier between natives and intruders (+1/-1); 5 minutes to cast | 1 |
| needs primitive: grapple then contest damage (Constriction Attack with Wrench Limb) | 1 |
| needs primitive: grapple then contest damage (Constriction Attack, Engulfing) | 1 |
| needs primitive: grapple then contest damage (after a grapple, a Quick Contest of ST against the victim's higher of ST and HT each turn; damage equals the margin of victory; victim SM no larger) | 1 |
| needs primitive: guided floating missile that explodes on command or contact (1d-1 burning per 2 energy within 1 yard, divided by 3x distance beyond) | 1 |
| needs primitive: halved Rapid Strike and multiple-parry penalties | 1 |
| needs primitive: hit-location DR (DR 1 per level on the eyes only, +1 per level to HT rolls against eye damage) | 1 |
| needs primitive: hit-location targeting (no legs to strike, cannot kick); Aerial, Aquatic, Sessile, Slithers or Tracked movement | 1 |
| needs primitive: illusion contested by IQ against Perception (Concentrate; light and sound images in a two-yard radius) | 1 |
| needs primitive: immobilizing encasement broken by a ST roll (-1 per 1/4 inch of ice) and thermal-shock FP loss (HT roll) | 1 |
| needs primitive: immunity to blinding (Flash and Vision-based attacks) | 1 |
| needs primitive: immunity to corrosive and toxic contact agents | 1 |
| needs primitive: immunity to inhaled gas and suffocation (Doesn't Breathe) | 1 |
| needs primitive: immunity to inhaled toxins, choking and strangulation | 1 |
| needs primitive: immunity to poisons | 1 |
| needs primitive: immunity to psionic abilities | 1 |
| needs primitive: immunity to telepathic powers and to spells that affect living minds | 1 |
| needs primitive: insubstantial state (immune to physical attacks and most magic, cannot wield weapons, -5 to spells; 30 seconds to cast) | 1 |
| needs primitive: insubstantial state (physical and energy attacks pass through both ways; psi and magic at -3; moves through solids) | 1 |
| needs primitive: insubstantial state (striking insubstantial spirits) | 1 |
| needs primitive: kick damage -1 per die and a two-hex body | 1 |
| needs primitive: knockback (+1 ST to resist knockback); -1 Disguise or Shadowing, +1 Swimming | 1 |
| needs primitive: knockback (+2 ST to resist knockback); -2 Disguise or Shadowing, +3 Swimming, HT 15 maximum | 1 |
| needs primitive: knockback (Blocking: negates 1 yard of knockback per energy) | 1 |
| needs primitive: knockback-only damage (1d per 2 energy each second; stream 5 yards per energy) | 1 |
| needs primitive: knockback-only damage (2d knockback per energy; injury only to vaporous beings and swarms) | 1 |
| needs primitive: knockdown and footing (+4 to DX rolls in combat to keep one's feet or avoid knockdown; +6 on slippery surfaces); +1 Acrobatics, Climbing and Piloting | 1 |
| needs primitive: knockdown and footing (DX roll, or DX-3 for a severe quake, each second to keep one's feet; 30 seconds to cast) | 1 |
| needs primitive: knockdown and footing (DX-2 per yard moved or fall) and a GURPS skill penalty in an area (-3 to melee and active defenses, -2 to other physical skills) | 1 |
| needs primitive: knockdown and footing (DX-2 per yard or fall) and a GURPS skill penalty in an area (-3 to melee and active defenses, -2 to other physical skills; 2 seconds per yard to cast) | 1 |
| needs primitive: knockdown roll each second (ST) with -5 to DX-based skills and -10 per yard to ranged attacks through the storm | 1 |
| needs primitive: local mana level (one step higher per level, up to two, for the user) | 1 |
| needs primitive: local mana level (one step lower per level, up to three, for the user; Area Effect widens it) | 1 |
| needs primitive: melee touch spell whose damage ignores DR (1d per energy, 1 to 3; affects the undead) | 1 |
| needs primitive: melee weapon with unlimited reach against one subject (ranged attack modifiers apply) | 1 |
| needs primitive: missile immunity for a duration (every missile misses the subject for 1 minute; 5 energy) | 1 |
| needs primitive: missing-limb rules (Crippled Legs: -3 to melee and unarmed combat and leg skills, Basic Move half Basic Speed; Missing Legs -6; Legless and Paraplegic) | 1 |
| needs primitive: missing-limb rules (as One Arm; unarmed parries with the handless arm; a hook or claw is an undroppable large knife) | 1 |
| needs primitive: missing-limb rules (no two-handed weapons, two weapons or weapon and shield; -4 on two-armed tasks such as most Wrestling) | 1 |
| needs primitive: no movement or manipulation (Paraplegic and No Manipulators) | 1 |
| needs primitive: no weapon use (cannot wield weapons, repair, pick locks or grasp firmly) | 1 |
| needs primitive: no weapon use (no limbs; objects pushed with the body or head) | 1 |
| needs primitive: off-hand penalty (-4 DX), which this removes | 1 |
| needs primitive: pain and stun immunity (no stun, no shock penalty) | 1 |
| needs primitive: paralysis and coma while the sun is above the horizon | 1 |
| needs primitive: per-arm ST for damage and lifting | 1 |
| needs primitive: psi negation (touch with an Attack maneuver, Quick Contest of Will; psionic powers off for minutes equal to the margin) | 1 |
| needs primitive: radiation dose (10 rads per energy, 1 to 3; DX-4 or Innate Attack) | 1 |
| needs primitive: radiation dose (a Protection Factor against it) | 1 |
| needs primitive: radiation dose (as Radiation Jet; the dose is not in the text) | 1 |
| needs primitive: radiation dose (divides the effective dose) | 1 |
| needs primitive: radiation dose (rads per hour in an area) | 1 |
| needs primitive: ranged attacks reflected onto the attacker for a duration (7 energy, 1 minute) | 1 |
| needs primitive: repulsion of beings of one ethical alignment (ST worth of repulsion, as Repel) | 1 |
| needs primitive: reroll of any roll (once per hour of play, or every 30 or 10 minutes: reroll one bad roll twice and take the best) | 1 |
| needs primitive: resistance bonus against telepathic abilities and Communication and Empathy or Mind Control spells (+level to IQ or Will) | 1 |
| needs primitive: resistance bonus by category (+3 or +8 to HT rolls against disease, poison or similar noxious effects and attacks using them; immunity at the top level) | 1 |
| needs primitive: rule-granted healing rate (the engine's regeneration is a card field) (1 HP per 12 hours, hour or minute; Very Fast 1 HP per second, Extreme 10 HP per second) | 1 |
| needs primitive: self-control roll (as a Phobia of vermin, gore and filth; Fright Check on a failure) | 1 |
| needs primitive: self-control roll that costs the turn (Do Nothing each turn, -10 in battle; defends and counterattacks an attacker) | 1 |
| needs primitive: self-control roll that costs the turn (each second in combat until the subject decides) | 1 |
| needs primitive: self-control roll that costs the turn (refuse physical danger, at -5 to risk death) and a Fright Check penalty by self-control number (-4 at 6 to -1 at 15) | 1 |
| needs primitive: self-control roll that costs the turn each turn in combat (failure: an All-Out Attack or other suicidal act) | 1 |
| needs primitive: sense or check modifier | 1 |
| needs primitive: sense penalty in an area (-1 per level to one sense within two yards; ten levels block it) | 1 |
| needs primitive: shock penalty (doubled shock) and -4 to resist knockdown, stunning and torture; a Will roll not to cry out | 1 |
| needs primitive: shock penalty (none for this trait) and +3 to HT rolls against knockdown and stunning | 1 |
| needs primitive: situational modifier (+1 to all rolls that pertain directly to a stated cause, e.g. Slay all demons, the GM's call) | 1 |
| needs primitive: situational modifier (+1 to all skill rolls while taking an unnecessary risk, the GM's call) and a reroll of critical failures | 1 |
| needs primitive: situational modifier (-3 to all skill rolls when the odds seem against you, the GM's call) | 1 |
| needs primitive: size change (+1 SM per level at 1 second per step; reach by SM, ST bought with it) | 1 |
| needs primitive: size change (-1 SM per level at 1 second per step; Move, reach, damage, HP and DR reduced with height) | 1 |
| needs primitive: size change (ST, HP and Basic Move x1.5 per +1 SM, +1 DR per 2 SM; 5 seconds to cast) | 1 |
| needs primitive: size change (ST, HP and Move x2/3 per -1 SM, -1 DR per 2 SM; 5 seconds to cast) | 1 |
| needs primitive: size modifier and reach (SM +1, +1 Basic Move); -2 Disguise or Shadowing | 1 |
| needs primitive: size modifier and reach (SM -1, -1 Basic Move, reach 1 yard shorter); -2 Disguise or Shadowing | 1 |
| needs primitive: skill level copied from another being (attribute+4 or skill+4, capped at the caster's skill) | 1 |
| needs primitive: skill level copied from another being (attribute+4 or skill+4, capped at the subject's skill) | 1 |
| needs primitive: skipped turns (Blocking: the caster leaves for 1 second per energy and reappears; Body Sense roll to act) | 1 |
| needs primitive: skipped turns (Blocking: the subject leaves for 1 second per energy and reappears) | 1 |
| needs primitive: spellcasting power | 1 |
| needs primitive: spellcasting power (Magery added to IQ for spells and to spell skill; Magery 0 senses magic items) | 1 |
| needs primitive: spellcasting power (Power Investiture added to IQ for one deity's clerical spells) | 1 |
| needs primitive: split DR (the Ultra-Tech armor table's 6/2: the lower value against crushing; flexible, marked *) | 1 |
| needs primitive: split DR (the Ultra-Tech armor table's 9/3: the lower value against crushing; flexible, marked *) | 1 |
| needs primitive: stun after teleportation (HT roll; hours on a failure) | 1 |
| needs primitive: stun resisted by HT minus energy (+1 HT per 5 DR), with a recovery roll each turn | 1 |
| needs primitive: suffocation (FP loss, B436) in an area of unbreathable air | 1 |
| needs primitive: suffocation, and a once-a-minute HT roll against 1d in a gas cloud | 1 |
| needs primitive: summoned ally built from a GURPS template (Skull-Spirit box: Toxic Attack 2, Injury Tolerance Diffuse; 24 hours; 20 energy) | 1 |
| needs primitive: summoned ally built to order (the caster alters the elemental template; casting seconds equal its character points) | 1 |
| needs primitive: summoned ally of any familiar species (no statblock in the row; seconds to cast equal the cost, 2 x (1 + SM)) | 1 |
| needs primitive: summoned or created ally (IQ 10, ST/DX/HT 12, skill 16 with one weapon; no weapon or armor when created) | 1 |
| needs primitive: sunlight area (its harm to sunlight-susceptible beings is their own trait's, not stated) | 1 |
| needs primitive: supernatural infection (as Dominance, which the row does not hold, without control of the infected) | 1 |
| needs primitive: target-dependent attack penalty (Reluctant Killer: -4 to hit a person whose face is visible, no Aim; other forms forbid or limit attacks) | 1 |
| needs primitive: the wearer names the result of one die roll | 1 |
| needs primitive: toxic damage (Poison Skin: Toxic Attack 2d; Aura; Resist HT-5) | 1 |
| needs primitive: toxic damage (Spores: Toxic Attack 1d; Area Effect 4 yards; Respiratory Agent) | 1 |
| needs primitive: toxic damage (Sting: Toxic Attack 3d; Aura; Contact Agent) | 1 |
| needs primitive: toxic damage (automatic 1 point sting, no roll) | 1 |
| needs primitive: unconsciousness duration (all times divided by 60) | 1 |
| needs primitive: unconsciousness on a critical hit by an electrical attack (and vulnerability to attacks only on Electrical) | 1 |
| needs primitive: underwater-only attack with double knockback (Pressure Wave; Jet range not printed) | 1 |
| needs primitive: wall that blocks line of sight both ways | 1 |
| needs primitive: wall that damages those crossing or touching it (1d-1 burning per 2 energy each turn) | 1 |
| needs primitive: wall that penalizes missiles per yard crossed (-10) and knocks back those within it (2d) | 1 |
| needs primitive: weapon created by a spell (1d burning per strike, reach 2 yards per energy) | 1 |
| no fight-turn effect: +1 Acting to act innocent, seldom spot-checked | 1 |
| no fight-turn effect: +1 on lengthy tasks, -3 to notice interruptions | 1 |
| no fight-turn effect: +1 or +2 per level to Stealth | 1 |
| no fight-turn effect: +1 per level to fine DX work, never to combat rolls | 1 |
| no fight-turn effect: +1 reaction from co-religionists and a title | 1 |
| no fight-turn effect: +1 reactions in social situations | 1 |
| no fight-turn effect: +2 Basic Move for jumping per energy (1 to 3) | 1 |
| no fight-turn effect: +2 Climbing skill per energy (1 to 3) | 1 |
| no fight-turn effect: +2 Climbing; half Move while brachiating | 1 |
| no fight-turn effect: +2 per level to Sense rolls to hear you, or -2 per level to Stealth | 1 |
| no fight-turn effect: +2 reactions, -1 to IQ-based skills when alone | 1 |
| no fight-turn effect: +2 to HT rolls for drinking | 1 |
| no fight-turn effect: +2 to Vision, Forensics, Observation and Search rolls in UV light | 1 |
| no fight-turn effect: +3 reactions from those who see you as helpless or in need | 1 |
| no fight-turn effect: +3 to Body Sense and Navigation | 1 |
| no fight-turn effect: +3 to others' Hearing over noise, +1 Intimidation when yelling | 1 |
| no fight-turn effect: +4 Disguise, copies another's features in 10 seconds | 1 |
| no fight-turn effect: +4 reactions, -2 to IQ-based skills when alone | 1 |
| no fight-turn effect: +4 to hearing tasks and to Shadowing a noisy target | 1 |
| no fight-turn effect: +4 to others' Empathy, Body Language, Psychology and lie-detecting rolls against you | 1 |
| no fight-turn effect: +4 to smell tasks and Tracking | 1 |
| no fight-turn effect: +4 to taste tasks | 1 |
| no fight-turn effect: +5 Lockpicking | 1 |
| no fight-turn effect: +5 effective HT on rolls to recover lost HP or crippling | 1 |
| no fight-turn effect: -1 Disguise and Shadowing, +1 to others identifying or following | 1 |
| no fight-turn effect: -1 Jumping | 1 |
| no fight-turn effect: -1 on most Artist, Chemistry, Driving, Merchant, Piloting and Tracking rolls | 1 |
| no fight-turn effect: -1 reactions to orders and slights | 1 |
| no fight-turn effect: -1 to -5 reactions between you and the people you dislike | 1 |
| no fight-turn effect: -1 to track you by scent, +1 reactions in close quarters | 1 |
| no fight-turn effect: -1 to use or resist Influence skills | 1 |
| no fight-turn effect: -2 or -4 to fine manipulation and social skills | 1 |
| no fight-turn effect: -2 reactions | 1 |
| no fight-turn effect: -2 reactions and a self-control roll | 1 |
| no fight-turn effect: -2 reactions where it shows | 1 |
| no fight-turn effect: -2 reactions, -4 toward strangers for a paranoid NPC | 1 |
| no fight-turn effect: -2 to -4 reactions toward rivals | 1 |
| no fight-turn effect: -2 to HT rolls for drinking | 1 |
| no fight-turn effect: -2 to Will and self-control rolls at the full moon, Laziness at the new moon | 1 |
| no fight-turn effect: -2 to creative and inventive tasks | 1 |
| no fight-turn effect: -3 Carousing, Connoisseur, Erotic Art and Gambling, -1 to -3 reactions | 1 |
| no fight-turn effect: -3 more to hangover penalties, three hours longer | 1 |
| no fight-turn effect: -3 or -6 to fine DX work and Fast-Draw | 1 |
| no fight-turn effect: -3 to HT rolls against rich food and drink | 1 |
| no fight-turn effect: -3 to skills that rely on understanding emotion | 1 |
| no fight-turn effect: -4 Savoir-Faire, -2 reactions, +4 to resist Sex Appeal | 1 |
| no fight-turn effect: -4 to Hearing and to understanding speech | 1 |
| no fight-turn effect: -5 to IQ rolls off the current task | 1 |
| no fight-turn effect: 1d HP lost per 1 to 30 minutes near a substance | 1 |
| no fight-turn effect: 2 HP lost once a day | 1 |
| no fight-turn effect: DX for tasks with one arm; combat skills do not benefit | 1 |
| no fight-turn effect: HP loss over minutes to weeks without a substance | 1 |
| no fight-turn effect: Immunity to Disease for an hour | 1 |
| no fight-turn effect: Information spell (Knowledge college cross-reference) | 1 |
| no fight-turn effect: Information spell (a craft spirit answers questions) | 1 |
| no fight-turn effect: Information spell (a glowing aura shows the subject's nature) | 1 |
| no fight-turn effect: Information spell (a plant's species and properties) | 1 |
| no fight-turn effect: Information spell (finds Raw Magic) | 1 |
| no fight-turn effect: Information spell (finds an animal) | 1 |
| no fight-turn effect: Information spell (finds machinery) | 1 |
| no fight-turn effect: Information spell (finds magic) | 1 |
| no fight-turn effect: Information spell (the caster's geographical location) | 1 |
| no fight-turn effect: Information spell (warns of nearby danger) | 1 |
| no fight-turn effect: Information spell (whether food is safe) | 1 |
| no fight-turn effect: Information spell (whether the subject is an illusion) | 1 |
| no fight-turn effect: Pressure Support or Vacuum Support | 1 |
| no fight-turn effect: Temperature Tolerance against heat; no protection from fire attacks | 1 |
| no fight-turn effect: Walk on Air (movement) | 1 |
| no fight-turn effect: Walk on Liquid | 1 |
| no fight-turn effect: a HT roll to fall asleep; wakes at nearby activity | 1 |
| no fight-turn effect: a bonus to Hearing rolls | 1 |
| no fight-turn effect: a bonus to Vision rolls | 1 |
| no fight-turn effect: a bonus to notice tastes and smells | 1 |
| no fight-turn effect: a bonus to touch rolls | 1 |
| no fight-turn effect: a curse taking the form of another trait (each its own row) or a commandment | 1 |
| no fight-turn effect: a daily DX roll against blunders | 1 |
| no fight-turn effect: a daily self-control roll to trick a dangerous subject | 1 |
| no fight-turn effect: a day without food or water | 1 |
| no fight-turn effect: a fate the GM sets in secret, no roll or modifier stated | 1 |
| no fight-turn effect: a flower transmits what it perceives | 1 |
| no fight-turn effect: a growing volcano over days (an hour to cast) | 1 |
| no fight-turn effect: a habit indulged daily | 1 |
| no fight-turn effect: a hidden fact | 1 |
| no fight-turn effect: a knot that only a password unties | 1 |
| no fight-turn effect: a light touch that only attracts attention | 1 |
| no fight-turn effect: a message held for a named recipient | 1 |
| no fight-turn effect: a month's plant growth in a minute | 1 |
| no fight-turn effect: a night without sleep | 1 |
| no fight-turn effect: a preference (quirk) | 1 |
| no fight-turn effect: a private conversation | 1 |
| no fight-turn effect: a rare food or fuel | 1 |
| no fight-turn effect: a remote ear | 1 |
| no fight-turn effect: a remote eye | 1 |
| no fight-turn effect: a remote hand with ST 2 that cannot strike | 1 |
| no fight-turn effect: a remote mouth that cannot bite | 1 |
| no fight-turn effect: a remote nose | 1 |
| no fight-turn effect: a second legal or illegal identity | 1 |
| no fight-turn effect: a self-control roll after the battle ends, Fright Check table on a failure | 1 |
| no fight-turn effect: a self-control roll against caution, +2 or -2 reactions | 1 |
| no fight-turn effect: a self-control roll against cruelty, -3 reactions | 1 |
| no fight-turn effect: a self-control roll against food | 1 |
| no fight-turn effect: a self-control roll against losing one's temper | 1 |
| no fight-turn effect: a self-control roll against making a romantic pass | 1 |
| no fight-turn effect: a self-control roll against social slights, reaction penalties | 1 |
| no fight-turn effect: a self-control roll to accept surrender or take prisoners | 1 |
| no fight-turn effect: a self-control roll to act | 1 |
| no fight-turn effect: a self-control roll to act rather than deliberate | 1 |
| no fight-turn effect: a self-control roll to feed and to stop feeding | 1 |
| no fight-turn effect: a self-control roll to notice strange things, -1 reactions to new things | 1 |
| no fight-turn effect: a self-control roll to refuse help | 1 |
| no fight-turn effect: a self-control roll to see through lies | 1 |
| no fight-turn effect: a servant that cannot fight | 1 |
| no fight-turn effect: a short-lived gate through an obstruction | 1 |
| no fight-turn effect: a talent for animal skills and animal reactions | 1 |
| no fight-turn effect: a talent for building and repair skills | 1 |
| no fight-turn effect: a talent for medical skills and patient reactions | 1 |
| no fight-turn effect: a talent for plant skills and plant reactions | 1 |
| no fight-turn effect: a talent for wilderness skills and explorer reactions | 1 |
| no fight-turn effect: a telepathic line through a plant | 1 |
| no fight-turn effect: a teleport with an immediate return (as Teleport; travel) | 1 |
| no fight-turn effect: a visual image with no physical effect | 1 |
| no fight-turn effect: a wider comfort zone; no resistance to fire or ice attacks (stated) | 1 |
| no fight-turn effect: ages food quickly | 1 |
| no fight-turn effect: alerts the caster to spying on an area | 1 |
| no fight-turn effect: always knows the absolute time | 1 |
| no fight-turn effect: an Ally or Dependent who cannot resist the owner's Possession | 1 |
| no fight-turn effect: an IQ roll to read people and spot lies | 1 |
| no fight-turn effect: an NPC adversary's cost and frequency of appearance | 1 |
| no fight-turn effect: an NPC companion's cost and frequency of appearance (the ally fights from its own sheet) | 1 |
| no fight-turn effect: an NPC patron's cost and frequency of appearance | 1 |
| no fight-turn effect: an NPC to protect | 1 |
| no fight-turn effect: an accurate mental clock | 1 |
| no fight-turn effect: an addiction | 1 |
| no fight-turn effect: an alarm on a door or floor | 1 |
| no fight-turn effect: an alarm on an area with plants | 1 |
| no fight-turn effect: an animated pen writes down music | 1 |
| no fight-turn effect: an energy pool that maintains another spell | 1 |
| no fight-turn effect: an energy reserve raised by an hours-long ceremony | 1 |
| no fight-turn effect: an illusion of all senses but touch, with no physical effect | 1 |
| no fight-turn effect: an illusion of sight and sound with no physical effect | 1 |
| no fight-turn effect: an illusion over an object; the object's own damage is unchanged | 1 |
| no fight-turn effect: an information source | 1 |
| no fight-turn effect: an invisible mark on the subject | 1 |
| no fight-turn effect: an invisible parasol against sun and heat | 1 |
| no fight-turn effect: an invisible remote ear | 1 |
| no fight-turn effect: an invisible remote eye | 1 |
| no fight-turn effect: an obligation | 1 |
| no fight-turn effect: an occasional -1 reaction | 1 |
| no fight-turn effect: animal behavior | 1 |
| no fight-turn effect: animates an object for repetitive work | 1 |
| no fight-turn effect: assembles a low fence (2 minutes to cast) | 1 |
| no fight-turn effect: automatic telepathic contact with named people | 1 |
| no fight-turn effect: awakens a building (its hostile actions are not stated) | 1 |
| no fight-turn effect: brings forth vegetation | 1 |
| no fight-turn effect: brings the dead back to life at 0 HP and FP (2 hours to cast) | 1 |
| no fight-turn effect: calls a machine, which does not attack | 1 |
| no fight-turn effect: calls an animal, which stays without attacking | 1 |
| no fight-turn effect: calls the nearest zombie, which neither attacks nor obeys | 1 |
| no fight-turn effect: cannot improve with earned points | 1 |
| no fight-turn effect: cannot process symbols, maps or runes | 1 |
| no fight-turn effect: carries cargo inside the body | 1 |
| no fight-turn effect: casts spells through a distant Wizard Eye (1 minute to cast) | 1 |
| no fight-turn effect: changes the colour of a light | 1 |
| no fight-turn effect: changes the colour of unliving material | 1 |
| no fight-turn effect: cleans an area or being | 1 |
| no fight-turn effect: concentrates a liquid | 1 |
| no fight-turn effect: converses through the subject's dreams | 1 |
| no fight-turn effect: converses with animals | 1 |
| no fight-turn effect: cooks a meal | 1 |
| no fight-turn effect: copies a held object (3 energy and 1 second per 5 lb.) | 1 |
| no fight-turn effect: copies a page of writing | 1 |
| no fight-turn effect: creates a simple object (2 energy and 1 second per 5 lb.) | 1 |
| no fight-turn effect: creates air or a five-second breeze | 1 |
| no fight-turn effect: creates ice or snow | 1 |
| no fight-turn effect: creates or dispels a storm whose effects the GM decides | 1 |
| no fight-turn effect: creates or dispels outdoor cloud cover | 1 |
| no fight-turn effect: creates or increases a spring (1 minute to cast) | 1 |
| no fight-turn effect: creates or prevents an inch of rain (1 minute to cast) | 1 |
| no fight-turn effect: creates or prevents snow | 1 |
| no fight-turn effect: creates paper (4 minutes to cast) | 1 |
| no fight-turn effect: creates water; cannot drown a foe | 1 |
| no fight-turn effect: crops harvest themselves | 1 |
| no fight-turn effect: crosses ice and snow without penalty | 1 |
| no fight-turn effect: cures a disease (10 minutes to cast) | 1 |
| no fight-turn effect: death within a set time | 1 |
| no fight-turn effect: digests any nontoxic protein | 1 |
| no fight-turn effect: displaced senses | 1 |
| no fight-turn effect: doubles a craftsman's rate of work | 1 |
| no fight-turn effect: doubles a crop's yield | 1 |
| no fight-turn effect: doubles long-distance travel speed; no effect on Move in combat | 1 |
| no fight-turn effect: draws a map of what the holder perceives | 1 |
| no fight-turn effect: draws spell energy from electrical power | 1 |
| no fight-turn effect: dresses out a slain animal | 1 |
| no fight-turn effect: drugs for humans have unpredictable effects | 1 |
| no fight-turn effect: eases teleport travel to an area | 1 |
| no fight-turn effect: enlarges an object | 1 |
| no fight-turn effect: exemption from ordinary law | 1 |
| no fight-turn effect: falls at 1 yard per second without falling damage | 1 |
| no fight-turn effect: faster FP recovery while resting | 1 |
| no fight-turn effect: feels distant objects by touch | 1 |
| no fight-turn effect: firewood burns longer and without smoke | 1 |
| no fight-turn effect: fixes what the caster perceives in memory | 1 |
| no fight-turn effect: floating plants stay on the surface (30 seconds to cast) | 1 |
| no fight-turn effect: floats a vehicle along a ley line | 1 |
| no fight-turn effect: grants literacy for a minute | 1 |
| no fight-turn effect: halves a crop's yield | 1 |
| no fight-turn effect: hands a running spell to another | 1 |
| no fight-turn effect: harms only those who drink the water | 1 |
| no fight-turn effect: heals a subject who rests motionless at the foot of a large tree for 10 minutes | 1 |
| no fight-turn effect: heals plants | 1 |
| no fight-turn effect: heats an object over minutes | 1 |
| no fight-turn effect: hidden things stand out in the subject's vision | 1 |
| no fight-turn effect: hides a nonliving object in another dimension | 1 |
| no fight-turn effect: hides an area from searchers (1 minute to cast) | 1 |
| no fight-turn effect: imaginary flame that does no real damage | 1 |
| no fight-turn effect: imitates sounds and voices (no stunning or deafening, stated) | 1 |
| no fight-turn effect: immune to vacuum | 1 |
| no fight-turn effect: implants are bought as their equivalent traits (each its own row) | 1 |
| no fight-turn effect: infection that turns the victim over 2d days; control is bought as an Ally | 1 |
| no fight-turn effect: instant mental arithmetic | 1 |
| no fight-turn effect: keeps moving after losing a leg; the kick is the normal kick | 1 |
| no fight-turn effect: keeps rain off | 1 |
| no fight-turn effect: keeps the subject clean | 1 |
| no fight-turn effect: kills grass and insects nearby, -2 reactions | 1 |
| no fight-turn effect: leaves no tracks and sets off no pressure plates | 1 |
| no fight-turn effect: lends a language for a minute | 1 |
| no fight-turn effect: lengthens an object in one dimension | 1 |
| no fight-turn effect: less falling damage | 1 |
| no fight-turn effect: less food and water | 1 |
| no fight-turn effect: less penalty in other gravity | 1 |
| no fight-turn effect: lights an area | 1 |
| no fight-turn effect: lights an area for 2d days | 1 |
| no fight-turn effect: links an animal to come when called later | 1 |
| no fight-turn effect: lodging and aid from a group | 1 |
| no fight-turn effect: logistical requirements | 1 |
| no fight-turn effect: long-distance communication | 1 |
| no fight-turn effect: lost memory | 1 |
| no fight-turn effect: lost sleep | 1 |
| no fight-turn effect: lowers the air temperature of an area (1 minute per application) | 1 |
| no fight-turn effect: magnification of objects within 1 foot | 1 |
| no fight-turn effect: makes a broken object look whole | 1 |
| no fight-turn effect: makes an area no-mana (10 minutes to cast) | 1 |
| no fight-turn effect: makes an area permanently no-mana (1 hour to cast) | 1 |
| no fight-turn effect: makes an object resistant to breakage | 1 |
| no fight-turn effect: makes an object transparent | 1 |
| no fight-turn effect: makes earth fertile and its stone or metal stronger | 1 |
| no fight-turn effect: makes fuel burn ten times as long | 1 |
| no fight-turn effect: makes nutritious food | 1 |
| no fight-turn effect: makes plants bloom and fruit | 1 |
| no fight-turn effect: makes writing unreadable | 1 |
| no fight-turn effect: microscopic vision; its only combat term is -2 to the subject's own melee attacks while it lasts | 1 |
| no fight-turn effect: mistaken for someone else | 1 |
| no fight-turn effect: molds inanimate material by hand; weapons the subject wields do half damage (a drawback of the spell) | 1 |
| no fight-turn effect: moves darkness made by other spells and reshapes shadows | 1 |
| no fight-turn effect: moves objects at a distance | 1 |
| no fight-turn effect: moves through a solid material at Basic Move | 1 |
| no fight-turn effect: moves water between two places | 1 |
| no fight-turn effect: no combat or reaction bonus (stated) | 1 |
| no fight-turn effect: no mathematical skills, -4 to notice being cheated | 1 |
| no fight-turn effect: no official records | 1 |
| no fight-turn effect: no supernatural skills or equipment | 1 |
| no fight-turn effect: obeys programming from a master | 1 |
| no fight-turn effect: obeys the law | 1 |
| no fight-turn effect: one craft work of higher quality | 1 |
| no fight-turn effect: one skill unlearnable, default at an extra -4 | 1 |
| no fight-turn effect: one-way thought communication | 1 |
| no fight-turn effect: passes through water and ice | 1 |
| no fight-turn effect: passes through wood | 1 |
| no fight-turn effect: penalizes information spells on the subject | 1 |
| no fight-turn effect: penalizes teleporting into or out of an area | 1 |
| no fight-turn effect: perceives and calls spirits, with no power to control them | 1 |
| no fight-turn effect: periodic skilled care to avoid HT loss | 1 |
| no fight-turn effect: plays back past images | 1 |
| no fight-turn effect: plays back past scents | 1 |
| no fight-turn effect: plays back past sounds | 1 |
| no fight-turn effect: poisons a meal; the poison acts when it is eaten | 1 |
| no fight-turn effect: posture and gait | 1 |
| no fight-turn effect: powered devices stop working | 1 |
| no fight-turn effect: prefers group action | 1 |
| no fight-turn effect: prevents sunburn; DR and other traits are bought separately | 1 |
| no fight-turn effect: produces a harmless odor | 1 |
| no fight-turn effect: produces food (30 seconds to cast) | 1 |
| no fight-turn effect: produces voices or music | 1 |
| no fight-turn effect: programs a creation or illusion | 1 |
| no fight-turn effect: propels a vehicle along a ley line | 1 |
| no fight-turn effect: protection from cold weather; none from cold attacks | 1 |
| no fight-turn effect: protects a corpse from necromancy (cast ceremonially, 10 minutes) | 1 |
| no fight-turn effect: protects plants of chosen species (1 minute to cast) | 1 |
| no fight-turn effect: purifies soil (30 seconds to cast) | 1 |
| no fight-turn effect: purifies water | 1 |
| no fight-turn effect: puts out fire and quenches thirst | 1 |
| no fight-turn effect: puts out fires in an area | 1 |
| no fight-turn effect: raises a ley line's Intensity | 1 |
| no fight-turn effect: raises an object's DR; no effect on armor | 1 |
| no fight-turn effect: raises the air temperature (1 minute per application) | 1 |
| no fight-turn effect: rapid aging after the aging threshold | 1 |
| no fight-turn effect: reaction and Influence bonuses | 1 |
| no fight-turn effect: reaction modifiers and social limits only | 1 |
| no fight-turn effect: reaction penalties with animals | 1 |
| no fight-turn effect: reads a subject's emotions and loyalty | 1 |
| no fight-turn effect: reads animals' emotions | 1 |
| no fight-turn effect: reads omens once a day | 1 |
| no fight-turn effect: reads surface thoughts (Quick Contest of IQ vs. Will) | 1 |
| no fight-turn effect: rebuilds an object from a fragment | 1 |
| no fight-turn effect: recalls a forgotten fact | 1 |
| no fight-turn effect: recharges a Powerstone (10 minutes to cast) | 1 |
| no fight-turn effect: reduces a spring's output | 1 |
| no fight-turn effect: reduces carried weight | 1 |
| no fight-turn effect: regrows a limb or eye over a month | 1 |
| no fight-turn effect: regrows lost body parts over weeks or months | 1 |
| no fight-turn effect: relieves a Delusion, Phobia or Compulsion for 10 minutes | 1 |
| no fight-turn effect: removes a year of age | 1 |
| no fight-turn effect: removes impurities and gas from the air | 1 |
| no fight-turn effect: removes poison and decay from food | 1 |
| no fight-turn effect: removes water; cannot dehydrate a foe | 1 |
| no fight-turn effect: repairs a broken object | 1 |
| no fight-turn effect: repels bad weather | 1 |
| no fight-turn effect: replaces a daily dose of a drug | 1 |
| no fight-turn effect: reshapes terrain over 10 seconds for 2d days, with no injury to those on it | 1 |
| no fight-turn effect: restores FP from a battery | 1 |
| no fight-turn effect: restores a crippled limb over a month | 1 |
| no fight-turn effect: restores mana to a no-mana zone | 1 |
| no fight-turn effect: restores one forgotten fact or skill | 1 |
| no fight-turn effect: restores running fatigue along a ley line | 1 |
| no fight-turn effect: reverses Flesh to Stone (5 seconds to cast) | 1 |
| no fight-turn effect: revives a dead or dying plant | 1 |
| no fight-turn effect: rides a creature as a trained mount | 1 |
| no fight-turn effect: rots food | 1 |
| no fight-turn effect: seasons food | 1 |
| no fight-turn effect: sees the whole electromagnetic spectrum | 1 |
| no fight-turn effect: sees through a gate | 1 |
| no fight-turn effect: sees through metal | 1 |
| no fight-turn effect: sees through plastic | 1 |
| no fight-turn effect: sees through smoke, fog and dust | 1 |
| no fight-turn effect: sees through vegetation | 1 |
| no fight-turn effect: senses a substance | 1 |
| no fight-turn effect: senses plants' health; Empathy with sentient plants | 1 |
| no fight-turn effect: sets the gas mix and pressure under a dome over hours | 1 |
| no fight-turn effect: shapes and bends light | 1 |
| no fight-turn effect: shrinks an object | 1 |
| no fight-turn effect: shrinks an object in one dimension | 1 |
| no fight-turn effect: skill and reaction modifiers in social use | 1 |
| no fight-turn effect: sleeps more than the human norm | 1 |
| no fight-turn effect: sleeps through disturbances | 1 |
| no fight-turn effect: snatches a small item from a parallel world (10 seconds' concentration) | 1 |
| no fight-turn effect: sound does not pass a wall; spells are unaffected | 1 |
| no fight-turn effect: spirits speak through a trance | 1 |
| no fight-turn effect: stealth: Vision and Sense rolls to find a still subject are penalized | 1 |
| no fight-turn effect: sterilizes an area of disease agents | 1 |
| no fight-turn effect: stops aging for a month | 1 |
| no fight-turn effect: stretches a limb 1 yard per second to reach things | 1 |
| no fight-turn effect: suppresses an item's enchantment for an hour | 1 |
| no fight-turn effect: survives high pressure | 1 |
| no fight-turn effect: swimming at full Move; removes underwater combat penalties | 1 |
| no fight-turn effect: tastes and smells distant objects | 1 |
| no fight-turn effect: tells whether an object is magical | 1 |
| no fight-turn effect: temporarily fixes a broken object | 1 |
| no fight-turn effect: temporarily restores lost hearing | 1 |
| no fight-turn effect: temporarily restores lost sight | 1 |
| no fight-turn effect: temporarily restores lost speech | 1 |
| no fight-turn effect: temporary use of crippled limbs (10 seconds to cast; the penalties are left to the GM) | 1 |
| no fight-turn effect: the GM steers a choice | 1 |
| no fight-turn effect: the caster becomes a plant that cannot move, attack or cast spoken spells | 1 |
| no fight-turn effect: the caster borrows a language for a minute | 1 |
| no fight-turn effect: the caster carries electrical power (the HP loss is from overloading himself) | 1 |
| no fight-turn effect: the caster knows where the subject is | 1 |
| no fight-turn effect: the caster senses through an animal | 1 |
| no fight-turn effect: the caster's insubstantial viewpoint can only perceive; his body is catatonic | 1 |
| no fight-turn effect: the disease takes its normal course, not apparent for some time (30 seconds to cast) | 1 |
| no fight-turn effect: the effects of Stuttering (p. 157), which the row does not hold | 1 |
| no fight-turn effect: the subject is heard at a distance | 1 |
| no fight-turn effect: the subject moves silently | 1 |
| no fight-turn effect: the subject remembers any path he treads | 1 |
| no fight-turn effect: transfers appearance levels | 1 |
| no fight-turn effect: travel of 100 miles per casting | 1 |
| no fight-turn effect: travel through time or to parallel worlds | 1 |
| no fight-turn effect: triples wood's strength and burning time | 1 |
| no fight-turn effect: turns earth or stone into air | 1 |
| no fight-turn effect: turns ice into water | 1 |
| no fight-turn effect: turns material into fuel (30 seconds to cast) | 1 |
| no fight-turn effect: turns steam into water | 1 |
| no fight-turn effect: turns water into ice | 1 |
| no fight-turn effect: turns water into wine | 1 |
| no fight-turn effect: two-way audio-visual communication at a distance | 1 |
| no fight-turn effect: two-way thought communication | 1 |
| no fight-turn effect: useless in combat (stated) | 1 |
| no fight-turn effect: vegetation hides objects from inspection (a Vision contest) | 1 |
| no fight-turn effect: walks in sleep | 1 |
| no fight-turn effect: walks on air at ground Move | 1 |
| no fight-turn effect: walks on clouds | 1 |
| no fight-turn effect: walks on liquid at ground Move | 1 |
| no fight-turn effect: walks on walls and ceilings | 1 |
| no fight-turn effect: warns of hostile intruders | 1 |
| no fight-turn effect: worsens an animal's reaction rolls | 1 |
| source: Bite damage type not printed (2d+4, Reach C, 1-2); the Cold Aura (Numb affliction) and Cold Breath (2d fatigue cone) need primitives | 1 |
| source: Scream range not printed (Jet; Reduced Range x2) | 1 |
| source: cross-reference only (as listed under Weather Spells, p. 198); the row holds no rule of its own | 1 |
| source: damaged row: the text under this heading (GURPS Magic p. 127) is the tail of Pentagram and Suspend Curse; there is no spell named Sure | 1 |
| source: multiplies an existing fire's damage, which the text does not state (Great Haste on fire beings) | 1 |
| source: no combat effect: cross-reference only (Technological Spells, p. 176) | 1 |
| source: no combat effect: cross-reference only (Technological Spells, p. 182) | 1 |
| source: range and damage type not printed (1d+1 per energy, 1 to 4; DX-4 or Innate Attack to hit; 2 seconds to cast) | 1 |
| source: spell range not stated (1d-3 crushing +2 per pound, from a plant part directly over the subject) | 1 |
| source: statblock states no attack (Brawling and Wrestling, no damage; it drowns victims) | 1 |
| source: statblock states no attack (Brawling-10 and basic damage, no attack line) | 1 |
| source: statblock states no attack (Brawling-13, no natural weapon) | 1 |
| source: statblock states no attack (Dehydrate-18 listed by spell name only) | 1 |
| source: statblock states no attack (Lightning-15 listed by spell name only) | 1 |
| source: statblock states no attack (Parry printed, no attack line) | 1 |
| source: statblock states no attack (a template: element slots chosen by the buyer) | 1 |
| source: statblock states no attack (a template: natural weapons come with the lenses) | 1 |
| source: statblock states no attack (an astral entity template) | 1 |
| source: statblock states no attack (basic Thrust and Swing only, no weapon; its Zombie spell is listed by name only) | 1 |
| source: statblock states no attack (its toxin harms only those who eat its meat) | 1 |
| source: statblock states no attack (sessile) | 1 |
| source: statblock states no attack (spells listed by college only) | 1 |
| source: statblock states no attack (spells listed by name only) | 1 |
| source: statblock states no attack (the monitor caste: no natural weapon or combat skill) | 1 |
| source: statblock states no attack (weapon skills only, weapons not given) | 1 |
| source: the acid mist's splashing damage is not stated | 1 |
| source: the animated object's abilities are left to the GM (no statblock to summon) | 1 |
| source: the animated plant's statistics are left to the GM (no statblock to summon) | 1 |
| source: the demon's statistics are left to the GM (no statblock to summon; 5 minutes to cast) | 1 |
| source: the elemental's capabilities are left to the GM (no statblock to summon), and it is not under the caster's control | 1 |
| source: the flame's damage is Create Fire's, which the text does not state (+1 damage, +2 to watery creatures) | 1 |
| source: the mount's traits are a pony's (p. B460), not in the text; only a War-Trained mount fights | 1 |
| source: the mud's effect on those bogged down in it is not stated | 1 |
| source: the phantom's attacks are left to the caster (ST and DX up to the spell skill; no weapon or damage stated) | 1 |
| source: the row holds the tail of Instant Neutralize Poison (name split from its heading) | 1 |
| source: the scroll casts another spell (that row's rule) at twice its casting time; the scroll itself states no effect | 1 |
| source: the shaped flame's damage is its fire's, which the text does not state (half damage spread over twice the area) | 1 |
| source: the steam scalds as a fire hex, whose damage the text does not state (10 seconds to cast) | 1 |
| source: the steam scalds as surrounding fire (pp. B443-444), whose damage the text does not state | 1 |
| source: the surface traps as Rooted Feet (p. 36), whose roll and escape the text does not state | 1 |
| source: the weapon takes its type's weapon-table stats, which the row does not print (knife to greatsword by blade length) | 1 |
| source: the zombie's abilities are left to the GM (no statblock to summon; 1 minute to cast) | 1 |
| source: triple the damage of ordinary acid, whose damage the text does not state | 1 |
| statblock: attack without damage dice | 1 |

## Corpus-translator batch 6: GURPS Magic spells Block to Wisdom, Basic Set traits Absent-Mindedness to Chauvinistic

120 rows of the corpus-translator queue (92 GURPS Magic spells and 28 Basic
Set traits whose gap named only a primitive family), read again from their
full text:

- Great Healing converts: a 60-second cast (1 minute), 20 energy, whose
  success heals the subject's whole HP score (`hp`; healing is capped at the
  maximum, so every missing HP returns). Once a day, and no cure for disease,
  poison or crippling, are listed under `omitted`.
- 119 rows carry a named verdict (`translations.VERDICTS`):
  - No-combat verdicts (`no fight-turn effect: ...`) for crafting, repair,
    long-term healing and utility spells (Create Object, Duplicate, Repair,
    Rejoin, Rebuild, Regeneration, Restoration, Final Rest, Volcano, ...),
    skill-only spells (Climbing, Jump, Locksmith) and social, sensory or
    background traits (Acute senses, Charisma, Bad Smell, Bully, ...).
  - Missing primitives, each with the numbers the text states: single-defense
    bonuses (Block, Hardiness, Forest Defense), GURPS attribute modifiers
    (Grace, Might, Vigor, Wisdom, Strengthen Will, Blessed's Heroic Feats),
    the darkness penalty (Darkness, Gloom), knockdown and footing (Earthquake,
    Grease, Ice Slick), blinding jets (Light, Mud, Sand, Snow), size change,
    FP pools, damage-type immunity granted by a rule (the Resist spells),
    burning damage armor protects against (Fire Cloud, Rain of Fire, Spark
    Cloud), missile immunity and reflection, extra maneuvers (Great Haste,
    Altered Time Rate), binding and affliction attacks, berserk and
    blindness.
  - Source reasons: Icy Breath prints no range or damage type; Lightning
    Armor is a cross-reference only; the Poison row holds the tail of Instant
    Neutralize Poison.

## Corpus-translator batch 5: Basic Set traits Lecherousness to Zeroed, creatures, Ultra-Tech armor

120 rows of the corpus-translator queue (80 Basic Set traits the non-combat
screen sent back for a combat re-check, 15 creatures, 18 Ultra-Tech armor
rows and 7 GURPS Magic spells), read again from their full text:

- Salamander (Dungeon Fantasy 5) converts: its Bite or Claw (14), 1d-4 cut,
  is written out in `translations.CREATURES` (fighter `salamander-g4`); the
  2d burning Flaming Aura and the DR 20 against heat and fire are listed
  under `omitted`.
- 119 rows carry a named verdict (`translations.VERDICTS`):
  - 51 no-combat verdicts (`no fight-turn effect: ...`) that name what the
    trait does: social, legal and background traits, survival traits,
    reaction modifiers only, and the traits whose text says they give no
    combat bonus (Shtick, Visualization, Temperature Tolerance).
  - Missing primitives, each named: senses granted by a rule (Night Vision,
    Scanning Sense, See Invisible, Vibration Sense), the GURPS darkness
    penalty (Night Blindness, Blackout), facing (Peripheral and Restricted
    Vision), mental stun (Rapier Wit), Fright Checks, self-control rolls,
    bleeding rolls, Rapid Strike and multiple-parry penalties (Trained By A
    Master), Accuracy from Aim (Telescopic Vision), immunities (Psi Static,
    Sealed), afflictions, bindings, possession, cone, aura, area and fatigue
    attacks (13 creatures), knockback-only damage (Air Jet), Sense roll
    modifiers (Alertness), a guided missile (Ball of Lightning), a per-attack
    contest (Bladeturning) and Bless's die-roll modifier.
  - The 18 Ultra-Tech Monocrys, Nanoweave and Reflex rows print split DR
    (24/8, 18/6, 12/4; gloves half that): the lower value applies against
    crushing, and the engine's DR has one value for every damage type.
  - Source reasons: the Ice Worm's bite prints no damage type; Blade of
    Grass makes a weapon whose stats are the weapon table's, not the row's.

## Corpus-translator batch 4: re-checked spells and traits, Essential Water to Klutz

120 rows of the corpus-translator queue whose no-combat verdict the
non-combat screen sent back for a combat re-check (58 GURPS Magic spells and
62 Basic Set traits), read again from their full text:

- Fortify translates: the enchanted armor's DR bonus (+1 to +5) as an
  `initial` `dr` modifier (the enchanting energy is not charged; the engine
  has no GURPS hit locations, so the bonus applies to every strike).
- Puissance translates: the enchanted weapon's damage bonus (+1 to +3) as an
  `initial` `bonus` modifier, as Sharpen.
- 118 rows carry a named verdict (`translations.VERDICTS`):
  - 82 no-combat verdicts (`no fight-turn effect: ...`) that name what the
    row does: information and sensing spells, food and water, travel and
    movement, social and background traits, reaction modifiers only. The
    combat word the screen found is a neighbouring entry printed in the
    same row, a cross-reference, or a remark with no rule.
  - Missing primitives, each named: senses granted by a rule (Infravision,
    Night Vision, See Invisible, Sonar; the engine's sight senses are card
    fields), facing (360-degree and Rear Vision), self-control rolls that
    cost the turn (Confused, Indecisive), off-hand penalty, GURPS skill
    modifiers (Bad Sight), immunity to inhaled gas, telepathy or mind
    spells, ending paralysis or seizures from any source, a turn every
    second second, an extra mental maneuver, compelled movement (Dread),
    seizures and pain bouts, death-check immunity (Soul Stone), naming a
    die roll (Lesser Wish), repulsion by alignment, radiation, the
    reflector's damage (Mirror) and the kick penalty of a horizontal body.
  - Source reasons: Fast Fire (the fire's own damage is not stated), Scroll
    (the scroll casts another row's spell), and Sure, a damaged row whose
    text is the tail of Pentagram and Suspend Curse (GURPS Magic p. 127).

## Corpus-translator batch 3: GURPS Magic spells, Projection to Zombie Summoning

120 rows of the corpus-translator queue (spells, three Martial Arts
techniques, and the first re-checked Enchantment and utility spells), read
from their full text:

- Deflect translates: the enchanted item's Defense Bonus (+1 to +5) added to
  every active defense of its user, as a `defense` modifier active from the
  start of the fight (the enchanting energy is not charged).
- 119 rows carry a named verdict (`translations.VERDICTS`):
  - 85 no-combat verdicts (`no fight-turn effect: ...`): utility, sensing,
    travel, weather, healing out of combat, remote senses (Wizard Eye, Ear,
    Hand, Mouth, Nose) and spells that affect inanimate objects only.
  - Missing primitives, each named: GURPS skill modifiers (Rain of Nuts,
    Accuracy), Block-only bonus, forced movement, area protection of one
    kind of animal, areas that expel animals or spirits, barriers and walls
    (Shape Water, Utter Dome, Wall of Light, Lightning and Wind), silence,
    suffocation, random lightning strikes, knockdown in a Windstorm,
    affliction and blinding traps, alternate form, poison and blinding
    immunity, sunlight, damage to a foe's weapon, fire-damage reduction,
    GURPS hit-location attacks (Targeted Attacks) and the close-combat Bulk
    penalty.
  - Source reasons where the text leaves out the numbers a rule needs:
    Shape Fire, Essential Acid and Earth to Water (damage or effect not
    stated), Summon Demon and Zombie (statistics left to the GM), Woodfall
    (range not stated).

## Corpus-translator batch 2: GURPS Magic spells, Boil Water to Prepare Game

120 spell rows of the corpus-translator queue, read from their full text:

- Geyser translates: a 5-second Area cast (base cost 5 per yard of radius)
  that deals 3d to each foe in the geyser at once (`area`, one round, no
  pulse). The push out of the area, the DX-5 roll to stay afoot, the falling
  spray (1d per second in the outer ring) and the caster's own exposure are
  listed under omitted.
- Plane Shift translates: a 5-second, 20-energy cast that moves the caster
  to the spell's plane (`relocate`, planar, voluntary), leaving the fight.
- 118 rows carry a named verdict (`translations.VERDICTS`):
  - 90 no-combat verdicts (`no fight-turn effect: ...`, or `source: no
    combat effect: cross-reference only` for the two rows whose text only
    points to another page). Utility, craft, sensing, communication and
    illusion spells. The non-combat converter records 48 of them; the rest
    stay gaps for a combat re-check, because the row's text (often a
    neighbouring spell printed on the same page) names a combat keyword.
  - 19 missing primitives, each named: radiation dose, skill copied from
    another being, created ally, mental stun, damage on a failed HT roll,
    unlimited-reach melee, binding, blinding by distance, barrier, Aim
    accuracy, alternate form, weapon created by a spell, fragmentation, and
    area penalties to fires, fire damage or IQ-based skills.
  - 8 source reasons, where the text leaves out the numbers a rule needs:
    the steam, fire and acid damage, the pony's traits, Rooted Feet, the
    elemental's and the phantom's attacks.
  - Penetrating Spell needs a spell cast on the next damage spell; the armor
    divisor itself is abilities DR_BYPASS (owner ruling 2026-12-09).

## Corpus-translator batch 1: armor materials, unreadable attack lines, verdicts

120 rows of the corpus-translator queue, read from their full text:

- 33 Low-Tech armor materials (Brigandine to Wood) translate to an `initial`
  `dr` modifier at the row's DR. The row prices a material; the buyer picks
  coverage and the engine has no GURPS hit locations, so the DR applies to
  every strike as for a full suit (listed under omitted, with blunt trauma
  for flexible DR marked `*`).
- 10 creature statblocks whose attack line the parser cannot read fight now
  (`translations.CREATURES`, applied by `statblock.creature_card(hand=...)`):
  Bat, Piranha, Corpse Rat, Cipher Scarab, Slasher Fish, Spoiler, Wing Mouth,
  Sylph, Clatternorn (5d cr battering, Brawling-8, DR 5) and Hellsharks (its
  trait-list natural weapons, which a misread trait line hid). Fixed "1 hp"
  damage is the profile `1d1`.
- 77 rows carry a named verdict (`translations.VERDICTS`): a no-combat
  verdict (`no fight-turn effect: ...`) for spells with no fight effect, a
  precise `needs primitive: ...` (aura on contact, affliction, binding,
  constriction, toxic or fatigue damage, defensive spines, fright check,
  attacker skill modifier, ...), or `source: statblock states no attack` for
  statblocks and templates that print no attack.

## Wave 4: blocking spells and area rains

The `gurps_spell` count rose from 41 to 55 rows (corpus_coverage, wave 4):

- Blocking spells (p. B241): Blink, Blink Other, Phase, Phase Other, Deflect
  Missile, Catch Missile, Return Missile and Iron Arm. Each is a `before`
  rule whose spell roll cancels the attack about to land
  (`abilities.blocking_cancel`); `codex_gurps4.validate` accepts no other
  before rule.
- Armor (p. B253) now that DR modifiers exist: DR 1 to 5 for 2 energy a
  point, 60 turns.
- Area spells (p. B239), costed at base cost x radius in yards: Rain of
  Stones (3 seconds to cast), Rain of Ice Daggers, Hail (the damaging big
  hailstones only) and Tangle Growth (Dodge -2 on each occupant).
- Tree Bark Armor, pre-cast (DR 5).
- `build.SPELL_REASONS` names what each reviewed row that stays gapped still
  needs.

## Parity

`tests/test_codex_gurps4.py` runs both the Python reference and the Rust kernel on the same turn and requires identical logs and states. It covers all 40 translated rows, each held by the control hobgoblin against the evoker on two seeds; the effect kinds include `profile`, `mod`, `heal` and `native_check`. It also covers every one of the 365 creature cards, testing each card's first attack and its Extra Attack rule against the control hobgoblin. With `NATIVE_REQUIRED=1`, these suites must run:

    NATIVE_REQUIRED=1 python -m unittest tests.test_codex_gurps4

The tests do not need the export. If it is present (`CODEX_EXPORT`, or the default private path), every receipt is also checked against the export's text.

## Rebuilding

With the export at hand:

    python -m scripts.importers.codex_gurps4_lib.build --export <engine_data.json>
    python scripts/importers/codex_gurps4.py --verify <engine_data.json>    # 0 receipt problems

`build.py` reads the text, and writes only cards, rule templates, names, gap tags and digests. If a row's text changes, its digest changes too, and `--verify` reports the row.

## Sheet opt-in (pending PR #225)

PR #225 adds the `SHEET_KEYS` sheet opt-in table to `scripts/importers/__init__.py`. That PR has not merged, so this change does not edit that file. Once it merges, the one entry is:

    from . import codex_gurps4 as _codex_gurps4_mod

    def _codex_gurps4(name, raw, params):
        rules, receipt = _codex_gurps4_mod.compile_entry(raw["family"], name, **params)
        return rules, receipt, None

    SHEET_KEYS["gurps4_codex"] = (_codex_gurps4, {"family"}, False)

A sheet would then name `{"gurps4_codex": {"family": "gurps_spell", "name": "Major Healing", "level": 13, "energy": 3}}`.
