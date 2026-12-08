# Codex converter: 40K Roleplay (wh40krp)

`scripts/importers/codex_wh40krp.py` is a plug-in converter (see
`scripts/importers/__init__.py`) for four Codex families of the Fantasy Flight
40K Roleplay lines (Dark Heresy, Rogue Trader, Deathwatch, Black Crusade, Only
War): adversaries, weapons, talents and psychic powers. A row counts as
converted only when its rule validates in `scripts/abilities.py`; every other
row carries a gap naming what is missing.

## What runs

* **Adversaries become fighters.** Every converted stat block fights in
  `fight.py` as `<slug>-40k` (`python fight.py --list` prints all of them):

      python fight.py imperial-guardsman-40k vs ork-boy-40k --count 20
      python fight.py plague-marine-40k vs owlbear
      python fight.py arik vs genestealer-40k
      python fight.py grey-knight-space-marine-40k vs bloodletter-40k daemonette-40k
      python fight.py ork-warboss-40k vs force-dragon
      python fight.py rubric-marine-40k vs hobgoblin hobgoblin

  Every 40K fighter but one (crystalwisp-40k: no WS, ranged only) completes a
  fight against the control hobgoblin on the Rust kernel.
* **Weapons** compile with `compile_weapon(name, characteristic=<WS or BS>)`.
* **Talents and psychic powers** compile with
  `compile_entry(family, name, book, **params)`; the parameters are listed per
  entry in `data/codex_wh40krp/rules.json`.

## Sources and privacy

* Adversaries are read from the owner's private full-text Codex export by a
  deterministic stat-block reader (`codex_wh40krp_lib/statblock.py`):
  characteristics, Wounds, Movement, body armour, Unnatural Strength,
  Toughness and Agility, Total TB, Dodge and Parry skill bonuses, Swift and
  Lightning Attack, and every weapon profile (range, RoF, damage, Pen,
  recognised quality names). Only those numbers and short weapon labels are
  committed (`data/codex_wh40krp/adversaries.json`), with the sha256 of each
  row's full text. Weapon labels longer than five words, or that read as
  prose, are stored as `Weapon N`; unrecognised qualities as `other quality`.
* Weapons are read from the tracked armoury table cells in
  `reference/wh40krp_weapon_index.json`.
* Talents and psychic powers: each translated entry was written by reading the
  row's full text (`codex_wh40krp_lib/translate.py`, `TRANSLATIONS`). Every
  other row's gap comes from a keyword classifier over its text that names the
  first mechanic the engine lacks; the classifier labels rows and never
  produces a rule. `data/codex_wh40krp/rules.json` holds rules, gaps and a
  sha256 per row; no text.
* Refresh (needs the private export):
  `python -m scripts.importers.codex_wh40krp --build EXPORT` and
  `python -m scripts.importers.codex_wh40krp_lib.translate EXPORT`;
  `--check EXPORT` verifies every receipt. The tests run the same checks when
  the export is present and fall back to the committed tables when it is not.

## Idiom table (LABELLED FIXTURE AWAITING OWNER RULING)

No approved 40K Roleplay to hybrid conversion exists. Two anchors come from the
owner's own exchange rates (system-translator skill, `source-protocols.md` and
`exchange-rates.md`, "Warhammer Fantasy / 40K"): Wounds x 4-6 = 3.5 HP, and WS
and BS are the melee and ranged attack bonuses. Everything else is a converter
idiom, one constant each in `codex_wh40krp_lib/idioms.py`:

| 40K | Hybrid | Why |
|---|---|---|
| Wounds | HP = 5 x Wounds | owner's rate, midpoint |
| Damage NdM+B | (2N)dM + 2B | same mean as x2; x2 gave the smallest hits-to-kill error (mean abs log ratio 0.48) against the 40K soak rule over core weapons and targets |
| Armour (body) + Toughness Bonus (with Unnatural Toughness, or the block's Total TB, or the Daemonic trait's TB) | DR | the 40K soak rule, on its own scale |
| Pen | not applied | no engine primitive for partial armour penetration: a weapon row with Pen > 0 is a gap; on a creature card the weapon is kept and Pen is listed under omitted |
| WS / BS | attack bonus (C + 10) // 5 - 6 | a Standard Attack (+10) hits AC 15 with the 40K chance C + 10 per cent |
| (every 40K creature) | AC 15, touch 15 | 40K hit chance ignores the target |
| T / Ag / WP | Fort / Ref / Will = C // 5 - 6 | an unmodified test succeeds C per cent against DC 15 |
| Dodge (Ag + skill bonus; Ag / 2 untrained), Parry (WS, melee weapon) | dodge and defense: the 3d6 number with the nearest success chance | the 40K reactions |
| Agility Bonus | initiative | |
| Full Move (metres) | speed = metres x 3.28, to 5 ft | |
| range (metres) | max_range = metres x 3.28 ft; long and extreme range omitted | |
| Swift Attack / Lightning Attack (on a block) | melee offsets [0, 0] / [0, 0, 0] | two or three melee attacks as a Full Action |
| d100 test modifier | +10 = +2 on d20, +1 on 3d6 | |
| Dark Heresy Power Roll (PR d10 + WP Bonus vs Threshold) | check DC 15 with the modifier of equal success chance | |
| Focus Power Test (later lines) | check DC 15, modifier (WP + 5 x PR + difficulty) // 5 - 6 | |
| Wounds healed | HP x 5 (1d5 -> 5d5) | |

Weapon qualities with no effect the engine models (Reliable, Accurate and
Inaccurate, which only matter when aiming, Ogryn-Proof) are carried; any other
quality is a gap on a weapon row and an omitted line on a creature card. A
gun-armed creature with no melee weapon gets the 40K core unarmed attack
(1d5-3+SB, Primitive omitted) so it can fight in reach of a card without a
hybrid Dodge; melee attacks are listed first.

## Sheet opt-in

`scripts/importers/__init__.py` has no sheet registry on main yet (PR #225
adds `SHEET_KEYS`). When it lands, the one entry this converter needs is:

```python
def _wh40krp(name, params, raw):
    from . import codex_wh40krp
    params = dict(params)
    family = raw.get("family", "talent")
    if family == "weapon":
        rule, receipt = codex_wh40krp.compile_weapon(name, **params)
    else:
        rule, receipt = codex_wh40krp.compile_entry("wh40krp_" + family, name, **params)
    return rule, receipt, None

SHEET_KEYS["wh40krp"] = (_wh40krp, {"family"}, False)
```

so a sheet writes `"Crushing Blow": {"wh40krp": "Crushing Blow", "family":
"talent", "params": {"accuracy": 6, "dice": "2d10", "bonus": 8}}`.

## Counts

Rows are the tracked Codex registry rows (`python -m
scripts.importers.codex_wh40krp`). Before this converter no row of these
families was executable.

| Family | Rows | Converted |
|---|---:|---:|
| wh40krp_adversary | 657 | 505 |
| wh40krp_weapon | 657 | 68 |
| wh40krp_talent | 840 | 25 |
| wh40krp_psychic | 420 | 3 |

| Gap | Rows | Examples |
|---|---:|---|
| wh40krp_weapon: needs primitive: armour penetration (Pen) | 382 | Long Las; MP Lascannon; Hand Cannon |
| wh40krp_talent: no combat effect in the engine vocabulary | 104 | Ambidextrous; Blind Fighting; Bulging Biceps |
| wh40krp_talent: no combat effect: social, knowledge or technical test | 104 | Chem Geld; Disturbing Voice; Electro Graft Use |
| wh40krp_talent: no engine effect: weapon proficiency (the engine has no untrained-weapon penalty) | 102 | Arms Master; Basic Weapon Training; Blademaster |
| wh40krp_adversary: source: no Wounds in the stat block | 101 | Irradial Cogitator; Arbitrator; Astropath |
| wh40krp_psychic: needs primitive: degrees-of-success riders | 79 | Personal Augury; Soul Sight; Mind Probe |
| wh40krp_talent: no combat effect: skill or characteristic test modifier | 79 | Air of Authority; Assassin Strike; Binary Chatter |
| wh40krp_talent: needs primitive: fear, pinning, frenzy, insanity or corruption | 72 | Armour of Contempt; Battle Rage; Dark Soul |
| wh40krp_psychic: needs primitive: overbleed (effects scaled by the Power Roll margin) | 71 | Call Creatures; Dull Pain; Fearful Aura |
| wh40krp_talent: no engine effect alone: grants psychic powers or Psy Rating (powers are separate rows) | 65 | Corpus Conversion; Discipline Focus; Mental Rage |
| wh40krp_talent: needs primitive: Fate or Infamy points | 56 | Blessed Radiance; Divine Ministration; Master Enginseer |
| wh40krp_psychic: no combat effect: test modifier, sensing or utility | 55 | Déjà Vu; Distort Vision; Float |
| wh40krp_weapon: needs primitive: armour doubled against Primitive weapons | 47 | Hand Bow; Flintlock Pistol; Musket |
| wh40krp_adversary: source: no weapon profile with damage | 46 | Logos Daemonis; Sinophian Bore Worm; Enslaver |
| wh40krp_talent: needs primitive: charge action | 41 | Berserk Charge; Energy Cache; Hard Target |
| wh40krp_psychic: needs primitive: armour penetration (Pen) | 38 | Psychic Blade; Precision Telekinesis; Force Shards |
| wh40krp_psychic: needs primitive: area effect with 40K riders | 34 | Chameleon; Psychometry; Holocaust |
| wh40krp_psychic: needs primitive: effects on allies | 32 | Inspiring Aura; Inspire; Delude |
| wh40krp_talent: needs primitive: 40K reaction economy (extra or modified Parry and Dodge) | 30 | Counter-attack; Deflect Shot; Step Aside |
| wh40krp_talent: needs primitive: initiative modifier | 29 | Lightning Reflexes; Rapid Reaction; Combat Formation |
| wh40krp_talent: needs primitive: wound or damage rule outside the attack profile | 29 | Autosanguine; Catfall; Prosanguine |
| wh40krp_psychic: needs primitive: 40K weapon quality on a power | 28 | Burning Fist; Call Flame; Wall of Fire |
| wh40krp_weapon: needs primitive: weapon parry modifier | 28 | Shield; Sword; Staff |
| wh40krp_talent: needs primitive: 40K critical damage | 27 | Crack Shot; Crippling Strike; Street Fighting |
| wh40krp_weapon: source: damage cell not a plain NdM+B type | 27 | Sling; Brass Knuckles; Improvised |
| wh40krp_talent: needs primitive: hit locations | 26 | Deadeye Shot; Precise Blow; Sharpshooter |
| wh40krp_psychic: needs primitive: damage outside a single-target energy packet | 24 | Lucky; Cellular Control; Regenerate |
| wh40krp_weapon: needs primitive: range-dependent damage (Scatter) | 22 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| wh40krp_psychic: needs primitive: fear, pinning, insanity or corruption | 21 | Mind Scan; Terrify; Puppet Master |
| wh40krp_weapon: source: range cell not metres | 20 | Frag; Frag; Virus |
| wh40krp_talent: needs primitive: degrees-of-success riders | 15 | Catfall; Hotshot Pilot; Infused Knowledge |
| wh40krp_talent: needs primitive: fatigue levels | 15 | Electrical Succour; Luminen Blast; Luminen Shock |
| wh40krp_psychic: needs primitive: 40K stun with Toughness test and duration | 13 | War Cry; Word of the Emperor; Choir of Poxes |
| wh40krp_weapon: needs primitive: stun on hit (Shocking) | 10 | Shock Maul; Officer s Cutlass; Shock Glove |
| wh40krp_psychic: no combat effect in the engine vocabulary | 9 | Call Item; Psychic Stench; Spectral Hands |
| wh40krp_talent: needs primitive: armour or Toughness Bonus modifier | 9 | Decadence; Armour-Monger; Enemy |
| wh40krp_weapon: needs primitive: toxin on hit (Toxic) | 9 | Needle Pistol; Needle Rifle; Dartcaster |
| wh40krp_weapon: needs primitive: unparryable attack | 8 | Flail; Electro-Flail; Groxwhip |
| wh40krp_psychic: no combat effect: Navigator or astropathic power | 7 | Astral Telepathy; Mental Bond; Flicker |
| wh40krp_talent: needs primitive: armour penetration (Pen) | 7 | Hammer Blow; Weapon-Tech; Double Team |
| wh40krp_weapon: needs primitive: weapon jam | 7 | Ork Shoota; Ork Slugga; Laslock |
| wh40krp_talent: needs primitive: Hordes (magnitude damage) | 5 | Storm of Iron; Whirlwind of Death; Hit and Run |
| wh40krp_weapon: source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| wh40krp_psychic: needs primitive: Unnatural characteristic change | 4 | Life Leech; Iron Arm; Warptime |
| wh40krp_weapon: needs primitive: keep-highest damage dice (Tearing) | 4 | Naval Pistol (Mars); Twin Lasgun; Auto-Stubber |
| wh40krp_weapon: needs primitive: area weapon and burning (Flame) | 3 | Tox Spray; Flamers Burst; Q’Sal Soul Cannon |
| wh40krp_adversary: source: characteristic row split in the export | 2 | Cursed Oracle; Administratum Adept |
| wh40krp_adversary: source: no full-text stat block in the export | 2 | Murderfiend Servitor; Stigmartus Offi cer-Bishop |
| wh40krp_weapon: needs primitive: area weapon (Blast) | 2 | Warp Cannon; Volonx Thunderclap |
| wh40krp_weapon: needs primitive: automatic fire (degrees of success) | 2 | VI Crank Cannon; Thresher Support Gun |
| wh40krp_weapon: needs primitive: post-hit wound damage (Crippling) | 2 | Harpoon Gun; Needle of Desire |
| wh40krp_adversary: source: no Toughness in the stat block | 1 | Hellbrute |
| wh40krp_psychic: needs primitive: Hordes (magnitude damage) | 1 | Abhorrent Ward |
| wh40krp_psychic: untranslated | 1 | Holocaust of Torment |
| wh40krp_weapon: needs primitive: ignore Unnatural Toughness (Felling) | 1 | Soulfire Lance (Ranged) |
| wh40krp_weapon: needs primitive: minimum damage die (Proven) | 1 | Cavalry Spear |
| wh40krp_weapon: needs primitive: psychic channelling (Force) | 1 | Force Rod |
| wh40krp_weapon: needs primitive: stun on hit (Concussive) | 1 | Cruciform of the Crusade |
| wh40krp_weapon: source: weapon quality 1 5 n a | 1 | Laspistol |
| wh40krp_weapon: source: weapon quality 24 2full | 1 | Shotcannon |
| wh40krp_weapon: source: weapon quality 8 5kg 100 | 1 | Armageddon |
| wh40krp_weapon: source: weapon quality flexible shocking | 1 | Electro-Flail |
| wh40krp_weapon: source: weapon quality haywire | 1 | Static Repeater |
| wh40krp_weapon: source: weapon quality living weapon | 1 | Snappa Gun |
| wh40krp_weapon: source: weapon quality special | 1 | Fire Lance |
