# Fight Engine Reference

Authoring and discovery guide for `fight.py`, the declarative rule schema (`scripts/abilities.py`), translated entries (`scripts/importers/translated.py`), and non-combat records (`scripts/noncombat.py`).

## 1. Quick-Start & Discovery CLI

Run fights with Python or the compiled Rust kernel (`native/target/release/new-path-kernel`):

```bash
python fight.py hobgoblin dire-rat --seed 0
python fight.py arik vs hobgoblin dire-rat --seed 7 --gap 30
python fight.py arik force-dragon --count 20
python fight.py hobgoblin+tr-cavalry-spear troll --markdown
python fight.py arik+codex-spell-summon-undead-i@dire-rat troll
python fight.py hobgoblin dire-rat --python   # Python reference instead of Rust kernel
```

### Fast Discovery (`--search` & `--inspect`)

Avoid dumping thousands of lines with `python fight.py --list` when looking for a specific fighter, spell, talent, weapon, armour, or condition:

```bash
# Search fighters and + add-ons (substring match across names, rules, effects, omitted notes)
python fight.py --search shocking --source tr
python fight.py --search "iron jaw" --source tr --limit 20
python fight.py --search fireball --source addable
python fight.py --search troll --source fighters   # fast monster/fighter-only lookup

# Inspect any + add-on, disambiguate duplicate tr- slugs, or inspect a built fighter/combo
python fight.py --inspect tr-cavalry-spear
python fight.py --inspect tr-iron-jaw
python fight.py --inspect abyssal-sorcerer-tr
python fight.py --inspect hobgoblin+tr-cavalry-spear
```

### Custom 3.5e Fighter `.json` Checklist

When authoring standalone 3.5e `.json` fighter sheets (for module playtesting or custom bosses):
- **Active defenses**: Set both `"defense": 0` and `"dodge": 0` for pure 3.5e AC-only creatures. Omitting `"dodge"` causes ranged attackers to fail closed with `hybrid Dodge unresolved`.
- **Weapon `power_category`**: Valid values are `"one_hand"`, `"two_hand"`, `"light"`, and `"natural"`. **Omit** `power_category` on ranged weapon profiles (`"ranged": true`); `"ranged"` is not a Power Attack category.
- **Flat regeneration / fast healing**: Model start-of-turn recovery with `"time": "start"` and `{"op": "heal", "value": N}` (record fire/acid suppression in `"omitted"` for table play).

### Attaching Add-Ons with `+`

Attach abilities, weapons, armour, spells, or non-combat records to any fighter with `+` (chained left to right):

| Prefix | Catalog |
|---|---|
| `tr-` | Translated talents, weapons, armour, spells, psychic powers, items, noncombat records (`scripts/importers/translated.py`) |
| `5e-spell-` | 5e SRD spells |
| `prc8-` | PRC8 converted spells |
| `templeplus-` | Temple+ spells |
| `psionic-` | PRC8 psionic powers |
| `tob-` | Tome of Battle maneuvers |
| `codex-spell-`, `codex-feat-` | Codex 3.5e spells and feats (`@creature` supplies summon targets) |
| `table-`, `mutation-` | Table-resolved notes and WFRP chaos mutations (`--gm` pauses to apply) |

- **Duplicate slug disambiguation**: When more than one source shares a slug, `fight.py` qualifies each with `-from-<qualifier>` (for example `tr-iron-jaw-from-black-crusade-core-rulebook-wh40krp-talent`). Run `--inspect tr-<slug>` to list exact qualified selectors.
- **Armour service minutes**: Armour rows with `armour_service_bonus` accept `tr-<armour>=<minutes>` (nonnegative integer).
- **Status (`bound` vs `open-mechanics`)**: A `translated` entry is `bound` when `omitted` is empty (and has no `unconverted_*` omissions); otherwise `omitted` lists what the conversion still leaves out.
- **Rust kernel parity**: `fight.py` runs on the Rust kernel by default and fails closed with `unsupported(...)` on unknown ops, profile keys, or mod stats. After editing `native/`, rebuild with `cargo build --release --manifest-path native/Cargo.toml`.

---

## 2. Rule Schema (`scripts/abilities.py`)

Every fighter/translated rule is a JSON object validated against `abilities.KEYS`, one timing window from `abilities.TIMES`, and a list of `effects` validated against `abilities.COMMON` + `abilities.EXTRA`.

### Timing Windows (`abilities.TIMES`)

- **Lifecycle & active windows**: `initial` (applied once when fight opens), `start` (actor's turn start), `main` (standard/main action), `swift` (swift action), `end` (actor's turn end), `opponent_end` (each opponent's turn end).
- **Reaction windows (`REACTION_WINDOWS`)**: `before` (before an incoming attack resolves), `targeted` (when targeted), `pre_save` (before rolling a save), `save` (on save result), `miss` (when an attack misses), `hurt` (on taking damage).
- **Free follow-up windows**: `hit` (the attacker's own window after a melee hit that was not Dodged or Parried, damaging or not; 40K Furious Assault) and `parried` (the defender's own window after it Parried a melee blow; 40K Counter Attack). Rules in them must be `free`; `uses_weapon` names the main-action weapon a follow-up swings (a power field that destroys it wrecks the follow-up too, and destroys that weapon, not the talent); a pool with `reset: "round"` limits them to once a round (owner ruling 2026-12-19 (a): GURPS defenses stay, Reaction talents that attack become once-a-round free attacks, extra-Reaction talents have no effect).

### Rule-Level Fields (`abilities.KEYS`)

- **Action & timing**: `time`, `effects`, `manual`, `full_round`, `free`, `seconds`, `opening`, `stride`, `stance_change`, `melee_attack_action`, `ready_time`
- **Resources & frequency**: `cost`, `cooldown`, `recharge`, `fatigue`, `prepared`, `lock_prepared`, `adaptive_use`, `additional`, `max_current_hp`
- **Triggers & gates**: `when`, `requires`, `requires_free`, `requires_effect`, `unless_effect`, `needs_sight`, `needs_status`, `blocked_status`, `forms`, `living_self`, `held`, `holding`, `melee_trigger`, `ranged_trigger`, `save_only`, `will_only`, `weapon_counter`, `deflect`
- **Casting & metadata**: `verbal`, `spoken_command`, `cast_concentration`, `provokes`, `opportunity_exemption`, `group`, `source`

### Common Effect Fields (`abilities.COMMON`)

Every effect dict in `rule["effects"]` may use these common keys alongside its `op`-specific keys:

`op`, `target`, `save`, `dc`, `half`, `sr`, `cl`, `spell`, `condition`, `contexts`, `only`, `except`, `by_type`, `reflect_tag`

---

## 3. Combat Effect Ops (`abilities.EXTRA`)

All 29 supported `op` values:

### `profile` — Weapon / Natural / Ray Attack Profile (59 keys)

- **Core attack & range**: `accuracy`, `dice`, `bonus`, `critical`, `multiplier`, `offsets`, `enhancement`, `ranged`, `max_range`, `close_range`, `touch`, `contact`, `confirm`, `once`, `declare`, `primary`
- **Damage, DR, & weapon qualities**: `damage_kind`, `overcomes`, `pen`, `armor_divisor`, `armour_piercing` (lowers the AC the strike is rolled against by N), `killing_blow` (`true` or `"heroic"`: a confirmed natural 20 that deals damage slays; ordinary Killing Blow not against monsters, swarms or Large Targets), `primitive`, `primitive_pen_only`, `daemonic_bane` (Force, Holy or Sanctified: the target's Daemonic toughness does not count), `damage_type` (a 40K hit's Energy, Explosive, Impact or Rending type for its Critical Effect; Impact when absent), `drop_lowest`, `proven`, `extra_hits`, `stun_test`, `snare`, `toxic`, `cutting_wound`, `nonlethal_packets`, `aligned_dice`, `extra_dice`, `riders`, `crit_riders`, `bypass_electric`, `sb_damage`, `ability_terms`, `fury`, `scale`, `scale_vs` (`{"immunity": tag, "scale": N}`: damage x N, as `scale`, against a target whose card lists the tag under `effect_immunities`; Dragon Slayer's Multiple Wounds against monsters uses `"killing_blow"`)
- **Special, ranged feats, & attack slots**: `precision`, `precision_when`, `point_blank`, `shoot_into_melee`, `precise_shot`, `deflectable`, `deceptive`, `nightmare`, `ray_cl`, `flurry_slots`, `paid_slot`, `extra_slots`, `power_category`, `best_pair`, `check_bonus`, `fatigue_exempt`, `requires_limb`, `on_hit`, `drain_temp_hp`

Card key `deathblow` (Warhammer Fantasy Deathblow): names one of the card's abilities. Reduced to 0 hit points by a melee strike, or by an `energy` effect whose `condition` is `"stomp"` (not Impact Hits), the creature at once makes that ability's first melee `profile` strike, as a single attack, against the creature that struck it, before it falls; once a fight (the unit's `deathblow_used`). The strike's log line ends "Deathblow as it falls"; if both fall, the fight is a draw.

Notes on touch spells:
- `ray_cl`: a touch spell's caster level, checked against the target's spell resistance after the attack lands: a ray (`ranged` touch) or a melee touch spell (Shocking Grasp). The check reads the target's current SR (see the `sr` modifier).
- `drain_temp_hp`: `{"turns": N, "group": G, "over": K}` gives the attacker a `temp_hp` pool equal to the damage a damaging strike dealt to its target (the hit points lost plus what the target's own `temp_hp` pools absorbed), for N of its turns; `over` caps the gain at the target's hit points and highest pool before the strike plus K (Vampiric Touch: `{"turns": 600, "over": 10}`).

Notes on recent weapon-quality primitives:
- `drop_lowest`: rolls `n + drop_lowest` dice per die term and drops the lowest `drop_lowest` dice (Tearing).
- `proven`: raises each rolled die below `proven` up to `proven` (Proven `(N)`).
- `extra_hits`: `{"per": P, "max": M, "twin": bool, "storm": bool}` adds hits to a strike that landed (40K Semi-Auto and Full Auto Bursts, Twin-linked, Storm; DEATHWATCH core). The margin is the d20 total over the AC (at least 0); `min(max, margin // per)` extra hits (none when `per` is 0), one more with `twin` at a margin of 4 (two Degrees of Success at two d20 points each), and `storm` doubles every hit (`2 x (hits + 1) - 1` extra). Each extra hit rolls the profile's dice and bonus again, with `drop_lowest` and `proven`, times `scale`, against the strike's DR (its Armour Points after Pen when the card has `armour`); it takes temporary hit points first, has no Fury or critical, and the hits stop when the target falls. The strike's `damage_dealt` counts them and its record lists each as `extra_hits` (`dmg_rolls`, `raw`, `dr`, `damage`); the log line adds "N extra hits (d, ... after DR)". Not with `check_bonus`, `best_pair`, `ray_cl`, `damage_kind` or `touch`. A Dodge against a burst (`per` above 0) that succeeds negates the first hit and one more for each Degree of Success (DEATHWATCH core p. 239; a Degree is one point of the 3d6 defense margin, the idiom table's `DEFENSE_PER_10`): the remaining extra hits still land against the card's standing DR, and the record carries `dodged_hits`; the log line reads "N hits dodged; M still hit (...)".
- `stun_test`: triggers a Toughness test with optional `{"kind", "modifier", "on_damage"}` (`on_damage: true` triggers only if post-DR/Toughness damage > 0, e.g., Shocking; Concussive leaves `on_damage` false).
- `power_field`: `true` on a melee weapon with the 40K Power Field quality (DEATHWATCH core p. 145). A card with `power_field_parry: true` parries with such a weapon: when its Parry stops a melee attack whose weapon lacks the quality and is not a natural weapon (`power_category` `natural` or `unarmed`), a d100 of 75 or less destroys that weapon, and its ability is refused ("weapon destroyed") for the rest of the fight.
- `toxic`: `{"per_point": -5, "scale": S, "value": dice}` (40K Toxic, DEATHWATCH core p. 144): each hit of the strike that dealt damage makes the target take a Toughness test at `per_point` x the 40K points dealt (the damage divided by `scale`, rounded up); a failure deals `value` as untyped `toxic` energy with no DR. A card listing `poison` under `effect_immunities` is immune. The event has `kind: "toxic"` and the `modifier`.
- 40K tests by creatures without characteristics (`TEST_SAVE`): a creature whose card has no `characteristics` takes a 40K test of T, Ag or WP (Toxic, Shocking, Concussive, Snare) as its Fortitude, Reflex or Will save against DC 15 less two d20 points per +10 of the test's modifier (the owner's translator table: an unmodified test is a save against DC 15); the test event then carries `save` and `dc` in place of `target_number`, and a Degree is two points of the save's margin.
- `extra_dice` entries may carry `"within": N`: rolled only while the foes stand at most N feet apart (40K Melta, an extra 1d10 at Short Range).
- `snare`: applies an Agility test with `modifier` (`-10 * rating`) or entangles/immobilizes the target until broken free.

### `energy` — Direct / Elemental / Psychic / Area Damage (18 keys)

`value`, `kind`, `empower`, `maximize`, `bypass`, `ignore_immunity`, `radius`, `center`, `cone`, `line`, `line_width`, `max_range`, `secondary`, `limit`, `packets`, `weapon_blast`, `ffg_hit`, `damaged`

`damaged` (a list of effects on the opponent) follows only when the packet dealt damage: a 40K Flame hit's second Agility test to catch fire.

### 40K Unnatural Characteristics

Card key `unnatural_multipliers` (`{"s": N, "t": N}`, N at least 2) records an Unnatural Strength or Toughness (xN) trait (DEATHWATCH core p. 136). A `char.s` or `char.t` modifier then moves the Strength or Toughness Bonus by N per ten points, so the damage or DR it changes moves N times as far. An Unnatural (+N) trait adds a constant and is not listed.

Card key `damage_scale` (an integer, default 1) is the scale a card's damage is printed on: a 40K card's is 2 (the translator's damage x2). A Strength Bonus change moves an `sb_damage` profile's damage by the change times the scale. The 40K converter marks every melee profile `sb_damage: true` (the printed melee damage holds the Strength Bonus) and every ranged one `false`.

### 40K Critical Damage

A vehicle card's `critical_damage` carries `"table": "vehicle"`: damage past Structural Integrity rolls the Vehicle Critical Hit Chart (DEATHWATCH Rites of Battle p. 169-170, `reference/wh40k_vehicle_critical.json`), cumulative like the creature tables, on the hull (body armour). Its rows add `immobile` (speed 0 for the rounds), `speed_loss` (metres of Tactical Speed for the fight; 0 is immobilised), `weapon_destroyed` (a random weapon, by name order, is wrecked; `cook_off` percent its damage, halved, hits the vehicle after DR less Pen), `armour_loss: "half"`, and `explodes` (radius and damage dice; anyone in reach takes the Explosive damage after DR).

Owner ruling 2026-12-19: a 40K creature fights on past 0 Wounds. Card key `critical_damage` (`{"levels": 10, "hp_per_level": N}`) puts ten levels of N HP each on top of the creature's Wounds; the 40K converter uses N = 2, the doubled damage scale, so one level is one point of 40K damage. Damage that takes the creature below that line is Critical Damage: its level is the HP below the line divided by N, rounded up, and each hit that adds to it applies the Deathwatch Critical Effect for the total level, the hit location (a d100 on the 40K table when the hit rolled none) and the hit's `damage_type` (`reference/wh40k_critical_effects.json`, DEATHWATCH core pp. 250-256; fire is Energy to the body). Level 10 kills on every table, and HP 0 is past it.

40K Daemonic Presence: card key `daemonic_presence` `{range_ft, modifier, tests, enemies}`, each block's own radius (feet; null for the whole fight), penalty and tests (`wp`, `t`), and whether only the creature's enemies or all creatures suffer it. A d100 test of one of those characteristics made within the radius takes the worst such penalty (`abilities.Turn.presence`; event key `daemonic_presence`).

40K Touched by the Fates: `codex_wh40krp.touched_by_the_fates` reads the trait or talent into the card's `fate` (the bracketed number; bare, half the Willpower Bonus rounding up). A Fate Point re-rolls a failed test.

40K Heavy weapons and Auto-Stabilised: a creature's Heavy weapon (`heavy` in its stat block) is fired braced, a full round in place, unless the creature is Auto-Stabilised. A Semi-Auto or Full Auto Burst is a full round in Dark Heresy, Rogue Trader and Deathwatch, and a half action in Only War and Black Crusade.

40K Toxic: on Dark Heresy, Rogue Trader and Deathwatch, each natural-weapon profile carries `toxic` with `on_hit` (a test for every hit) and `soak: "tb"` (the failure lands as a 40K hit that ignores armour, not Toughness). On Only War and Black Crusade, card key `toxic_retaliation` `{modifier, value}`: every hit that deals the creature damage has the attacker test Toughness at the modifier or take the value as its own weapon's damage type, unsoaked.

40K Hoverer: the trait's flight speed is an initial `flight` mod (as Flyer), and card key `hover_ceiling` (7 ft, 2 m) refuses any move, path point or `toward` goal above it (`roster.Turn.under_ceiling`); a hovering route never climbs over a taller obstacle (`terrain.route` `ceiling`).

40K Synapse and Instinctive Behaviour: card keys `tyranid`, `synapse` `{range_ft}` (Willpower Bonus x 10 m) and `instinct` (`feed` or `lurk`). A Tyranid within range of another present, non-hostile synapse creature passes Fear and Pinning tests unrolled (`abilities.Turn.synapse`). At the start of its turn without Synapse (`instinct_upkeep`), Feed becomes Frenzied (group `instinct.feed`: melee accuracy +2 and WS +10, S, T, WP +10, ranged accuracy -4 and BS -20, Int -20, no Parry, `test_pass` Fear and Pinning, `stun_immune`) until Synapse returns; Lurk flees the fight. New modifier stats: `accuracy.melee`, `accuracy.ranged`, `stun_immune`.

40K Power Through Pain: card key `power_through_pain` `{range_ft}` (Perception Bonus in metres). `abilities.Turn.pain_scan` runs after the turn's upkeep and at its end: a holder gains one Pain Token (unit key `pain_tokens`) when, since the last scan, a living creature (not `non_living`: Machine, Daemonic, From Beyond; not a 3.5 undead or construct) other than itself within range was killed, Stunned, took Critical Damage, suffered Blood Loss or failed a Fear or Pinning test. Eight tokens become a Fate Point (a `fate` modifier, group `pain.fate`).

40K Blind: the trait grants the `blinded` modifier for the encounter (the same one a critical's blinding sets). A blinded creature cannot use a ranged profile, takes -30 Weapon Skill on melee attacks (`test_modifier_d20`, -6) and -3 on its Parry (3d6, -1 per 10); with `blind_fighting` (the Blind Fighting talent) it is -15 and -1 (`abilities.blind_penalty`, `blind_parry`). A block whose own rule cancels it (Voltrasse, the Beast of Solomon) keeps no Blind.

40K Incorporeal and Phase: card key `incorporeal`, `"always"` or `"phase"`. An insubstantial creature (unit key `solid` absent) is immune to blows unless the attacker is incorporeal or a `warp_creature` (Daemonic, From Beyond, Daemon Engine), or the profile is a `force_weapon` or a psychic hit; and its own blows touch no solid target unless marked `material`. The blow "passes through" in the miss hook, before any roll. Phase (`abilities.phase_start` / `phase_end`): an insubstantial phaser that has not moved and has a foe in reach turns solid (a Half Action: no Full Action that turn) and strikes; a solid one that strikes without moving or a Full Action turns insubstantial at the end of its turn. Black Crusade's Hoverer (6) flight modifier (group `incorporeal.hover`) is lifted while solid. An always-incorporeal creature's printed attacks are `material` (owner ruling 2026-12-21).

40K Warp Weapon: profile key `ignore_armour`, value `"mundane"` (the trait on every profile of the creature; the quality on its weapon). The hit location's Armour Points count as 0 unless the card's armour is `warp_warded`; Toughness, Daemonic toughness and force fields still count. The strike line reads "armour 0 (Warp Weapon)".

40K Blood for the Blood God: card key `blood_for_the_blood_god`, `"gore"` (Black Crusade, Dark Heresy: no penalties from gore and blood) or `"damage"` (Rogue Trader, The Koronus Bestiary: no penalties from physical damage). In `critical_effect` both skip Blood Loss (`bleeding`) and a row marked `gore` in `reference/wh40k_critical_effects.json` (rending head 2, blood in the eyes); `"damage"` also skips `prone`, a Weapon Skill halving and the WS half of a WS/BS penalty (applied to `accuracy.ranged` only), and a useless arm's -20. Each skipped part logs a `khorne_ignores` event. Stunning, Fatigue, lost limbs and death still apply.

40K Primitive (X) (Only War, Black Crusade): profile key `die_cap` X, each damage die above X counting as X (the mirror of `proven`), applied to every damage roll of the profile, extra hits included. Armoury weapons (the weapon index, recovered rows and the translated add-ons) and the Unarmed Warrior talent (the Natural Weapon trait, 1d10 + SB, Primitive (7)) carry the same key. Natural Weapons there are Primitive (7) unless the creature has Deadly or Improved Natural Weapons or the profile prints its own X.

40K Two-Weapon Wielder and Multiple Arms: on Deathwatch, Dark Heresy and Rogue Trader the pair is a Full Action of two single attacks; on Only War and Black Crusade it is a Half Action of the two weapons' printed attacks (Swift and Lightning included), each at -20 (-10 with Ambidextrous) and, without Ambidextrous, -20 more for each secondary-hand attack. Multiple Arms (X) there adds X // 2 attacks with the best melee weapon to the melee pair, which then needs no second weapon profile; without Two-Weapon Wielder (Melee) it adds none. Reactions (Furious Assault, Counter Attack) never pair.

40K Mechanicus Implants: the respirator's +20 against airborne toxins and gas weapons is the encounter modifier `test.gas` +20. A weapon with both Toxic and Smoke has an airborne toxin (`toxic.airborne`), and its Toughness test adds the target's `test.gas` (event `gas_protection`).

40K Daemon Engine: From Beyond and The Stuff of Nightmares together (immune to Fear, Pinning, stunning, poison, disease and mind control), and its +X Toughness Bonus is `daemonic_toughness`, which Force, Holy and Sanctified weapons and psychic hits ignore; where the printed Total TB holds less than X, the printed part.

40K Crawler: card key `crawler: true`. Rough ground adds nothing to the creature's movement cost (`terrain.cost` `rough=False`) and does not obstruct its charge.

40K Mob Rule: card key `mob_rule` `{kin, range_ft, bonus}` (`ork` or `gretchin`, 33 ft, +10). A Willpower Test of kind `fear`, `snap_out`, `pinning` or `pinning_escape` gains the bonus for every other present, non-hostile creature of the same kin within range (`abilities.Turn.mob_bonus`; event key `mob_rule`).

40K Bestial: card key `bestial: true`. At the end of any step in which the creature lost hit points, and after it fails a Fear test, it takes a Willpower Test (+0); failed, it flees and is out of the fight (`abilities.Turn.bestial_test`).

40K The Stuff of Nightmares: card key `stuff_of_nightmares: true`. A Critical Damage result applies only when it kills the creature outright, and it is immune to Stun, unless the hit came from a psychic power (`ffg_hit` `psychic`) or a force, holy or sanctified weapon (profile `daemonic_bane`) (`abilities.nightmare_bane`).

40K Warp Instability: card key `warp_instability` `{dice: "1"}` (`"1d5"` in Black Crusade). A creature that loses hit points and makes no other creature lose any by the end of its next turn takes a Willpower Test; failed, it loses dice + Degrees of Failure Damage (times its damage scale) past armour and Toughness, and is cast back into the warp when that reaches its Wounds line (`abilities.Turn.warp_upkeep`).

40K Fear: card key `fear` (1 or more) makes each foe take a Willpower Test at the start of its turn against the most fearsome foe it sees, once per degree, at 0/-10/-20/-30 (Fear 5: -50, `abilities.fear_modifier`) (a card without characteristics makes it as a Will save against that foe). A failure rolls d100 + 10 per Degree of Failure on the Shock Table (`reference/wh40k_shock_table.json`, DEATHWATCH core Tables 9-6 and 9-7); effects that last until the creature snaps out of it end when a Willpower Test at the start of its turn passes, before it is known whether it can act, so it acts that turn (`abilities.Turn.snap_out`). While a creature attacks wildly (rows 131-140, mod `wild_attack`) every other creature is its enemy (`roster.Turn.enemies`). A card with `battle_brother: true` never rolls: -10 per degree of Fear on its Willpower Tests while such a foe stands (`abilities.Turn.fear_upkeep`).

An effect can kill outright or on a failed test, Stun (the Iron Jaw test applies), give Fatigue, knock the creature prone or back, make it drop its weapon (no wielded-weapon attack until its next turn ends), leave an arm useless (wielded weapons at -20 Weapon Skill, -4 accuracy), a leg useless (half speed, no Dodge), halve its speed, blind it (no ranged attacks, -30 Weapon Skill), allow only Half Actions, lower or halve characteristics, strip armour points at the location (`ap_loss.<location>` modifiers), cause Blood Loss (a 10% chance of death at the start of each of its turns), set it on fire, or risk death or more damage each turn. 40K Fatigue (any level: -10 to tests, -2 to attacks; more levels than the Toughness Bonus and the creature collapses unconscious) comes with it.

### 40K Pinning

A `mod` of stat `pinned` (value 1, `until: "encounter"`, group `pinned`) marks a Pinned creature (DEATHWATCH core p. 248): its ranged attacks are at -4 (-20 BS on the d20), and an ability with `full_round` is refused ("pinned: half actions only"). At the start of its turn a pinned creature within 5 ft of an enemy escapes ("A character engaged in melee combat automatically escapes Pinning"); otherwise at the end of its turn it makes a Willpower test (+0), or its Will save (`TEST_SAVE`), and escapes on a success. The log reads "X is no longer Pinned (reason)". The move to cover, or away from the attacker, is not modelled. The Ironclad Dreadnought's Frag Assault Launchers (a swift action, one shot a fight, a 40K hit without a roll within 10 m) force the Pinning test.

### 40K Flame and Fire

A Flame weapon (DEATHWATCH core p. 144) is a `test` effect of `kind: "flame"` on the target's Agility (+0) with `max_range`: no BS roll; a failure lets the weapon's Energy `ffg_hit` packet through, and its `damaged` list holds a second Agility test that on a failure applies a `dot` with `burning: true`. A burning record (ON_FIRE, DEATHWATCH core p. 260) has no `rounds` or `ends`: at the start of each of the burning creature's turns it deals its 1d10 (x2) fire damage past armour; a creature with 40K characteristics gains a level of Fatigue; a card with `enclosed_armour: true` (power, Terminator or Artificer armour, a void suit, every vehicle) fights on; any other makes a Willpower test (+0), and on a failure its turn is lost running and screaming, on a success it spends the turn on a Hard (-20) Agility test that puts the fire out. A creature without 40K characteristics takes these tests as its Reflex and Will saves (`TEST_SAVE`).

### `mod` — Timed or Encounter Stat Modifiers (10 keys)

`stat`, `value`, `until`, `turns`, `stack`, `group`, `bonus`, `empower`, `maximize`, `dr_bypass`

### Other Combat Effect Ops (28 ops)

| `op` | Purpose & Allowed Keys |
|---|---|
| `dot` | Damage over time: `value`, `kind`, `rounds`, `now`, `saved_rounds`, `ends`, `group`, `burning` |
| `entangle` | Entangled / grapple condition: `rounds`, `escape`, `anchored`, `grapple`, `pulse`, `partial`, `group` |
| `frighten` | Fear / frighten aura or save: `radius` |
| `heal` | Hit point recovery: `value`, `from_pool`, `empower`, `maximize`, `fate_recovery` |
| `restore` | Refill a resource pool: `pool`, `value` |
| `ability_damage` | D&D 3.5 ability damage (or drain) to one score of the target: `ability`, `value`, `drain`, `empower`, `maximize` |
| `ability_heal` | Heal ability damage (with `drain`, drained points too): `ability` (a score or `all`), `value` (every point when left out), `drain` |
| `test` | FFG / 40K characteristic test with DoS/DoF branches: `stat`, `modifier`, `kind`, `dos`, `effects`, `fail`, `degrees`, `fail_degrees`, `retest`, `opposed`, `fail_on`, `max_range` |
| `power_roll` | Power / threshold roll with step & degrees: `dice`, `bonus`, `threshold`, `step`, `effects`, `fail`, `degrees` |
| `check` | Combat skill/ability check gate: `modifier`, `effects`, `context` |
| `native_check` | Named skill check gate: `skill`, `modifier`, `effects`, `context`, `max_range` |
| `quick_contest` | GURPS quick contest: `skill`, `modifier`, `resist`, `resist_modifier`, `effects`, `max_range`, `resisted_ability` |
| `opposed` | Opposed check: `modifier`, `opponent`, `effects` |
| `area` | Persistent hazard / zone: `radius`, `rounds`, `center`, `effects`, `tags`, `max_range`, `pulse`, `enter`, `drift`, `seek` |
| `summon` | Summon allied creatures: `duration`, `count`, `concentration` |
| `weapon_boon` | Timed elemental/psychic weapon buff: `kind`, `value`, `rounds`, `level`, `concentration`, `hit_effect`, `mind_affecting` |
| `dismiss` | Dismiss an active creature/effect: `rule`, `range` |
| `hold` | Hold/paralyze condition: `bonus`, `escape`, `pulse`, `recharge` |
| `trip` | Trip attempt + follow-up: `bonus`, `follow` |
| `substitute` | Substitute ability value: `value` |
| `save_bonus` | One-shot/passive save bonus: `value` |
| `purge` | Remove matching active effect groups: `groups` |
| `guard` | Guarded stance / riposte: `value`, `reply` |
| `adapt` | Adaptive resistance/group switch: `group` |
| `replace_ac` | Replace base AC value: `value` |
| `dodge_ac` | Dodge AC modifier: `value` |
| `remove` | Remove an effect group: `group` |
| `relocate` | Teleport/planar relocation: `destination`, `destination_plane`, `boundary`, `voluntary`, `bypass_protection` |

Note on `ability_damage` / `ability_heal` (D&D 3.5 "Ability Score Loss"):
- `ability` is one of `str`, `dex`, `con`, `int`, `wis`, `cha`; `value` is an integer or dice. The loss lasts the encounter, adds up hit after hit, and never takes a score below 0. Attack, damage, AC, saves and hit points follow the score exactly as they follow an ability-score modifier.
- With `save` and `half`, a successful save halves the points (rounded down); without `half` it negates them. `sr` and `cl` roll spell resistance first.
- A score at 0 from damage or drain leaves the creature helpless; Constitution 0 kills it (`ability_zero` in the log). A plain penalty (`mod` with a negative value) never does this.
- A lowered Constitution takes 1 hit point per Hit Die for each point the modifier drops, but never takes the hit point total below 1 per Hit Die (`hd`); only Constitution 0 kills outright.
- No loss, and no dice rolled, against a construct, an undead (drain to any score, damage to `str`, `dex`, `con`), a score the card lists as a nonability (`"no Con score (nonability)"` under `omitted`), or a card listing `ability_damage` / `ability_drain` under `effect_immunities`. The log shows `immune` with the reason. `only` / `except` / `by_type` are read first, so a `by_type` branch written for such a creature (an undead that is held instead) still runs, and a branch that is itself `ability_damage` is tested on its own score.
- The target card needs the base score under `attributes` (and `hd` for Constitution), as for any ability-score modifier.

---

## 4. Modifier Stats (`abilities.MODS` + Parameterized Families)

### Static `MODS` (67 keys)

- **Defenses, saves, & HP**: `ac`, `defense`, `dodge`, `dr`, `sr`, `temp_hp`, `evasion`, `improved_evasion`, `fort`, `ref`, `will`, `max_hp`, `natural_healing_rate`, `gurps_regeneration_interval`, `force_field`, `field_overload`, `field_ranged_only`, `catfall`, `sealed_toxin_disease_ht`
- **Attacks, combat states, & actions**: `reroll_misses` and `reroll_misses_faster` (re-roll a missed attack roll; Hatred, Always Strikes First), `accuracy`, `bonus`, `enhancement`, `confirm`, `extra`, `charge_accuracy`, `charge_damage` (added to the charge attack's damage; 40K Brutal Charge), `grapple_defense` (added to the defender's grapple check; 40K Sturdy), `wild_attack` (attacks the nearest creature of either side; 40K Shock Table 131-140), `ambush`, `blind_fighting`, `cannot_be_flanked`, `frenzied_no_parry`, `battle_rage`, `reroll_miss_per_round`, `stun_resist`, `ffg_stunned`, `forgo_turn`, `skip`, `dazed`, `silence_reactions`, `initiative`, `initiative_roll_twice`, `flight`, `phase`, `fate`, `sovereignty`
- **Ability scores & setters**: `str`, `dex`, `con`, `int`, `wis`, `cha`, `str_set`, `dex_set`, `con_set`, `int_set`, `wis_set`, `cha_set`
- **Stealth, senses, & mental states**: `concealment`, `invisible`, `trackless`, `optical_darkvision`, `optical_infravision`, `night_visual_percentile`, `night_visual_spot`, `night_visual_vision`, `olfactory_fright_will`, `photon_flash_immune`, `frightened_source`, `corruption`, `insanity`

Note on spell resistance & temporary hit points:
- `sr`: a positive value grants spell resistance; SR does not stack, so the holder's SR is the highest of its card's `sr` and its positive `sr` modifiers. A negative value lowers it (Spell Vulnerability, a shattermantle weapon): reductions add up (`stack: true` keeps several from one source) and never take SR below 0. Every caster level check (`sr`, `ray_cl`, sustained spells) and `inspect_resistance` read the result.
- `temp_hp`: a pool of temporary hit points (an integer or dice, rolled on application). Lethal damage comes off the pool before hit points and a spent pool is removed (`temp_hp_absorbed` event). Pools do not stack: the highest holds, every pool loses what a packet takes, and a new pool leaves a larger one of its group standing. A pool is at least 1 point: dice that can roll under 1 (`1d4-6`) are refused. Healing does not refill a pool; damage a pool takes is still damage dealt (a caster's Concentration check after an attack of opportunity, a readied attack or during a longer casting, and a disarm attempt interrupted by the defender's attack of opportunity, all count it); nonlethal damage is not absorbed.

Note on Sprint 2–3 conditions & talents:
- `max_hp`: adds flat HP to both max and current HP on application (Sound Constitution).
- `stun_resist`: resists Stunned at `1`+; with `test_reroll.fear` / active `battle_rage` covers Iron Jaw and Battle Rage.
- `frenzied_no_parry`: disables active parry while active (Frenzy / Frenzon).
- `reroll_miss_per_round`: grants one free melee miss reroll per round, reset on turn upkeep (Blademaster).

### Parameterized `mod` Stat Families

- **Energy resistance (`resist.<energy>`)** — `RESIST_ENERGIES`: `acid`, `cold`, `electricity`, `fire`, `sonic` (non-stacking; takes max with card's `resistance`).
- **DR bypass (`overcome.<prop>`)** — `DR_PROPERTIES`: `adamantine`, `bludgeoning`, `chaotic`, `cold_iron`, `epic`, `evil`, `good`, `lawful`, `magic`, `piercing`, `silver`, `slashing`.
- **FFG & save reroll/pass hooks (`TEST_STATS`: `test`, `test_reroll`, `test_pass`)**: `test.<name>`, `test_reroll.<name>`, `test_pass.<name>`. Notably, `test_reroll.fear` grants roll-twice-take-better favor on saves carrying `"contexts": ["fear"]` as well as Fear test rerolls.
- **Spellcasting (`SPELL_STATS`)**: `spell_dc`, `spell_penetration`, plus tagged `spell_dc.<tag>` and `spell_penetration.<tag>` matching `"spell": [tags]`.
- **Movement**: `speed` (land speed in feet; typed bonuses consolidate, and haste counts as a +30 ft. enhancement bonus) and `speed.fly` (raises a fly speed the creature already has).
- **Skills, ability checks, characteristics, aligned dice**: `skill.<name>` / `skill.*`, `check.<ability>` / `check.*`, `char.<stat>`, `aligned_d6.<alignment>`.

---

## 5. Translated Entries & Non-Combat Records

### Translated Corpus (`scripts/importers/translated.py`)

- **Entry `KINDS`**: `creature`, `rule`, `weapon`, `armour`, `noncombat`, `weapon_boon`, `mutation`, `psychic_focus`, `ammunition`
- **Weapon keys (`WEAPON_KEYS`, 21 keys)**: `dice`, `bonus`, `attack`, `strength`, `critical`, `multiplier`, `ranged`, `max_range`, `power_category`, `enhancement`, `overcomes`, `aligned_dice`, `extra_dice`, `contact`, `pen`, `primitive`, `primitive_pen_only`, `drop_lowest`, `proven`, `extra_hits`, `stun_test`, `snare`
- A `weapon` or `armour` entry may also attach at most one passive `rules` side-rule (for example Cavalry Spear's `-1` `defense` penalty).

### Non-Combat Schema (`scripts/noncombat.py`)

- **Categories (`CATEGORIES`, 14)**: `utility`, `divination`, `information`, `social`, `knowledge`, `technical`, `test_modifier`, `sensory`, `movement`, `proficiency`, `background`, `descriptive`, `item`, `table_resolved`
- **Typed `effects` ops (`OPS`, 8 ops)**:
  - `check_mod`: `check`, `skill`, `value`
  - `reaction_mod`: `value`
  - `sense`: `sense`, `range_ft`
  - `movement`: `mode`, `speed_ft`
  - `uses`: `count`, `per`
  - `charges`: `count`
  - `information`: `reveals`
  - `proficiency`: `grant`

### Codex Rows With No Fight Rule (`scripts/importers/noncombat.py`)

A Codex row ends as a fight rule, a non-combat record, or a table-resolved record the GM applies by hand (`scripts/importers/table_resolved.py`, category `table_resolved`).

- **Non-combat record**: every converter that reads the row finds no fight rule in it, and the row's text names no combat effect.
- **Keyword screen**: the text is checked against a deliberately wide list of combat words (damage, attack, heal, resist, poison, undead, ...). A row that names one stays table-resolved, tagged `noncombat: text states a combat effect (...)`, because a fight rule recorded as non-combat would be lost silently.
- **Re-read**: `scripts/importers/data/noncombat_reviewed.json` holds the verdict of two readers who re-read screened rows in full. It is keyed `family|book|name` and holds the sha256 of each export copy they read, `no_fight_effect` or `fight_effect`, their one-line reason and (for a fight effect) the primitive the row needs. It holds no book text.
  - `no_fight_effect`: the row passes the screen and becomes a non-combat record whose `verdict` also carries `re-read: <reason>`.
  - `fight_effect`: the row stays table-resolved, and its record says what the text does: `noncombat: re-read: fight effect: <reason> (needs primitive: <mechanic>)`.
  - If the row's text in the export no longer has the digests the readers read, the re-read is ignored and the keyword screen applies again.

```
python scripts/importers/noncombat.py --show "Efficient Item Creation"   # the record, or why the row is not one
python -m scripts.importers.table_resolved --show "Augmented Alchemy"     # the table-resolved record and its reasons
python scripts/importers/noncombat.py                                     # counts by family (re-read rows counted apart)
python scripts/importers/noncombat.py --reviewed verified_chunk_*.json    # write the readers' verdict files into the re-read table
```

These commands read the private Codex export (`NEW_PATH_CODEX_EXPORT`, default `../private/codex-build/engine_data.json`).

---

## 6. Minimal Verified Authoring Examples

### Translated Weapon with Quality + Passive Side-Rule

```json
{
  "tier": 4,
  "kind": "weapon",
  "weapon": {
    "dice": "1d10",
    "bonus": 0,
    "strength": 1,
    "critical": 19,
    "multiplier": 2,
    "ranged": false,
    "proven": 2
  },
  "omitted": [],
  "rules": {
    "Cavalry Spear Defense": {
      "time": "initial",
      "effects": [
        {
          "op": "mod",
          "stat": "defense",
          "value": -1,
          "until": "encounter",
          "group": "tr.cavalry_spear.parry"
        }
      ]
    }
  }
}
```

### Combat Spell Rule with Resource Pool & Save

```json
{
  "kind": "rule",
  "tier": 3,
  "omitted": [],
  "rules": {
    "Abyssal Maw": {
      "time": "main",
      "manual": true,
      "effects": [
        {
          "op": "energy",
          "target": "other",
          "value": "5d8",
          "kind": "physical",
          "save": "ref",
          "dc": 17,
          "half": true
        }
      ],
      "cost": {"abyssal_maw_slots": 1}
    }
  },
  "pools": {"abyssal_maw_slots": {"max": 2, "reset": "day"}}
}
```

### Passive Talent (`time: "initial"`)

```json
{
  "kind": "rule",
  "tier": 4,
  "omitted": [],
  "rules": {
    "Iron Jaw": {
      "time": "initial",
      "effects": [
        {
          "op": "mod",
          "stat": "stun_resist",
          "value": 1,
          "until": "encounter",
          "group": "tr.iron_jaw.black_crusade_core_rulebook"
        }
      ]
    }
  }
}
```

### Typed Non-Combat Record (`noncombat.py`)

```json
{
  "op": "proficiency",
  "grant": "wh40krp:Basic Weapon Training"
}
```
