# Codex 3.5 subsystems: powers, maneuvers, mysteries, utterances, soulmelds, vestiges

`scripts/importers/codex_dnd35_subsystems.py` turns Codex rows of the six 3.5
subsystem families into engine rules. Each row was translated by hand from its
Codex text into the rule vocabulary of `scripts/abilities.py`
(`scripts/importers/codex_dnd35_subsystems_lib/`, one module per family). A row
counts as converted only when its rule, compiled at fixture parameters onto the
hobgoblin warrior control, passes `abilities.validate`. Every other row records
the first engine primitive its text needs, as a gap; no new primitive was
added.

The Codex text is private and is not in the repository. The committed table
(`scripts/importers/data/codex_dnd35_subsystems/`) holds only the engine rule,
its parameter names, what the translation leaves out, and the sha256 of the
row's full text. `--export PATH` refuses the table when any row's text has
changed; `--build --export PATH` regenerates it.

Rows the PRC8 converters already run (`prc8_tob`, `prc8_psionics`,
`prc8_othersystems`, and the hand `transcribed` maneuver adapters) stay with
them: `codex_converted` answers False for those rows.

## Counts

Rows of edition 3.5 in each family, rows converted before this converter (the
PRC8 converters and the hand adapters), and after.

| Family | Rows | Before | After |
|---|---:|---:|---:|
| power | 409 | 22 | 71 |
| maneuver | 208 | 31 | 93 |
| mystery | 69 | 2 | 8 |
| utterance | 65 | 5 | 8 |
| soulmeld | 89 | 5 | 13 |
| vestige | 32 | 0 | 9 |

## Parameters

A rule is a template over the sheet's numbers: `level` (manifester, initiator,
caster, truenamer, meldshaper or binder level), `key` (the casting ability
modifier), `attack` / `ranged` (melee and ranged touch or weapon attack
bonus), the weapon (`dice`, `bonus`, `critical`, `multiplier`), ability
modifiers (`str`, `dex`, `con`), `essentia`, `truespeak`, `sense_motive`,
`jump`. `compile_entry(family, name, **params)` returns `(rule, receipt,
casting)`; a vestige returns one rule per granted ability it can run. A rule
that provokes (powers, mysteries, utterances) needs `concentration`, and its
casting record carries the row's level. `pool=` renames the cost pool (power
points default to `pp`, mysteries to `mystery`).

Conventions taken from the subsystem rules: a power's save DC is 10 + power
level + key, and the electricity choice of an energy power adds +2 to DC and
to the manifester level check; a mystery's DC is 10 + mystery level + key; an
utterance spoken on yourself needs a Truespeak check against 15 + 2 x CR
(CR taken as the truenamer level) and is not spoken again while it lasts; a
vestige ability's DC is 10 + 1/2 binder level + key, and "cannot do so again
for 5 rounds" is a 5-round cooldown; a soulmeld translates its shaped benefit
and essentia scaling (chakra binds are listed as left out).

## Fights

Every converted row fights as `codex-<name>` on the hobgoblin warrior control
at fixture parameters (`python fight.py --list` shows them):

```
python fight.py codex-mountain-hammer hobgoblin
python fight.py codex-energy-bolt hobgoblin
python fight.py codex-killing-shadows hobgoblin
python fight.py codex-strike-of-might hobgoblin
python fight.py codex-lightning-gauntlets hobgoblin
python fight.py codex-amon hobgoblin
python fight.py codex-focalor evoker
```

## Wiring into the sheet registry (#225)

When #225 (`SHEET_KEYS` in `scripts/importers/__init__.py`) merges, add:

```python
def _codex(family):
    def compile_(spec):
        params = {k: v for k, v in spec.items() if k not in ("name", "family")}
        return codex_dnd35_subsystems.compile_entry(family or spec["family"], spec["name"], **params)
    return compile_

"codex_power": (_codex("power"), set(), True),
"codex_maneuver": (_codex("maneuver"), set(), True),
"codex_subsystem": (_codex(None), {"family"}, True),
```

## Coverage

<!-- generated: python scripts/importers/codex_dnd35_subsystems.py --markdown -->
| Family | Converted | Gap recorded |
|---|---:|---:|
| power | 54 | 326 |
| maneuver | 72 | 102 |
| mystery | 8 | 58 |
| utterance | 3 | 53 |
| soulmeld | 9 | 56 |
| vestige | 9 | 20 |

| Gap | Rows |
|---|---:|
| needs primitive: movement or position in the turn (charge path, move, step, teleport) | 39 |
| needs primitive: utility effect with no combat mechanic in the engine | 26 |
| needs primitive: divination or information | 25 |
| needs primitive: lasting natural attack or weapon enchantment | 25 |
| needs primitive: skill, utility or out-of-combat benefit | 22 |
| needs primitive: allies (the effect only helps or targets allies) | 17 |
| needs primitive: power points, psionic focus or powers of the target | 16 |
| needs primitive: senses, climbing or non-combat movement | 15 |
| source: the text defers to another spell's text | 13 |
| needs primitive: charm, compulsion or mind control | 12 |
| needs primitive: created or summoned creature | 11 |
| needs primitive: trigger on an event the engine has no window for | 11 |
| needs primitive: altering, copying or dispelling other spells | 10 |
| needs primitive: bonus conditioned on the opponent (alignment, size, footing, creature type) | 10 |
| needs primitive: instant death, petrification or banishment | 10 |
| needs primitive: negative levels | 10 |
| needs primitive: bull rush, overrun, grapple or sunder | 9 |
| needs primitive: boost that adds damage or effects to later attacks this turn | 8 |
| needs primitive: energy resistance or immunity as an effect | 8 |
| needs primitive: reroll or fixed result for attacks and checks | 7 |
| source: the row's text is incomplete for the mechanic | 7 |
| needs primitive: healing that repeats each round | 6 |
| needs primitive: object or item effects | 5 |
| needs primitive: confusion | 4 |
| needs primitive: incorporeal or total concealment | 4 |
| needs primitive: nonlethal damage | 4 |
| needs primitive: poison coating discharged by the next hit | 4 |
| needs primitive: redirect an attack to another creature | 4 |
| needs primitive: save bonus against one kind of effect | 4 |
| needs primitive: temporary damage reduction | 4 |
| needs primitive: a check against the target's AC | 3 |
| needs primitive: ability score change | 3 |
| needs primitive: grant spell or power resistance | 3 |
| needs primitive: knocked prone on a failed save | 3 |
| needs primitive: one saving throw gating several modifiers | 3 |
| needs primitive: shared damage and healing link | 3 |
| needs card: astral construct (the summon op needs the created creature's card) | 2 |
| needs card: shadow elemental (the summon op needs the summoned creature's card) | 2 |
| needs primitive: area of continuing damage (walls, zones) | 2 |
| needs primitive: curing ability damage | 2 |
| needs primitive: fear (frightened, panicked, fleeing) | 2 |
| needs primitive: initiative change | 2 |
| needs primitive: losing one kind of action (standard, move, full attack, AoO) | 2 |
| needs primitive: reach or size change | 2 |
| needs primitive: removing conditions or ongoing effects | 2 |
| needs primitive: size change | 2 |
| needs primitive: target cannot be attacked (sanctuary-style ward) | 2 |
| needs primitive: temporary hit points | 2 |
| needs primitive: terrain, cover or area control | 2 |
| needs primitive: touch attack without hit point damage (ability damage only) | 2 |
| needs primitive: transfer damage to the target (up to the damage taken, healed by the same amount, Will half) | 2 |
| needs primitive: unlimited no-action retaliation damage when struck in melee (free hurt-window effects need a limit) | 2 |
| needs card: ectoplasmic swarm (the summon op needs the swarm's card, it attacks every creature in its area) | 1 |
| needs card: elemental steward (the summon op needs the summoned creature's card) | 1 |
| needs primitive: +/- 5 damage dice on another creature's energy effect (immediate action) | 1 |
| needs primitive: AC bonus against creatures larger than you (size condition); the +2 on Strength checks alone would drop it | 1 |
| needs primitive: DR bypass (damage reduction 10/adamantine for 1 round when the attack hits; the DR-bypass ruling is pending) | 1 |
| needs primitive: DR bypass (damage reduction 20/adamantine for 1 round when the attack hits; the DR-bypass ruling is pending) | 1 |
| needs primitive: DR bypass (damage reduction 5/adamantine for 1 round when the attack hits; the DR-bypass ruling is pending) | 1 |
| needs primitive: Hit Dice limit on the target (as daze: a humanoid of 4 HD or less is dazed 1 round, Will negates) | 1 |
| needs primitive: Hit Dice-limited compulsion to act as disabled (4 HD total, broken by a standard action or damage, Will negates) | 1 |
| needs primitive: a Spellcraft check to cast spells in an area | 1 |
| needs primitive: a charge held on the weapon until the next successful attack, which then deals dissolving touch's 4d6 acid | 1 |
| needs primitive: a compulsion to attack oneself (an automatic critical hit with its own weapon, Will negates) | 1 |
| needs primitive: a conjured suit of armor or shield of a chosen kind, donned for the duration | 1 |
| needs primitive: a conjured weapon of a chosen kind, counted as magic against damage reduction (the DR-bypass ruling is pending) | 1 |
| needs primitive: a created claw that grapples (touch +12, grapple 17 + Int, 3d6 energy each round) | 1 |
| needs primitive: a duplicate of the manifester as a created creature | 1 |
| needs primitive: a lasting retort field (once per round, after the first successful attack against the manifester, a free 4d6 energy ranged touch attack at its source) | 1 |
| needs primitive: a modifier applied to every creature in a burst on one failed save (cocooned and helpless for 1 hour/level, Reflex negates) | 1 |
| needs primitive: a moving ectoplasmic area (1 point per two manifester levels each round, vision 5 ft., Concentration DC 15 + level to manifest inside) | 1 |
| needs primitive: a natural bite attack granted for 1 min./level (1d8 for a Medium creature, extra 1d8 per 5 psychic warrior levels) | 1 |
| needs primitive: a new saving throw at +2 against a compulsion or charm already affecting the subject | 1 |
| needs primitive: a power stored in a weapon and manifested from it later without cost | 1 |
| needs primitive: a sense granted by an effect (blindsense 30 ft.); the +5 insight Listen bonus alone would drop the stance's main effect | 1 |
| needs primitive: a sense granted by an effect (scent) | 1 |
| needs primitive: a stored companion power brought into effect by a stated trigger | 1 |
| needs primitive: a thrown weapon that returns to the thrower's hand at once, usable again the same turn (Will negates for an attended object) | 1 |
| needs primitive: a triggered glyph (trap) laid over 10 minutes (as glyph of warding) | 1 |
| needs primitive: a wall of energy (2d6 within 10 ft. and 1d6 to 20 ft. of one side each round, 2d6 + level to those passing through) | 1 |
| needs primitive: ability damage siphoned to the attacker as an enhancement bonus | 1 |
| needs primitive: ability score change (+4 enhancement bonus to one chosen ability score for 1 min./level) | 1 |
| needs primitive: acting out of initiative order (the manifester takes its round's actions at once, as an immediate action) | 1 |
| needs primitive: allies (good creatures gain one smite, +2 AC and saves against evil, and nauseate evil attackers) | 1 |
| needs primitive: altitude sickness (+4 competence bonus on saves against it) | 1 |
| needs primitive: an animated nonmagical fire that moves as a creature and deals damage per round by its size, and the DC 25 Reflex save to put out a controlled fire | 1 |
| needs primitive: an animated object under the manifester's control (slam 1d6 + Int, attack = base attack + Int) | 1 |
| needs primitive: an area that knocks creatures prone on a failed Reflex save each round (as grease) | 1 |
| needs primitive: an aura with one Will save gating -2 on attack rolls, saves, checks and weapon damage, plus damage to good creatures only and +2 AC and saves against good creatures | 1 |
| needs primitive: an ethereal scrying sensor creature (AC 14 + Dexterity modifier, destroyed by 10 points of damage) | 1 |
| needs primitive: animated plants as created creatures (as animate plants) | 1 |
| needs primitive: area illumination level (each 25% less light gives +1 circumstance bonus on Hide checks in the area; more light can dazzle light-sensitive creatures) | 1 |
| needs primitive: attack and damage bonus against creatures larger than you (size condition) | 1 |
| needs primitive: attack chain that stops at the first miss | 1 |
| needs primitive: attacks of opportunity on any movement, including a 5-foot step | 1 |
| needs primitive: aura that penalizes nearby enemies | 1 |
| needs primitive: banishing extraplanar creatures (as banishment, Will negates) | 1 |
| needs primitive: barring teleportation and extradimensional travel (as dimensional anchor, ray) | 1 |
| needs primitive: bonuses against traps (+4 insight on Reflex saves and AC against traps) | 1 |
| needs primitive: borrowing another creature's psionic feats | 1 |
| needs primitive: cannot be killed by hit point loss | 1 |
| needs primitive: charm (as charm person, Will negates) | 1 |
| needs primitive: climb speed on stone and earth at base speed, attacking and keeping the Dexterity bonus to Armor Class while climbing | 1 |
| needs primitive: command (a one-word compulsion on a living creature within 30 ft., Will negates; suggestion from binder level 14), once per 5 rounds; and ability damage healing of 1 point per round | 1 |
| needs primitive: command (a one-word compulsion; Will negates) or a 1-round daze limited to undead and constructs, one version per casting | 1 |
| needs primitive: compelled to move away for 1d4 rounds (cone, Will negates) | 1 |
| needs primitive: conditional bonuses (+10 Bluff only against Sense Motive to discern intent, +4 on saves only against mind-reading powers) | 1 |
| needs primitive: control water or control winds (the text defers to those spells) | 1 |
| needs primitive: controlling a creature's body (the manifester moves it, holds it helpless or attacks with it, Fortitude negates) | 1 |
| needs primitive: counters without an immediate action | 1 |
| needs primitive: cover or pushing buffer | 1 |
| needs primitive: created ammunition (2d4 bolts, arrows or bullets with +1 enhancement on attack and damage rolls with them) | 1 |
| needs primitive: created creature (astral construct) bonuses on dispel checks and against dismiss ectoplasm | 1 |
| needs primitive: creating a permanent nonmagical item | 1 |
| needs primitive: creature template | 1 |
| needs primitive: critical-hit trigger or immunity | 1 |
| needs primitive: d20 table choosing the ability damage and its special effect; halving rolled ability damage | 1 |
| needs primitive: damage conditioned on the target's remaining hit points | 1 |
| needs primitive: damage over time on every creature in an area | 1 |
| needs primitive: damage reduction 10/psionics (the DR-bypass ruling is pending), immunity to poison and critical hits, no physical attacks, 20 ft. perfect flight | 1 |
| needs primitive: darkvision granted by an effect | 1 |
| needs primitive: deleting 1d4 powers from a psionic creature's repertoire (Fortitude negates) | 1 |
| needs primitive: detecting undead and negative energy auras by rounds of study | 1 |
| needs primitive: difficult terrain as an effect | 1 |
| needs primitive: disarm | 1 |
| needs primitive: disarm as an on-hit rider | 1 |
| needs primitive: dismissing ectoplasmic creatures and effects, and an ectoplasmic reserve (+1 manifester level to the next metacreativity power) | 1 |
| needs primitive: dismissing ectoplasmic creatures, objects and effects (Will negates) | 1 |
| needs primitive: dispel | 1 |
| needs primitive: dispel (+5 to the DC of dispel checks against the subject's effects) | 1 |
| needs primitive: divination by rounds of study (auras), whose third round dazes the manifester for 1 round and ends the power when a creature seen has 5 or more Hit Dice more | 1 |
| needs primitive: divination of a location's past events by concentration | 1 |
| needs primitive: domination (as dominate person, Will negates) | 1 |
| needs primitive: duplicate a chosen power up to a level cap, or a chosen effect of that power level (a creature's next attack automatically hits, or -8 on its next saving throw) | 1 |
| needs primitive: duplicate a chosen power up to a level cap, or one of a list of wish-like effects | 1 |
| needs primitive: earthquake terrain effects (as earthquake) | 1 |
| needs primitive: end named conditions on a touched creature (ability damage, blinded, confused, dazed, dazzled, deafened, diseased, exhausted, fatigued, immobilized, nauseated, sickened, stunned, poisoned) | 1 |
| needs primitive: ending invisibility on every creature in a burst (Reflex negates) | 1 |
| needs primitive: energy absorption pool (cold, 12 points per caster level) and an extra 1d6 cold on the subject's melee attacks | 1 |
| needs primitive: energy resistance as an effect | 1 |
| needs primitive: energy resistance as an effect (resist 10 acid, cold, electricity, fire and sonic, 20 at 9th and 30 at 13th manifester level) | 1 |
| needs primitive: energy resistance as an effect (resist 10 against one chosen energy type) | 1 |
| needs primitive: energy resistance as an effect, storing the damage resisted for later rays of that damage | 1 |
| needs primitive: energy resistance or immunity as an effect (cold 15; evasion and seeing in darkness ride with it) | 1 |
| needs primitive: environmental hazard damage (the manifester takes half of any environment's per-round damage dice, such as lava) | 1 |
| needs primitive: escaping death by discorporating (Will save DC 5 + damage when reduced to 0 hit points) | 1 |
| needs primitive: ethereal state (as ethereal jaunt) | 1 |
| needs primitive: ethereal state for the manifester and linked creatures (as etherealness) | 1 |
| needs primitive: evasion on one Reflex save as an immediate action | 1 |
| needs primitive: exploding damage dice | 1 |
| needs primitive: extra action or feat granted for a turn | 1 |
| needs primitive: extra turn | 1 |
| needs primitive: extradimensional refuge (occupants hidden and beyond powers and area effects that do not cross planes) | 1 |
| needs primitive: falling damage (taken as if the fall were 10 ft. shorter) | 1 |
| needs primitive: falsified sense of one creature (a distracted manifester makes Concentration checks as if grappled or pinned) | 1 |
| needs primitive: fast healing as an effect | 1 |
| needs primitive: flat-footed (lose Dex to AC) as an effect | 1 |
| needs primitive: food and water needs (the row also carries a sidebar fragment about gaze attack immunity from another power) | 1 |
| needs primitive: forcing a creature onto the Ethereal Plane (Will negates) | 1 |
| needs primitive: forcing a creature to repeat its previous turn's actions (Will negates) | 1 |
| needs primitive: fortification (chance to negate critical hits) | 1 |
| needs primitive: freedom of movement (as the spell: grapple escape and immunity to movement impediments) | 1 |
| needs primitive: fusing two creatures into one | 1 |
| needs primitive: ghost touch projectiles (force missiles that strike incorporeal creatures) | 1 |
| needs primitive: granting power points to another psionic creature | 1 |
| needs primitive: halve damage from powers | 1 |
| needs primitive: halving rolled ability damage (1d8 Dexterity, Fortitude half) with a halved speed penalty | 1 |
| needs primitive: halving rolled ability damage (Will half) | 1 |
| needs primitive: heal spell (full heal and conditions) | 1 |
| needs primitive: healing ability damage (2 points to one ability score) | 1 |
| needs primitive: healing an ally by touch while taking half the amount as damage | 1 |
| needs primitive: healing half the base damage of each claw hit on a living creature | 1 |
| needs primitive: hurled objects with weight-based damage | 1 |
| needs primitive: ignore concealment (not invisibility) of creatures within 30 ft. for 1 round | 1 |
| needs primitive: immediate-action shield bash that makes the target's next attack miss | 1 |
| needs primitive: immobilized condition (Tome of Magic p.140) from an area save | 1 |
| needs primitive: immunities as an effect | 1 |
| needs primitive: immunity to critical hits as an effect | 1 |
| needs primitive: implanted attraction compulsion outside combat (+4 on interaction checks with the subject, Will negates) | 1 |
| needs primitive: implanted aversion compulsion (the subject avoids a chosen creature, object or action, -2 on attack rolls and checks when forced into it, Will negates) | 1 |
| needs primitive: imprisonment that blocks line of effect, with a save each round to escape (1d6 cold each round, 1d4 Con damage on a failed escape) | 1 |
| needs primitive: imprisonment that blocks line of effect, with a save each round to escape (3d6 cold each round, a negative level on a failed escape) | 1 |
| needs primitive: instant death (Will negates) and control of the risen creature | 1 |
| needs primitive: instant death by Hit Dice limit (11 HD or less dies on a failed Fortitude save, otherwise 7d6 damage) | 1 |
| needs primitive: invisible and undetectable to each of several creatures after its failed save | 1 |
| needs primitive: invisible and undetectable to one creature after its failed save (new save on obvious actions, ends on attacking it) | 1 |
| needs primitive: invulnerability | 1 |
| needs primitive: keen threat range (19-20) on an existing claw attack | 1 |
| needs primitive: land speed modifier (+10 ft. enhancement bonus for 1 round, swift action) | 1 |
| needs primitive: language comprehension (as tongues; not with creatures immune to mind-affecting powers) | 1 |
| needs primitive: lasting energy rider on an existing claw attack (+1d6 cold, electricity or fire, more on a critical hit) | 1 |
| needs primitive: minimize the variable numbers of the next power or spell that affects you | 1 |
| needs primitive: miss chance on the target's own attacks | 1 |
| needs primitive: miss chance on the target's own attacks (concealment against adjacent foes, total concealment beyond 5 ft.), or deafened, or lost scent and tremorsense, or a DC 5 Balance check each round against falling prone; one sense per manifestation (Fortitude negates) | 1 |
| needs primitive: negating one attack of opportunity provoked by the manifester's movement | 1 |
| needs primitive: nonlethal damage and one Will save gating both 3d6 nonlethal damage and dazed for 1d4 rounds | 1 |
| needs primitive: nonlethal damage conversion of one weapon's damage | 1 |
| needs primitive: null psionics field limited to one energy descriptor | 1 |
| needs primitive: object hardness and hit points change (hardness +/-5, 3 hp per inch per point gained, 2 lost) | 1 |
| needs primitive: one damage roll split across two energy types | 1 |
| needs primitive: one saving throw gating several modifiers (-4 on Listen, Spot, Search and Sense Motive checks, Will negates) | 1 |
| needs primitive: one saving throw gating several modifiers (-4 on attacks, saves and checks, and total concealment from the subject) | 1 |
| needs primitive: one saving throw gating several modifiers on each creature in an area (shaken: -2 attack rolls, saves and checks, Will negates) | 1 |
| needs primitive: one target per level in a spread | 1 |
| needs primitive: permanent crystallization (as petrification, Fortitude negates) | 1 |
| needs primitive: petrification on a weapon hit (Fortitude negates, flesh creatures only) | 1 |
| needs primitive: petrifying gaze (one creature per round, Fortitude negates, averting eyes gives concealment) | 1 |
| needs primitive: plane shift (escape, or banish a touched creature) | 1 |
| needs primitive: provoking attacks of opportunity from every threatening foe on a failed save | 1 |
| needs primitive: raising other manifesters' power point costs by 4 in an area (Will negates each manifestation) and psi-like abilities as full-round actions | 1 |
| needs primitive: ranged attacks that provoke no attacks of opportunity (swift action, 1 round, +1 round per extra power point) | 1 |
| needs primitive: reading surface thoughts (Will negates); the manifester is stunned 1 round and the power ends on reading an Intelligence 26+ mind | 1 |
| needs primitive: redirect another creature's teleportation destination (Will negates, power resistance applies) | 1 |
| needs primitive: removing a creature's cerebral function (helpless and senseless, death in 1d4 days, Fortitude negates) | 1 |
| needs primitive: restoring a severed limb or head (no hit point or condition effect stated) | 1 |
| needs primitive: retaliation damage on each melee hit taken (equal to the damage dealt, at most 5, ignoring damage reduction) | 1 |
| needs primitive: roll two d20 for one attack and choose (the lower adds 1d6 cold) | 1 |
| needs primitive: save DC equal to a check result | 1 |
| needs primitive: scent (detect creatures within 30 ft. by smell, pinpoint one within 5 ft.) | 1 |
| needs primitive: see invisibility (sees invisible and ethereal creatures) | 1 |
| needs primitive: see invisibility and darkvision granted by an effect | 1 |
| needs primitive: shapeable area of 5-ft. squares (the engine's persistent area is a radius) | 1 |
| needs primitive: shared damage and healing link (creatures in a 20-ft. emanation take all damage the manifester takes and share its penalties, not its healing, Fortitude negates) | 1 |
| needs primitive: shared damage and healing link between two creatures (Will negates) | 1 |
| needs primitive: shared senses with a willing creature (the manifester loses its Dexterity bonus to AC while sensing through it) | 1 |
| needs primitive: size change (one size larger: +2 Str, -2 Dex, -1 size penalty on attack rolls and AC, larger weapon damage and reach) | 1 |
| needs primitive: size change (one size smaller: +2 Dex, -2 Str, +1 size bonus on attack rolls and AC, smaller weapon damage and reach) | 1 |
| needs primitive: slaying a dying creature by touch for temporary hit points, +2 Strength and +1 caster level (as death knell) | 1 |
| needs primitive: speed halved (Reflex negates) | 1 |
| needs primitive: speed set by an effect (20 ft.) and ignoring terrain within 5 ft. of the ground | 1 |
| needs primitive: spell resistance granted as an effect | 1 |
| needs primitive: stabilizing a dying creature at range | 1 |
| needs primitive: stance adding typed damage dice to attacks | 1 |
| needs primitive: stance granting sneak attack dice | 1 |
| needs primitive: stasis substance on objects (1 damage per round to living flesh in partial contact, from 10 rounds after contact) | 1 |
| needs primitive: suffocation (a standard action each round to breathe, else a Fortitude save each round against falling to 0 then -1 hit points, Will negates) | 1 |
| needs primitive: suspended-animation trance (ends 4 rounds after taking damage) | 1 |
| needs primitive: swapping positions with an ally | 1 |
| needs primitive: taking control of another manifester's concentration power | 1 |
| needs primitive: telekinetic movement of an object of up to 250 lb., 20 ft. per round (Will negates for a possessed object) | 1 |
| needs primitive: teleport 10 ft. as a swift action | 1 |
| needs primitive: teleport as an immediate action (and a 50% miss chance on the one attack it answers) | 1 |
| needs primitive: teleport within close range without provoking attacks of opportunity | 1 |
| needs primitive: teleportation of the manifester and touched creatures (as dimension door) | 1 |
| needs primitive: time stop | 1 |
| needs primitive: true seeing granted by an effect | 1 |
| needs primitive: two natural claw attacks granted for 1 hour/level (1d4 plus Strength for a Medium creature) | 1 |
| needs primitive: two natural claw attacks granted for 1 round/level (1d4 cold plus Strength for a Medium creature), slow on a grapple and +5 ft. reach as a swift action | 1 |
| needs primitive: walking on liquid and unfirm surfaces, and halved falling damage | 1 |
| needs primitive: walking on walls and ceilings at half speed (no Climb checks, Dexterity bonus to AC kept, no jumping or running) | 1 |
| needs primitive: wall effect (blocks line of sight; damage on passing through) | 1 |
| needs primitive: weapon damage dice as one size larger | 1 |
| needs primitive: weapon range increment multiplier (doubles the range increment of a thrown or ranged weapon) | 1 |
| needs primitive: weapon reach +5 ft. that no longer threatens adjacent squares | 1 |
| needs primitive: wild surge and wild magic on all manifesting and casting in an area | 1 |
| needs primitive: wind speed and direction (creatures blown away, knocked down or checked by the DMG wind table) | 1 |
| needs primitive: zone of truth (creatures in the area cannot lie; Will negates) | 1 |
| no combat effect: a new Knowledge check at +4 after a failed one | 1 |
| no combat effect: a remote scrying sensor | 1 |
| no combat effect: a soul-storage crystal that acts only after the manifester's death, over days | 1 |
| no combat effect: as endure elements (comfortable in hot or cold environments) | 1 |
| no combat effect: created sounds and words | 1 |
| no combat effect: creating a demiplane over a week | 1 |
| no combat effect: far hand at a distance through clairvoyant sense (the telekinetic attack options are augmentations) | 1 |
| no combat effect: protection against clairsentience powers | 1 |
| no combat effect: telekinetic movement of an unattended 5-lb. object | 1 |
| source: the text defers to another spell's text (incendiary cloud, as cold) | 1 |
<!-- end generated -->
