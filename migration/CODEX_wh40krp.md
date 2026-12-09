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
| Pen | profile `pen`, on the 40K scale | reduces the target card's `armour` points (never its TB part), not below 0 (`fused_round.location_armour`) |
| Armour by location (a block stating different values, e.g. "Body 4, Arms 3") | card `armour` = `{"points": {head, arms, body, legs}, "table": "40k"}`; DR counts the body | each hit rolls d100 on Table 7-7 (01-10 head, 11-30 arms, 31-70 body, 71-00 legs) and uses that location's points |
| Primitive quality (Dark Heresy, Rogue Trader, Deathwatch) | profile `primitive` | the target's Armour Points doubled unless its armour is Primitive (Primitive armour gives half, round up, against other weapons) |
| Primitive (X) (Only War, Black Crusade) | not applied | each damage die above X counts as X: no engine primitive yet; weapon rows stay gapped and adversary cards list it under omitted |
| Tearing | not applied on the idiom scale | the engine has `drop_lowest` (recovered-text weapons use it); under doubled dice it has no ratified form |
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
(1d5-3+SB, Primitive) so it can fight in reach of a card without a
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

## Hand-read rows

Rows the deterministic readers cannot read are read by hand from the row's
full text and, where the export lost or interleaved a profile box, the book
PDF's own page:

* `codex_wh40krp_lib/hand.py` `HAND`: adversary values (weapons, Wounds,
  Armour, Total TB, Movement, Unnatural traits) with the page they were read
  from, and `unarmed_only` for blocks that state no weapon ("Weapons: None",
  "fights unarmed"), which fight with the core 40K unarmed attack. `BLOCKED`
  names why a block, read by hand, cannot become a card.
* `codex_wh40krp.WEAPON_HAND`: armoury rows whose "Special" cell is a rule in
  the book's description (a digi-las fires once a fight; Holy and Force are
  gaps). A thrown weapon's "SBxN" range is N x the thrower's Strength Bonus
  (`compile_weapon(..., strength_bonus=)`).
* `codex_wh40krp_lib/translate.py` `GAPS`: the precise missing mechanic, or a
  no-combat verdict, for powers and talents the keyword classifier labels too
  loosely. Black Crusade powers translate as a d100 Focus Power Test
  (abilities D100_TEST) at the power's difficulty plus 5 x Psy Rating.
* Rows whose export text is a one-line summary or truncated (Flagellant, Arms
  Master) are read from the sourcebook OCR; the paragraph is kept in the
  private repair store (`private/source-repairs/codex_wh40krp.json`) and the
  committed entry carries only `text_source` and `text_sha256`. Summary rows
  with no fuller text anywhere (Deathwatch Training, Hammer Blow) stay gapped
  as `source: summary-only row`.
* Batch 3 read Rite of Pure Thought (DH, DW) and Unarmed Warrior (DW) from
  the OCR the same way, and Unarmed Master (OW, BC) from the Deadly Natural
  Weapons and Natural Weapons trait paragraphs the talent points to (1d10+SB,
  not Primitive). Unarmed Warrior in Only War and Black Crusade grants
  Natural Weapons, which is Primitive (7): gapped as the damage die cap.

* Batch 4 translated Dark Heresy powers with the engine's own Power Roll
  (abilities POWER_ROLL: Psy Rating d10 plus Willpower Bonus against the
  Threshold, Overbleed tiers per step): Bio-lightning, Fire Bolt (each
  Overbleed bolt with its own Willpower Test, a `$repeat` template), Fire
  Storm, Enhanced Senses and Flesh Like Iron. 40K Energy damage at Pen 0 is a
  physical packet (reduced by the card's DR, Armour plus TB); damage that
  ignores Armour and Toughness (Chaos Mind) is a non-physical packet. The
  Cursed Oracle's split characteristic row is read from the word positions of
  the Black Crusade core PDF page 362.

* Batch 5 translated Force Bolt, Force Barrage, Psychic Crush and Inflict
  Pain (DH core) and My Will, Known (Ascension) on the Power Roll; Inflict
  Pain is the target's own resisting Willpower Test (a d100 test with
  ``target: other``), so the kernel parity fixture gives the opponent
  characteristics for it too. Inviolable Flesh (BC), Iron Arm (OW) and Might
  of Heroes (DW) change the characteristic or its bonus (``char.tb``,
  ``char.sb``, ``char.s``): Black Crusade and Only War Unnatural
  Characteristics add their rating to the bonus. Precognition (BC) is a
  Psyniscience Focus Power Test (Perception). Psychic Bolts and Storms that
  the target may Dodge stay gapped: an energy packet cannot be dodged.

## Counts

Rows are the tracked Codex registry rows (`python -m
scripts.importers.codex_wh40krp`). Before this converter no row of these
families was executable. Counted with the private export present: a weapon
whose index cells convert is still gapped when its full text shows a quality
the engine lacks, Primitive (X), or a rule in its description
(`codex_wh40krp.full_text_gap`; the index's Special cell is often empty after
an OCR column shift).

| Family | Rows | Converted |
|---|---:|---:|
| wh40krp_adversary | 657 | 632 |
| wh40krp_weapon | 657 | 164 |
| wh40krp_talent | 840 | 69 |
| wh40krp_psychic | 420 | 24 |

| Gap | Rows | Examples |
|---|---:|---|
| wh40krp_weapon: needs primitive: weapon parry modifier | 84 | Axe; Great Weapon; Hammer |
| wh40krp_talent: no combat effect: social, knowledge or technical test | 69 | Disturbing Voice; Electro Graft Use; Logis Implant |
| wh40krp_talent: no combat effect in the engine vocabulary | 68 | Ambidextrous; Bulging Biceps; Concealed Cavity |
| wh40krp_talent: needs primitive: Fate or Infamy points | 56 | Blessed Radiance; Divine Ministration; Master Enginseer |
| wh40krp_weapon: needs converter: Tearing (drop_lowest) under the idiom table's doubled dice | 55 | Chain Axe; Naval Pistol (Mars); Boltgun (Locke) |
| wh40krp_talent: needs primitive: fear, pinning, frenzy, insanity or corruption | 54 | Armour of Contempt; Battle Rage; Dark Soul |
| wh40krp_talent: needs primitive: charge action | 41 | Berserk Charge; Energy Cache; Hard Target |
| wh40krp_weapon: needs primitive: weapon destruction on parry | 35 | Power Blade; Omnissian Axe (Sollex); Power Axe (Mezoa) |
| wh40krp_psychic: needs primitive: overbleed (effects scaled by the Power Roll margin) | 30 | Sense Presence; Spasm; Staunch Bleeding |
| wh40krp_talent: needs primitive: 40K reaction economy (extra or modified Parry and Dodge) | 30 | Counter-attack; Deflect Shot; Step Aside |
| wh40krp_weapon: needs primitive: area weapon (Blast) | 30 | Frag; Fire Bomb; Multi-Melta (Mars) |
| wh40krp_talent: needs primitive: initiative modifier | 29 | Lightning Reflexes; Rapid Reaction; Combat Formation |
| wh40krp_talent: needs primitive: wound or damage rule outside the attack profile | 29 | Autosanguine; Catfall; Prosanguine |
| wh40krp_talent: needs primitive: 40K critical damage | 27 | Crack Shot; Crippling Strike; Street Fighting |
| wh40krp_talent: needs primitive: called shots (choosing the hit location; random locations exist) | 27 | Deadeye Shot; Precise Blow; Sharpshooter |
| wh40krp_weapon: source: damage cell not a plain NdM+B type | 27 | Sling; Brass Knuckles; Improvised |
| wh40krp_talent: no engine effect alone: grants psychic powers or Psy Rating (powers are separate rows) | 26 | Mental Rage; Psy Rating 3; Psy Rating 4 |
| wh40krp_talent: no engine effect: weapon proficiency (the engine has no untrained-weapon penalty) | 26 | Arms Master; Basic Weapon Training; Exotic Weapon Training |
| wh40krp_weapon: needs primitive: area weapon and burning (Flame) | 25 | Hand Flamer; Flamer; Hand Flamer (Mezoa) |
| wh40krp_weapon: needs primitive: range-dependent damage (Scatter) | 25 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| wh40krp_weapon: needs primitive: weapon jam | 24 | Flintlock Pistol; Musket; Plasma Pistol (Ryza) |
| wh40krp_psychic: needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K Damage less Armour minus Pen and TB; energy applies the full DR and a profile needs an attack roll) | 23 | Force Shards; Assail; Crush |
| wh40krp_talent: no combat effect: skill or characteristic test modifier | 23 | Air of Authority; Binary Chatter; Double Team |
| wh40krp_psychic: needs primitive: degrees-of-success riders | 20 | Soul Sight; Reprogram; Sensory Deprivation |
| wh40krp_weapon: needs primitive: damage die cap (Primitive X) | 20 | Hand Bow; Flintlock Pistol; Flintlock Musket |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces) | 17 | Gunslinger; Two-Weapon Wielder; Ambidextrous |
| wh40krp_weapon: needs primitive: automatic fire (degrees of success) | 17 | Heavy Stubber; Heavy Bolter; Heavy Stubber (Orthlack) |
| wh40krp_psychic: no combat effect: test modifier, sensing or utility | 15 | Float; Wall Walk; Dowsing |
| wh40krp_talent: needs primitive: degrees-of-success riders | 15 | Catfall; Hotshot Pilot; Infused Knowledge |
| wh40krp_talent: needs primitive: fatigue levels | 15 | Electrical Succour; Luminen Blast; Luminen Shock |
| wh40krp_weapon: needs primitive: toxin on hit (Toxic) | 13 | Needle Pistol; Needle Rifle; Virus |
| wh40krp_psychic: needs primitive: 40K weapon quality on a power | 12 | Wall of Fire; Telekinetic Shield; Spontaneous Combustion |
| wh40krp_weapon: needs primitive: stun on hit (Concussive) | 12 | Krak Grenade; Hunting Lance; Cruciform of the Crusade |
| wh40krp_weapon: needs primitive: stun on hit (Shocking) | 12 | Shock Maul; Officer s Cutlass; Shock Glove |
| wh40krp_psychic: needs primitive: effects on allies | 11 | The Gate of Infinity; Storm Caller; Tempest’s Wrath |
| wh40krp_weapon: needs primitive: unparryable attack | 11 | Flail; Electro-Flail; Groxwhip |
| wh40krp_psychic: needs primitive: area effect with 40K riders | 10 | Storm of Force; Psychometry; Veil of Time |
| wh40krp_psychic: needs primitive: damage outside a single-target energy packet | 10 | Regenerate; Shape Flesh; Telekinetic Crush |
| wh40krp_psychic: needs primitive: fear, pinning, insanity or corruption | 10 | Terrify; Puppet Master; Short-range Telepathy |
| wh40krp_weapon: source: range cell not metres | 10 | Knife; Chain-Stick; Double Flail |
| wh40krp_talent: needs primitive: armour or Toughness Bonus modifier | 9 | Decadence; Armour-Monger; Enemy |
| wh40krp_psychic: needs primitive: control of an enemy's actions (a simple command for one Round, or the psyker splitting his Actions with the target, on an Opposed Willpower Test) | 8 | Compel; Dominate; Compel |
| wh40krp_talent: no combat effect: grants a psychic power, arcana or discipline (each power is its own row) | 8 | Minor Psychic Power; Navigator Power; Psychic Discipline |
| wh40krp_psychic: needs primitive: 40K stun with Toughness test and duration | 7 | War Cry; Word of the Emperor; Soul’s Secrets Unleashed |
| wh40krp_talent: needs primitive: Hordes (magnitude damage) | 7 | Storm of Iron; Whirlwind of Death; Storm of Iron |
| wh40krp_talent: needs primitive: ganging up (the outnumbering bonus in melee) | 7 | Combat Master; Combat Master; Double Team |
| wh40krp_psychic: source: no combat rule in the text (reads a mind or senses minds: information only) | 6 | Mind Scan; Mind Probe; Mind Scan |
| wh40krp_weapon: needs primitive: Penetration doubled at Short Range (Melta) | 6 | Digi-melta; Inferno Pistol; Legion Meltagun |
| wh40krp_weapon: needs primitive: psychic channelling (Force) | 6 | Force Staff; Force Rod; Staff of Change |
| wh40krp_adversary: source: no weapon profile with damage | 5 | Ministorum Preacher; Tech-Assassin; Disciple Of Crox |
| wh40krp_psychic: needs converter: power with Penetration awaiting hand translation (profile pen exists; sustained, multi-hit and area powers do not fit one rule) | 5 | Smite; Smite; Vortex of Doom |
| wh40krp_talent: needs converter: situational Penetration change (profile pen exists; All Out Attack, vehicle targets and once-per-combat rounds are not modelled) | 5 | Hammer Blow; Weapon-Tech; Double Team |
| wh40krp_talent: needs primitive: 40K action economy (a Full Move and a single shot as one Full Action; the hybrid turn has no Full Action to lift) | 5 | Hip Shooting; Hip Shooting; Hip Shooting |
| wh40krp_talent: needs primitive: 40K obscured-vision attack penalties (halved by this talent) | 5 | Blind Fighting; Blind Fighting; Blind Fighting |
| wh40krp_talent: needs primitive: a Toughness Test to ignore being Stunned | 5 | Iron Jaw; Iron Jaw; Iron Jaw |
| wh40krp_talent: needs primitive: a free half move after a melee attack on an Acrobatics Test, provoking no free attack | 5 | Assassin Strike; Assassin Strike; Assassin Strike |
| wh40krp_talent: needs primitive: an attack modifier against one named enemy group (40K factions are not creature types) | 5 | Hatred; Hatred; Hatred |
| wh40krp_talent: needs primitive: re-roll of the attacker's own missed attack (once per Round, bladed weapons) | 5 | Blademaster; Blademaster; Blademaster |
| wh40krp_talent: no combat effect: sets Psy Rating, the pr parameter every psychic power row reads | 5 | Psy Rating 1; Psy Rating 2; Psy Rating |
| wh40krp_talent: source: no combat rule in the text (calls an unsecured metal object to the hand) | 5 | Ferric Summons; Ferric Summons; Ferric Summons |
| wh40krp_weapon: needs primitive: ignore Unnatural Toughness (Felling) | 5 | Long Las; Long-Las; Reaver Long Rifl e |
| wh40krp_weapon: needs primitive: post-hit wound damage (Crippling) | 5 | Harpoon Gun; Axon Razor; Membrane Dagger |
| wh40krp_weapon: needs primitive: twin shot per hit (Storm) | 5 | Storm Bolter (Mars); Astartes Storm Bolter; Storm Bolter |
| wh40krp_weapon: needs primitive: weapon side rule in its text | 5 | Hand Cannon; Hand Cannon; Hand Cannon |
| wh40krp_weapon: source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| wh40krp_weapon: source: weapon quality ame | 5 | Flamer; Hand Flamer; Heavy Flamer |
| wh40krp_psychic: needs primitive: the Open Flame rule (a source of fire within Psy Rating metres the power originates from) | 4 | Fire Bolt; Fire Barrage; Fire Storm |
| wh40krp_talent: needs primitive: the 40K shooting-into-melee penalty (40K profiles carry none to waive) | 4 | Target Selection; Target Selection; Target Selection |
| wh40krp_talent: needs primitive: the Flame quality (an Agility Test to avoid catching fire, at -20 against this attacker) | 4 | Cleanse and Purify; Cleanse and Purify; Cleanse and Purify |
| wh40krp_weapon: needs primitive: degrees-of-success riders (Razor Sharp doubles Pen) | 4 | Eviscerator; Flensing Blade; Chain Glaive |
| wh40krp_weapon: needs primitive: fire every other round (Recharge) | 4 | Plasma Pistol; Plasma Gun; Kronos |
| wh40krp_weapon: source: weapon quality aximal | 4 | Legion Plasma Gun; Legion Plasma Pistol; Plasma Gun |
| wh40krp_psychic: no combat effect: Navigator or astropathic power | 3 | Mental Bond; Inward View; Mental Alacrity |
| wh40krp_psychic: source: no combat rule in the text (a Tarot reading that answers one question) | 3 | Augury; Divining the Future; Augury |
| wh40krp_talent: needs primitive: 40K range bands (the long and extended range penalties this talent removes) | 3 | Marksman; Marksman; Marksman |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces); one Test hits with both weapons | 3 | Dual Shot; Dual Strike; Dual Shot |
| wh40krp_talent: needs primitive: degrees-of-success extra hits (the Only War and Black Crusade Swift and Lightning Attack actions, Half Actions printed in the combat chapter) | 3 | Lightning Attack; Swift Attack; Lightning Attack |
| wh40krp_talent: needs primitive: readying a weapon (the Ready action this talent makes Free; cards start armed) | 3 | Quick Draw; Quick Draw; Quick Draw |
| wh40krp_talent: no combat effect: Social Conflict (an Opposed Test in a debate) | 3 | Mimic; Nerves of Steel; Polygot |
| wh40krp_talent: no combat effect: social test (-10 Fellowship with one group) | 3 | Enemy; Enemy; Enemy |
| wh40krp_talent: no engine effect: weapon proficiency (melee weapon groups) | 3 | Melee Weapon Training; Melee Weapon Training; Melee Weapon Training |
| wh40krp_weapon: needs primitive: bonus damage against daemons (Sanctified) | 3 | Purgatus Crossbow; Hellax Infernus; Malleus Psycannon |
| wh40krp_weapon: needs primitive: minimum damage die (Proven) | 3 | Hell Hammer Lascannon; Cavalry Spear; Rod of Covenant (Ranged) |
| wh40krp_adversary: source: horde profile (Magnitude 30 in place of Wounds); needs primitive: 40K horde Magnitude | 2 | Mutating Tide (Horde); Frenzied Mob (Horde) |
| wh40krp_adversary: source: no full-text stat block in the export | 2 | Murderfiend Servitor; Stigmartus Offi cer-Bishop |
| wh40krp_adversary: source: passive-mode profile (WS -, no weapon); it attacks only in its active profile | 2 | Arco-flagellant (Passive Mode); Arco-Flagellant Passive Mode |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (levels per Degree on an Opposed Test, then Damage) | 2 | Blood Boil; Blood Boil |
| wh40krp_psychic: needs primitive: 40K reaction economy (a Focus Power Test in place of an Evasion Test) | 2 | Foreboding; Precognitive Dodge |
| wh40krp_psychic: needs primitive: control of an animal (a simple command each Round by Reaction) | 2 | Beastmaster; Beastmaster |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (Pinning removed, +10 against Fear) | 2 | Inspire; Inspire |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (1d10 per Degree ignoring Armour and Toughness; destroyed on a five-Degree win) | 2 | Banishment; Banishment |
| wh40krp_psychic: source: no combat rule in the text (a bonus to Interaction Tests against the target) | 2 | Delude; Delude |
| wh40krp_psychic: source: no combat rule in the text (a telepathic link to talk) | 2 | Mind Link; Mind Link |
| wh40krp_psychic: source: no combat rule in the text (reads psychic impressions over many Rounds) | 2 | Psychometry; Psychometry |
| wh40krp_talent: needs primitive: 40K Full Move and Run actions (Agility Bonus extra metres, a doubled Run, Fatigue on consecutive use; read from the OCR) | 2 | Sprint; Sprint |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces); targets more than 10m apart | 2 | Independent Targeting; Independent Targeting |
| wh40krp_talent: needs primitive: Psychic Phenomena and Perils of the Warp (one result ignored per session for 1d5 Damage and a Turn without Focus Power Tests) | 2 | Warp Lock; Warp Lock |
| wh40krp_talent: needs primitive: Tearing on the doubled-dice idiom (awaiting owner ruling); this talent rolls two extra damage dice and drops the two lowest | 2 | Flesh Render; Chain Weapon Expertise |
| wh40krp_talent: needs primitive: a stun attack (a hit deals no Damage; the target makes a Toughness Test or is Stunned for 1 Round) | 2 | Takedown; Takedown |
| wh40krp_talent: needs primitive: an Armour Point bonus on the locations the armour covers (a dr modifier ignores Penetration and reaches unarmoured locations) | 2 | Armour-Monger; Armour-Monger |
| wh40krp_talent: needs primitive: an extra melee attack by Reaction after a hit | 2 | Furious Assault; Furious Assault |
| wh40krp_talent: needs primitive: characteristic changes that re-derive the card (S and T +10, Ag and Fel -5) and mechadendrite-mounted weapons | 2 | Machinator Array; Machinator Array |
| wh40krp_talent: needs primitive: damage die cap (Primitive X): the Natural Weapons trait the talent grants is 1d10+SB, Primitive (7) | 2 | Unarmed Warrior; Unarmed Warrior |
| wh40krp_talent: needs primitive: effects on allies (grants Hatred to listeners on a Charm Test) | 2 | Inspire Wrath; Inspire Wrath |
| wh40krp_talent: needs primitive: immunity to Daemonic Presence and Daemonic Mastery Tests (its effective Psy Rating 4 is the pr parameter) | 2 | Master Sorcerer; Master Sorcerer |
| wh40krp_talent: needs primitive: swap places with an ally and take the attacks aimed at it | 2 | Guardian; Guardian |
| wh40krp_talent: no combat effect: an effective Psy Rating of 2 (the pr parameter) and Arcana powers, each its own row | 2 | Sorcerer; Sorcerer |
| wh40krp_talent: no combat effect: counts as awake for Awareness Tests and surprise while asleep (fights in the engine start awake) | 2 | Light Sleeper; Light Sleeper |
| wh40krp_talent: no combat effect: grants one more psychic power (each power is its own row) | 2 | Psychic Power; Psychic Technique |
| wh40krp_talent: no combat effect: social test (immune to seduction, resistant to charm) | 2 | Chem Geld; Chem Geld |
| wh40krp_talent: no engine effect: weapon proficiency (mechadendrites) | 2 | Mechadendrite Use; Mechadendrite Use |
| wh40krp_talent: no engine effect: weapon proficiency (one exotic weapon) | 2 | Exotic Weapon Training; Exotic Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (one weapon group) | 2 | Weapon Training; Weapon Training |
| wh40krp_talent: source: summary-only row (the core book's talent table line); the full description is in neither the export nor the OCR | 2 | Deathwatch Training; Hammer Blow |
| wh40krp_weapon: needs primitive: bonus damage against daemons (Holy) | 2 | Catechist; Daemon Pike |
| wh40krp_weapon: needs primitive: entangle on hit (Snare) | 2 | Man-Catcher; Bola Launcher |
| wh40krp_weapon: needs primitive: extra damage on fury (Volatile) | 2 | Astartes Plasma Gun (Ragefire); Astartes Plasma Pistol |
| wh40krp_weapon: source: weapon quality 5 kg | 2 | Hunting Quoit; Javelin |
| wh40krp_weapon: source: weapon quality special | 2 | Flick Bow; Fire Lance |
| wh40krp_adversary: needs primitive: Cryptos Possession (no weapon and Strength -, so no unarmed attack) | 1 | Cryptos Natural Form |
| wh40krp_adversary: needs primitive: automatic fire (its only weapon, the burst cannon, is full-auto only) | 1 | Heavy Gun Drone |
| wh40krp_adversary: needs primitive: automatic fire (its only weapon, the razor cannon, is full-auto only) | 1 | Gun-Thrall |
| wh40krp_adversary: needs primitive: possession attack (the true form has no weapon; its attack engulfs and possesses) | 1 | Blood Wraith (True Form) |
| wh40krp_adversary: source: Burrowing Teeth states no damage roll (latch-and-burrow rule) | 1 | Sinophian Bore Worm |
| wh40krp_adversary: source: Wounds printed as a dash | 1 | Irradial Cogitator |
| wh40krp_adversary: source: both weapons (hand flamer, plasma pistol) print no damage roll (book page 236 the same) | 1 | Magos Xenologis Klute |
| wh40krp_adversary: source: characteristic row printed split in the book too (page 364, '22 2 3 24 ...') | 1 | Administratum Adept |
| wh40krp_adversary: source: its attacks (ribbons, limb-bodies) state no damage roll | 1 | Logos Daemonis |
| wh40krp_adversary: source: no Toughness in the stat block | 1 | Hellbrute |
| wh40krp_adversary: source: the only weapon (Las Pistol) prints no damage roll (book page 236 the same) | 1 | Adept Bhrawk |
| wh40krp_adversary: source: vehicle profile (Structural Integrity 25 in place of Wounds, p. 57); needs primitive: 40K vehicle damage | 1 | Deff Dread |
| wh40krp_adversary: source: vehicle profile (Structural Integrity 8 in place of Wounds, p. 55); needs primitive: 40K vehicle damage | 1 | Killa Kan |
| wh40krp_adversary: source: weapons 'as fused or equipped' (none stated) | 1 | Simuloptera Hive |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (Willpower Bonus levels on all in range) | 1 | Psychic Shriek |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (an area Opposed Willpower Test) | 1 | Black Sleep |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (an aura Toughness Test) and catching fire on the psyker's melee hits | 1 | Heat of the Furnace |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (one on the Librarian per use) and a death burst (2d10 Energy within 5 m when the target dies) | 1 | Blood Boil |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (one on the psyker per use); 1d10 per Degree to every enemy within 4 m | 1 | Bloodboil |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (removes levels from allies) | 1 | Enduring Faith |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (removes levels) | 1 | Dull Pain |
| wh40krp_psychic: needs primitive: 40K Fatigue levels and halved movement on an unwilling target (the willing trance lasts days) | 1 | Embrace of Emptiness |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) (a Routine Willpower Test for all within 20 m) | 1 | Flash Bang |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) and a Fear rating on the psyker | 1 | Know Thy Place |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) for one Round per Degree, unconscious on a five-Degree win | 1 | Acquiescence |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) for one Round, and Fatigue on doubles; the row is truncated, its tail read from the OCR | 1 | Enfeeble |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target); an area Opposed Toughness Test for 1d10 + Psy Rating Damage | 1 | Choir of Poxes |
| wh40krp_psychic: needs primitive: 40K blindness (sight Tests failed, half speed, -20 to fighting Tests) for 1d10 x Psy Rating Rounds on all within 12 m | 1 | Blinding Flash |
| wh40krp_psychic: needs primitive: 40K invisibility (unseen until found by a Psyniscience Test, then attacks against the psyker at -30) | 1 | Distort Vision |
| wh40krp_psychic: needs primitive: 40K reaction economy (an extra Reaction that may only Parry, at +3 x Psy Rating) | 1 | Iron Arm |
| wh40krp_psychic: needs primitive: Armour Points added by location mid-fight (2 per Degree to unarmoured locations) | 1 | Chitin Shell |
| wh40krp_psychic: needs primitive: Armour Points added mid-fight while the psyker does not move (3 x Psy Rating on all locations; a dr modifier ignores Penetration) and Pen 0 for all ranged attacks at Psy Rating 5+ | 1 | Force Barrier |
| wh40krp_psychic: needs primitive: Corruption Points equal to the Damage healed (a linked roll) | 1 | Desperate Transmogriﬁcation |
| wh40krp_psychic: needs primitive: Corruption Points per Degree of Failure on every failed Willpower Test in an area | 1 | Host of Fiends |
| wh40krp_psychic: needs primitive: Infamy Points and delayed drawbacks | 1 | Fate Loom |
| wh40krp_psychic: needs primitive: Penetration bonus and Tearing on the psyker's own melee attacks while sustained | 1 | Smash Da Gitz |
| wh40krp_psychic: needs primitive: Penetration bonus on every attack against a cursed target | 1 | Curse of the Raven |
| wh40krp_psychic: needs primitive: Psychic Phenomena and Perils of the Warp (forced on a target psyker) | 1 | Hammer of Witches |
| wh40krp_psychic: needs primitive: Psychic Phenomena and Perils of the Warp (forced on an enemy psyker by Reaction) | 1 | Phantom Parry |
| wh40krp_psychic: needs primitive: Unnatural Characteristics or Traits chosen mid-fight, and Warp Instability | 1 | Protean Form |
| wh40krp_psychic: needs primitive: Unnatural Strength and Agility gained mid-fight and immunity to stun and Fatigue | 1 | Ecstatic Oblivion |
| wh40krp_psychic: needs primitive: Unnatural characteristic change | 1 | Warptime |
| wh40krp_psychic: needs primitive: a Damage bonus on every melee attack against a marked target (and automatic Righteous Fury) | 1 | Mark of Scorn |
| wh40krp_psychic: needs primitive: a Fear rating granted to allies | 1 | Fear the Darkness |
| wh40krp_psychic: needs primitive: a Fear rating on the psyker (Fear 2, +1 per 10 Overbleed) | 1 | Fearful Aura |
| wh40krp_psychic: needs primitive: a Penetration bonus on the psyker's own melee attacks while sustained (with +Psy Rating Damage) | 1 | Might of the Ancients |
| wh40krp_psychic: needs primitive: a Toughness Test at the start of each of the target's Rounds limiting it to a Half Action (no Actions and Fatigue on a 3-Degree failure) | 1 | Agony |
| wh40krp_psychic: needs primitive: a Toughness Test each sustained Round (1d5 Damage ignoring Armour and TB on a failure); one chosen option such as +10 to a characteristic | 1 | Cellular Control |
| wh40krp_psychic: needs primitive: a Willpower Test an attacker must pass to target the psyker (-5 x Psy Rating; failure forbids the attack); and Psychic Phenomena and Perils of the Warp | 1 | Abhorrent Ward |
| wh40krp_psychic: needs primitive: a blast centred on a corpse, with Toxic, Tearing and Pinning and a Fear (2) Test | 1 | Corpse Burst |
| wh40krp_psychic: needs primitive: a bonus on only the first attack of the Turn (+5 x Psy Rating) | 1 | Precognitive Strike |
| wh40krp_psychic: needs primitive: a cone with an Agility or Toughness Test and the Unstable quality | 1 | Deff Wave |
| wh40krp_psychic: needs primitive: a damage aura with the Toxic (4) and Tainted qualities, ignoring unsealed Armour | 1 | Nurgle’s Rot |
| wh40krp_psychic: needs primitive: a dodgeable psychic hit with the Unstable quality | 1 | Mental Force |
| wh40krp_psychic: needs primitive: a forced charge at the psyker (ranged weapons dropped, -30 WS) for one turn | 1 | Enrage |
| wh40krp_psychic: needs primitive: a free Run or Charge (+2 m per Degree) | 1 | Dis Iz Takin’ Too Long! |
| wh40krp_psychic: needs primitive: a line area (the beast's charge) and Pinning Tests | 1 | Fury of the Ancients |
| wh40krp_psychic: needs primitive: a line area hitting friend and foe, soaked by Armour but not Toughness | 1 | Blood Lance |
| wh40krp_psychic: needs primitive: a negative Armour Point modifier on the target (half Psy Rating, all locations) and weapon jams on its missed attacks | 1 | Misfortune |
| wh40krp_psychic: needs primitive: a one-use bonus on the next single Skill Test (+30) | 1 | Glimpse |
| wh40krp_psychic: needs primitive: a one-use bonus on the next single Skill Test (+5 x Psy Rating on the first non-Evasion Skill Test; the row's tail is a table, the effect read from the OCR) | 1 | Glimpse |
| wh40krp_psychic: needs primitive: a per-casting Psy Rating bonus for the next power (and its Pen 4 Shocking self-hit) | 1 | Boon of Tzeentch |
| wh40krp_psychic: needs primitive: a ranged-only attack modifier (+30 to ranged attacks until the end of the next Turn) | 1 | Unnatural Aim |
| wh40krp_psychic: needs primitive: a re-roll of any one dice roll (Damage included) | 1 | Lucky |
| wh40krp_psychic: needs primitive: a repeating Willpower Test each Round with one 1d10 loss shared by Strength, Toughness and Agility | 1 | Drain Vigour |
| wh40krp_psychic: needs primitive: a summon of 40K profiles (Psy Rating Imperial Guardsmen, Deathwatch core p. 376) over an Extended (2) action; the row's tail is the next power | 1 | Call to Arms |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (+2 Damage, Energy) after the Power Roll | 1 | Call Flame |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (1d10+SB Energy, not Primitive) after the Power Roll | 1 | Burning Fist |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (2d10 + 2 x SB Impact, Power Field, two-weapon attacks) | 1 | Malleus Hammerhand |
| wh40krp_psychic: needs primitive: a sustained damage aura (each Round) that also burns the psyker | 1 | Holocaust |
| wh40krp_psychic: needs primitive: a sustained penalty the target may end with an Opposed Willpower Test each Turn (-5 x Psy Rating to WS, BS, S, Ag, Int, Fel) | 1 | Mind Worm |
| wh40krp_psychic: needs primitive: a sustained psychic weapon (manifested once, then struck with Willpower each Turn; Pen 2 x WP Bonus, cannot Parry) | 1 | Psychic Blade |
| wh40krp_psychic: needs primitive: a telekinetic stand-in using Willpower for every Characteristic Test and Psy Rating as Strength Bonus | 1 | Precision Telekinesis |
| wh40krp_psychic: needs primitive: a trigger on slaying a foe | 1 | Butcher’s Offering |
| wh40krp_psychic: needs primitive: an Initiative change mid-fight (Degrees of Success to Initiative) and Unnatural Perception | 1 | Preternatural Awareness |
| wh40krp_psychic: needs primitive: an Initiative change mid-fight (Willpower Bonus to Initiative, more per 10 Overbleed; Initiative modifiers apply only when the fight rolls Initiative) | 1 | Awareness |
| wh40krp_psychic: needs primitive: an area harming only creatures already damaged (Toughness Test or Psy Rating Rending Damage ignoring Armour and TB) | 1 | Dirge of Decay |
| wh40krp_psychic: needs primitive: an area penalty on everyone else in the radius (-10 to "physical actions", not a Test set the engine names) | 1 | Psychokinetic Storm |
| wh40krp_psychic: needs primitive: an area that penalises Focus Power Tests and stuns daemons (40K cards carry no Daemonic trait) | 1 | Aether Doldrums |
| wh40krp_psychic: needs primitive: an automatic hit with the psyker's ranged weapon (no attack roll, no Dodge) | 1 | Divine Shot |
| wh40krp_psychic: needs primitive: an available object to throw (damage set by its weight) | 1 | Fling |
| wh40krp_psychic: needs primitive: an available object to throw (damage set by its weight); or the Fly trait | 1 | Lift |
| wh40krp_psychic: needs primitive: an effect only on an already wounded target (and Blood Loss) | 1 | Open Wounds |
| wh40krp_psychic: needs primitive: an obscuring area penalising melee and ranged attacks apart (-10 WS, -20 BS) for Degrees-of-Success Rounds | 1 | Psycho-kinetic Mist |
| wh40krp_psychic: needs primitive: catching fire (an Agility Test or set on fire) in a blast of 1d10 x Psy Rating Energy | 1 | Hellfire |
| wh40krp_psychic: needs primitive: catching fire automatically, in an area that grows each sustained Round | 1 | Inferno |
| wh40krp_psychic: needs primitive: control of an enemy's actions (it attacks the nearest target with its best weapon for Psy Rating Turns); the row breaks at a page, its tail read from the OCR | 1 | Lash of Submission |
| wh40krp_psychic: needs primitive: control of an enemy's actions (the psyker splits his Actions with the dominated target) | 1 | Puppet Master |
| wh40krp_psychic: needs primitive: damage ignoring Armour but not Toughness Bonus; and 40K Stunned (no Actions or Reactions, +20 to hit the target) | 1 | Psychic Scream |
| wh40krp_psychic: needs primitive: damage immunity by 40K weapon class (Primitive and SP immune, Bolt, Las, Plasma, Melta halved; weapon classes are not damage kinds) | 1 | Barrier |
| wh40krp_psychic: needs primitive: damage scaled by the target's Degrees of Failure in an Opposed Test (the engine reads the tester's own Degrees); and a random mutation on four Degrees | 1 | Gift of Chaos |
| wh40krp_psychic: needs primitive: damage scaled by the target's Degrees of Failure in an Opposed Test (the engine reads the tester's own Degrees); recast on a kill | 1 | Haemorrhage |
| wh40krp_psychic: needs primitive: damage that grows each sustained Round (ignoring Armour and Toughness) | 1 | Incinerate |
| wh40krp_psychic: needs primitive: damage that grows each sustained Round (ignoring Armour), ending on any Reaction | 1 | Incinerate |
| wh40krp_psychic: needs primitive: denying the target its Reactions while sustained, and +10 to Dodge or Parry its attacks | 1 | Ebb and Flow |
| wh40krp_psychic: needs primitive: difficult ground (an Agility Test or fall when moving faster than a Half Move) | 1 | Field of Pestilence |
| wh40krp_psychic: needs primitive: directional armour (Armour Points equal to Psy Rating in a 90-degree arc, movable to an ally within 2m) | 1 | Psycho-kinetic Shield |
| wh40krp_psychic: needs primitive: disguised appearance (takes another person's form) | 1 | Mask of Deceit |
| wh40krp_psychic: needs primitive: divination or information (learns a foe's Armour, TB and powers) | 1 | Baleful Watcher |
| wh40krp_psychic: needs primitive: effects on allies (+10 Strength and Toughness to Psy Rating Battle-Brothers, more per cybernetic) | 1 | Deus Ex Ferrum |
| wh40krp_psychic: needs primitive: effects on allies (+20 to resist Fear and Pinning) | 1 | Inspiring Aura |
| wh40krp_psychic: needs primitive: effects on allies (+5 Strength and Toughness per two Degrees on allies) | 1 | Glory of the Just |
| wh40krp_psychic: needs primitive: effects on allies (+5 WS and BS, +5 per Degree) | 1 | Chorus of the Righteous |
| wh40krp_psychic: needs primitive: effects on allies (2 x Psy Rating Armour Points against ranged attacks only, in a sphere around the psyker) | 1 | Force Dome |
| wh40krp_psychic: needs primitive: effects on allies (Pinning and Fear immunity) | 1 | Inspire |
| wh40krp_psychic: needs primitive: effects on allies (Psy Rating re-rolls of Tests and Damage) | 1 | Precognition |
| wh40krp_psychic: needs primitive: effects on allies (Wounds healed on Psy Rating allies and the psyker; Pinning removed) | 1 | Endurance |
| wh40krp_psychic: needs primitive: effects on allies (Wounds healed on Psy Rating allies; the row's tail is the next power's text) | 1 | Glory of the Emperor |
| wh40krp_psychic: needs primitive: effects on allies (allies attack by Reaction; enemies lose Actions) | 1 | Echoes of Malice |
| wh40krp_psychic: needs primitive: effects on allies (allies make an immediate Standard Attack) | 1 | His Will Be Done |
| wh40krp_psychic: needs primitive: effects on allies (allies use the Librarian's characteristic) | 1 | Paragon |
| wh40krp_psychic: needs primitive: effects on allies (an immediate Half Action with all enemies surprised) | 1 | Corax’s Ingenuity |
| wh40krp_psychic: needs primitive: effects on allies (damage reduction of Psy Rating on a touched ally, ending after one attack plus one per Degree) | 1 | Bastion of the Imperium |
| wh40krp_psychic: needs primitive: effects on allies (ignoring Critical Damage) | 1 | Call of Faith |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (+2 x Psy Rating WS and BS) | 1 | Prescience |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (+2 x Psy Rating to Evasion Tests) | 1 | Forewarning |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (Pinning removed, +10 against Fear; the row's description, read from the OCR, follows a table) | 1 | Inspire |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (ignore cover; the row breaks at a page, its tail is in the Haemorrhage row) | 1 | Perfect Timing |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (the Fearless talent) | 1 | Mental Fortitude |
| wh40krp_psychic: needs primitive: enchanted ammunition (Warp Weapon and Blast on one shell) | 1 | Incendiary of Tzeentch |
| wh40krp_psychic: needs primitive: extra Damage on the first hit each Turn against one chosen foe | 1 | Eye of Oblivion |
| wh40krp_psychic: needs primitive: fatigue levels and a Willpower Test to take each Reaction or Concentration action | 1 | Brain Fever |
| wh40krp_psychic: needs primitive: forced repeat of the target's last action | 1 | Déjà Vu |
| wh40krp_psychic: needs primitive: immunity to Flame weapons and halved Plasma and Melta damage (40K weapon classes are not damage kinds) | 1 | Endure Flames |
| wh40krp_psychic: needs primitive: immunity to Flame weapons, halved las, plasma and melta damage, and catching fire on melee contact | 1 | Flameshroud |
| wh40krp_psychic: needs primitive: immunity to Telepathy powers by Willpower comparison, and to Fear's effects | 1 | Mask of Shadows |
| wh40krp_psychic: needs primitive: knockback (thrown Psy Rating metres on an Opposed Strength Test); an available object to throw (damage set by its weight) | 1 | Mind Over Matter |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only | 1 | In Harm’s Way |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (-20) and +30 Concealment | 1 | Chameleon |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (-30 until the end of the next Turn) | 1 | Precognitive Dodge |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (and Stealth) | 1 | Invisibility |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (and allies within 5 m x Psy Rating) | 1 | Blessed by the Emperor |
| wh40krp_psychic: needs primitive: negate a number of incoming solid-projectile hits | 1 | Catch Projectiles |
| wh40krp_psychic: needs primitive: poison (Toxic) and Fatigue immunity; the other options are environmental | 1 | Cellular Control |
| wh40krp_psychic: needs primitive: possessing a willing ally's body | 1 | My Will, Obeyed |
| wh40krp_psychic: needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K Damage less Armour minus Pen and TB; energy applies the full DR and a profile needs an attack roll); plus Felling and Corruption | 1 | Bolt of Change |
| wh40krp_psychic: needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K Damage less Armour minus Pen and TB; energy applies the full DR and a profile needs an attack roll); plus catching fire and a suffocating smoke cloud | 1 | Conflagration |
| wh40krp_psychic: needs primitive: re-rolls of failed attack and defence rolls (40K card attacks are not d100 Tests) | 1 | Precognition |
| wh40krp_psychic: needs primitive: retaliatory damage on anyone who hits the psyker (Psy Rating Energy Damage ignoring Armour and Toughness) | 1 | Fire Shield |
| wh40krp_psychic: needs primitive: retaliatory damage on anyone who hits the psyker in melee (with the Shocking quality) | 1 | Lightning Field |
| wh40krp_psychic: needs primitive: retaliatory damage when the psyker is damaged (blood spray: Agility Test or 1d10 E, Pen 5, Toxic) | 1 | Acidium Vitae |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 + Psy Rating Toughness) and Unnatural Toughness scaled by it | 1 | Life Leech |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 Intelligence each Turn) and 40K Stunned (no Actions or Reactions, +20 to hit the target) | 1 | Labyrinthine Conundrum |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 Strength, Toughness and Agility per Degree, less the target's Degrees on a Toughness Test) | 1 | Hex of Decrepitude |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (2d10 Willpower) with Fatigue and the Shocking quality on a triggered Opposed Test | 1 | Pangs of Misery |
| wh40krp_psychic: needs primitive: structure damage and an earthquake (a Hard Agility Test to stay standing) over an Extended (5) Action | 1 | Hammer of the Emperor |
| wh40krp_psychic: needs primitive: suffocation (Toughness Tests and Fatigue each Round) | 1 | Last Breath |
| wh40krp_psychic: needs primitive: suffocation (a Full Action Toughness Test each Round) | 1 | Constrict |
| wh40krp_psychic: needs primitive: sustained Strength Bonus multiplier with natural weapons | 1 | Hammerhand |
| wh40krp_psychic: needs primitive: sustained penalty the target may end with a Willpower Test each Turn | 1 | Heresy’s Price |
| wh40krp_psychic: needs primitive: sustained self-transformation (fire damage reduction, damage aura, Deadly Natural Weapons, Unnatural Toughness 3) | 1 | Molten Man |
| wh40krp_psychic: needs primitive: sustained self-transformation (fire immunity, damage aura, unarmed attacks with Pen and Power Field, +3 Toughness Bonus) | 1 | Molten Man |
| wh40krp_psychic: needs primitive: swapped appearance (the psyker and a target look like each other) | 1 | Mantle of Lies |
| wh40krp_psychic: needs primitive: the Concussive and Warp Weapon qualities on a Psychic Blast | 1 | Hellshriek |
| wh40krp_psychic: needs primitive: the Concussive quality (a Toughness Test or Stunned) on a Psychic Bolt | 1 | Psychic Shriek |
| wh40krp_psychic: needs primitive: the Crippling, Snare and Tearing qualities on a Psychic Blast (1d10+3 R in a Psy Rating radius); the row breaks at a page, its tail read from the OCR | 1 | Foul Cage |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (Malediction or Daemonic Mastery) | 1 | Daemon Wrack |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (Regeneration and Initiative for daemons in 20 m) | 1 | Black Channelling |
| wh40krp_psychic: needs primitive: the Flame quality (an Agility Test or catch fire) | 1 | Flame Breath |
| wh40krp_psychic: needs primitive: the Flame quality (an Agility Test or catch fire) on a Psychic Blast | 1 | Inferno |
| wh40krp_psychic: needs primitive: the Flame quality (an Agility Test or catch fire); a sustained aura blast each Turn | 1 | Fiery Form |
| wh40krp_psychic: needs primitive: the Frenzied state (Frenzy talent) imposed by a power (everyone in the radius) | 1 | Hatestorm |
| wh40krp_psychic: needs primitive: the Frenzied state (Frenzy talent) imposed by a power (spreading to another target per Degree) | 1 | Incite Rage |
| wh40krp_psychic: needs primitive: the Frenzied state (Frenzy talent) imposed by a power and Hatred (everyone in the radius); the row's tail is the next power's text | 1 | Maelstrom of Rage |
| wh40krp_psychic: needs primitive: the Hallucinogenic (X) quality and Disorders | 1 | Befuddling Curse |
| wh40krp_psychic: needs primitive: the Hallucinogenic Effects table | 1 | Hallucination |
| wh40krp_psychic: needs primitive: the Haywire Field (weapons jam, machines seize) | 1 | Objuration Mechanicum |
| wh40krp_psychic: needs primitive: the Heavily Damaged condition, a Free Aim and a Reaction Willpower Test that cancels a psychic power | 1 | Blessing of Magnus |
| wh40krp_psychic: needs primitive: the Incorporeal and Hover traits gained mid-fight, and Psychic Strength | 1 | Aegis of Euphedros |
| wh40krp_psychic: needs primitive: the Incorporeal trait gained mid-fight (and Psy Rating as Agility Bonus for movement) | 1 | Flicker |
| wh40krp_psychic: needs primitive: the Incorporeal trait gained mid-fight (the psyker's astral form) | 1 | My Will, Manifest |
| wh40krp_psychic: needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, answered by the target's Dodge; an energy packet cannot be dodged); knocked prone 1d5 m back on 3 Degrees | 1 | Force Bolt |
| wh40krp_psychic: needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, answered by the target's Dodge; an energy packet cannot be dodged); thrown 1d5 m and prone on 4 Degrees | 1 | Force Bolt |
| wh40krp_psychic: needs primitive: the Psychic Storm attack (one hit per Degree of Success, as full-auto fire, each dodgeable) | 1 | Force Storm |
| wh40krp_psychic: needs primitive: the Shocking quality (1d10 + Psy Rating Rending ignoring Armour and Toughness, Stun on a Toughness Test) | 1 | Death Grip |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); half Damage to another target within 3 m per Degree of Success | 1 | Frazzle |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); with Warp Weapon and a forced head hit | 1 | Psychic Scream |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); with psychic Pen 3 | 1 | Lightning Arc |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); with psychic Pen 5 on every opponent in range | 1 | Lightning Storm |
| wh40krp_psychic: needs primitive: the Spray and Flame qualities (a heavy flamer shot: cone, Agility Test to avoid, catching fire) with Pen 2 x Psy Rating | 1 | Avenger |
| wh40krp_psychic: needs primitive: the Tearing quality on the psyker's next hits | 1 | Death’s Messenger |
| wh40krp_psychic: needs primitive: the Unreliable quality on the target's weapons and a curse lasting days | 1 | Evil Eye |
| wh40krp_psychic: needs primitive: the Warp Weapon quality (ignores mundane Armour, not TB) | 1 | Hellish Blast |
| wh40krp_psychic: needs primitive: the Warp Weapon quality (ignores mundane Armour, not TB); with Shocking and rolled characteristic damage each Turn per Degree | 1 | Mindscourge |
| wh40krp_psychic: needs primitive: traits gained mid-fight (Natural Armour, Natural Weapons, Multiple Arms, Flyer...) | 1 | Flesh Mould |
| wh40krp_psychic: needs primitive: transformation of the target into another creature (a Squig, on Damage over twice its TB) | 1 | I’z Gunna Squig Ya! |
| wh40krp_psychic: needs primitive: two sustained spectral attackers that hit unless Dodged or Parried (Rending, Pen 3 x Psy Rating) and the Shock Table; the row's tail is the next power's text | 1 | Fury of the Wolf Spirits |
| wh40krp_psychic: needs primitive: vehicles and weapon jams | 1 | Machine Curse |
| wh40krp_psychic: needs primitive: weapon qualities chosen per Degree for the psyker's force weapon (Flame, Power Field, Tearing, Felling, Warp Weapon...) | 1 | Blade of Baleful Might |
| wh40krp_psychic: no combat effect in the engine vocabulary | 1 | Psychic Stench |
| wh40krp_psychic: source: no combat rule in the text (+10 to one non-combat Test) | 1 | Knack |
| wh40krp_psychic: source: no combat rule in the text (a bonus to the next Interaction Test) | 1 | Defraud |
| wh40krp_psychic: source: no combat rule in the text (a light source and an Open Flame; too unwieldy to be a weapon) | 1 | Manifest Flame |
| wh40krp_psychic: source: no combat rule in the text (a physical disguise) | 1 | Mask of Flesh |
| wh40krp_psychic: source: no combat rule in the text (a psychic beacon for navigation) | 1 | Beacon |
| wh40krp_psychic: source: no combat rule in the text (a reading that answers one question) | 1 | Personal Augury |
| wh40krp_psychic: source: no combat rule in the text (a telepathic link to talk, -30 to lie) | 1 | Common Thoughts |
| wh40krp_psychic: source: no combat rule in the text (a travel gate: Extended Action (3), kilometres of range, 12 hours' recovery) | 1 | Gate of Infinity |
| wh40krp_psychic: source: no combat rule in the text (an illusory double for Deceive Tests, it cannot fight) | 1 | Cedron’s Twin |
| wh40krp_psychic: source: no combat rule in the text (astropathic messages across the void, the row's tail is the next power's text) | 1 | Astrotelepathy |
| wh40krp_psychic: source: no combat rule in the text (astropathic messages; cannot be used during combat) | 1 | Astral Telepathy |
| wh40krp_psychic: source: no combat rule in the text (boosts another psyker's Divination powers) | 1 | Auto-séance |
| wh40krp_psychic: source: no combat rule in the text (calls a prepared hand-held item to the psyker's hand) | 1 | Call Item |
| wh40krp_psychic: source: no combat rule in the text (erases or implants memories by touch) | 1 | Alter Memories |
| wh40krp_psychic: source: no combat rule in the text (fewer Corruption Points gained) | 1 | Pass Unscathed |
| wh40krp_psychic: source: no combat rule in the text (fine manipulation at range; the row's tail is the Telekinetic Weapon power's text) | 1 | Precision Telekinesis |
| wh40krp_psychic: source: no combat rule in the text (locates a familiar object or person) | 1 | Psycholocation |
| wh40krp_psychic: source: no combat rule in the text (locates a known object or person) | 1 | Divination |
| wh40krp_psychic: source: no combat rule in the text (moves objects within 30m; no effect on living targets) | 1 | Spectral Hands |
| wh40krp_psychic: source: no combat rule in the text (projects the mind to speak with a known creature across a solar system) | 1 | Projection |
| wh40krp_psychic: source: no combat rule in the text (senses warp taint) | 1 | Detect Taint |
| wh40krp_psychic: source: no combat rule in the text (telepathic messages) | 1 | Long-range Telepathy |
| wh40krp_psychic: source: no combat rule in the text (the target forgets meeting the psyker) | 1 | Forget Me |
| wh40krp_psychic: source: no combat rule in the text (vermin arrive after 2d10 minutes and do not serve) | 1 | Call Creatures |
| wh40krp_psychic: source: no combat rule in the text (vertical movement up to Psy Rating metres) | 1 | Levitation |
| wh40krp_psychic: source: the protection is Table 6-1: Mind Ward, which is not in the row | 1 | Mind Ward |
| wh40krp_psychic: untranslated | 1 | Holocaust of Torment |
| wh40krp_talent: needs primitive: 40K critical damage (Righteous Fury rolled twice, the higher taken, on three or more Degrees) | 1 | Righteous Blow |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces); one Test fires both pistols | 1 | Gunfighter Saint |
| wh40krp_talent: needs primitive: Fate Points spent for extra Degrees on an Opposed psychic Test | 1 | Mental Maze |
| wh40krp_talent: needs primitive: Indirect weapons and scatter | 1 | Bombardier |
| wh40krp_talent: needs primitive: Only War Comrades and Orders (+1 Damage per Comrade in a Ranged Volley Order, max +3, with las weapons) | 1 | Lasgun Volley |
| wh40krp_talent: needs primitive: Only War Comrades and Orders (+5 to Volley and Close Quarters Orders) | 1 | Veteran Comrade |
| wh40krp_talent: needs primitive: Proven, Felling and Razor-Sharp weapon qualities and Elite or Master creature tiers | 1 | Honour or Death |
| wh40krp_talent: needs primitive: Pushing psychic powers and Psychic Phenomena (+1 Psy Rating when Pushing) | 1 | Child of the Warp |
| wh40krp_talent: needs primitive: a Focus Power Test bonus from a slain sacrificial victim (+5 per Degree of a Forbidden Lore Test) and Psychic Phenomena and Perils of the Warp burst through the victim | 1 | Sacrifice |
| wh40krp_talent: needs primitive: a Power Roll modifier from a talent (power rows read only Psy Rating and Willpower Bonus) (+1 per selection; read from the OCR) | 1 | Power Well |
| wh40krp_talent: needs primitive: a Power Roll modifier from a talent (power rows read only Psy Rating and Willpower Bonus) (+2 for one Discipline) | 1 | Discipline Focus |
| wh40krp_talent: needs primitive: a Power Roll modifier from a talent (power rows read only Psy Rating and Willpower Bonus) (Willpower Bonus added per 2 Damage self-inflicted; read from the OCR) | 1 | Corpus Conversion |
| wh40krp_talent: needs primitive: a Willpower Test to ignore a psychic power aimed at the character (an Infamy Point spent; Frenzy on a failure) | 1 | Blood God’s Contempt |
| wh40krp_talent: needs primitive: a per-casting Psy Rating bonus (+1 for a Half Action longer Focus Power Test), Psychic Phenomena and Perils of the Warp; row truncated, read from the OCR | 1 | Blasphemous Incantation |
| wh40krp_talent: needs primitive: a re-roll of a failed arcana for 1d5 self-Damage, -20 to resist disease and poison and +1d10 from Toxic hits | 1 | Fuelled by Flesh |
| wh40krp_talent: needs primitive: a temporary Psy Rating with chosen powers (Psy Rating 4 for 10 Rounds; an automatic Wound per 9 rolled) | 1 | Power of the Warp |
| wh40krp_talent: needs primitive: a warded area that strips the Daemonic trait from a chosen daemon and bars it (Very Hard Willpower Test to cross) | 1 | Rite of Banishment |
| wh40krp_talent: needs primitive: a weapon range modifier (melta range + 2 x Ballistic Skill Bonus metres) | 1 | Melta Weapon Expertise |
| wh40krp_talent: needs primitive: a weapon striking its own wielder (Eviscerator self-hits) | 1 | Chain Weapon Expert |
| wh40krp_talent: needs primitive: an attack and damage bonus against daemons (+10 Weapon Skill and +2 melee Damage, read from the OCR; 40K cards carry no daemon type) | 1 | Slayer of Daemons |
| wh40krp_talent: needs primitive: an attack modifier against one declared enemy (+10 Weapon Skill) and effects on allies | 1 | Transcendent Hate |
| wh40krp_talent: needs primitive: automatic fire (semi- and full-auto extra hits allocated within 5m) | 1 | Storm of Iron |
| wh40krp_talent: needs primitive: bonus Degrees on a Focus Power Test paid with Toughness Damage and Corruption | 1 | Corpus Conversion |
| wh40krp_talent: needs primitive: characteristic changes that re-derive the card (S and T +10 change damage and DR) and the Machine (7) trait | 1 | Exemplar of Metal |
| wh40krp_talent: needs primitive: control of an enemy's actions (commands a Machine creature of Intelligence 20 or less on an Opposed Tech-Use Test) | 1 | Subversive Programming |
| wh40krp_talent: needs primitive: degrees-of-success riders (+1 Damage per two extra Degrees with las weapons) | 1 | Las Weapon Mastery |
| wh40krp_talent: needs primitive: degrees-of-success riders (+2 Degrees in a one-on-one melee) | 1 | Duelist |
| wh40krp_talent: needs primitive: degrees-of-success riders (+2 Penetration per two extra Degrees with melta weapons) | 1 | Melta Weapon Mastery |
| wh40krp_talent: needs primitive: degrees-of-success riders (-5 to the target's Dodge per extra Degree with las weapons) | 1 | Las Weapon Expertise |
| wh40krp_talent: needs primitive: degrees-of-success riders (one extra Degree on semi- or full-auto Bolt fire without a Move Action) | 1 | Bolter Drill |
| wh40krp_talent: needs primitive: degrees-of-success riders (one extra Degree on semi- or full-auto Las fire without a Move Action) | 1 | Lasgun Barrage |
| wh40krp_talent: needs primitive: effects on allies (extends Hatred's +10 Weapon Skill against the hated group to allies on a Charm Test) | 1 | Litany of Hate |
| wh40krp_talent: needs primitive: frenzy (characteristic swings, immunity to fear, pinning and stun, forced melee), charge bonus, and an extra attack by Reaction on All-Out Attack hits | 1 | Berserker |
| wh40krp_talent: needs primitive: ganging up (the outnumbering bonus in melee) (allies take none of its penalties for a Round; +10 to armsmen in a boarding action) | 1 | Master & Commander |
| wh40krp_talent: needs primitive: minions who take hits for the character (an Agility Test within Agility Bonus metres) | 1 | Unholy Devotion |
| wh40krp_talent: needs primitive: re-roll of the attacker's own missed attack, a second Parry Reaction, a riposte after a Parry, ganging up and a free move after attacking | 1 | Blade Dancer |
| wh40krp_talent: needs primitive: retaliatory damage on a psyker who targets this character (the psyker's Willpower Test or 1d10 + Willpower Bonus Damage); plus +10 to resist psychic effects and re-rolls against mind powers | 1 | Mental Aegis |
| wh40krp_talent: needs primitive: retaliatory damage on a psyker who targets this character (the psyker's Willpower Test or 1d10 + Willpower Bonus Damage); the row is the summary line, the effect read from the OCR of the book page | 1 | Mental Fortress |
| wh40krp_talent: needs primitive: talent grants chosen by career (each granted talent is its own row; the Imperial Psyker gains one Wound) | 1 | Sicarius Tutoring |
| wh40krp_talent: needs primitive: talent grants chosen by cult type (skills, +5 Fellowship and talents such as Hardy or Frenzy, each its own row) | 1 | Cult Briefing |
| wh40krp_talent: needs primitive: the Aim action (a Free Aim once per encounter with the chosen group; the row's text continues in the Modify Payload row) | 1 | Ranged Weapon Expert |
| wh40krp_talent: needs primitive: the Blast and Smoke qualities (a Tech-Use Test raises a prepared grenade's Damage and Blast); the row's tail is Ranged Weapon Expert's text | 1 | Modify Payload |
| wh40krp_talent: needs primitive: the Blood Loss condition and First Aid | 1 | Swift Suture |
| wh40krp_talent: needs primitive: the Maximal quality (a fire mode adding Damage, Penetration and Blast) | 1 | Plasma Weapon Mastery |
| wh40krp_talent: needs primitive: the Overheats quality (overheats only on 96+ or a Jam) | 1 | Plasma Weapon Expertise |
| wh40krp_talent: needs primitive: the Proven (X) quality (X = half Ballistic Skill Bonus) | 1 | Solid Projectile Weapon Mastery |
| wh40krp_talent: needs primitive: the Shocking quality (cybernetic-limb attacks gain it for Intelligence Bonus Rounds on a Tech-Use Test) | 1 | Rite of Static Overload |
| wh40krp_talent: needs primitive: vehicle targets (BS Bonus added to Penetration against vehicles only) | 1 | Tank Hunter |
| wh40krp_talent: needs primitive: vehicles (bike Dodge without the size penalty, 180-degree turns) | 1 | Born in the Saddle |
| wh40krp_talent: needs primitive: weapon jams (the talent makes Flame weapons Reliable) | 1 | Flame Weapon Expert |
| wh40krp_talent: needs primitive: weapon jams (un-jams by touch, or Intelligence Bonus weapons in 10m on a Test); the rest are out-of-fight Tech-Use, Inquiry and Lore bonuses | 1 | Machine Spirit Empathy |
| wh40krp_talent: needs primitive: weapon jams and reloading (clearing a jam also reloads and loses one Round, not the clip) | 1 | Solid Projectile Weapon Expertise |
| wh40krp_talent: needs primitive: weapon parry modifier (the improvised-weapon profile is Unbalanced) | 1 | Creative Killer |
| wh40krp_talent: no combat effect: Arcana cast without words or gestures at +2 Threshold (no silence or binding in the engine to cast through), the row's tail is the Mask of Flesh arcana | 1 | Sublime Arts |
| wh40krp_talent: no combat effect: Social Conflict (Willpower sapped in a debate) | 1 | Demagogue |
| wh40krp_talent: no combat effect: divination (a Lore Test once per session) | 1 | Emperor's Tarot |
| wh40krp_talent: no combat effect: grav-chute landing Test and falling distance | 1 | Drop Trooper |
| wh40krp_talent: no combat effect: investigation and Inquiry test bonus | 1 | Whispers |
| wh40krp_talent: no combat effect: natural healing rate | 1 | Hardy |
| wh40krp_talent: no combat effect: resistance to drugs and alcohol | 1 | Decadence |
| wh40krp_talent: no combat effect: social test modifiers and Insanity bookkeeping | 1 | Cold Soul |
| wh40krp_talent: no combat effect: starship gunnery (+10 Ballistic Skill to fire a starship's guns; no starship combat in the engine) | 1 | Void Tactician |
| wh40krp_talent: no combat effect: stealth Test penalties of power armour removed | 1 | Guerilla Training |
| wh40krp_talent: no combat effect: the Navigator gene (Navigator Powers are their own rows) | 1 | Navigator |
| wh40krp_talent: no engine effect: weapon proficiency (Astartes weapons; the row's heal clause is the next table line, Autosanguine) | 1 | Astartes Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (Flame weapons) | 1 | Flame Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (every group but Exotic) | 1 | Legion Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (lends a Weapon Training talent on a Command Test) | 1 | Drill Instruction |
| wh40krp_talent: no engine effect: weapon proficiency (one Basic weapon group) | 1 | Basic Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (one Heavy weapon group) | 1 | Heavy Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (pistol groups) | 1 | Pistol Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (thrown weapons) | 1 | Thrown Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (untrained weapons at -10 instead of -20; row text truncated, read from the OCR of the book page) | 1 | Arms Master |
| wh40krp_talent: source: no combat rule in the text (lifts or calls unsecured metal objects; cannot attack with them) | 1 | Call of Iron |
| wh40krp_weapon: needs primitive: alternate fire mode (Maximal) | 1 | Plasma Pistol |
| wh40krp_weapon: needs primitive: ignore mundane armour (Warp Weapon) | 1 | Fang Dagger |
| wh40krp_weapon: needs primitive: machine disruption field (Haywire) | 1 | Haywire Rifle |
| wh40krp_weapon: needs primitive: minimum damage die (Proven (4)) and the Gauss quality | 1 | Heavy Gauss Cannon |
| wh40krp_weapon: needs primitive: variable damage multiplier (Unstable) | 1 | Morgauth Burn Caster |
| wh40krp_weapon: source: weapon quality 1 5 n a | 1 | Laspistol |
| wh40krp_weapon: source: weapon quality 1 6kg 200 | 1 | Fate Bringer |
| wh40krp_weapon: source: weapon quality 10kg 2 | 1 | Nomad |
| wh40krp_weapon: source: weapon quality 2 5kg 200 | 1 | Carnodon |
| wh40krp_weapon: source: weapon quality 24 2full | 1 | Shotcannon |
| wh40krp_weapon: source: weapon quality 8 5kg 100 | 1 | Armageddon |
| wh40krp_weapon: source: weapon quality ast | 1 | Plasma Cannon |
| wh40krp_weapon: source: weapon quality flexible shocking | 1 | Electro-Flail |
| wh40krp_weapon: source: weapon quality gauss | 1 | Gauss Cannon |
| wh40krp_weapon: source: weapon quality haywire | 1 | Static Repeater |
| wh40krp_weapon: source: weapon quality living weapon | 1 | Snappa Gun |
| wh40krp_weapon: source: weapon quality n a | 1 | Hellstrike Missiles |
| wh40krp_weapon: source: weapon quality null | 1 | Sceptre of a Thousand Moons |
| wh40krp_weapon: source: weapon quality reliable 40kg | 1 | Heavy Stubber M34 Autocannon |
| wh40krp_weapon: source: weapon quality rld 5 | 1 | Ryza-pattern Plasma Gun |
| wh40krp_weapon: source: weapon quality shock | 1 | Toxic Shock Blaster |
| wh40krp_weapon: source: weapon quality smoke | 1 | Blind Grenade |
| wh40krp_weapon: source: weapon quality varies with loaded toxins | 1 | Æthéme Blade |
