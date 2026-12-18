# Codex converter: 40K Roleplay (wh40krp)

`scripts/importers/codex_wh40krp.py` is a plug-in converter (see
`scripts/importers/__init__.py`) for four Codex families of the Fantasy Flight
40K Roleplay lines (Dark Heresy, Rogue Trader, Deathwatch, Black Crusade, Only
War): adversaries, weapons, talents and psychic powers. A row counts as
converted only when its rule validates in `scripts/abilities.py`; every other
row carries a gap naming what is missing.

## Hybrid corpus conversion checkpoint

### Fate talents at queue ranks 1–2

**Abiding Resilience** is Tier 4. Only War: Hammer of the Emperor,
printed p. 96 (PDF p. 97), requires Toughness 40. Only War core p. 33
establishes that the Fate recovery option applies to ordinary Damage.
The private export row digest is
`afa05eb37a9672908e059806d91b16f694f7cfcbffb8d5a50dba2a321434dbe0`.

In 3.5e the trained fighter may spend one of their existing Fate-equivalent
points on a swift recovery action while injured. Keep the 1d5 from the
source and heal four HP per Wound rolled, plus four times their live
Toughness Bonus. The approved attribute band anchors the adjudicated
Toughness Bonus at Constitution modifier +3, with a floor of zero and
cap of seven. Reduce tracked fatigue by one, to a floor of zero.
Healing leaves persistent critical consequences in place and cannot
raise HP past maximum. No save or spell resistance applies.

GURPS 4e uses the 5-point adjudicated recovery power-up. Spend an
existing Destiny Point or Luck use, roll 1d with six rerolled, and
restore that many HP plus HT minus seven (minimum zero, maximum
seven bonus HP), alongside 3 FP up to maximum.

The effect shares the point balance used by native Fate rerolls.
A character or scene must already declare the points, and the talent
does not create a source of Fate. An encounter handoff records the
spent count and preserves it in the next encounter. The existing GM
adjustment can reflect a separately adjudicated replenishment.
[Sourcebook](https://studylib.net/doc/28197155/only-war---hammer-of-the-emperor)
[Fate balance tests](../tests/test_fate_recovery.py)

**Abhor the Witch** remains open. Deathwatch core printed p. 113
(PDF p. 114) requires spending one specific point before the mission
and independently testing Will against each warp effect that targets
the Marine, including helpful powers, area effects, and powers without
a normal save. The private export p. 110 summary digest is
`00f1605c7586cdeb346c9a5276f6cdcd1453366357de2d82f4a394c4fda6ee5f`.
The separate mission activation and a common effect-origin tag, retained
through multi-packet and persistent areas, are still needed. The old
re-roll on a failed Will save remains outside the registered table.

### Air of Authority

The first recoverable leadership subgroup, ranks 3–6, uses the saved
Tier 5 translations. [The registered rows](../scripts/importers/data/translated/40k-command.json)
retain the four source receipts.

| Edition | 3.5e command scope | Additional effect |
|---|---|---|
| Black Crusade core, printed p. 118 (PDF p. 119) | 10 × (Cha modifier + 3) | +1 loyalty for the commander's present minions |
| Black Crusade Tome of Excess, printed p. 63 (PDF p. 64) | Same base talent | +1 to the command check in a social conflict |
| Only War core, printed p. 140 (PDF p. 141) | 100 × (Cha modifier + 3) | Own squad orders extend 330 ft |
| Rogue Trader core, printed p. 94 (PDF p. 95) | 1d10 + Cha modifier + 3 | No additional bonus |

Use Diplomacy or Intimidate to command in 3.5e and Leadership in GURPS.
The GURPS records use IQ − 7 as the characteristic term. The saved Rogue
Trader conversion changes the audience die to 1d6+2, preserving the mean
with a narrower distribution. The eligibility threshold is Cha or IQ 10.
The command applies only to non-hostile NPCs. The listener's actual
response remains a table decision.

Attach the edition through the source-qualified selector in
`python fight.py --list`. Call `scripts/noncombat.py::command` on the
card with the measured range and the declared audience in address
order. It resolves a real check with the existing dice adapter and
returns the eligible listeners reached on success, source receipt,
range, rolled capacity where applicable, and any loyalty bonus. The
Tome bonus applies only under the social-conflict command context. It
has no effect on ordinary Diplomacy or Intimidate checks.

### Ambush, queue rank 10

Only War: Hammer of the Emperor, printed p. 96 (PDF p. 97), gives the
Stealth-trained character one additional Damage per two Degrees of
Success after the first on a weapon attack against an Unaware Target.
Only War Core Rulebook, printed p. 255 (PDF p. 256), describes awareness
of the impending attack. Surprise is one way to meet the condition.
The private Codex block has SHA-256
`3e68381b8b2b23ddf099b0f1667535202dd86564aac7b34c7501d101895aa12f`.

The Tier 5 passive 3.5e effect requires one rank of Hide or Move Silently.
The saved tables exchange one FFG degree for two d20 margin points and
one Damage for one flat point. A final weapon attack total above the
actual AC by 6, 10, 14, or 18 adds 1, 2, 3, or 4 damage respectively.
The saved cap is 4. This modifier becomes part of the ordinary weapon
damage, with the normal armor and critical resolution.

The saved adjudicated GURPS 4e version is a 4-point power-up (Striking
ST +4, -60% for an unaware target and -20% for scaling by margin). The
attack adds one flat point per two full points of success margin beyond
the first, capped at 4. The defender must be unaware of the attack and
gets no active defense. This is the saved table form for GURPS play.

`tr-ambush` evaluates the roster's explicit target-to-attacker
`perceived` declaration before each qualifying weapon swing. A previous
fix, a locating or seeing sense, or explicit `known` identification
overrides exclusion from the perceived list. In a retained fight with
AC 15, a weapon total of 25 and five base damage deals seven with the
declared setup. After the first hit locates the attacker, the second
strike with the same total deals five. A shortbow fixture at 25 ft
deals six from a four-point roll and marks the attacker known to the
guard. The retained melee trace replays to the recorded outcome.
[Behavior regression](../tests/test_ambush_translation.py)

Keep this entry open for source situations outside the declared roster
relation. An actor can perceive an apparent ally while being unaware
of an impending attack. The roster has no intent-specific relation for
that case. The hybrid strike retains its ordinary defense resolution.

### Berserk Charge

The resumed talent queue contains 549 source rows. This batch reconstructs
ranks 37–41, the five book versions of Berserk Charge, as one shared,
source-checked talent. The first four rows replace an unconditional first-turn
accuracy modifier. Rogue Trader adds the previously missing fifth row.
The three verified batches cover fifteen source rows. The balance of 534 includes
ten other provisional engine rows and 26 paper translations in the first pass.

Tier 5, baseline extraordinary talent, personal and passive. No cost,
separate save or spell resistance. The 3.5e version adds +1 to the charge's
single melee attack, bringing its total charge bonus from +2 to +3 while
retaining the -2 AC penalty through the start of the charger's next turn.
It gives zero bonus to ordinary opening or later attacks. Ground movement
must reach the nearest attack distance along a clear line of at least 10 ft.
It uses up to double speed, or one move at speed if the actor can take only
one action because of staggering. Existing movement handles opportunities
and interruptions. A flying charge still has no declaration here.
[SRD Charge](https://www.d20srd.org/srd/combat/specialAttacks.htm#charge)

The GURPS 4e version is an adjudicated Hard technique costing 2 points for
one level over the default. It gives +1 on the qualifying attack after at
least 4 straight yards on a Move and Attack or slam. The Move and Attack
cap continues to apply. The technique grants no bonus to an ordinary
attack and has no separate action or resource cost.
[GURPS Update, p. 23](https://www.sjgames.com/gurps/resources/4eupdate.pdf#page=23)

The table records source selection and the private export digests used by
the importer. Each row is sourced from its own edition and points to the
consolidated runtime table. Full FFG talent entries were checked in all
five source PDFs.
[Runtime table](../scripts/importers/data/translated/40k-talents.json)

| Queue rank | FFG source | Codex PDF page | Full rule PDF page | Source charge adjustment | SHA-256 of the private Codex block |
|---:|---|---:|---:|---|---|
| 37 | Black Crusade Core Rulebook | 120 | 120 | +20 to +30 | `a77824f619861eacdb577c7834c082f2ad00b177cf127a236912b4d91316c5be` |
| 38 | Dark Heresy Core Rulebook | 111 | 114 | +10 to +20 | `d755f5c08b9637014dd09370e63e62f5dae64bfc02deeaac9cf3eb1c60f8a65e` |
| 39 | Deathwatch Core Rulebook | 110 | 115 | +10 to +20 | `bd2ec331bef064cef1883348ab6401a9bbd9c016c93990a7bcc46858bce16b3e` |
| 40 | Only War Core Rulebook | 142 | 142 | +20 to +30 | `85ba09148f6be284075e6f3b65b4e99fa87b49e8500cf2ab5476ad50589f2417` |
| 41 | Rogue Trader Core Rulebook | 95 | 95 | +10 to +20 | `6833520770c5401139a408e89ad4b8a82c4e9af603a5a74246df144b54377d5e` |

For the behavior receipt, run `python fight.py hobgoblin+tr-berserk-charge-from-rogue-trader-core-rulebook-wh40krp-talent dire-rat --seed 0 --gap 65`.
The hobgoblin charges 30 ft and attempts one attack at +5 total (+2
baseline and +3 from the talented charge). Its AC is 13 against the next
attack, and returns to 15 at the start of its following turn. Starting
within reach produces ordinary +2 attacks. A 9-ft charge is rejected
with the input checkpoint intact.
[Behavior regression](../tests/test_berserk_charge.py)

### Autosanguine, queue ranks 26–27

The Dark Heresy and Rogue Trader talents use the same Tier 5 effect.
An implanted character recovers ordinary injury at their lightly wounded
rate, with two Damage recovered per day instead of one. The source
describes the character's implants and has no characteristic minimum.

In D&D 3.5e, double natural HP recovery. A night of rest restores two
HP per character level and full bed rest restores four. The trait is
permanent, extraordinary and personal. It costs no action or resource
and uses no save or spell resistance. The normal roster turns do not
restore HP from the talent. The next encounter handoff applies the
higher rate to an explicit rest and carries the resulting injury record.
[Dark Heresy core PDF p. 114](https://www.christophedia.com/Repository/DarkHeresy/Dark%20Heresy%201st%20Edition/Whitespace%20Dark%20Heresy%2040k.pdf#page=114)

In GURPS 4e, Regeneration (Slow) costs 10 points and restores one HP
per 12 hours in addition to ordinary healing. Both conversions restore
ordinary HP up to maximum and leave persistent injury consequences in
place.
[GURPS Basic Set p. B80](https://www.pinpointcommercial.com/assets/pdf/GURPS%20-%204th%20Edition%20-%20Basic%20Set.pdf#page=82)

The GURPS handoff uses recorded elapsed time with a viability ruling.
Eight hours carried through save, load and a Rust replay. Four additional
hours restored one HP, with the original crippled hand, fatigue and
nonlethal damage intact. Ordinary GURPS healing and the underlying Rapid
Healing HT bonus remain separate from the timed recovery path.

| Rank | Source | Codex PDF page | Talent printed/PDF page | SHA-256 of the private Codex block |
|---:|---|---:|---|---|
| 26 | Dark Heresy core | 111 | 113 / 114 | `736c560424fe918cb84bc2293a75901623b01646f412d77f5ee235d471220afb` |
| 27 | Rogue Trader core | 95 | 94 / 95 | `b1f52f1a553f73edf838731b6308cb28cf509f20a8bc9609b2a7c40eb43c07b2` |

At level 4 and 10 HP, the source-qualified talents preserved 10 HP
during a Rust roster turn and restored eight HP after an eight-hour
night, against the control's four. A short rest preserved the same HP.
Full bed rest restored sixteen. The same encounter handoff preserved
the restored HP and original crippled hand in the next encounter.
[Behavior regression](../tests/test_autosanguine.py)

### Blind Fighting, queue ranks 55–59

These five Tier 5 entries preserve two readings of the printed effects.
Black Crusade and Only War explicitly restrict the benefit to melee. The
Dark Heresy, Deathwatch and Rogue Trader descriptions describe halving
sight penalties without a separate ranged exclusion. Their shared
translation applies that clause to melee and ranged attacks.

In 3.5e, halve the concealment miss chance on a qualifying attack, rounding
up. The target must be valid under the existing perception rules. The
talent does not affect phase miss chances. When a fighter also has the
native Blind-Fight feat, the engine chooses the stronger protection once.
This is an extraordinary personal passive with no cost, save, or spell
resistance. Acquisition follows the Perception 30 source prerequisite,
calibrated to basic perception training for a Tier 5 fighter.

In GURPS 4e, the adjudicated campaign Hard technique halves the applicable
visibility penalty, rounding its magnitude up. It prices relief of up to
five penalty points at six character points using the Hard progression
against the ten-point visibility cap. A target must already be located.
It has no separate activation roll or resource cost.
[GURPS Basic Set, p. B551](https://www.pinpointcommercial.com/assets/pdf/GURPS%20-%204th%20Edition%20-%20Basic%20Set.pdf#page=551)
[GURPS Update, p. 23](https://www.sjgames.com/gurps/resources/4eupdate.pdf#page=23)

| Queue rank | FFG source | Codex PDF page | Talent entry PDF page | Attack scope | SHA-256 of the private Codex block |
|---:|---|---:|---:|---|---|
| 55 | Black Crusade Core Rulebook | 121 | 121 | Melee | `a64ca5b23117aa335df2bc47e90dff033a444d8ab04691db60ad30e05ee8f31b` |
| 56 | Dark Heresy Core Rulebook | 111 | 114 | Melee and ranged | `94c8456d39765300eba6ec58c14c191fe1130cee7e479a2f9c188056bfe08d43` |
| 57 | Deathwatch Core Rulebook | 110 | 115 | Melee and ranged | `bcb40833228ddcfe69cc91cf49c5128b6c8c1890979a26be3f7435896a1a0d4b` |
| 58 | Only War Core Rulebook | 142 | 142 | Melee | `802fd7c87952aa5be1c6b94f0c0a11ad7464b3e3cea1cb78f0c88427e4f1ee5e` |
| 59 | Rogue Trader Core Rulebook | 96 | 96 | Melee and ranged | `218314d3792a6a4867bd9b7f375092c9c83b2906d826cf42802b8171869fd93e` |

Run `python fight.py hobgoblin+tr-blind-fighting-from-black-crusade-core-rulebook-wh40krp-talent hobgoblin+codex-spell-fog-cloud --seed 1`.
The trained fighter's melee concealment checks use 10%, compared with
20% for the untrained control. The ranged fixture resolves 20% for Black
Crusade and Only War, and 10% for Dark Heresy, Deathwatch and Rogue Trader.
[Behavior regression](../tests/test_blind_fighting.py)

### Catfall, queue ranks 66–70

Tier 5, extraordinary personal landing technique. Agility 30 is the
FFG prerequisite. Its baseline is D&D Dexterity 10 or GURPS DX 10, using
the actual score on the sheet for each fall. No mana, hostile saving
throw, spell resistance, or additional attack is involved.

Black Crusade and Only War automatically exclude a distance equal to
the Agility Bonus in metres from the damage calculation. If the
character can act and has a Tumble total, also roll Tumble at +2
(their +20 Acrobatics bonus) against DC 15 to subtract 10 additional
feet. It applies only to that landing check.

Dark Heresy, Deathwatch and Rogue Trader instead allow a free
Dexterity check against DC 15. Success, plus each two points of
margin, subtract an Agility Bonus worth of metres, with a cap of ten
increments. Failure subtracts zero. The Catfall reduction is decided
before fall damage rolls. In both versions, the approved percentile
band is used to adjudicate the local Agility Bonus as the nonnegative
Dexterity modifier plus three, and converted metres are rounded to
nearest feet. Existing scenes use the landing feature when an actor
loses flight aloft. A scenario explicitly declaring a safe landing
needs no Catfall roll.
[PHB p. 84, Tumble](https://www.dndtools.one/index.php/tumble)
[DMG p. 303, Falling](https://new.dndtools.org/rules/falling-189)

For GURPS 4e, the 10-point B41 Catfall advantage prices the adjudicated
FFG alternatives. Use DX minus seven (minimum zero) metres converted
to yards in place of the fixed normal Catfall reduction. The three
earlier versions roll DX once and subtract that distance on a success
and again per point of margin, up to ten increments. The two automatic
versions subtract it first and grant +2 on the separate B431 controlled
landing Acrobatics check when applicable. Effective distance has a
floor of zero.
[GURPS Basic Set, p. B41](https://mentor.gurps.ru/books/basic_set_4ed_eng.pdf#page=43) · [GURPS Basic Set, p. B431](https://www.pinpointcommercial.com/assets/pdf/GURPS%20-%204th%20Edition%20-%20Basic%20Set.pdf#page=435)

| Queue rank | FFG source | Codex PDF page | Talent entry PDF page | Variant | SHA-256 of the private Codex block |
|---:|---|---:|---:|---|---|
| 66 | Black Crusade Core Rulebook | 121 | 121 | Automatic and Tumble | `863badbf6c1be44d75be987af18282f2126fe5d2ca21e06ae9d61b6ff100be52` |
| 67 | Dark Heresy Core Rulebook | 111 | 114 | Dexterity and margin | `ab4da66cfccee79db7e940617317f2fb18db22c932a7330d9554e4ad31adde8e` |
| 68 | Deathwatch Core Rulebook | 110 | 115 | Dexterity and margin | `058730806cbc8745e0176e43eedde624b270bbee8329f18a9f4a4c73fed1bb79` |
| 69 | Only War Core Rulebook | 142 | 142 | Automatic and Tumble | `920e748f77579012c75aa154b3f2b86aeee973e5a0ad7886b485a7681ff05344` |
| 70 | Rogue Trader Core Rulebook | 96 | 96 | Dexterity and margin | `12a135a4fd941b5629a498a56f46234c3f46a774ff5fbeb56d1827be07c52089` |

The retained-dice behavior fixture uses the normal ability graft and
roster landing actions. From 45 feet with Dexterity 12, successful
automatic-variant Tumble reduces the effective fall to 22 feet and
rolls 2d6. Without a Tumble total it remains 32 feet and rolls 3d6.
The other editions' successful check at total 19 leaves six effective
feet and rolls zero damage dice. Failure leaves the 45-foot drop's 4d6.
The engine requires a sourced Dexterity score before resolving the talent.
[Behavior regression](../tests/test_catfall_translation.py)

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

* Batch 6 translated Seal Wounds (DH core) on the Power Roll (each 5 points
  of Overbleed adds the extra 1d10 + WP Bonus) and Unnatural Healing (BC:
  Tome of Fate) as self-healing (Wounds x 5 = HP); Telekinetic Crush (RT) as
  an Opposed Willpower against Toughness Test (it cannot be dodged, so an
  energy packet fits); Time Distortion (DH: Disciples) as +4 AC (-20 to hit)
  and a 50 per cent miss chance (an odd 1d10); Walking the Path (RT) as +10
  to WS and BS Tests (attack and Parry). Only War Psychic Blasts and Barrages
  stay gapped: their targets may Dodge, as with Bolts and Storms. Wind of
  Chaos (BC), Telekinetic Weapon (RT), Shape Flesh (DH) and Abhor the Witch
  (DW) were read past their row breaks from the OCR.

* Batch 7 translated Combat Sense (RT, DW, OW, BC, DH: Ascension) as an
  initiative modifier of the Perception Bonus less the Agility Bonus when
  higher (the card's initiative is its Agility Bonus); Combat Formation (OW,
  BC) as +1 initiative and the character's own Intelligence Bonus in place of
  his Agility Bonus (the squad's share needs effects on allies); Consumed by
  Spite (DH: Disciples) as +10 to resist Fear and mind control and +30 against
  Intimidation; Death Blow (DH: Ascension) as +2 melee Damage; Favoured by
  Fate (DH: Ascension) as one Fate Point. The 40K Charge action, Critical
  Damage, called shots, Frenzy, Corruption, Fate Point spending and the
  free attack after a Parry stay precise gaps. The Deathwatch core summary
  lines of Combat Formation, Armour-Monger, Flesh Render, Death From Above,
  Bastion of Iron Will and Dual Strike were read from the OCR.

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
| wh40krp_talent | 840 | 79 |
| wh40krp_psychic | 420 | 29 |

| Gap | Rows | Examples |
|---|---:|---|
| wh40krp_weapon: needs primitive: weapon parry modifier | 84 | Axe; Great Weapon; Hammer |
| wh40krp_talent: no combat effect: social, knowledge or technical test | 69 | Disturbing Voice; Electro Graft Use; Logis Implant |
| wh40krp_talent: no combat effect in the engine vocabulary | 68 | Ambidextrous; Bulging Biceps; Concealed Cavity |
| wh40krp_weapon: needs converter: Tearing (drop_lowest) under the idiom table's doubled dice | 55 | Chain Axe; Naval Pistol (Mars); Boltgun (Locke) |
| wh40krp_talent: needs primitive: fear, pinning, frenzy, insanity or corruption | 37 | Into the Jaws of Hell; Iron Discipline; Jaded |
| wh40krp_talent: needs primitive: Fate or Infamy points | 36 | Master Enginseer; Pure Faith; Purge the Unclean |
| wh40krp_weapon: needs primitive: weapon destruction on parry | 35 | Power Blade; Omnissian Axe (Sollex); Power Axe (Mezoa) |
| wh40krp_weapon: needs primitive: area weapon (Blast) | 30 | Frag; Fire Bomb; Multi-Melta (Mars) |
| wh40krp_talent: needs primitive: charge action | 29 | Hard Target; Luminen Charge; Hard Target |
| wh40krp_weapon: source: damage cell not a plain NdM+B type | 27 | Sling; Brass Knuckles; Improvised |
| wh40krp_talent: no engine effect: weapon proficiency (the engine has no untrained-weapon penalty) | 26 | Arms Master; Basic Weapon Training; Exotic Weapon Training |
| wh40krp_weapon: needs primitive: area weapon and burning (Flame) | 25 | Hand Flamer; Flamer; Hand Flamer (Mezoa) |
| wh40krp_weapon: needs primitive: range-dependent damage (Scatter) | 25 | Shotgun; Pump-Action Shotgun; Combat Shotgun |
| wh40krp_talent: no engine effect alone: grants psychic powers or Psy Rating (powers are separate rows) | 24 | Mental Rage; Psy Rating 3; Psy Rating 4 |
| wh40krp_weapon: needs primitive: weapon jam | 24 | Flintlock Pistol; Musket; Plasma Pistol (Ryza) |
| wh40krp_psychic: needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K Damage less Armour minus Pen and TB; energy applies the full DR and a profile needs an attack roll) | 23 | Force Shards; Assail; Crush |
| wh40krp_talent: no combat effect: skill or characteristic test modifier | 23 | Air of Authority; Binary Chatter; Double Team |
| wh40krp_talent: needs primitive: called shots (choosing the hit location; random locations exist) | 20 | Precise Blow; Sharpshooter; Sure Strike |
| wh40krp_weapon: needs primitive: damage die cap (Primitive X) | 20 | Hand Bow; Flintlock Pistol; Flintlock Musket |
| wh40krp_talent: needs primitive: 40K reaction economy (extra or modified Parry and Dodge) | 19 | Step Aside; Wall of Steel; Furious Assault |
| wh40krp_talent: needs primitive: wound or damage rule outside the attack profile | 19 | Prosanguine; Sound Constitution; Hardy |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces) | 17 | Gunslinger; Two-Weapon Wielder; Ambidextrous |
| wh40krp_talent: needs primitive: initiative modifier | 17 | Lightning Reflexes; Rapid Reaction; Light Sleeper |
| wh40krp_weapon: needs primitive: automatic fire (degrees of success) | 17 | Heavy Stubber; Heavy Bolter; Heavy Stubber (Orthlack) |
| wh40krp_talent: needs primitive: 40K critical damage | 15 | Street Fighting; True Grit; Master Chirurgeon |
| wh40krp_weapon: needs primitive: toxin on hit (Toxic) | 13 | Needle Pistol; Needle Rifle; Virus |
| wh40krp_psychic: no combat effect: test modifier, sensing or utility | 12 | Float; Wall Walk; Dowsing |
| wh40krp_talent: needs primitive: degrees-of-success riders | 12 | Hotshot Pilot; Infused Knowledge; Hotshot Pilot |
| wh40krp_talent: needs primitive: fatigue levels | 12 | Luminen Blast; Luminen Shock; Meditation |
| wh40krp_weapon: needs primitive: stun on hit (Concussive) | 12 | Krak Grenade; Hunting Lance; Cruciform of the Crusade |
| wh40krp_weapon: needs primitive: stun on hit (Shocking) | 12 | Shock Maul; Officer s Cutlass; Shock Glove |
| wh40krp_weapon: needs primitive: unparryable attack | 11 | Flail; Electro-Flail; Groxwhip |
| wh40krp_weapon: source: range cell not metres | 10 | Knife; Chain-Stick; Double Flail |
| wh40krp_psychic: needs primitive: control of an enemy's actions (a simple command for one Round, or the psyker splitting his Actions with the target, on an Opposed Willpower Test) | 8 | Compel; Dominate; Compel |
| wh40krp_talent: needs primitive: ganging up (the outnumbering bonus in melee) | 8 | Combat Master; Combat Master; Double Team |
| wh40krp_talent: no combat effect: grants a psychic power, arcana or discipline (each power is its own row) | 8 | Minor Psychic Power; Navigator Power; Psychic Discipline |
| wh40krp_talent: needs primitive: Hordes (magnitude damage) | 7 | Storm of Iron; Whirlwind of Death; Storm of Iron |
| wh40krp_psychic: source: no combat rule in the text (reads a mind or senses minds: information only) | 6 | Mind Scan; Mind Probe; Mind Scan |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces); one Test hits with both weapons | 6 | Dual Shot; Dual Strike; Dual Shot |
| wh40krp_weapon: needs primitive: Penetration doubled at Short Range (Melta) | 6 | Digi-melta; Inferno Pistol; Legion Meltagun |
| wh40krp_weapon: needs primitive: psychic channelling (Force) | 6 | Force Staff; Force Rod; Staff of Change |
| wh40krp_adversary: source: no weapon profile with damage | 5 | Ministorum Preacher; Tech-Assassin; Disciple Of Crox |
| wh40krp_talent: needs primitive: 40K Critical Damage (+2 Damage when a ranged hit causes Critical Damage) | 5 | Crack Shot; Crack Shot; Crack Shot |
| wh40krp_talent: needs primitive: 40K action economy (a Full Move and a single shot as one Full Action; the hybrid turn has no Full Action to lift) | 5 | Hip Shooting; Hip Shooting; Hip Shooting |
| wh40krp_talent: needs primitive: 40K obscured-vision attack penalties (halved by this talent) | 5 | Blind Fighting; Blind Fighting; Blind Fighting |
| wh40krp_talent: needs primitive: 40K reaction economy (a free attack at -20 after a successful Parry) | 5 | Counter-attack; Counter Attack; Counter Attack |
| wh40krp_talent: needs primitive: a Toughness Test to ignore being Stunned | 5 | Iron Jaw; Iron Jaw; Iron Jaw |
| wh40krp_talent: needs primitive: a free half move after a melee attack on an Acrobatics Test, provoking no free attack | 5 | Assassin Strike; Assassin Strike; Assassin Strike |
| wh40krp_talent: needs primitive: an attack modifier against one named enemy group (40K factions are not creature types) | 5 | Hatred; Hatred; Hatred |
| wh40krp_talent: needs primitive: armour or Toughness Bonus modifier | 5 | Unremarkable; Unremarkable; Patient Hunter |
| wh40krp_talent: needs primitive: called shots (the -20 called-shot penalty reduced to -10) | 5 | Deadeye Shot; Deadeye Shot; Deadeye Shot |
| wh40krp_talent: needs primitive: re-roll of the attacker's own missed attack (once per Round, bladed weapons) | 5 | Blademaster; Blademaster; Blademaster |
| wh40krp_talent: needs primitive: senses, climbing or non-combat movement (falling Damage reduced by Agility Bonus metres) | 5 | Catfall; Catfall; Catfall |
| wh40krp_talent: needs primitive: the Frenzied state (Parry while Frenzied, a re-roll to enter or leave Frenzy) | 5 | Battle Rage; Battle Rage; Battle Rage |
| wh40krp_talent: no combat effect: sets Psy Rating, the pr parameter every psychic power row reads | 5 | Psy Rating 1; Psy Rating 2; Psy Rating |
| wh40krp_talent: source: no combat rule in the text (calls an unsecured metal object to the hand) | 5 | Ferric Summons; Ferric Summons; Ferric Summons |
| wh40krp_weapon: needs primitive: ignore Unnatural Toughness (Felling) | 5 | Long Las; Long-Las; Reaver Long Rifl e |
| wh40krp_weapon: needs primitive: post-hit wound damage (Crippling) | 5 | Harpoon Gun; Axon Razor; Membrane Dagger |
| wh40krp_weapon: needs primitive: twin shot per hit (Storm) | 5 | Storm Bolter (Mars); Astartes Storm Bolter; Storm Bolter |
| wh40krp_weapon: needs primitive: weapon side rule in its text | 5 | Hand Cannon; Hand Cannon; Hand Cannon |
| wh40krp_weapon: source: Pen cell not a number | 5 | Spectre; Eviscerator; Midnight |
| wh40krp_weapon: source: weapon quality ame | 5 | Flamer; Hand Flamer; Heavy Flamer |
| wh40krp_psychic: needs primitive: the Open Flame rule (a source of fire within Psy Rating metres the power originates from) | 4 | Fire Bolt; Fire Barrage; Fire Storm |
| wh40krp_talent: needs converter: situational Penetration change (profile pen exists; All Out Attack, vehicle targets and once-per-combat rounds are not modelled) | 4 | Hammer Blow; Weapon-Tech; Hammer Blow |
| wh40krp_talent: needs primitive: the 40K shooting-into-melee penalty (40K profiles carry none to waive) | 4 | Target Selection; Target Selection; Target Selection |
| wh40krp_talent: needs primitive: the Flame quality (an Agility Test to avoid catching fire, at -20 against this attacker) | 4 | Cleanse and Purify; Cleanse and Purify; Cleanse and Purify |
| wh40krp_talent: no combat effect: social test (-10 Fellowship with one group) | 4 | Enemy; Enemy; Enemy |
| wh40krp_weapon: needs primitive: degrees-of-success riders (Razor Sharp doubles Pen) | 4 | Eviscerator; Flensing Blade; Chain Glaive |
| wh40krp_weapon: needs primitive: fire every other round (Recharge) | 4 | Plasma Pistol; Plasma Gun; Kronos |
| wh40krp_weapon: source: weapon quality aximal | 4 | Legion Plasma Gun; Legion Plasma Pistol; Plasma Gun |
| wh40krp_psychic: no combat effect: Navigator or astropathic power | 3 | Mental Bond; Inward View; Mental Alacrity |
| wh40krp_psychic: source: no combat rule in the text (a Tarot reading that answers one question) | 3 | Augury; Divining the Future; Augury |
| wh40krp_psychic: source: no combat rule in the text (telepathic messages) | 3 | Long-range Telepathy; Short-range Telepathy; Thought Sending |
| wh40krp_talent: needs primitive: 40K range bands (the long and extended range penalties this talent removes) | 3 | Marksman; Marksman; Marksman |
| wh40krp_talent: needs primitive: degrees-of-success extra hits (the Only War and Black Crusade Swift and Lightning Attack actions, Half Actions printed in the combat chapter) | 3 | Lightning Attack; Swift Attack; Lightning Attack |
| wh40krp_talent: needs primitive: readying a weapon (the Ready action this talent makes Free; cards start armed) | 3 | Quick Draw; Quick Draw; Quick Draw |
| wh40krp_talent: needs primitive: the 40K Charge action (+20 Weapon Skill on a Charge) | 3 | Berserk Charge; Berserk Charge; Berserk Charge |
| wh40krp_talent: no combat effect: Social Conflict (an Opposed Test in a debate) | 3 | Mimic; Nerves of Steel; Polygot |
| wh40krp_talent: no combat effect: natural healing rate | 3 | Autosanguine; Hardy; Autosanguine |
| wh40krp_talent: no engine effect: weapon proficiency (melee weapon groups) | 3 | Melee Weapon Training; Melee Weapon Training; Melee Weapon Training |
| wh40krp_talent: source: no combat rule in the text (Command Tests on more friendly NPCs; no effect on hostile targets) | 3 | Air of Authority; Air of Authority; Air of Authority |
| wh40krp_talent: source: no combat rule in the text (seduction and Charm) | 3 | Chem Geld; Cold Hearted; Cold Hearted |
| wh40krp_weapon: needs primitive: bonus damage against daemons (Sanctified) | 3 | Purgatus Crossbow; Hellax Infernus; Malleus Psycannon |
| wh40krp_weapon: needs primitive: minimum damage die (Proven) | 3 | Hell Hammer Lascannon; Cavalry Spear; Rod of Covenant (Ranged) |
| wh40krp_adversary: source: horde profile (Magnitude 30 in place of Wounds); needs primitive: 40K horde Magnitude | 2 | Mutating Tide (Horde); Frenzied Mob (Horde) |
| wh40krp_adversary: source: no full-text stat block in the export | 2 | Murderfiend Servitor; Stigmartus Offi cer-Bishop |
| wh40krp_adversary: source: passive-mode profile (WS -, no weapon); it attacks only in its active profile | 2 | Arco-flagellant (Passive Mode); Arco-Flagellant Passive Mode |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (levels per Degree on an Opposed Test, then Damage) | 2 | Blood Boil; Blood Boil |
| wh40krp_psychic: needs primitive: 40K reaction economy (a Focus Power Test in place of an Evasion Test) | 2 | Foreboding; Precognitive Dodge |
| wh40krp_psychic: needs primitive: Unnatural Weapon Skill, Ballistic Skill and Agility gained mid-fight (they add to the bonuses only; Initiative and movement are fixed when the card is built) | 2 | Warp Speed; Warptime |
| wh40krp_psychic: needs primitive: control of an animal (a simple command each Round by Reaction) | 2 | Beastmaster; Beastmaster |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (Pinning removed, +10 against Fear) | 2 | Inspire; Inspire |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (1d10 per Degree ignoring Armour and Toughness; destroyed on a five-Degree win) | 2 | Banishment; Banishment |
| wh40krp_psychic: source: no combat rule in the text (a bonus to Interaction Tests against the target) | 2 | Delude; Delude |
| wh40krp_psychic: source: no combat rule in the text (a telepathic link to talk) | 2 | Mind Link; Mind Link |
| wh40krp_psychic: source: no combat rule in the text (reads psychic impressions over many Rounds) | 2 | Psychometry; Psychometry |
| wh40krp_talent: needs primitive: 40K Critical Damage (+2 Damage when a melee hit causes Critical Damage) | 2 | Crippling Strike; Crippling Strike |
| wh40krp_talent: needs primitive: 40K Critical Damage (+4 Damage when a melee hit causes Critical Damage) | 2 | Crippling Strike; Crippling Strike |
| wh40krp_talent: needs primitive: 40K Fatigue levels (Luminen Blast, Charge and Shock cost none) | 2 | Energy Cache; Energy Cache |
| wh40krp_talent: needs primitive: 40K Full Move and Run actions (Agility Bonus extra metres, a doubled Run, Fatigue on consecutive use; read from the OCR) | 2 | Sprint; Sprint |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces); targets more than 10m apart | 2 | Independent Targeting; Independent Targeting |
| wh40krp_talent: needs primitive: Armour Points against Primitive and Thrown ranged hits only (+WS Bonus on all locations with a readied melee weapon) | 2 | Deflect Shot; Deflect Shot |
| wh40krp_talent: needs primitive: Corruption Points gained reduced by 1, and a Willpower Test to ignore accumulated Corruption for a Round | 2 | Armour of Contempt; Armour of Contempt |
| wh40krp_talent: needs primitive: Parry against Primitive ranged attacks | 2 | Deflect Shot; Deflect Shot |
| wh40krp_talent: needs primitive: Psychic Phenomena and Perils of the Warp (one result ignored per session for 1d5 Damage and a Turn without Focus Power Tests) | 2 | Warp Lock; Warp Lock |
| wh40krp_talent: needs primitive: Tearing on the doubled-dice idiom (awaiting owner ruling); this talent rolls two extra damage dice and drops the two lowest | 2 | Flesh Render; Chain Weapon Expertise |
| wh40krp_talent: needs primitive: a stun attack (a hit deals no Damage; the target makes a Toughness Test or is Stunned for 1 Round) | 2 | Takedown; Takedown |
| wh40krp_talent: needs primitive: an Armour Point bonus on the locations the armour covers (a dr modifier ignores Penetration and reaches unarmoured locations) | 2 | Armour-Monger; Armour-Monger |
| wh40krp_talent: needs primitive: an extra melee attack by Reaction after a hit | 2 | Furious Assault; Furious Assault |
| wh40krp_talent: needs primitive: characteristic changes that re-derive the card (S and T +10, Ag and Fel -5) and mechadendrite-mounted weapons | 2 | Machinator Array; Machinator Array |
| wh40krp_talent: needs primitive: damage die cap (Primitive X): the Natural Weapons trait the talent grants is 1d10+SB, Primitive (7) | 2 | Unarmed Warrior; Unarmed Warrior |
| wh40krp_talent: needs primitive: effects on allies (grants Hatred to listeners on a Charm Test) | 2 | Inspire Wrath; Inspire Wrath |
| wh40krp_talent: needs primitive: effects on allies (other members of the group may use the character's Intelligence Bonus for Initiative) | 2 | Combat Formation; Combat Formation |
| wh40krp_talent: needs primitive: immunity to Daemonic Presence and Daemonic Mastery Tests (its effective Psy Rating 4 is the pr parameter) | 2 | Master Sorcerer; Master Sorcerer |
| wh40krp_talent: needs primitive: spending a Fate Point (Medicae healing of Willpower Bonus, Fatigue removed, a burned one turning death into Critically Wounded) | 2 | Divine Ministration; Divine Ministration |
| wh40krp_talent: needs primitive: spending a Fate Point (a Fate Point given to an ally; a burned one makes allies immune to Fear and daemonic presence with +10 against psychic attack) | 2 | Blessed Radiance; Blessed Radiance |
| wh40krp_talent: needs primitive: swap places with an ally and take the attacks aimed at it | 2 | Guardian; Guardian |
| wh40krp_talent: needs primitive: the 40K Charge action (+30 Weapon Skill on a Charge) | 2 | Berserk Charge; Berserk Charge |
| wh40krp_talent: no combat effect: an effective Psy Rating of 2 (the pr parameter) and Arcana powers, each its own row | 2 | Sorcerer; Sorcerer |
| wh40krp_talent: no combat effect: counts as awake for Awareness Tests and surprise while asleep (fights in the engine start awake) | 2 | Light Sleeper; Light Sleeper |
| wh40krp_talent: no combat effect: grants one more psychic power (each power is its own row) | 2 | Psychic Power; Psychic Technique |
| wh40krp_talent: no combat effect: resistance to drugs and alcohol | 2 | Decadence; Decadence |
| wh40krp_talent: no combat effect: social test (immune to seduction, resistant to charm) | 2 | Chem Geld; Chem Geld |
| wh40krp_talent: no engine effect: weapon proficiency (mechadendrites) | 2 | Mechadendrite Use; Mechadendrite Use |
| wh40krp_talent: no engine effect: weapon proficiency (one exotic weapon) | 2 | Exotic Weapon Training; Exotic Weapon Training |
| wh40krp_talent: no engine effect: weapon proficiency (one weapon group) | 2 | Weapon Training; Weapon Training |
| wh40krp_talent: source: no combat rule in the text (Infamy in a Social Conflict) | 2 | Dark Oratory; Eloquent |
| wh40krp_talent: source: no combat rule in the text (Malignancy Tests from Corruption) | 2 | Dark Soul; Dark Soul |
| wh40krp_talent: source: no combat rule in the text (removing Fatigue over a minute of ritual) | 2 | Electrical Succour; Electrical Succour |
| wh40krp_talent: source: no combat rule in the text (social and Minion rules) | 2 | Addictrix; Beloved Leader |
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
| wh40krp_psychic: needs primitive: 40K Blood Loss (the power halts it) | 1 | Staunch Bleeding |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (Willpower Bonus levels on all in range) | 1 | Psychic Shriek |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (an area Opposed Willpower Test) | 1 | Black Sleep |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (an aura Toughness Test) and catching fire on the psyker's melee hits | 1 | Heat of the Furnace |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (one on the Librarian per use) and a death burst (2d10 Energy within 5 m when the target dies) | 1 | Blood Boil |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (one on the psyker per use); 1d10 per Degree to every enemy within 4 m | 1 | Bloodboil |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (removes levels from allies) | 1 | Enduring Faith |
| wh40krp_psychic: needs primitive: 40K Fatigue levels (removes levels) | 1 | Dull Pain |
| wh40krp_psychic: needs primitive: 40K Fatigue levels and halved movement on an unwilling target (the willing trance lasts days) | 1 | Embrace of Emptiness |
| wh40krp_psychic: needs primitive: 40K Force Fields (protection rating 5 x Psy Rating, never overloading) | 1 | Vulkan’s Anvil |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) (a Routine Willpower Test for all within 20 m) | 1 | Flash Bang |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) and Fatigue levels on anyone in the radius who rolls a double on a Test | 1 | Symphony of Pain |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) and a Fear rating on the psyker | 1 | Know Thy Place |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) for one Round per Degree, unconscious on a five-Degree win | 1 | Acquiescence |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) for one Round, and Fatigue on doubles; the row is truncated, its tail read from the OCR | 1 | Enfeeble |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target) on Psy Rating targets; Daemonic targets take 1d10 x Psy Rating | 1 | Word of the Emperor |
| wh40krp_psychic: needs primitive: 40K Stunned (no Actions or Reactions, +20 to hit the target); an area Opposed Toughness Test for 1d10 + Psy Rating Damage | 1 | Choir of Poxes |
| wh40krp_psychic: needs primitive: 40K blindness (sight Tests failed, half speed, -20 to fighting Tests) for 1d10 x Psy Rating Rounds on all within 12 m | 1 | Blinding Flash |
| wh40krp_psychic: needs primitive: 40K blindness and deafness imposed by an Opposed Willpower Test | 1 | Sensory Deprivation |
| wh40krp_psychic: needs primitive: 40K cover (Armour Points equal to Psy Rating on all locations, kept against Warp Weapons) | 1 | Telekinetic Shield |
| wh40krp_psychic: needs primitive: 40K invisibility (unseen until found by a Psyniscience Test, then attacks against the psyker at -30) | 1 | Distort Vision |
| wh40krp_psychic: needs primitive: 40K lighting levels and a Fear (2) Test on entering a radius around the psyker | 1 | Umbral Halo |
| wh40krp_psychic: needs primitive: 40K poisons (purged); and 40K Stunned (no Actions or Reactions, +20 to hit the target) for 1d10 - TB Rounds on a failed Toughness Test | 1 | Toxic Siphon |
| wh40krp_psychic: needs primitive: 40K poisons (the power purges them for the target's Full Action) | 1 | Toxic Siphon |
| wh40krp_psychic: needs primitive: 40K reaction economy (an extra Dodge Reaction each Round for a Half Action of the next Turn) | 1 | Warp Vigil |
| wh40krp_psychic: needs primitive: 40K reaction economy (an extra Reaction that may only Parry, at +3 x Psy Rating) | 1 | Iron Arm |
| wh40krp_psychic: needs primitive: 40K reaction economy (the Charmer's Gaze Reaction) and shedding grapples and fire with a free Half Move | 1 | Serpent’s Ward |
| wh40krp_psychic: needs primitive: Armour Points added by location mid-fight (2 per Degree to unarmoured locations) | 1 | Chitin Shell |
| wh40krp_psychic: needs primitive: Armour Points added mid-fight on all locations (1, +1 per 10 Overbleed; a dr modifier ignores Penetration) | 1 | Telekinetic Shield |
| wh40krp_psychic: needs primitive: Armour Points added mid-fight on all locations (Psy Rating, also against Warp Weapons; a dr modifier ignores Penetration) | 1 | Telekinetic Shield |
| wh40krp_psychic: needs primitive: Armour Points added mid-fight while the psyker does not move (3 x Psy Rating on all locations; a dr modifier ignores Penetration) and Pen 0 for all ranged attacks at Psy Rating 5+ | 1 | Force Barrier |
| wh40krp_psychic: needs primitive: Corruption Points equal to the Damage healed (a linked roll) | 1 | Desperate Transmogriﬁcation |
| wh40krp_psychic: needs primitive: Corruption Points per Degree of Failure on every failed Willpower Test in an area | 1 | Host of Fiends |
| wh40krp_psychic: needs primitive: Infamy Points and delayed drawbacks | 1 | Fate Loom |
| wh40krp_psychic: needs primitive: Insanity Points on an attacker's missed attack (a linked trigger) and a ban on all but Move Actions while sustained | 1 | Shielded by the Warp |
| wh40krp_psychic: needs primitive: Penetration bonus and Tearing on the psyker's own melee attacks while sustained | 1 | Smash Da Gitz |
| wh40krp_psychic: needs primitive: Penetration bonus on every attack against a cursed target | 1 | Curse of the Raven |
| wh40krp_psychic: needs primitive: Perception used in place of WS and BS for Turns set by Degrees, and a Dodge and Parry penalty on the Navigator's targets | 1 | Seek the Path |
| wh40krp_psychic: needs primitive: Psychic Phenomena and Perils of the Warp (a Reaction that redirects or cancels an enemy psyker's power and forces Perils of the Warp) | 1 | Unbalanced Mind |
| wh40krp_psychic: needs primitive: Psychic Phenomena and Perils of the Warp (forced on a target psyker) | 1 | Hammer of Witches |
| wh40krp_psychic: needs primitive: Psychic Phenomena and Perils of the Warp (forced on an enemy psyker by Reaction) | 1 | Phantom Parry |
| wh40krp_psychic: needs primitive: Unnatural Characteristics or Traits chosen mid-fight, and Warp Instability | 1 | Protean Form |
| wh40krp_psychic: needs primitive: Unnatural Strength and Agility gained mid-fight and immunity to stun and Fatigue | 1 | Ecstatic Oblivion |
| wh40krp_psychic: needs primitive: Unnatural Weapon Skill, Ballistic Skill and Agility gained mid-fight (they add to the bonuses only; Initiative and movement are fixed when the card is built); and leaving the fight and returning later for Degrees-of-Success Rounds | 1 | Shattertime |
| wh40krp_psychic: needs primitive: Warp Shock (the Shock Table of a failed daemonic Fear Test) on a Willpower Test in a sustained 20 m radius | 1 | Revelation of Truth |
| wh40krp_psychic: needs primitive: a Damage bonus on every melee attack against a marked target (and automatic Righteous Fury) | 1 | Mark of Scorn |
| wh40krp_psychic: needs primitive: a Fear rating granted to allies | 1 | Fear the Darkness |
| wh40krp_psychic: needs primitive: a Fear rating on the psyker (Fear 1, +1 per 3 Psy Rating) against the target | 1 | Terrify |
| wh40krp_psychic: needs primitive: a Fear rating on the psyker (Fear 2, +1 per 10 Overbleed) | 1 | Fearful Aura |
| wh40krp_psychic: needs primitive: a Penetration bonus on the psyker's own melee attacks while sustained (with +Psy Rating Damage) | 1 | Might of the Ancients |
| wh40krp_psychic: needs primitive: a Power Roll bonus for every psyker in range; and Psychic Phenomena and Perils of the Warp on 8 to 10 | 1 | Weaken Veil |
| wh40krp_psychic: needs primitive: a Toughness Test at the start of each of the target's Rounds limiting it to a Half Action (no Actions and Fatigue on a 3-Degree failure) | 1 | Agony |
| wh40krp_psychic: needs primitive: a Toughness Test each sustained Round (1d5 Damage ignoring Armour and TB on a failure); one chosen option such as +10 to a characteristic | 1 | Cellular Control |
| wh40krp_psychic: needs primitive: a Toughness Test every melee attacker must make first (-10 to the attack and a Fatigue level on failure) | 1 | Void Substantiation |
| wh40krp_psychic: needs primitive: a Willpower Test an attacker must pass to target or approach the psyker (failure forfeits the turn); Warp Weapon attacks halved and stopped by Armour | 1 | Sanctuary |
| wh40krp_psychic: needs primitive: a Willpower Test an attacker must pass to target or approach the psyker (failure forfeits the turn); Warp Weapon attacks halved and stopped by Armour; Overbleed shares it with allies | 1 | Sanctuary |
| wh40krp_psychic: needs primitive: a Willpower Test an attacker must pass to target the psyker (-5 x Psy Rating; failure forbids the attack); and Psychic Phenomena and Perils of the Warp | 1 | Abhorrent Ward |
| wh40krp_psychic: needs primitive: a blast centred on a corpse, with Toxic, Tearing and Pinning and a Fear (2) Test | 1 | Corpse Burst |
| wh40krp_psychic: needs primitive: a bonus on only the first attack of the Turn (+5 x Psy Rating) | 1 | Precognitive Strike |
| wh40krp_psychic: needs primitive: a cone pushing creatures back by Degrees of Failure and knocking them prone (a Strength Test at -5 x Psy Rating) | 1 | The Howling Wind |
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
| wh40krp_psychic: needs primitive: a pool of re-rolls each Round (half Psy Rating, rounded up) | 1 | Veil of Time |
| wh40krp_psychic: needs primitive: a pull toward a point (a Toughness Test or prone and slid 2 m; 2d10 Impact at the centre) and -20 BS through the area | 1 | Warp Vortex |
| wh40krp_psychic: needs primitive: a ranged-only attack modifier (+30 to ranged attacks until the end of the next Turn) | 1 | Unnatural Aim |
| wh40krp_psychic: needs primitive: a re-roll of any one dice roll (Damage included) | 1 | Lucky |
| wh40krp_psychic: needs primitive: a repeating Willpower Test each Round with one 1d10 loss shared by Strength, Toughness and Agility | 1 | Drain Vigour |
| wh40krp_psychic: needs primitive: a rolled characteristic increase (Strength and Toughness + Psy Rating + 1d10 per Degree) and a Corruption Point each sustained Round | 1 | Warp Spasm |
| wh40krp_psychic: needs primitive: a short teleport (1d5 or 1d10+2 m) with Stun and Damage on arriving inside matter | 1 | Space Slip |
| wh40krp_psychic: needs primitive: a single die multiplied by Psy Rating (1d10 x Psy Rating Energy on a failed Agility Test) in a drifting vortex of random size, and Corruption Points | 1 | Vortex of Doom |
| wh40krp_psychic: needs primitive: a single die multiplied by Psy Rating (1d10 x Psy Rating Energy) with Penetration Psy Rating, in a 1 m x Psy Rating radius at the target | 1 | Smite |
| wh40krp_psychic: needs primitive: a single die multiplied by Psy Rating (1d10 x Psy Rating Rending), or blinding Psy Rating opponents | 1 | The Unkindness of Deliverance |
| wh40krp_psychic: needs primitive: a single die multiplied by Psy Rating (1d5 x Psy Rating Energy ignoring Armour and TB on a failed Hard Toughness Test) in a sustained radius that blocks vision | 1 | Punish the Weak |
| wh40krp_psychic: needs primitive: a stasis area (occupants frozen and unharmable for 1d5 Rounds behind an impassable barrier) | 1 | Stasis Shell |
| wh40krp_psychic: needs primitive: a summon of 40K profiles (Psy Rating Imperial Guardsmen, Deathwatch core p. 376) over an Extended (2) action; the row's tail is the next power | 1 | Call to Arms |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (+2 Damage, Energy) after the Power Roll | 1 | Call Flame |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (1d10 + Psy Rating Impact without SB) with the Toxic (3) quality and Deadly Natural Weapons | 1 | Putrefying Embrace |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (1d10+SB Energy, not Primitive) after the Power Roll | 1 | Burning Fist |
| wh40krp_psychic: needs primitive: a sustained change to the unarmed profile (2d10 + 2 x SB Impact, Power Field, two-weapon attacks) | 1 | Malleus Hammerhand |
| wh40krp_psychic: needs primitive: a sustained conjured melee weapon (1d10 + Psy Rating + SB Rending, Pen Psy Rating) | 1 | Telekinetic Weapon |
| wh40krp_psychic: needs primitive: a sustained conjured melee weapon (a sword: Weapon Skill Test, 1d10 + 3 x Psy Rating Rending with Penetration); the row breaks at a page, its tail read from the OCR | 1 | Telekinetic Weapon |
| wh40krp_psychic: needs primitive: a sustained damage aura (each Round) that also burns the psyker | 1 | Holocaust |
| wh40krp_psychic: needs primitive: a sustained penalty the target may end with an Opposed Willpower Test each Turn (-5 x Psy Rating Willpower on Psy Rating foes) | 1 | Weaken Resolve |
| wh40krp_psychic: needs primitive: a sustained penalty the target may end with an Opposed Willpower Test each Turn (-5 x Psy Rating to WS, BS, S, Ag, Int, Fel) | 1 | Mind Worm |
| wh40krp_psychic: needs primitive: a sustained psychic weapon (manifested once, then struck with Willpower each Turn; Pen 2 x WP Bonus, cannot Parry) | 1 | Psychic Blade |
| wh40krp_psychic: needs primitive: a sustained storm area (-20 BS, a Strength Test or a Half Action only, visibility 1d10 m) with debris attacks and Fatigue on the psyker | 1 | Tempest |
| wh40krp_psychic: needs primitive: a target that must be a psyker or Daemon (40K cards carry no such trait) and Psychic Techniques barred | 1 | The Warp Unbound |
| wh40krp_psychic: needs primitive: a target that must have a Psy Rating (40K cards carry none): + 2 x Psy Rating Damage ignoring Armour and TB on melee hits and a Round without powers | 1 | True Strike |
| wh40krp_psychic: needs primitive: a telekinetic stand-in using Willpower for every Characteristic Test and Psy Rating as Strength Bonus | 1 | Precision Telekinesis |
| wh40krp_psychic: needs primitive: a trigger on slaying a foe | 1 | Butcher’s Offering |
| wh40krp_psychic: needs primitive: a wall area (an immobile barrier) with Agility Tests, catching fire, and 1d10+5 Energy ignoring Armour | 1 | Wall of Fire |
| wh40krp_psychic: needs primitive: an Initiative change mid-fight (Degrees of Success to Initiative) and Unnatural Perception | 1 | Preternatural Awareness |
| wh40krp_psychic: needs primitive: an Initiative change mid-fight (Willpower Bonus to Initiative, more per 10 Overbleed; Initiative modifiers apply only when the fight rolls Initiative) | 1 | Awareness |
| wh40krp_psychic: needs primitive: an area harming only creatures already damaged (Toughness Test or Psy Rating Rending Damage ignoring Armour and TB) | 1 | Dirge of Decay |
| wh40krp_psychic: needs primitive: an area penalty on everyone else in the radius (-10 to "physical actions", not a Test set the engine names) | 1 | Psychokinetic Storm |
| wh40krp_psychic: needs primitive: an area penalty on ranged attacks inside, into or out of the radius (by weapon class) and hindered flight; the row's tail is the next power's text | 1 | Tempest’s Wrath |
| wh40krp_psychic: needs primitive: an area that penalises Focus Power Tests and stuns daemons (40K cards carry no Daemonic trait) | 1 | Aether Doldrums |
| wh40krp_psychic: needs primitive: an automatic hit with the psyker's ranged weapon (no attack roll, no Dodge) | 1 | Divine Shot |
| wh40krp_psychic: needs primitive: an available object to throw (damage set by its weight) | 1 | Fling |
| wh40krp_psychic: needs primitive: an available object to throw (damage set by its weight); or the Fly trait | 1 | Lift |
| wh40krp_psychic: needs primitive: an effect only on an already wounded target (and Blood Loss) | 1 | Open Wounds |
| wh40krp_psychic: needs primitive: an obscuring area penalising melee and ranged attacks apart (-10 WS, -20 BS) for Degrees-of-Success Rounds | 1 | Psycho-kinetic Mist |
| wh40krp_psychic: needs primitive: catching fire (an Agility Test or set on fire) in a blast of 1d10 x Psy Rating Energy | 1 | Hellfire |
| wh40krp_psychic: needs primitive: catching fire automatically, in an area that grows each sustained Round | 1 | Inferno |
| wh40krp_psychic: needs primitive: control of an enemy's actions (a simple command for one Round, or the psyker splitting his Actions with the target, on an Opposed Willpower Test) (everyone in a radius, friend and foe) | 1 | Zone of Compulsion |
| wh40krp_psychic: needs primitive: control of an enemy's actions (it attacks the nearest target with its best weapon for Psy Rating Turns) | 1 | Soul’s Secrets Unleashed |
| wh40krp_psychic: needs primitive: control of an enemy's actions (it attacks the nearest target with its best weapon for Psy Rating Turns); the row breaks at a page, its tail read from the OCR | 1 | Lash of Submission |
| wh40krp_psychic: needs primitive: control of an enemy's actions (it may not attack the psyker and attacks whoever harms him, -10 to its other Tests) | 1 | Unnatural Obsession |
| wh40krp_psychic: needs primitive: control of an enemy's actions (the psyker splits his Actions with the dominated target) | 1 | Puppet Master |
| wh40krp_psychic: needs primitive: damage ignoring Armour but not Toughness Bonus (1d10 + 2 x WP Bonus Explosive) and Critical Effects on two locations | 1 | Soul Killer |
| wh40krp_psychic: needs primitive: damage ignoring Armour but not Toughness Bonus; and 40K Stunned (no Actions or Reactions, +20 to hit the target) | 1 | Psychic Scream |
| wh40krp_psychic: needs primitive: damage immunity by 40K weapon class (Primitive and SP immune, Bolt, Las, Plasma, Melta halved; weapon classes are not damage kinds) | 1 | Barrier |
| wh40krp_psychic: needs primitive: damage scaled by the target's Degrees of Failure in an Opposed Test (the engine reads the tester's own Degrees); and a random mutation on four Degrees | 1 | Gift of Chaos |
| wh40krp_psychic: needs primitive: damage scaled by the target's Degrees of Failure in an Opposed Test (the engine reads the tester's own Degrees); recast on a kill | 1 | Haemorrhage |
| wh40krp_psychic: needs primitive: damage that grows each sustained Round (ignoring Armour and Toughness) | 1 | Incinerate |
| wh40krp_psychic: needs primitive: damage that grows each sustained Round (ignoring Armour), ending on any Reaction | 1 | Incinerate |
| wh40krp_psychic: needs primitive: degrading a target's weapon or armour (craftsmanship, qualities, -2 AP) | 1 | Tendrils of Corrosion |
| wh40krp_psychic: needs primitive: denying Reactions to Psy Rating foes (no Parry or Dodge until the psyker's next Turn) | 1 | War Cry |
| wh40krp_psychic: needs primitive: denying the target its Reactions while sustained, and +10 to Dodge or Parry its attacks | 1 | Ebb and Flow |
| wh40krp_psychic: needs primitive: difficult ground (an Agility Test or fall when moving faster than a Half Move) | 1 | Field of Pestilence |
| wh40krp_psychic: needs primitive: directional armour (Armour Points equal to Psy Rating in a 90-degree arc, movable to an ally within 2m) | 1 | Psycho-kinetic Shield |
| wh40krp_psychic: needs primitive: disguised appearance (takes another person's form) | 1 | Mask of Deceit |
| wh40krp_psychic: needs primitive: divination or information (learns a foe's Armour, TB and powers) | 1 | Baleful Watcher |
| wh40krp_psychic: needs primitive: effects on allies (+10 Strength and Toughness to Psy Rating Battle-Brothers, more per cybernetic) | 1 | Deus Ex Ferrum |
| wh40krp_psychic: needs primitive: effects on allies (+20 to resist Fear and Pinning) | 1 | Inspiring Aura |
| wh40krp_psychic: needs primitive: effects on allies (+5 Intelligence and Perception, +5 per Degree, on Psy Rating allies other than the psyker) | 1 | Strength of Truth |
| wh40krp_psychic: needs primitive: effects on allies (+5 Strength and Toughness per two Degrees on allies) | 1 | Glory of the Just |
| wh40krp_psychic: needs primitive: effects on allies (+5 WS and BS, +5 per Degree) | 1 | Chorus of the Righteous |
| wh40krp_psychic: needs primitive: effects on allies (2 x Psy Rating Armour Points against ranged attacks only, in a sphere around the psyker) | 1 | Force Dome |
| wh40krp_psychic: needs primitive: effects on allies (Pinning and Fear immunity) | 1 | Inspire |
| wh40krp_psychic: needs primitive: effects on allies (Psy Rating Armour Points against attacks from outside a dome) | 1 | Telekine Dome |
| wh40krp_psychic: needs primitive: effects on allies (Psy Rating re-rolls of Tests and Damage) | 1 | Precognition |
| wh40krp_psychic: needs primitive: effects on allies (Wounds healed on Psy Rating allies and the psyker; Pinning removed) | 1 | Endurance |
| wh40krp_psychic: needs primitive: effects on allies (Wounds healed on Psy Rating allies; the row's tail is the next power's text) | 1 | Glory of the Emperor |
| wh40krp_psychic: needs primitive: effects on allies (a Reaction that prevents an attack's Damage on an ally and returns it to the attacker) | 1 | Reward of the Renegade |
| wh40krp_psychic: needs primitive: effects on allies (allied Orks ignore Fatigue, +5 x Psy Rating against Pinning and Fear) | 1 | Up An’ at ‘em! |
| wh40krp_psychic: needs primitive: effects on allies (allies attack by Reaction; enemies lose Actions) | 1 | Echoes of Malice |
| wh40krp_psychic: needs primitive: effects on allies (allies make an immediate Standard Attack) | 1 | His Will Be Done |
| wh40krp_psychic: needs primitive: effects on allies (allies use the Librarian's characteristic) | 1 | Paragon |
| wh40krp_psychic: needs primitive: effects on allies (an immediate Half Action with all enemies surprised) | 1 | Corax’s Ingenuity |
| wh40krp_psychic: needs primitive: effects on allies (damage reduction of Psy Rating on a touched ally, ending after one attack plus one per Degree) | 1 | Bastion of the Imperium |
| wh40krp_psychic: needs primitive: effects on allies (half Psy Rating melee Damage and a re-rolled Weapon Skill Test for allied Orks, the Weirdboy among them) | 1 | Warpath |
| wh40krp_psychic: needs primitive: effects on allies (ignoring Critical Damage) | 1 | Call of Faith |
| wh40krp_psychic: needs primitive: effects on allies (the Lightning Attack talent for Orks in the radius) | 1 | Warpath |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (+2 x Psy Rating WS and BS) | 1 | Prescience |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (+2 x Psy Rating to Evasion Tests) | 1 | Forewarning |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (Pinning removed, +10 against Fear; the row's description, read from the OCR, follows a table) | 1 | Inspire |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (ignore cover; the row breaks at a page, its tail is in the Haemorrhage row) | 1 | Perfect Timing |
| wh40krp_psychic: needs primitive: effects on allies (the psyker and Psy Rating allies in range) (the Fearless talent) | 1 | Mental Fortitude |
| wh40krp_psychic: needs primitive: enchanted ammunition (Warp Weapon and Blast on one shell) | 1 | Incendiary of Tzeentch |
| wh40krp_psychic: needs primitive: extra Damage on the first hit each Turn against one chosen foe | 1 | Eye of Oblivion |
| wh40krp_psychic: needs primitive: extra radii of Nurgle's Rot centred on targets (Nurgle's Rot itself is gapped) | 1 | Vile Contagion |
| wh40krp_psychic: needs primitive: fatigue levels and a Willpower Test to take each Reaction or Concentration action | 1 | Brain Fever |
| wh40krp_psychic: needs primitive: forbidding one chosen action (moving, a ranged or melee attack, or a power) on the target's next turn | 1 | Shackle Soul |
| wh40krp_psychic: needs primitive: forced repeat of the target's last action | 1 | Déjà Vu |
| wh40krp_psychic: needs primitive: healing each Round while sustained (1d5 Damage) and Fatigue removed | 1 | Regenerate |
| wh40krp_psychic: needs primitive: immunity to Flame weapons and halved Plasma and Melta damage (40K weapon classes are not damage kinds) | 1 | Endure Flames |
| wh40krp_psychic: needs primitive: immunity to Flame weapons, halved las, plasma and melta damage, and catching fire on melee contact | 1 | Flameshroud |
| wh40krp_psychic: needs primitive: immunity to Telepathy powers by Willpower comparison, and to Fear's effects | 1 | Mask of Shadows |
| wh40krp_psychic: needs primitive: immunity to Willpower penalties and Corruption, and Warp Weapon attacks treated as against a Holy target | 1 | Soul of Adamantium |
| wh40krp_psychic: needs primitive: knockback (thrown Psy Rating metres on an Opposed Strength Test); an available object to throw (damage set by its weight) | 1 | Mind Over Matter |
| wh40krp_psychic: needs primitive: knocked prone (40K Stand Action to rise) on a failed Willpower Test, and a forced shot from the target's ranged weapon at the nearest creature | 1 | Spasm |
| wh40krp_psychic: needs primitive: knocked prone (40K Stand Action to rise) on an Opposed Willpower against Strength Test; and 40K Fatigue levels per Degree | 1 | Push |
| wh40krp_psychic: needs primitive: leaving the fight and returning later (1d5 Rounds, a Willpower Test to act on return) | 1 | Time Fade |
| wh40krp_psychic: needs primitive: leaving the fight and returning later (as a Reaction, until the psyker's next Turn) with 1d10+5 Insanity Points | 1 | Shifting Lines of Fate |
| wh40krp_psychic: needs primitive: lost Half Actions on targets, or an extra Full Action on a passed Willpower Test | 1 | Warp Time |
| wh40krp_psychic: needs primitive: lost turns that repeat until a Willpower Test passes, with 2d10 ignoring Armour and TB on four Degrees of Failure | 1 | Word of the Emperor |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only | 1 | In Harm’s Way |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (-20) and +30 Concealment | 1 | Chameleon |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (-30 until the end of the next Turn) | 1 | Precognitive Dodge |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (-5 x Psy Rating, also on his own ranged attacks) and effects on allies in the radius | 1 | Storm Caller |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (and Stealth) | 1 | Invisibility |
| wh40krp_psychic: needs primitive: modifier to ranged attacks against the bearer only (and allies within 5 m x Psy Rating) | 1 | Blessed by the Emperor |
| wh40krp_psychic: needs primitive: modifiers to Focus Power Tests against or by the host (-20 for enemy Telepathy, +5 to his own), lasting days | 1 | Æther Worm |
| wh40krp_psychic: needs primitive: negate a number of incoming solid-projectile hits | 1 | Catch Projectiles |
| wh40krp_psychic: needs primitive: poison (Toxic) and Fatigue immunity; the other options are environmental | 1 | Cellular Control |
| wh40krp_psychic: needs primitive: possessing a willing ally's body | 1 | My Will, Obeyed |
| wh40krp_psychic: needs primitive: possessing the target's body (the psyker's mind takes it over, his own body left helpless) | 1 | Puppet Master |
| wh40krp_psychic: needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K Damage less Armour minus Pen and TB; energy applies the full DR and a profile needs an attack roll); plus Felling and Corruption | 1 | Bolt of Change |
| wh40krp_psychic: needs primitive: psychic damage with Penetration (a Focus Power hit dealing 40K Damage less Armour minus Pen and TB; energy applies the full DR and a profile needs an attack roll); plus catching fire and a suffocating smoke cloud | 1 | Conflagration |
| wh40krp_psychic: needs primitive: psychic damage with Penetration equal to a growing radius, and a vortex the psyker must keep sustaining (a Willpower Test each Turn); the row's tail is on the next page | 1 | Vortex of Doom |
| wh40krp_psychic: needs primitive: rage or flight imposed on everyone in a sustained 50 m radius (a Willpower Test each Round, resisted as Fear) | 1 | Storm of Malignancy |
| wh40krp_psychic: needs primitive: re-rolls of Characteristic Tests (Psy Rating per Round, for the psyker or allied Orks) and the Weird Fings table | 1 | We’z Gotta Be Lucky |
| wh40krp_psychic: needs primitive: re-rolls of failed attack and defence rolls (40K card attacks are not d100 Tests) | 1 | Precognition |
| wh40krp_psychic: needs primitive: retaliatory damage on anyone who hits the psyker (Psy Rating Energy Damage ignoring Armour and Toughness) | 1 | Fire Shield |
| wh40krp_psychic: needs primitive: retaliatory damage on anyone who hits the psyker in melee (with the Shocking quality) | 1 | Lightning Field |
| wh40krp_psychic: needs primitive: retaliatory damage when the psyker is damaged (blood spray: Agility Test or 1d10 E, Pen 5, Toxic) | 1 | Acidium Vitae |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the psyker himself (1d5 Intelligence each sustained Turn) with + 2 x Psy Rating on all his Tests | 1 | Vile Revelation |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 + Psy Rating Toughness) and Unnatural Toughness scaled by it | 1 | Life Leech |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 Intelligence each Turn) and 40K Stunned (no Actions or Reactions, +20 to hit the target) | 1 | Labyrinthine Conundrum |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 Strength, Toughness and Agility per Degree, less the target's Degrees on a Toughness Test) | 1 | Hex of Decrepitude |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (1d10 permanent Willpower per Degree of an Opposed Willpower Test); a Fatigue level on the psyker if he loses | 1 | Purgatus |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (2d10 + Psy Rating Strength, Toughness and Agility each Round) with Fatigue and 40K Stunned (no Actions or Reactions, +20 to hit the target) | 1 | Wither Hex |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (2d10 Willpower) and Unnatural Willpower the psyker gains from it | 1 | Psyphon |
| wh40krp_psychic: needs primitive: rolled characteristic damage on the target (2d10 Willpower) with Fatigue and the Shocking quality on a triggered Opposed Test | 1 | Pangs of Misery |
| wh40krp_psychic: needs primitive: structure damage and an earthquake (a Hard Agility Test to stay standing) over an Extended (5) Action | 1 | Hammer of the Emperor |
| wh40krp_psychic: needs primitive: suffocation (Toughness Tests and Fatigue each Round) | 1 | Last Breath |
| wh40krp_psychic: needs primitive: suffocation (a Full Action Toughness Test each Round) | 1 | Constrict |
| wh40krp_psychic: needs primitive: summoned 40K lesser daemons (one per Degree; no daemon card to summon); and Psychic Phenomena and Perils of the Warp (+20, powers forced to Push) | 1 | Sunder the Veil |
| wh40krp_psychic: needs primitive: sustained Strength Bonus multiplier with natural weapons | 1 | Hammerhand |
| wh40krp_psychic: needs primitive: sustained penalty the target may end with a Willpower Test each Turn | 1 | Heresy’s Price |
| wh40krp_psychic: needs primitive: sustained self-transformation (fire damage reduction, damage aura, Deadly Natural Weapons, Unnatural Toughness 3) | 1 | Molten Man |
| wh40krp_psychic: needs primitive: sustained self-transformation (fire immunity, damage aura, unarmed attacks with Pen and Power Field, +3 Toughness Bonus) | 1 | Molten Man |
| wh40krp_psychic: needs primitive: swapped appearance (the psyker and a target look like each other) | 1 | Mantle of Lies |
| wh40krp_psychic: needs primitive: the Concussive and Warp Weapon qualities on a Psychic Blast | 1 | Hellshriek |
| wh40krp_psychic: needs primitive: the Concussive quality (a Toughness Test or Stunned) on a Psychic Bolt | 1 | Psychic Shriek |
| wh40krp_psychic: needs primitive: the Crippling, Snare and Tearing qualities on a Psychic Blast (1d10+3 R in a Psy Rating radius); the row breaks at a page, its tail read from the OCR | 1 | Foul Cage |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (Malediction or Daemonic Mastery) | 1 | Daemon Wrack |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (Psy Rating Damage per Degree ignoring Armour) and a Focus Power penalty on psykers and sorcerers | 1 | Seal the Breach |
| wh40krp_psychic: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities) (Regeneration and Initiative for daemons in 20 m) | 1 | Black Channelling |
| wh40krp_psychic: needs primitive: the Felling (2), Tainted and Warp Weapon qualities (and one by alignment) on a Spray cone (2d10 + Psy Rating Energy, opposed by Agility); the row breaks at a box, its description read from the OCR | 1 | Wind of Chaos |
| wh40krp_psychic: needs primitive: the Flame quality (an Agility Test or catch fire) | 1 | Flame Breath |
| wh40krp_psychic: needs primitive: the Flame quality (an Agility Test or catch fire) on a Psychic Blast | 1 | Inferno |
| wh40krp_psychic: needs primitive: the Flame quality (an Agility Test or catch fire); a sustained aura blast each Turn | 1 | Fiery Form |
| wh40krp_psychic: needs primitive: the Flyer trait with its own Movement (Psy Rating) gained mid-fight | 1 | Wings of Sanguinius |
| wh40krp_psychic: needs primitive: the Frenzied state (Frenzy talent) imposed by a power (everyone in the radius) | 1 | Hatestorm |
| wh40krp_psychic: needs primitive: the Frenzied state (Frenzy talent) imposed by a power (spreading to another target per Degree) | 1 | Incite Rage |
| wh40krp_psychic: needs primitive: the Frenzied state (Frenzy talent) imposed by a power and Hatred (everyone in the radius); the row's tail is the next power's text | 1 | Maelstrom of Rage |
| wh40krp_psychic: needs primitive: the Hallucinogen Effects table (a gaze power) and Insanity Points | 1 | Vision of Hell |
| wh40krp_psychic: needs primitive: the Hallucinogenic (X) quality and Disorders | 1 | Befuddling Curse |
| wh40krp_psychic: needs primitive: the Hallucinogenic Effects table | 1 | Hallucination |
| wh40krp_psychic: needs primitive: the Haywire Field (weapons jam, machines seize) | 1 | Objuration Mechanicum |
| wh40krp_psychic: needs primitive: the Heavily Damaged condition, a Free Aim and a Reaction Willpower Test that cancels a psychic power | 1 | Blessing of Magnus |
| wh40krp_psychic: needs primitive: the Incorporeal and Hover traits gained mid-fight, and Psychic Strength | 1 | Aegis of Euphedros |
| wh40krp_psychic: needs primitive: the Incorporeal trait gained mid-fight (and Psy Rating as Agility Bonus for movement) | 1 | Flicker |
| wh40krp_psychic: needs primitive: the Incorporeal trait gained mid-fight (the psyker's astral form) | 1 | My Will, Manifest |
| wh40krp_psychic: needs primitive: the Mental Traumas table (on a failed Willpower Test) | 1 | Touch of Madness |
| wh40krp_psychic: needs primitive: the Multiple Arms trait gained mid-fight with a conjured unarmed profile (1d5 + Psy Rating Rending, Pen Psy Rating) | 1 | Ætheric Appendage |
| wh40krp_psychic: needs primitive: the Open Flame rule (a source of fire within Psy Rating metres the power originates from) (shaping an existing fire; a burst makes adjacent targets Test Agility or catch fire) | 1 | Sculpt Flame |
| wh40krp_psychic: needs primitive: the Psychic Barrage attack (one hit plus one per two further Degrees, as semi-auto fire, each dodgeable); with Pen 4 | 1 | Smite |
| wh40krp_psychic: needs primitive: the Psychic Blast attack (every target in the radius may Dodge as against an area attack; an energy packet cannot be dodged) (centred on the psyker); and pushing targets Psy Rating metres away | 1 | Shockwave |
| wh40krp_psychic: needs primitive: the Psychic Blast attack (every target in the radius may Dodge as against an area attack; an energy packet cannot be dodged); with the Toxic (3) quality, Pen Psy Rating and Pinning Tests | 1 | Rain of Foulness |
| wh40krp_psychic: needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, answered by the target's Dodge; an energy packet cannot be dodged); knocked prone 1d5 m back on 3 Degrees | 1 | Force Bolt |
| wh40krp_psychic: needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, answered by the target's Dodge; an energy packet cannot be dodged); one hit on each of Psy Rating targets each sustained Round | 1 | Storm of Force |
| wh40krp_psychic: needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, answered by the target's Dodge; an energy packet cannot be dodged); thrown 1d5 m and prone on 4 Degrees | 1 | Force Bolt |
| wh40krp_psychic: needs primitive: the Psychic Bolt attack (the Focus Power Test as the hit roll, answered by the target's Dodge; an energy packet cannot be dodged); with the Flame quality | 1 | Spontaneous Combustion |
| wh40krp_psychic: needs primitive: the Psychic Storm attack (one hit per Degree of Success, as full-auto fire, each dodgeable) | 1 | Force Storm |
| wh40krp_psychic: needs primitive: the Psychic Storm attack (one hit per Degree of Success, as full-auto fire, each dodgeable); with the Flame quality | 1 | Sunburst |
| wh40krp_psychic: needs primitive: the Regeneration (X) trait gained mid-fight (a Toughness Test each Turn to heal, + Psy Rating) | 1 | Regeneration |
| wh40krp_psychic: needs primitive: the Shock Table (+10 x Psy Rating, on an Opposed Willpower Test) | 1 | Terrify |
| wh40krp_psychic: needs primitive: the Shock Table (on failed Willpower Tests, +10 per 5 Overbleed) | 1 | Terrify |
| wh40krp_psychic: needs primitive: the Shocking quality (1d10 + Psy Rating Rending ignoring Armour and Toughness, Stun on a Toughness Test) | 1 | Death Grip |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); half Damage to another target within 3 m per Degree of Success | 1 | Frazzle |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); with Warp Weapon and a forced head hit | 1 | Psychic Scream |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); with psychic Pen 3 | 1 | Lightning Arc |
| wh40krp_psychic: needs primitive: the Shocking quality (a Toughness Test or Stunned); with psychic Pen 5 on every opponent in range | 1 | Lightning Storm |
| wh40krp_psychic: needs primitive: the Spray and Flame qualities (a heavy flamer shot: cone, Agility Test to avoid, catching fire) with Pen 2 x Psy Rating | 1 | Avenger |
| wh40krp_psychic: needs primitive: the Tearing quality on the psyker's next hits | 1 | Death’s Messenger |
| wh40krp_psychic: needs primitive: the Unreliable quality on the target's weapons and a curse lasting days | 1 | Evil Eye |
| wh40krp_psychic: needs primitive: the Warp Weapon quality (ignores mundane Armour, not TB) | 1 | Hellish Blast |
| wh40krp_psychic: needs primitive: the Warp Weapon quality (ignores mundane Armour, not TB) on the psyker's held melee weapon (sustained) | 1 | Warp Weapon |
| wh40krp_psychic: needs primitive: the Warp Weapon quality (ignores mundane Armour, not TB); with Shocking and rolled characteristic damage each Turn per Degree | 1 | Mindscourge |
| wh40krp_psychic: needs primitive: the mutant trait on 40K cards (it affects only mutants and Navigators); a Fear (1) rating and a Willpower Test each Turn against 1d10 Rending ignoring Armour and TB | 1 | Rebuke the Mutant |
| wh40krp_psychic: needs primitive: the psyker imperceptible to targets that fail a Willpower Test (they cannot attack him directly) | 1 | See Me Not |
| wh40krp_psychic: needs primitive: traits gained mid-fight (Natural Armour, Natural Weapons, Multiple Arms, Flyer...) | 1 | Flesh Mould |
| wh40krp_psychic: needs primitive: traits gained mid-fight (one of Flier, Natural Armour (2), Natural Weapons at 1d10 + SB and others per manifestation); the row breaks, its tail read from the OCR | 1 | Shape Flesh |
| wh40krp_psychic: needs primitive: transformation of the target into another creature (a Squig, on Damage over twice its TB) | 1 | I’z Gunna Squig Ya! |
| wh40krp_psychic: needs primitive: two Lightning Attacks in one Turn at +5 per Degree (40K two-weapon multiple attacks) and Fatigue when it ends | 1 | The Six Blades of Prosepheron |
| wh40krp_psychic: needs primitive: two sustained spectral attackers that hit unless Dodged or Parried (Rending, Pen 3 x Psy Rating) and the Shock Table; the row's tail is the next power's text | 1 | Fury of the Wolf Spirits |
| wh40krp_psychic: needs primitive: vehicles and weapon jams | 1 | Machine Curse |
| wh40krp_psychic: needs primitive: weapon jams (a Willpower Test jams one weapon in range) and machines stopped for a Round | 1 | Weapon Jinx |
| wh40krp_psychic: needs primitive: weapon qualities chosen per Degree for the psyker's force weapon (Flame, Power Field, Tearing, Felling, Warp Weapon...) | 1 | Blade of Baleful Might |
| wh40krp_psychic: no combat effect in the engine vocabulary | 1 | Psychic Stench |
| wh40krp_psychic: source: no combat rule in the text (+10 to Charm, Intimidate and Deceive against listeners) | 1 | Whispers of the Warp |
| wh40krp_psychic: source: no combat rule in the text (+10 to one non-combat Test) | 1 | Knack |
| wh40krp_psychic: source: no combat rule in the text (a bonus to the next Interaction Test) | 1 | Defraud |
| wh40krp_psychic: source: no combat rule in the text (a light source and an Open Flame; too unwieldy to be a weapon) | 1 | Manifest Flame |
| wh40krp_psychic: source: no combat rule in the text (a light source that gives no heat) | 1 | Torch |
| wh40krp_psychic: source: no combat rule in the text (a physical disguise) | 1 | Mask of Flesh |
| wh40krp_psychic: source: no combat rule in the text (a psychic beacon for navigation) | 1 | Beacon |
| wh40krp_psychic: source: no combat rule in the text (a reading that answers one question) | 1 | Personal Augury |
| wh40krp_psychic: source: no combat rule in the text (a rift for travel up to 10 km x Psy Rating, an Extended Action) | 1 | The Gate of Infinity |
| wh40krp_psychic: source: no combat rule in the text (a telepathic link to talk, -30 to lie) | 1 | Common Thoughts |
| wh40krp_psychic: source: no combat rule in the text (a telepathic suggestion; +20 to Interaction Skills) | 1 | Suggestion |
| wh40krp_psychic: source: no combat rule in the text (a travel gate: Extended Action (3), kilometres of range, 12 hours' recovery) | 1 | Gate of Infinity |
| wh40krp_psychic: source: no combat rule in the text (an Extended contest of wills that prepares later domination) | 1 | Seed Mind |
| wh40krp_psychic: source: no combat rule in the text (an illusory double for Deceive Tests, it cannot fight) | 1 | Cedron’s Twin |
| wh40krp_psychic: source: no combat rule in the text (astropathic messages across the void, the row's tail is the next power's text) | 1 | Astrotelepathy |
| wh40krp_psychic: source: no combat rule in the text (astropathic messages; cannot be used during combat) | 1 | Astral Telepathy |
| wh40krp_psychic: source: no combat rule in the text (boosts another psyker's Divination powers) | 1 | Auto-séance |
| wh40krp_psychic: source: no combat rule in the text (calls a prepared hand-held item to the psyker's hand) | 1 | Call Item |
| wh40krp_psychic: source: no combat rule in the text (detects living creatures in range) | 1 | Sense Presence |
| wh40krp_psychic: source: no combat rule in the text (drowns out all sound in range for one Round) | 1 | Warp Howl |
| wh40krp_psychic: source: no combat rule in the text (erases or implants memories by touch) | 1 | Alter Memories |
| wh40krp_psychic: source: no combat rule in the text (fewer Corruption Points gained) | 1 | Pass Unscathed |
| wh40krp_psychic: source: no combat rule in the text (fine manipulation at range; the row's tail is the Telekinetic Weapon power's text) | 1 | Precision Telekinesis |
| wh40krp_psychic: source: no combat rule in the text (hinders psychic and technological detection) | 1 | White Noise |
| wh40krp_psychic: source: no combat rule in the text (locates a familiar object or person) | 1 | Psycholocation |
| wh40krp_psychic: source: no combat rule in the text (locates a known object or person) | 1 | Divination |
| wh40krp_psychic: source: no combat rule in the text (locates minds across the void at void-unit range) | 1 | Quest for Warmth |
| wh40krp_psychic: source: no combat rule in the text (moves objects within 30m; no effect on living targets) | 1 | Spectral Hands |
| wh40krp_psychic: source: no combat rule in the text (projects the mind to speak with a known creature across a solar system) | 1 | Projection |
| wh40krp_psychic: source: no combat rule in the text (reads an aura: information only) | 1 | Soul Sight |
| wh40krp_psychic: source: no combat rule in the text (reads psychic impressions from an object over an Extended Action) | 1 | Psychometry |
| wh40krp_psychic: source: no combat rule in the text (rewrites memories over 2d5 Rounds) | 1 | Reprogram |
| wh40krp_psychic: source: no combat rule in the text (senses warp taint) | 1 | Detect Taint |
| wh40krp_psychic: source: no combat rule in the text (the target forgets meeting the psyker) | 1 | Forget Me |
| wh40krp_psychic: source: no combat rule in the text (vermin arrive after 2d10 minutes and do not serve) | 1 | Call Creatures |
| wh40krp_psychic: source: no combat rule in the text (vertical movement up to Psy Rating metres) | 1 | Levitation |
| wh40krp_psychic: source: no combat rule in the text (withers plant life) | 1 | Wither |
| wh40krp_psychic: source: the protection is Table 6-1: Mind Ward, which is not in the row | 1 | Mind Ward |
| wh40krp_psychic: untranslated | 1 | Holocaust of Torment |
| wh40krp_talent: needs primitive: 40K Critical Damage (+1d5-1 Damage when a melee hit causes Critical Damage) | 1 | Crippling Strike |
| wh40krp_talent: needs primitive: 40K Critical Damage and Size classes (+3 Damage on Critical Effects against Hulking or larger creatures) | 1 | Beast Hunter |
| wh40krp_talent: needs primitive: 40K critical damage (Righteous Fury rolled twice, the higher taken, on three or more Degrees) | 1 | Righteous Blow |
| wh40krp_talent: needs primitive: 40K two-weapon fighting (the off-hand and Two-Weapon Wielder penalties this talent reduces); one Test fires both pistols | 1 | Gunfighter Saint |
| wh40krp_talent: needs primitive: Fate Points spent for extra Degrees on an Opposed psychic Test | 1 | Mental Maze |
| wh40krp_talent: needs primitive: Indirect weapons and Pinning Tests from their hits | 1 | Calculated Barrage |
| wh40krp_talent: needs primitive: Indirect weapons and scatter | 1 | Bombardier |
| wh40krp_talent: needs primitive: Only War Comrades and Orders (+1 Damage per Comrade in a Ranged Volley Order, max +3, with las weapons) | 1 | Lasgun Volley |
| wh40krp_talent: needs primitive: Only War Comrades and Orders (+5 to Volley and Close Quarters Orders) | 1 | Veteran Comrade |
| wh40krp_talent: needs primitive: Opposed Tests against psychic powers (Psy Rating doubled in them; powers carry no tag a resistance can read) | 1 | Bastion of Iron Will |
| wh40krp_talent: needs primitive: Proven, Felling and Razor-Sharp weapon qualities and Elite or Master creature tiers | 1 | Honour or Death |
| wh40krp_talent: needs primitive: Pushing psychic powers and Psychic Phenomena (+1 Psy Rating when Pushing) | 1 | Child of the Warp |
| wh40krp_talent: needs primitive: Surprised or Unaware targets (attacks gain Proven (3) against them) | 1 | Deathwing Assault |
| wh40krp_talent: needs primitive: Tearing on the doubled-dice idiom (awaiting owner ruling); this talent rolls one extra die and keeps the highest with Tearing melee weapons; the row is the talent table line, its description read from the OCR | 1 | Flesh Render |
| wh40krp_talent: needs primitive: Unaware targets (+1 Damage per two further Degrees of Success against them) | 1 | Ambush |
| wh40krp_talent: needs primitive: a Fear rating gained when attacking from unseen (Fear (1), or +1) | 1 | Ded Sneaky |
| wh40krp_talent: needs primitive: a Focus Power Test bonus from a slain sacrificial victim (+5 per Degree of a Forbidden Lore Test) and Psychic Phenomena and Perils of the Warp burst through the victim | 1 | Sacrifice |
| wh40krp_talent: needs primitive: a Power Roll modifier from a talent (power rows read only Psy Rating and Willpower Bonus) (+1 per selection; read from the OCR) | 1 | Power Well |
| wh40krp_talent: needs primitive: a Power Roll modifier from a talent (power rows read only Psy Rating and Willpower Bonus) (+2 for one Discipline) | 1 | Discipline Focus |
| wh40krp_talent: needs primitive: a Power Roll modifier from a talent (power rows read only Psy Rating and Willpower Bonus) (Willpower Bonus added per 2 Damage self-inflicted; read from the OCR) | 1 | Corpus Conversion |
| wh40krp_talent: needs primitive: a Weapon Skill-only penalty on a foe (-10, -5 more per Degree) from an Opposed Charm against Willpower Test | 1 | Combat Flair |
| wh40krp_talent: needs primitive: a Willpower Test that negates any psychic power affecting the bearer (powers carry no tag a resistance can read), paid with a Fate Point per mission; the row is the talent table line, its description read from the OCR | 1 | Abhor the Witch |
| wh40krp_talent: needs primitive: a Willpower Test to ignore a psychic power aimed at the character (an Infamy Point spent; Frenzy on a failure) | 1 | Blood God’s Contempt |
| wh40krp_talent: needs primitive: a chosen weapon or armour with a random curse (Table 4-5); the row breaks into Table 4-4, its curse table in the Double Team row | 1 | Cursed Heirloom |
| wh40krp_talent: needs primitive: a daemonic transformation (Daemonic, From Beyond and Warp Instability traits and a -10 Willpower presence for 10 Rounds) | 1 | Daemonic Essence |
| wh40krp_talent: needs primitive: a per-casting Psy Rating bonus (+1 for a Half Action longer Focus Power Test), Psychic Phenomena and Perils of the Warp; row truncated, read from the OCR | 1 | Blasphemous Incantation |
| wh40krp_talent: needs primitive: a re-roll of a failed arcana for 1d5 self-Damage, -20 to resist disease and poison and +1d10 from Toxic hits | 1 | Fuelled by Flesh |
| wh40krp_talent: needs primitive: a temporary Psy Rating with chosen powers (Psy Rating 4 for 10 Rounds; an automatic Wound per 9 rolled) | 1 | Power of the Warp |
| wh40krp_talent: needs primitive: a warded area that strips the Daemonic trait from a chosen daemon and bars it (Very Hard Willpower Test to cross) | 1 | Rite of Banishment |
| wh40krp_talent: needs primitive: a weapon range modifier (melta range + 2 x Ballistic Skill Bonus metres) | 1 | Melta Weapon Expertise |
| wh40krp_talent: needs primitive: a weapon striking its own wielder (Eviscerator self-hits) | 1 | Chain Weapon Expert |
| wh40krp_talent: needs primitive: an Armour Point bonus on the locations the armour covers (+2; a dr modifier ignores Penetration and reaches unarmoured locations); the row is the talent table line, its description read from the OCR | 1 | Armour-Monger |
| wh40krp_talent: needs primitive: an attack and damage bonus against daemons (+10 Weapon Skill and +2 melee Damage, read from the OCR; 40K cards carry no daemon type) | 1 | Slayer of Daemons |
| wh40krp_talent: needs primitive: an attack modifier against one declared enemy (+10 Weapon Skill) and effects on allies | 1 | Transcendent Hate |
| wh40krp_talent: needs primitive: automatic fire (semi- and full-auto extra hits allocated within 5m) | 1 | Storm of Iron |
| wh40krp_talent: needs primitive: bonus Degrees on a Focus Power Test paid with Toughness Damage and Corruption | 1 | Corpus Conversion |
| wh40krp_talent: needs primitive: characteristic changes that re-derive the card (S and T +10 change damage and DR) and the Machine (7) trait | 1 | Exemplar of Metal |
| wh40krp_talent: needs primitive: control of an enemy's actions (commands a Machine creature of Intelligence 20 or less on an Opposed Tech-Use Test) | 1 | Subversive Programming |
| wh40krp_talent: needs primitive: craftsmanship on 40K weapon and armour profiles (one item made Exceptional or Master-Crafted) | 1 | Artificer |
| wh40krp_talent: needs primitive: degrees-of-success riders (+1 Damage per two extra Degrees with las weapons) | 1 | Las Weapon Mastery |
| wh40krp_talent: needs primitive: degrees-of-success riders (+2 Degrees in a one-on-one melee) | 1 | Duelist |
| wh40krp_talent: needs primitive: degrees-of-success riders (+2 Penetration per two extra Degrees with melta weapons) | 1 | Melta Weapon Mastery |
| wh40krp_talent: needs primitive: degrees-of-success riders (-5 to the target's Dodge per extra Degree with las weapons) | 1 | Las Weapon Expertise |
| wh40krp_talent: needs primitive: degrees-of-success riders (one extra Degree on semi- or full-auto Bolt fire without a Move Action) | 1 | Bolter Drill |
| wh40krp_talent: needs primitive: degrees-of-success riders (one extra Degree on semi- or full-auto Las fire without a Move Action) | 1 | Lasgun Barrage |
| wh40krp_talent: needs primitive: effects on allies (+5 against Fear and Pinning for the squad after a Trade (Cook) Test before the fight) | 1 | Excellent Cook |
| wh40krp_talent: needs primitive: effects on allies (extends Hatred's +10 Weapon Skill against the hated group to allies on a Charm Test) | 1 | Litany of Hate |
| wh40krp_talent: needs primitive: effects on allies (other members of the group may use the character's Intelligence Bonus for Initiative); the row is the talent table line, its description read from the OCR | 1 | Combat Formation |
| wh40krp_talent: needs primitive: frenzy (characteristic swings, immunity to fear, pinning and stun, forced melee), charge bonus, and an extra attack by Reaction on All-Out Attack hits | 1 | Berserker |
| wh40krp_talent: needs primitive: ganging up (the outnumbering bonus in melee) (allies take none of its penalties for a Round; +10 to armsmen in a boarding action) | 1 | Master & Commander |
| wh40krp_talent: needs primitive: ignoring the effects of injury, Fatigue and Stunning for the fight (40K Critical Effects, Fatigue and Stunned) | 1 | Duty Unto Death |
| wh40krp_talent: needs primitive: minions who take hits for the character (an Agility Test within Agility Bonus metres) | 1 | Unholy Devotion |
| wh40krp_talent: needs primitive: re-roll of the attacker's own missed attack, a second Parry Reaction, a riposte after a Parry, ganging up and a free move after attacking | 1 | Blade Dancer |
| wh40krp_talent: needs primitive: retaliatory damage on a psyker who targets this character (the psyker's Willpower Test or 1d10 + Willpower Bonus Damage); plus +10 to resist psychic effects and re-rolls against mind powers | 1 | Mental Aegis |
| wh40krp_talent: needs primitive: retaliatory damage on a psyker who targets this character (the psyker's Willpower Test or 1d10 + Willpower Bonus Damage); the row is the summary line, the effect read from the OCR of the book page | 1 | Mental Fortress |
| wh40krp_talent: needs primitive: spending a Fate Point after a ranged kill (a Command Test: +5 per Degree to allies' and -5 per Degree to foes' next WS or BS Test in 10 m) | 1 | Final Judgement |
| wh40krp_talent: needs primitive: spending a Fate Point and Unnatural Agility or Strength gained mid-fight, with a Fatigue level each Round | 1 | Cybernetic Boost |
| wh40krp_talent: needs primitive: spending a Fate Point for +Degrees of Success Damage and Pen on one ranged attack | 1 | Eye of Vengeance |
| wh40krp_talent: needs primitive: spending a Fate Point for Unnatural Strength until the end of the Turn, with as many Fatigue levels | 1 | Feat of Strength |
| wh40krp_talent: needs primitive: spending a Fate Point to regain Wounds (1d5 + Toughness Bonus) and remove a Fatigue level | 1 | Abiding Resilience |
| wh40krp_talent: needs primitive: spending a Fate Point to turn a ranged Damage die's 1 into a 10 | 1 | Death Serves the Righteous |
| wh40krp_talent: needs primitive: spending an Infamy Point for +Degrees of Success Damage and Pen on one ranged attack | 1 | Eye of Vengeance |
| wh40krp_talent: needs primitive: talent grants chosen by career (each granted talent is its own row; the Imperial Psyker gains one Wound) | 1 | Sicarius Tutoring |
| wh40krp_talent: needs primitive: talent grants chosen by cult type (skills, +5 Fellowship and talents such as Hardy or Frenzy, each its own row) | 1 | Cult Briefing |
| wh40krp_talent: needs primitive: the 40K Charge action with a jump pack (+1d10 Damage per two Degrees, at most 2d10); the row is the talent table line, its description read from the OCR | 1 | Death From Above |
| wh40krp_talent: needs primitive: the Aim action (a Free Aim once per encounter with the chosen group; the row's text continues in the Modify Payload row) | 1 | Ranged Weapon Expert |
| wh40krp_talent: needs primitive: the Blast and Smoke qualities (a Tech-Use Test raises a prepared grenade's Damage and Blast); the row's tail is Ranged Weapon Expert's text | 1 | Modify Payload |
| wh40krp_talent: needs primitive: the Blood Loss condition and First Aid | 1 | Swift Suture |
| wh40krp_talent: needs primitive: the Daemonic trait on 40K cards (the power affects only daemons or warp entities); Warp Instability Tests in a Willpower Bonus radius, 1d5 per Degree of Failure ignoring Armour and TB | 1 | Aura of Faith |
| wh40krp_talent: needs primitive: the Frenzied state (combat bonuses in a psychotic rage) | 1 | Frenzy |
| wh40krp_talent: needs primitive: the Maximal quality (a fire mode adding Damage, Penetration and Blast) | 1 | Plasma Weapon Mastery |
| wh40krp_talent: needs primitive: the Overheats quality (overheats only on 96+ or a Jam) | 1 | Plasma Weapon Expertise |
| wh40krp_talent: needs primitive: the Proven (X) quality (X = half Ballistic Skill Bonus) | 1 | Solid Projectile Weapon Mastery |
| wh40krp_talent: needs primitive: the Shocking quality (a Toughness Test or Stunned) (a 10 m or melee attack of 1d10 + WP Bonus Energy, Pen WP Bonus, boosted by spending Wounds) | 1 | Electro Illumination |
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
| wh40krp_talent: source: no combat rule in the text (+10 to Command in a Social Conflict) | 1 | Air of Authority |
| wh40krp_talent: source: no combat rule in the text (Infamy Tests after killing an ally or Minion) | 1 | Betrayer |
| wh40krp_talent: source: no combat rule in the text (lifts or calls unsecured metal objects; cannot attack with them) | 1 | Call of Iron |
| wh40krp_talent: source: no combat rule in the text (resources and currency) | 1 | Excessive Wealth |
| wh40krp_talent: source: no combat rule in the text (study and recall) | 1 | Conditioned Intellect |
| wh40krp_talent: source: no combat rule in the text (vehicle Operate Tests) | 1 | Ace Operator |
| wh40krp_talent: source: no combat rule in the text (wins ties on Opposed Pilot and Interaction Tests) | 1 | Best of the Best |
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

## 40K tabletop unit names

A 40K codex profile is not a conversion source (system-translator
`source-protocols.md`: FFG sourcebooks only), so the 106 unit names of the
Codex `wh40k_wargame` rows never become fighters from their tabletop numbers.
`scripts/importers/codex_wh40krp_lib/tabletop.py` lists every name once: 17
fight as the FFG roleplay stat block of the same unit, 89 have no fighter and
stop with the reason. Of those 89, 64 have no FFG stat block in any book; the
other 25 (tanks, transports, bikes and Dreadnoughts) are printed by FFG as
vehicle profiles, and those are NOT converted yet: the engine has no 40K
vehicle rules (Structural Integrity, facing armour, crew or pilot
characteristics). That is unfinished work, not a missing source.

`python fight.py "Great Harlequin" hobgoblin` (or `great-harlequin`, or
`great-harlequin-wh40k`) runs `troupe-master-40k` and says so in its notes.

| Tabletop name | Fighter | FFG stat block |
|---|---|---|
| Space Marine | `space-marine-40k` | Space Marine, Black Crusade: Core Rulebook |
| Servitor | `servitor-40k` | Servitor, Only War: Core Rulebook |
| Ork | `ork-boy-40k` | Ork Boy, Dark Heresy: Creatures Anathema |
| N0b | `nob-40k` | Nob, Only War: Enemies of the Imperium |
| Warboss | `warboss-40k` | Warboss, Only War: Enemies of the Imperium |
| Runtherd | `runtherd-40k` | Runtherd, Rogue Trader: The Koronus Bestiary |
| Dire Avenger | `dire-avenger-40k` | Dire Avenger, Dark Heresy: Creatures Anathema |
| SwoopingHwk | `swooping-hawk-40k` | Swooping Hawk, Rogue Trader: The Koronus Bestiary |
| Dark Reaper | `dark-reaper-40k` | Dark Reaper, Rogue Trader: The Koronus Bestiary |
| Farseers | `eldar-farseer-40k` | Eldar Farseer, Rogue Trader: The Navis Primer |
| Termagant | `termagant-40k` | Termagant, Deathwatch: Core Rulebook |
| Harlequ~n | `harlequin-40k` | Harlequin, Black Crusade: Core Rulebook |
| Harlequin | `harlequin-40k` | Harlequin, Black Crusade: Core Rulebook |
| Shadowseer | `shadowseer-40k` | Shadowseer, Black Crusade: Core Rulebook |
| Death Jester | `death-jester-40k` | Death Jester, Black Crusade: Tome of Excess |
| Great Harlequin | `troupe-master-40k` | Troupe Master, Black Crusade: Tome of Excess |
| Gt Harlequin | `troupe-master-40k` | Troupe Master, Black Crusade: Tome of Excess |

Three of those blocks have no Codex row and are read from the owner's PDF of
the book (`python scripts/importers/codex_wh40krp.py --books`): Termagant
(Deathwatch core p. 372), Servitor (Only War core p. 372) and Eldar Farseer
(The Navis Primer p. 126). The profile-box text stays in
`private/source-repairs/codex_wh40krp_books.json`;
`data/codex_wh40krp/book_blocks.json` holds the parsed numbers with the
text's sha256 and page.

No fighter (the tabletop profile is not used instead). The Dreadnought,
vehicle, bike and Venom rows have an FFG vehicle profile that is not converted
yet; every other row has no FFG stat block:

| Names | Why |
|---|---|
| Lord Dante, Dante, Brother-Captain Tycho, Cpt. Tycho, Tycho, Mephiston, Brother Corbulo, Corbulo, Chaplain Lemartes, Lemartes, Marneus Calgar, Marneus Calqar, Cato Sicarius, Varro Tigurius, Ortan Cassius, Sergeant Telion, Antaro Chronus, Chronus, Pedro Kantor, Darnath Lysander, Kayvaan Shrike, Vulkan He'stan, Kor'sarro Khan | A named Chapter character: no FFG book prints a stat block for him (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Death Company, Company, Honor Guard, Honour Guard, Veteran, Veteran Sgt, Chaplain, Librarian, Captain, Company Captain, Terminator, Terminator Sergeant, Techmarine, Scout, Scout Sergeant, Chapter Master, Chapter Champion, Company Champion, Apothecary, Space Marine Sergeant, Space Marine Sgt, Master of the Forge | No FFG stat block of this Space Marine rank or squad: the FFG lines print one Space Marine adversary (Black Crusade core, 'Space Marine') and build the rest as Deathwatch player characters (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Damned Legionnaire, Damned Sergeant | The Legion of the Damned Battle-Brother of Deathwatch: Honour the Chapter (PDF p. 121) is a template added to a fallen player character's own profile (+2d10 WS, Wounds +10), not a stat block: it has no characteristics of its own |
| Dreadnought, Venerable Dreadnought, Ironclad Dreadnought, Ironclad | FFG prints the Dreadnought as a walker chassis (Deathwatch: Rites of Battle, chapter IV, PDF pp. 181-182): Strength, Toughness, Structural Integrity and facing armour, with Weapon Skill, Ballistic Skill and the rest marked 'Uses Pilot Stats'. Needs the 40K vehicle rules and an owner ruling on the interred pilot |
| Furioso Dreadnought, Furioso | FFG prints the Dreadnought as a walker chassis (Deathwatch: First Founding, PDF p. 42, on the Rites of Battle rules): Strength, Toughness, Structural Integrity and facing armour, with Weapon Skill, Ballistic Skill and the rest marked 'Uses Pilot Stats'. Needs the 40K vehicle rules and an owner ruling on the interred pilot |
| Drop Pod, Land Raider, Land Raider Crusader, Land Raider Redeemer, Land Speeder, Land Speeder Storm, Predator/Baal Predator, Razorback, Rhino, Vindicator, Whirlwind | FFG prints this as a vehicle profile only (Deathwatch: Rites of Battle, chapter IV): Structural Integrity and facing armour, no characteristics or Wounds, and the weapons fire on the crew's Ballistic Skill, which the profile does not print. Needs the 40K vehicle rules and an owner ruling on the crew |
| Predator | The tabletop Predator is the battle tank. FFG prints this as a vehicle profile only (Deathwatch: Rites of Battle, chapter IV): Structural Integrity and facing armour, no characteristics or Wounds, and the weapons fire on the crew's Ballistic Skill, which the profile does not print. Needs the 40K vehicle rules and an owner ruling on the crew. The fighter predator-40k is another thing: the Koronus Bestiary's generic predatory beast |
| Biker, Biker Sergeant, Space Marine Biker, Scout Biker, Scout Biker Sergeant, Attack Bike | A Space Marine on a bike: FFG prints the Space Marine Bike and its Attack Bike upgrade as a vehicle profile (Deathwatch: Rites of Battle, chapter IV, PDF p. 176) ridden by a player character, and no stat block of the rider |
| Harlequin Jetbike, Harl. Jetbike, Harl. Jetbike Ld | No FFG Harlequin jetbike: the only Eldar jetbike profile is the Dark Eldar Reaver Jetbike, a vehicle (Rogue Trader: The Soul Reaver, PDF p. 140) |
| Venom | FFG prints this as a vehicle profile only (the Dark Eldar Venom, Rogue Trader: The Soul Reaver, PDF p. 140): Structural Integrity and facing armour, no characteristics or Wounds, and the weapons fire on the crew's Ballistic Skill, which the profile does not print. Needs the 40K vehicle rules and an owner ruling on the crew |
| Troupe leader, Troupe Ld, Solitaire | No FFG stat block: the Harlequin blocks are the Harlequin, Shadowseer (Black Crusade core), Death Jester and Troupe Master (Tome of Excess); the Troupe Master is the Great Harlequin, and no book prints the squad leader or the Solitaire (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Bigboss, Madboy | No FFG stat block: the Ork blocks (Boy, Nob, Meganob, Warboss, Runtherd, Mekboy, Weirdboy and others) include no second-edition Bigboss, and Madboyz are an Insanity rule for Ork player characters (Rogue Trader: Into the Storm, The Navis Primer), not a block (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Electro Priests | No FFG stat block: Dark Heresy: The Lathe Worlds gives the Electro-Priest as a player background and career ranks only (PDF p. 12) (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Champion, Hero, MightyHero, MlghtyHero | A second-edition generic character tier (Champion, Hero, Mighty Hero) of the Codex Imperialis army lists, not a unit: no FFG block corresponds |
| Lord | The Squat Ancestor Lord: no FFG book prints a Squat stat block (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Beastman, Hound | No FFG stat block of the Chaos Beastman or the Hound of Chaos (the Flesh Hound of Khorne is a daemon, another creature) (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
| Hybrid | No FFG stat block of the Genestealer Hybrid: the books state the Genestealer, Purestrain Genestealer and Broodlord only (searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, Rogue Trader, Deathwatch, Black Crusade and Only War book under I:/Sourcebooks/_text/Warhammer/40K Roleplay) |
