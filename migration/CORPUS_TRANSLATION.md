# Corpus translation continuation

The existing Codex worklists and private conversion records are the inputs to
the Corpus Mass Translator pipeline. Each candidate uses System Translator
and its category workflow. The working reference files for this pass were
Corpus Mass Translator 1.0.0 (`pipeline-phases.md`,
`wargame-profile-conversion.md`) and System Translator 1.0.0
(`exchange-rates.md`, `category-workflows.md`, `source-protocols.md`,
`calibration-catalog.md`), from the construction plugin.

## 10 December 2026 intake

GitHub `main` was `c622ca57`. The private input was
`private/codex_translation/tr-*-queue.json` and the corresponding
`private/codex-build/engine_data.json`.

| Saved queue | Rows | Distinct source keys |
|---|---:|---:|
| 40K arms and armour | 493 | 493 |
| 40K gear | 275 | 275 |
| 40K psychic powers and adversaries | 386 | 386 |
| 40K talents | 549 | 549 |
| D&D 5e | 423 | 423 |
| Other editions | 341 | 341 |
| WFRP | 297 | 296 |
| **Total** | **2,764** | **2,763** |

The WFRP Cross-Breed / Cross-breed spelling alias is one effect, with separate
book page and access-roll receipts on pp. 172, 174, 175 and 177. Preserve the
four receipts if registering the effect.

| Existing evidence | Distinct keys |
|---|---:|
| Source-matched engine drafts on main, with open mechanics | 2 |
| Source-matched engine drafts outside main, with open mechanics | 53 |
| Paper-only talent records | 26 |
| Table heading without an independent entry | 1 |
| No accepted draft or translation receipt | 2,681 |

The 53 drafts comprise 39 arms and armour rows on the local `tr-40k-arms`
branch and 14 talents in [PR #346](https://github.com/CFhacky/the-new-path-engine/pull/346).
The arms register includes an additional Primitive Armour table heading.
Exclude synthetic and probe rows from progress. The original intake established
zero fully verified conversions among the draft rows.

The private export initially had source attachments for 2,760 distinct queued
keys. The three remaining blocks were located in existing primary book extracts
and attached to a private copy with the existing recovery merge. Attachment
recovery does not change a candidate's conversion status.

| Candidate | Sourcebook and page | Inclusive lines in private extraction | Recovered text SHA-256 |
|---|---|---|---|
| Murderfiend Servitor | Rogue Trader: The Soul Reaver, p. 136 | 14224–14266, 14321–14339 | `0ca1b174f26a729e5ae37230bf97c37153bb67e04171b3692fffc5e8d7e07eba` |
| Stigmartus Officer-Bishop | Deathwatch: The Achilus Assault, p. 73 | 6422–6476 | `856b1fd780fc09921e4afe1b8d0c4220f1f9edc446e9af2d62ba113d96261951` |
| Holocaust of Torment | Dark Heresy: Disciples of the Dark Gods, p. 128 | 10466–10490 | `78986710688219d840334b881e4c9c5393a07a14c4066a29a13c1d6f26ad4d41` |

Source spans are in the matching book Markdown files under
`I:/Sourcebooks/_text/Warhammer/40K Roleplay`. Slice each inclusive range,
strip leading and trailing whitespace from each fragment, and separate
fragments with two LF characters. Match recovered text to
`(family, book, name, page)` using the private `merge_recovered.py`.

## Engine verification

Use the same private export for source comparison and the fight run.
`NEW_PATH_CODEX_EXPORT` points to the export. With an export present, roster
and rule lookups verify the pinned digest before exposing a translation.
Source-qualified selectors distinguish same-name rules from different books.
See `python fight.py --list` for the exact selectors. The fight receipt prints
the chosen source and any open omissions. The private source, conversion
receipt and observed fight behavior are separate acceptance evidence.

## WFRP cosmetic mutations

Tier 6. Eight existing worklist keys describe mutations with Fear 0 and no
combat effect. The relevant worklist order is Bizarre Coloration,
Brightly Patterned Skin, Extra Fingers or Toes, Feathered Hide, Fur,
Head Crest, Minor Cosmetic Change, Uncanny Resemblance.
The main mutation table and the applicable patron tables agree on the
effect and differ in acquisition rolls. The
[batch table](../scripts/importers/data/translated/wfrp-cosmetic.json)
retains 25 source receipts with 23 distinct text digests. Source rules come from
*Tome of Corruption*, pp. 31–34, 37–40 and 53–56. The digit-location chart continues
onto p. 38.

| Queue rank | Mutation | D&D 3.5e and GURPS 4e effect |
|---:|---|---|
| 92 | Bizarre Coloration | Repeatable. Roll the affected area and colour separately. |
| 97 | Brightly Patterned Skin | Repeatable. Roll the pattern and use the patron's palette or the GM's choice. A camouflage-like pattern grants no concealment bonus. |
| 137 | Extra Fingers or Toes | One acquisition. Roll the affected extremities, then 1d10 digits separately for each. Fit gloves and footwear to the changed extremities. |
| 162 | Feathered Hide | One acquisition. Feathers and a skin membrane with no flight or natural armour. |
| 171 | Fur | One acquisition. Short fur, discomfort in clothing and a tendency to purr. No natural armour. |
| 176 | Head Crest | One acquisition. Bony crest without an armour effect. |
| 222 | Minor Cosmetic Change | Repeatable. Record each small appearance change without an appearance penalty. |
| 282 | Uncanny Resemblance | One acquisition. The GM names the prominent person whose face the bearer resembles. |

In 3.5e these are permanent descriptive traits. In GURPS each is a
zero-point feature. Fitting gear and adjudicating a disguise remain
table decisions. The engine attaches each rule definition through the
existing noncombat card contract. It neither rolls the original
appearance tables nor tracks separate acquisitions of a repeatable trait.
`python fight.py hobgoblin+tr-extra-fingers-or-toes troll --seed 2`
loads an example. The regression loads all eight at once and compares the
Rust fight's attempts and dice tape with the same encounter without the
traits.

The independently checked chart spans in the primary `Tome_of_Corruption.md`
extract have the following hashes. Hash the inclusive LF-joined span after trimming it.

| Chart | Inclusive lines | SHA-256 |
|---|---|---|
| Bizarre Coloration | 3489–3533 | `0abf118c7d136c04c125f8a77daadc69817f35e4e6708e51d17cf08deb32e849` |
| Brightly Patterned Skin | 3725–3756 | `412761f5165c9dade48d6f38a12ca89e199c229c6a52489c633546f7694015c6` |
| Extra Fingers or Toes | 4404–4422 | `e38a2a42d2aedc1e569013a4861e6e6c14c1cab35a709a84016f0b9d919298d4` |

## 40K force fields and charge talents

[Iron Halo and Refractor Field](../scripts/importers/data/translated/40k-fields.json)
are bound to Deathwatch p. 167 and Only War p. 197, respectively. The verified
combat scope includes strikes, source-tagged weapon blasts and one equipped
field. One percentile roll checks protection and overload for each wearer.
Overload removes the field and its linked modifiers. Deathwatch blast damage
is rolled per target and Only War uses one shared damage roll. Area spells
without the weapon blast tag retain their existing behavior.

The encounter handoff carries an overloaded field's manual balance of
zero into the next fight. A sourced GM restoration reinstates a repaired
or recharged field without changing HP or recording rest. The GM still
resolves any repair check. The Only War field's active Hide modifier is
stored and its removal on overload is tested. The fight planner does
not declare Hide checks. The light-dependent Black Crusade variant
requires separate work. Individual blast weapons retain their existing
conversion status.

[Berserk Charge](CODEX_wh40krp.md#hybrid-corpus-conversion-checkpoint)
reconciles five source editions at ranks 37–41. The engine distinguishes
a legal charge from an ordinary attack and applies the penalty through
the charger's next turn. Ground charges run in both runtimes. Flying
charges remain open.

Blind Fighting reconciles five source editions at ranks 55–59. Melee
training halves the chance of a miss from fog. The Black Crusade and Only
War traits are melee only; the other three use the broader recorded
reading of their source wording. The suite checks all five with a ranged
attack under obscuring terrain and exercises the melee talent through a
normal fight. See the [40K rules and receipts](CODEX_wh40krp.md).

Catfall reconciles ranks 66–70 in the landing resolver. The five source
rows preserve two distinct edition rules. The test starts from actual
flight-loss state and compares the fall distance, Acrobatics result
where applicable, and damage dice. A missing Dexterity score is refused.
See the [40K rules and receipts](CODEX_wh40krp.md).

Air of Authority resumes the earlier leadership subgroup, ranks 3–6.
The four audience formulas use the source-qualified card record and the
existing skill dice. Tests check squad range, non-hostile NPC scope,
the conditional social-conflict bonus, and the 3.5e and GURPS dice.

The runtime tables in this integration cover 29 queue keys in addition
to the two original drafts. They include eight descriptive mutations,
19 talent versions, and two force fields. There are 2,734 distinct queue
keys outside these batches, including the two original drafts and the
non-entry armour table heading. Within a batch, a source receipt
and a runnable binding still leave any listed omitted mechanics open.

| Outside the resumed batches | Distinct keys |
|---|---:|
| Original engine drafts on main with open mechanics | 2 |
| Source-matched engine drafts left in earlier worktrees or PRs | 46 |
| Paper-only translations left in the existing private receipts | 23 |
| Non-entry armour table heading | 1 |
| No accepted draft or translation receipt | 2,662 |
| **Total outside these batches** | **2,734** |

## Respiratory gear

The [translated records](../scripts/importers/data/translated/40k-respiratory.json)
cover 13 source keys in the 275-row 40K gear queue. Each record pins the Codex
attachment and PDF page, gives the 3.5e and GURPS 4e rulings, and retains any
source price, weight and scarcity given in the row. All are Tier 5 equipment.
The flat modifiers use the existing provisional
[40K conversion idiom table](CODEX_wh40krp.md#idiom-table-labelled-fixture-awaiting-owner-ruling).

| Queue ranks | Source item | 3.5e / GURPS 4e |
|---:|---|---|
| 87–90 | Filtration Plugs | Against inhaled gas, Fortitude +4 / HT +2. In Black Crusade and Only War, Good gives +6 / +3 and Poor clogs after 5 hours of worn use. |
| 188–191 | Rebreather or Re-Breather | One hour of air and protection against inhaled gas. Replacing a canister requires a full round / Ready. Black Crusade and Only War Good canisters last two hours and Poor replacements require twice the actions. Those two editions require a depth ruling for underwater use. |
| 195–197 | Respirator/Gas Mask | Against inhaled gas, Fortitude +6 / HT +3 and one optional failed-save retry. In Black Crusade and Only War, Good gives +8 / +4 and Poor clogs after 10 hours of worn use. |
| 198–199 | Respiratory Filter Implant | Ignores inhaled toxic gas and airborne contaminants. Extraordinary protection / Filter Lungs [5]. Requires ambient air. |

The normal fight loader attaches these edition-qualified records to the card.
The [exposure procedure](../docs/runtime-control/GM_SCENES.md#dmg-procedures-and-recall)
uses the card to resolve due checks. Tests exercise failed saves and retries,
protection ending at the stated boundary, and a gap in protection during
canister changes. The fight can now take a played canister replacement
action against the wearer's declared stock. The first of two actions
starts opening the apparatus. The second consumes the spare and restores
the source air capacity. The exposure procedure still needs the scene
clock to link action times to air use and subsequent checks.

The [bionic lung records](../scripts/importers/data/translated/40k-bionic-respiratory.json)
cover ranks 29–33. Common lungs give Fortitude +4 / HT +2 against inhaled gas
and airborne toxins. Where the source lists Poor lungs, their breathing
penalty is −2 on 3.5e or −1 on GURPS strenuous checks. Their noisy mechanism
adds −4 / −2 to the source's stealth skill. Only War applies this to its
combined Stealth skill. Good lungs keep the wearer oxygenated through
respiratory failure. Deathwatch lists Exceptional lungs and covers power
armour air failure as well. Deliberately concealed implants still need
discovery and scanner resolution.

## Seven Fettered 40K attack powers

The [source receipts](../scripts/importers/data/translated/40k-psychic-focus.json)
pin seven distinct entries from the 386-key psychic/adversary queue. The
construction 1.0.0 receipts use the Corpus Mass Translator pipeline and
System Translator's FFG source, category, exchange-rate and calibration
references. In all three source editions this Fettered slice halves base
Psy Rating rounded up. The Focus Power Test adds +5 per effective point
to Willpower, plus the individual power's modifier. A roll of 91 or higher
fails. The source’s safe Fettered strength carries no Psychic Phenomena.

| Rank | Entry and PDF page | Action | Source hit | Pen |
|---:|---|---|---|---:|
| 32 | Only War Assail, 235 | Half | 1d10 + PR Impact | 2 |
| 60 | Black Crusade Bolt of Change, 219 | Half | PR d10 Energy | 9 |
| 63 | Navis Primer Breathstealing Barrage, 95–96 | Full | 1d10 + PR Energy per bolt | 4 + target Fatigue |
| 85 | Only War Crush, 235 | Half | 1d10 + PR Impact to Body after opposed Toughness | 2 |
| 105 | Black Crusade Doombolt, 214 | Half | 1d10 + PR Energy per bolt | 8 |
| 135 | Black Crusade Force Bolt, 226 | Half | 1d10 + 2 + 2 × PR Impact | 0 |
| 136 | Rogue Trader Force Bolt, 172 | Half | 1d10 + 2 + 2 × PR Impact | 0 |

A `translated_focus` sheet ability names the spell and exact `book` from
the receipts, with `psy_rating` giving base PR. Half actions use the usual
3.5e main action and Full actions use a stationary full-round action. The
move, sight and range checks remain live. Assail and Black Crusade Force
Bolt add +10 to Focus. The Rogue Trader edition of Force Bolt uses the
unmodified check beyond the common rating bonus. The separate 3.5e weapon
calibration doubles damage dice and flat damage additions while retaining
the source's Armor Points and Toughness scale. On a valid direct hit,
Penetration subtracts from Armour Points and leaves the target's remaining
DR intact. Crush uses the body location. Other hits use the standing
location chart when declared Armour Points differ by location. Aggregate
DR with no armour breakdown is preserved and tagged in the trace.

The barrage uses the source edition's degree convention and the effective
rating cap. The currently supported route assigns successive bolts to the
primary target. The Doom test retains two hits after a five on Focus would
otherwise yield more. The Navis test adds two observed Fatigue to Pen 4,
reduces Armour 7 to 1, leaves 3 other DR and deals 8 per packet. Bolt of
Change at effective PR 3 rolls six calibrated dice. The retained test lands
21 raw damage, reduces Armour 5 to zero and applies 18 after other DR.

Black Crusade Core printed p. 149 (PDF p. 150) caps Felling at the target's
Unnatural Toughness contribution for the current hit. Bolt of Change uses
effective Psy Rating for this cap. The source-backed Flayed One card
(printed p. 369, PDF p. 370) has T 45, Unnatural Toughness (4), and AP 6.
At effective PR 3, Pen 9 removes all 6 AP, Felling removes 3 of the 4
Unnatural Toughness points, and the remaining 5 soak reduces a 21-point
hit to 16. The Apostate Paragon's single Unnatural Toughness point caps
that same Felling at 1. Older cards without the trait breakdown retain
their standing soak and report the missing Felling input. Saved packets
without Felling still replay with their original soak. Temporary Unnatural
Toughness modifiers and living-target Corruption remain open.

The Black Crusade Daemonic trait excludes only its own Toughness bonus when
the attack is psychic (printed p. 140, PDF p. 141). The stat-block importer
now carries the separately named rank from 22 matching private export rows,
20 with live soak bindings. The Mutilator still has no executable source
weapon profile. The Burning Man (Tome of Fate printed p. 103, PDF p. 104)
lists T 46, Unnatural Toughness (5), and Daemonic (2), which sum to 11,
while its printed Total TB is 9. Its standing soak keeps that printed 9
and the conflicting Daemonic contribution stays open.
Ax’senaea (printed p. 359, PDF p. 360) has T 62, Unnatural Toughness (5),
Daemonic (3), and 8 AP except the head. Bolt of Change at effective PR 3
removes 8 AP with Pen 9, bypasses Daemonic 3, and removes 3 of the 5 Unnatural
points with Felling. Base Toughness 6 and the remaining 2 Unnatural points
reduce the retained 21-point hit to 13. Force Bolt with Pen 0 confirms that
body AP 8 still applies and the unarmoured head has zero AP. Saved packets
without the psychic marker retain their existing soak. The separate force
weapon, holy attack, and Daemonic-attacker bypass cases remain open.
The Warp Talon (Tome of Excess printed p. 109, PDF p. 110) has body AP 10,
8 AP elsewhere, base Toughness 4, Unnatural Toughness 4 and Daemonic 2.
The same Bolt of Change leaves 1 AP, 4 base Toughness and 1 Unnatural
Toughness. The 21-point hit deals 15 damage.

Only War Crush applies Snare rated half effective Psy Rating rounded down
after the foe fails its opposed Toughness test (printed p. 234, PDF p. 235).
Only War's Snare rule (printed p. 173, PDF p. 174) then gives the foe an
Agility test at −10 per rank. On failure, the foe cannot move or take
ordinary actions and is helpless for the engine's active defense windows.
On its own turn it can declare `escape_snare: s` or `escape_snare: ag`.
That Strength or Agility check uses the same penalty. The default turn
tries the higher known score. Successful escape frees it for subsequent
turns. The Chaos Space Marine from *Enemies of the Imperium*, p. 116,
has Agility 45 and Strength 51. At effective PR 3, the same roll of 38
fails against Agility 35 and succeeds against Strength 41. Targets with no
percentile Agility record keep their damage and
produce a missing-input event. The Only War melee rule for helpless
targets (printed p. 253, PDF p. 254), independently overlapping snares,
and GURPS Snare remain open.

Assail and the two Force Bolt editions now resolve knockback at 3, 4, and
3 Degrees of Success respectively. A qualifying hit rolls 1d5 metres,
moves the target away from the attacker along the clear ground line, and
leaves it prone. A three-metre roll from 30 ft moves the target to 39.84 ft.
Only War Assail and Black Crusade Force Bolt honor the source's discretionary
large-target immunity when the scene declares it. The damage still resolves.
Blocked paths, partial displacement, vertical paths, and restrained targets
carry explicit movement gaps.

The receipts also give adjudicated GURPS Will/HT checks, a 1d+2 equivalent
for each source d10's mean, typed packets, and source action distinctions.
All seven rows remain open for their recorded scopes. The principal gaps
are Unfettered and Push, active Dodge, assignment across several targets,
secondary saves and conditions, the original location-roll convention,
and GURPS advantage or reserve costing. Rogue Trader p. 231 uses complete
ten-point margins. Only War p. 31 and Black Crusade p. 37 count the initial
success as a degree. Earlier Betrayal of Flesh requires distinct Machine
and Daemonic exclusions and its target-centred area. Weirdboy Frazzle
cannot use Fettered strength (Only War printed p. 368, PDF p. 369).
[Focus Power regressions](../tests/test_40k_psychic_focus.py)

### GURPS single-hit Focus

A `gurps4` sheet with the same `translated_focus` selection now plays
Assail, Bolt of Change, Crush, and both Force Bolt editions. It reads
the caster's Will, with IQ as the sheet fallback, and applies
`floor((source modifier + 5 × effective Psy Rating) / 10)`. Fettered
uses half base Psy Rating rounded up. A source d10 becomes 1d6+2
with the same 5.5 mean. The source's flat additions and Penetration
remain in points. The retained single-hit route applies damage to
Body armour and preserves other DR. A successful Assail test rolled
5 on 1d6+5, reduced Body armour from 5 to 3 and dealt 4 HP after 3
additional DR. A 17 on activation failed at effective Will 22.

Crush uses Will against HT as a resisted ability. Basic Set B348–349
and Powers p. 158 retain the defender's roll even on a critical
activation. The retained test resisted a casting roll of 3 with an
HT 16 resistance roll of 3. A separate successful contest dealt 4 HP.
Both casts enforce source range and line of effect. The stationary
action is playable. The GURPS Concentrate Step, other hit locations,
barrage maneuvers, active Dodge, and downstream source riders remain
in the open scopes. [GURPS Focus regressions](../tests/test_gurps_psychic_focus.py)

## Follow-up single-target psychic bolts

These source-pinned powers use the same 3.5e Fettered Focus check, half
action, and 40K damage calibration. The Rogue Trader entry's Half Action
comes from Table 6–4 (PDF p. 164). The edition-qualified spell selector
keeps the two same-named Psychic Screams distinct.

| Rank | Source and PDF page | Willpower modifier before PR | Source damage | Armour |
|---:|---|---:|---|---|
| 255 | Black Crusade Psychic Scream, 225 | −20 | 1d10 + 2 × PR Explosive | Always head, ordinary AP bypassed, warded AP retained |
| 256 | Rogue Trader Psychic Scream, 165 | +0 | 1d10 + PR Impact | Worn AP bypassed |
| 258 | Only War Psychic Shriek, 238 | +0 | 1d10 + 2 + 2 × PR Explosive | Pen 0 |
| 308 | Only War Spontaneous Combustion, 235 | +10 | 1d10 + 2 + 2 × PR Energy | Pen 0 |

Black Crusade Warp Weapon (PDF p. 153) preserves warded armour and
Toughness. At effective PR 3 against head AP 8 and 3 non-armour DR, the
retained 20-point Black Crusade hit deals 17 through ordinary armour and
9 through warded armour. A hit that also triggers the engine's critical
resolver keeps the same head location. The Rogue Trader hit has unqualified armour
bypass and retains 3 non-armour DR on its own 14-point Impact packet.
The two Only War packets roll the same calibrated `2d10+16` at effective
PR 3 and keep their distinct damage types and Focus modifiers. Each
entry retains its exact secondary rules in the
[source receipts](../scripts/importers/data/translated/40k-psychic-focus.json).
Black Crusade Shocking (printed p. 151, PDF p. 152) checks Toughness at
−5 per effective Psy Rating immediately after contact, even if armour
absorbs the damage. The printed Stunned condition (PDF p. 258) denies
actions and reactions while keeping the target distinct from Helpless.
At effective PR 3 against Toughness 45, a 44 against the modified 30
fails by two degrees and the target loses two turns. The retained follow-up
weapon hit verifies suppression of its active defense. The duration uses
the existing target-turn boundary. Missing percentile Toughness is recorded
while the primary damage still resolves. The incoming +20 WS/BS rule needs a
source-tagged attack adapter and remains open, as does GURPS Shocking.

Only War Psychic Shriek's Concussive (1) quality (PDF p. 170) tests
Toughness at −10. The source-profile Chaos Space Marine's Toughness 48
produces a target of 38. A roll of 57 causes two target turns of Stun.
The Chaos Space Marine's matched stat block now imports its printed
location armour (PDF p. 116) from the source-pinned repair. Body AP 10 plus
TB 8 leaves 18 soak and takes 6 from the retained 24-point hit. The same
attack to the head uses AP 8 plus TB 8 and deals 8. A positive hit records
the independent Prone comparison as unresolved.
It needs the target's effective source Strength Bonus including Unnatural
Strength, and the source damage boundary with doubled dice and unscaled DR.

Rogue Trader Psychic Scream (PDF p. 165) also tests Toughness at −5 per
effective PR. Rogue Trader counts full 10-point failure margins (PDF
p. 232) and adds one round of Stun on any failure. Against effective
Toughness 30, a 31 has zero failure degrees and removes one turn. A 40
has one failure degree and removes two turns. The retained fights verify
both durations. The Rogue Trader Stunned rule (PDF p. 262) uses the same
action and reaction suppression. Its incoming +20 WS/BS modifier is open.

Flame ignition and vehicle effects remain open. Warp Weapon's
separate force-field and cover-AP interactions also remain open.
Rogue Trader's awareness-only targeting alternative remains open. Black
Crusade and Only War require line of sight for these Psychic Bolts.
The receipts provide GURPS equivalents. Live GURPS bindings for this
group remain open.

## Seven weapon boons from the Almanac

The 5e queue's Mordenkainen’s Almanac of Adventurers spells below were
checked against chapter 7, printed pp. 80–81 (PDF pp. 82–83), and the
private Codex export digests. The full rules support touch on one weapon,
a bonus action, verbal and somatic components, and up to one minute of
concentration. Each two slot levels above the listing adds one die of
the same type and raises the eligible weapon count by one.
The construction 1.0.0 conversion receipts use the Corpus Mass Translator
pipeline, System Translator category and source procedures, the calibration
catalog and its exchange rates. Spell Compendium's Weapon of Energy is a
3.5e touch-to-weapon precedent with a distinct critical rider and duration.

| Rank | Source spell | Slot | D&D 3.5e rider | GURPS 4e rider |
|---:|---|---:|---|---|
| 377 | Fire Boon | 1 | 1d6 fire | 1d burning |
| 381 | Force Boon | 3 | 1d8 force | 1d+1 crushing force without an armour divisor |
| 387 | Ice Boon | 1 | 1d6 cold | 1d cold burning |
| 391 | Lightning Boon | 1 | 1d6 electricity | 1d electrical burning |
| 396 | Necrotic Boon | 2 | 1d6 negative | 1d toxic necrosis |
| 398 | Psychic Boon | 3 | 1d8 untyped, mind-affecting | 1d+1 Fatigue, Will-resisted (adjudicated) |
| 417 | Thunder Boon | 2 | 1d6 sonic | 1d crushing plus a Hearing Affliction build still open |

Register a sheet ability as `translated_boon` with the spell name and
its `book` as recorded in the [source table](../scripts/importers/data/translated/5e-weapon-boons.json).
Supply the effective `spell_level` and a `cost` naming the one real slot
spent. Fragile boons also need the caster's `concentration` bonus. A standard action touches
the item in the currently equipped sourced form. These spells materially
change the encounter, so the campaign dictionary's bonus-action rule gives
them a standard action. The cast and a standard weapon attack cannot share
that action. Retained fights keep the historical rules saved with the trace.
[Campaign conversion dictionary](https://app.notion.com/p/3b7e821484b0812a84aec9dc36ae34cc)

A declared attack uses the rider only when its allowed forms identify
that same item. Stowing and
redrawing it retains the rider during its ten rounds. Switching to a
different weapon leaves that weapon's damage and dice ordinary.

Fire, Ice, and Lightning use a fixed ten-round duration under the campaign
dictionary's fixed-duration counterpart rule and Spell Compendium p. 236.
The other four keep the current one-boon fragility checks. Their injury DC
is 10 + damage taken + effective spell level. Failed checks, incapacitation,
or expiry remove fragile boons. Psychic's rider honors mind-affecting
immunity and leaves the weapon's ordinary damage intact. Extra damage is
a separate packet and follows the 3.5e
critical hit convention. In GURPS, the adjudicated Imbue analogue uses
one Concentrate maneuver to touch the weapon and holds for up to 60 s.
The campaign’s Follow-Up convention applies to the named carrier weapon.
The +1 on the GURPS d6 form of the 5e d8 retains the original die's mean.
[Power-Ups 1 publisher preview](https://dtrpg-public-files.s3.us-east-2.amazonaws.com/custom_previews/12199/226214.pdf#page=6)

All seven entries remain open. Current scope is one weapon in the caster's
own hands and attacks that identify it. Additional weapons, another bearer,
weapon-bound reaction coverage, cross-spell concentration exclusions, and
GURPS point costing remain open. Necrotic now decreases a separate target's
maximum by the whole applied lethal hit, including its physical damage.
The measured permanent loss survives the handoff and is distinct from
temporary Constitution when applying the record to a character sheet.
Shared HP tracks, nonlethal hits, a maximum reaching zero, undead healing,
and Death Ward distinctions remain open.
A Thunder hit on a clear ground path moves the target five feet directly
away from the weapon strike without a separate save. The push checks the terrain and enters
areas. Remaining swings stop if the target is out of reach. Collision,
partial displacement, vertical direction and restraint cases remain open.
[Weapon boon regressions](../tests/test_weapon_boons.py)

## Armour replacement, Fate, and natural healing

The [13 armour records](../scripts/importers/data/translated/40k-armour.json)
recover the primary source locations and worn protection from the earlier
queue. In a 3.5e card the suit replaces the old armour component, adjusts the
Dexterity cap and armour-check penalties, and preserves unrelated AC. In a
40K card it replaces the AP map and preserves the existing non-armour DR.
Scale Armour retains its source Primitive distinction. These 13 rows remain
open for the item-specific qualities and costs listed in their receipts.
Nonproficiency uses the old and new armour penalties only when applicable
training is sourced. The Talax test applies its check penalty once on the
wearer's attack. Open Lock changes from +2 to +1 for the untrained wearer.
Changing to Holo-Armour or Mecronid removes a known prior nonproficiency
penalty because both saved frames have zero check penalty.

The worn suit contributes its saved 3.5e spell failure percentage. The
engine checks it once when a known arcane spell with somatic components
has paid its slot and action. A roll at or below the listed percentage
ruins the casting before any spell effect. Divine spells, spells without
somatic components, and bard spells in light armour omit the roll.
[SRD armour](https://www.d20srd.org/srd/equipment/armor.htm#arcaneSpellFailure)

| Saved 40K armour records | Arcane spell failure |
|---|---:|
| Mecronid Armour | 0% |
| Holo-Armour | 10% |
| Talax Hide Armour | 15% |
| Sanctified Chain Coat, Scale Armour, Volcanis Shroud, Wind Armour | 20% |
| Cameleoline Combat Armour, Obsidian Armour | 25% |
| Hospitaller Carapace | 30% |
| Astartes Power Armour, Shock Carapace | 35% |
| Augmetic Engine-Plate | 40% |

An SRD transcription can declare `caster_class` in its parameters. For
a field spell, declare `activation: spell`, its effective spell level,
and its Concentration bonus as well. The compiler checks the class and
components against the spell's SRD record. An older casting with neither
class nor effective component evidence keeps its previous behavior.
Shield failure and spells whose effective components change need their
own equipment or casting facts. The table only supplies body armour.
[Behaviour regressions](../tests/test_armour_spell_failure.py)

The retained Talax trace spends the slot on a wizard's Magic Missile and
records a 15 as a ruined spell before spell resistance or damage. A 16
resolves the missile. The tests also use wizard Darkness, which has no
somatic component, and cleric Cure Light Wounds, which is divine.
[Magic Missile](https://www.d20srd.org/srd/spells/magicMissile.htm)
[Darkness](https://www.d20srd.org/srd/spells/darkness.htm)
[Cure Light Wounds](https://www.d20srd.org/srd/spells/cureLightWounds.htm)

The recovered Talax Hide Armour receipt gives +1 Fortitude in 3.5e and +1 HT
in GURPS for the Concussive resistance test. The source targets that test
only. The [Accursed Crozius receipt](../scripts/importers/data/translated/40k-concussive.json)
identifies the two-handed source contact at rank 39. The retained trace shows
a roll of 11 failing with Fortitude +3 and succeeding with Talax at +4.
The same unrelated save stays at +3. The Crozius still needs its full
degree-dependent duration, prone clause, and other source qualities.
Talax still needs its GURPS Gadget cost.

Hospitaller Carapace now applies the saved +2 Fortitude or HT to
nonpenetrating toxins and disease. Its +1 Will or GURPS Fright Check
modifier applies only to smell-based fear, with the GURPS cap intact.
Volcanis Shroud uses its built-in 60 ft photo-visor in the same sight
resolver as the separately converted gear. The item receipts retain
the remaining rebreather details, movement, native AP and Agility
effects.

Only War's Abiding Resilience (*Hammer of the Emperor*) spends one point from the actual Fate
reserve, rolls the source d5 with live Toughness, and removes one fatigue
level. The saved handoff preserves the expenditure. Dark Heresy and Rogue
Trader Autosanguine both double ordinary recovery in 3.5e. The GURPS handoff
restores one ordinary HP per verified
12 hours. Both paths preserve existing critical limb injuries. See
the [40K talent receipts](CODEX_wh40krp.md). Abhor the Witch remains open
for mission commitment and the scope of Warp effects.

Only War Ambush now grants the source-derived damage bonus on a hit where
the declared perception state establishes the victim was unaware of the
attacker before the strike. It uses the final attack margin after the
normal accuracy modifiers. The source receipt records the remaining
case where a victim sees a person and remains unaware of their intent
to attack, and the GURPS defense ruling.

## Vision equipment

Six [vision gear receipts](../scripts/importers/data/translated/40k-vision.json)
pin gear ranks 119, 174–175 and 178–180. Thermal optics help the wearer see
warm targets in ordinary darkness. The converted night check uses +4 Spot
or +2 GURPS Vision from the source's +20 visual Perception. Daytime and
nonvisual checks keep their original totals. The 60 ft or 20 yd night
vision range uses the target-system equipment benchmark because the source
does not supply a distance. The control tests cover the edge of the range,
unlit and lit targets, normal obstructions and the Darkness spell.
The field adds the magical sight distinction when vision gear is in the
encounter. Older recordings preserve the original field and trace shape.

Good photo-visors in Only War and Rogue Trader carry protection against
photon flash. The test exercises the tagged defense gate. The actual
grenade blindness effect, thermal identification, applicable craftsmanship
disguises and acquisition costs remain open in the relevant receipts.

## WFRP Fear from cosmetic mutations

Four [Tome of Corruption receipts](../scripts/importers/data/translated/wfrp-fear-mutations.json)
cover Crown of Flesh (rank 118), Limb Transference (198), Rearranged Face
(246), and Transparent Skin (278). Each uses the ordinary `mutation-`
loader and the source's cumulative Fear rules. The Fear 1 tier grants
Menacing and its bonuses to Intimidate and Torture. The checked 3.5e and
GURPS values are +2 and +1. Stacking two Fear points replaces Menacing
with Unsettling.

Transparent Skin tests the selected enemy's d100 Willpower on opening
visual contact. Its next turn clears the penalty without a reroll if it
has lost visual contact. Blindsight alone does not trigger the effect.
All-enemy first sight, expiration between turn boundaries, and target-system
saves remain open.
Crown of Flesh and Rearranged Face resolve the original appearance charts
from retained d10 faces, including each independent face feature and the
conditional front-face roll. `mutation-rearranged-face=eye:2/7,nose:10`
resolves the eye at front middle and the nose at the neck. The fight
reports the result without a GM prompt when those faces are supplied.
Limb Transference resolves declared body and destination pairs, retaining
the printed 36–44 gap, roll 100, and unresolved odd-count rounding.

### WFRP Movement mutations

The [Movement receipts](../scripts/importers/data/translated/wfrp-movement-mutations.json)
pin all eight source variants for Animalistic Legs (rank 85), Fast (160),
and Long Legs (199). The mutation reads the printed Movement value from
the source-matched fighter and increments it by 1 before applying the
existing conversion table. A bandit goes from M4 and 30 ft to M5 and
40 ft. A second acquisition of Fast gives M6 and 45 ft. Tests reject
movement past the resulting limit and verify that changes to Movement
preserve each entry's Fear rating and acquisition limits.
GURPS records +1 Basic Move [5] as an adjudicated equivalent. Fast and
Long Legs now apply it to the unencumbered ground movement of a compiled
`gurps4` sheet with an explicit `basic_move`. A Basic Move 5 sheet goes
from 15 to 18 ft. Taking a path to the compiled `.json` through the normal
fight command also works for the GURPS Focus conversions. GURPS encumbrance
recalculation and Animalistic Legs' target-system Fear and alternate
acquisition roll remain open.

## Planescape named weapon variants

The first [Other Editions receipts](../scripts/importers/data/translated/planescape-named-weapons.json)
cover Shiere (rank 4) and the Lesser and Noble Salamanders (ranks 21–22).
The source entries specify weapon-dependent attacks, and the tested
variants choose documented equipment. Descending AC and THAC0 use
the existing AD&D intake thresholds. Hit points use the named average
d8 fixture, and weapon dice use the 2e table for a small or medium target.

| Entry | Source page | Tested variant | AC / HP / move |
|---|---:|---|---|
| Shiere | Appendix II 35 | +3 longsword, two attacks at +10 with 1d8+9 | 24 / 48 / 40 ft |
| Lesser Salamander | Appendix III 92 | Iron spear at +1 for 1d6, plus 2 fire on contact | 12 / 11 / 30 ft |
| Noble Salamander | Appendix III 92 | +2 spear at +13 for 1d6+6, plus 1d6 fire on contact | 20 / 54 / 45 ft |

The retained Rust fight includes all three fighters. Separate tests
proved that a contacted hit can deal heat after physical DR reduces the
weapon damage to zero, and that a miss or successful Parry gives no heat.
The heat resolves in the same strike, including the strike that ends the
encounter. A Noble critical tripled 9 physical damage and added the fire
die's 5 once, for 32.
Shiere's tested Magic Missile immunity prevents the SRD spell without
rolling damage. A separate force packet still deals its 3 damage.
The receipts include GURPS builds and preserve exceptional abilities,
alternative weapons and sizes as open mechanics.

### Rilmani, Tso, and elemental homunculi

The [Rilmani and Tso receipts](../scripts/importers/data/translated/planescape-rilmani-tso.json)
cover Argenach (rank 18), Aurumach (19), and Tso (29). Argenach uses one
+12 sword strike for 1d8+10 or one +12 fist strike for 1d10. Aurumach
has three +17 sword attacks at 1d10+11 or three +14 fists at 2d8. The
weapon enhancement is counted once in the printed bonuses. The AC 19
Tso staff variant has two claws, a bite, and its staff in one full-round
action. The retained damage sequence was 2, 3, 4, and 5. Its shield
loadout and poison and paralysis remain open, as do exceptional Rilmani
defences and powers.

Shiere takes half cold damage and both Rilmani take half acid damage.
The native resolver applies that fraction after saves and the strongest
flat resistance. A 15-point cold packet saved to 7, lost 3 to flat
resistance, then halved to 2. The source-specific checks also confirmed
that the converse elements stay at full damage and electrical immunity
still applies. GURPS limited Injury Tolerance pricing and execution
remain open.

The [elemental homunculus receipts](../scripts/importers/data/translated/planescape-elemental-homunculi.json)
cover the Breather (rank 8) and Skin (9). The declared ash Breather
protects breathing while held by the mouth. A fire-keyed worn Skin
suppresses fire exposure damage to the wearer and leaves AC and DR
unchanged. The scene tests verify the declared active interval and
preserve exposure rolls after it ends. Alternate elemental variants,
life and repair tracking, other Breather media, and the Skin's hit
interception and exposure of outer equipment remain open.

## Armour-Monger daily service

The [Armour-Monger receipts](../scripts/importers/data/translated/40k-armour-monger.json)
cover Black Crusade (talent rank 11), Deathwatch (12), and Only War (13).
Each requires at least 60 minutes of the wearer's own daily maintenance.
Black Crusade and Deathwatch improve normally protected locations by 2 AP.
Only War improves them by 1 AP. A source-qualified `tr-armour-monger`
selector accepts `=60` to record the opening day's service time.

The tests compared 59 and 60 minutes separately for all three versions.
At 60 minutes, Black Crusade Body AP 5 became 7, while the unprotected
head stayed at zero. The retained Rust fight reduced the enhanced Body
7 to 5 with Pen 2 and preserved 3 other DR, for total soak 8. A separate
GURPS sheet applied Only War's +1 to worn DR and preserved its AC.
Daily completion tracking, acquisition gates and GURPS pricing are open.

## Infernal ammunition

The [ammunition receipts](../scripts/importers/data/translated/5e-infernal-arrows.json)
cover Arrow of Detonation (5e rank 58) and Arrow of Hellfire (59). A
`translated_ammunition` sheet ability names the source, the equipped
Medium bow form, pre-enhancement attack and damage totals, bow enhancement,
and the stock pool. The shot consumes one arrow on either a hit or a miss.
The higher bow or arrow enhancement applies once.

Hellfire adds 2d8 fire on a hit. Detonation adds 3d8 sonic to the target
and rolls a shared 2d8 sonic burst within 10 ft. The campaign dictionary
maps the item's source Constitution save to Fortitude DC 15. A successful
save halves the burst. In the retained fight, a 28-point direct hit was
followed by a 15-point burst. The target failed its save and the ally
exactly 10 ft away took 7 on success. The creature 15 ft away took no burst damage.
The manual stock pool retained the spent arrow across the encounter handoff.

The GURPS receipts price Accuracy and Puissance at 25 energy each for
Hellfire and 100 each for Detonation (Magic p. 65, missile rate). They
preserve the mean of each damage packet and the radius. Runtime GURPS,
payload pricing, other bow variants, longer range penalties, and object
impacts remain open.

Arrow of Hellish Wailing (rank 60) triggers a separate Will DC 15 save for
the target and each creature within 10 ft, including allies. The source
specifies Wisdom DC 14. The campaign dictionary supplies the converted
item save. A failed save gives the fear penalty, blocks declared movement
segments toward the archer, and expires at the end of that creature's next
own turn. The demonstrated case used Will rolls of 8 and 14. The affected
creatures lost 2 on attacks while the fear lasted, and spent stock stayed
at zero after replay. Compulsory escape planning, special escape actions,
escalating fear conditions, persistence across encounters, and the GURPS
binding remain open.

## Conventional 40K melee weapons

The [source receipts](../scripts/importers/data/translated/40k-conventional-melee.json)
cover 12 ranked weapon entries from seven armoury tables. The two Axes and
three Swords keep their edition-specific selectors. The hybrid fixture
doubles the printed dice count, damage adds, and the Strength Bonus analogue.
GURPS profiles use the vendored Basic Set weapon swing and add each source
weapon's printed grade. The GURPS sheet uses its own ST and the declared
weapon skill. The resulting attack runs under the existing hybrid skill
band conversion.

The Inquisitor's Handbook gives the two-handed Fervious Long-Sabre an
explicit table-specific rule. Pen 2 applies only to Primitive armour. On
modern armour the weapon doubles AP 4 to 8. On Primitive armour it reduces
AP 4 to 2. In both cases the target's 3 other DR remains. The Dark Heresy
Core erratum's general doubling rule stays available on other profiles.
The Deathwatch Ceremonial Sword and Rogue Trader Ork Choppa use Pen 2. The
provisional GURPS armour divisor (2) matches that reduction at reference
DR 4. GURPS cutting profiles apply a 1.5x cutting-wound multiplier on
penetrating damage with `slashing` DR bypass, and the Hammer applies 1x
with `bludgeoning` DR bypass; `multiplier=1` disables the d20 critical
multiplier on those GURPS swings. Strength minimums, alternate attacks,
weapon-specific Parry, and edition-specific prerequisites are listed in
the receipts. The Duelling Tulwar's free attack on Defensive Stance is
still open. The tier and both target-system weapon profiles are provisional.

Eleven higher-priority chain-weapon entries have matching recovered
source blocks. Their existing source-scale importer can roll and discard
the low Tearing die. The doubled-dice fixture has no adjudicated Tearing
rule. The source-strength version and the conversion's doubled version
have different roll distributions. Keep those eleven keys open pending the
roll convention before using the scaled profile.

## Remaining 40K force fields

The [force field receipts](../scripts/importers/data/translated/40k-fields.json)
now cover all 13 `wh40krp_forcefield` entries across Deathwatch (p. 167),
Black Crusade (PDF pp. 179–180), and Only War (PDF pp. 196–197), adding the
11 pending entries at arms ranks 26–31 and 33–37 alongside Iron Halo and the
Only War Refractor Field.

| Ranks | Field | 3.5e protection / overload | GURPS 4e DR (Force Field) | Notes |
|---:|---|---|---|---|
| 26 | Deathwatch Astartes Combat Shield | 12% / 5 | DR 5 (22 pts) | Balanced parry/bash profile (1d5+1 I) open |
| 27 | Deathwatch Astartes Storm Shield | 27% / 5 | DR 11 (47 pts) | Physical +4 Arm/Body AP, Defensive, Guarded Attack, bash open |
| 28–29 | Black Crusade / Only War Conversion Field | 25% / 5 | DR 10 (43 pts) | >12-damage photon-flash burst open |
| 30–31 | Black Crusade / Only War Displacer Field | 27% / 5 | DR 11 (47 pts) | 3d10 m warp displacement, triple-match Corruption/delay, action loss open |
| 33–34 | Black Crusade / Only War Power Field (Personal) | 40% / 5, −2 Hide | DR 16 (68 pts) | `field_ranged_only=4` skips melee and ranged within 1 m (< 4 ft); 1-hr endurance & Encumbered open |
| 35–36 | Black Crusade / Only War Power Field (Vehicle/Emplacement) | 40% / 5, −2 Hide | DR 16 (68 pts ref) | `field_ranged_only=4`; 500 kg non-portable mounting & envelope open |
| 37 | Black Crusade Refractor Field | 15% / 5 | DR 6 (26 pts) | No unconditional Hide mod; low-light/night −1 Hide open |

The engine adds `field_ranged_only` in both Python and Rust so Power Fields
do not roll against melee strikes or ranged strikes within 1 metre (< 4 ft),
while blocking ranged strikes beyond 1 metre and weapon blasts and clearing
`field_ranged_only` and `skill.hide` on overload.

## Power and Terminator Armour suits

Five additional full-body powered suits from `tr-40k-arms-queue.json` (ranks
8, 13–15, and 23) are now bound in [40k-armour.json](../scripts/importers/data/translated/40k-armour.json):
Black Crusade *Tome of Blood* Mantle of Hate (AP 8, +4 Str, Tier 2), Black
Crusade / Dark Heresy / Rogue Trader Power Armour (AP 8, +4 Str, Tier 3), and
Black Crusade Terminator Armour (AP 14, +6 Str, Max Dex 0, ACP −8, 45% arcane
spell failure, Tier 2). Each exchanges the worn 3.5e chassis or native 40K AP
map, applies its powered Strength bonus (`+4` or `+6`), and records power
supply endurance, size steps, sub-systems, and Mantle of Hate's Full Action
hatred sap in its receipt. [Power armour tests](../tests/test_40k_power_armour.py)

## Combat Master, Lightning Reflexes, Chem Geld, and Cold Hearted

Fifteen ranked 40K talents from `tr-40k-talents-queue.json` are bound in
[40k-combat-and-social-talents.json](../scripts/importers/data/translated/40k-combat-and-social-talents.json):

- **Combat Master** (ranks 88–92, all five core rulebooks): adds
  `cannot_be_flanked` in Python and Rust so adjudicated melee flanking cannot
  trigger flanking Sneak Attack or Cunning against the bearer. GURPS uses
  Peripheral Vision [15] (Basic Set B74/B391).
- **Lightning Reflexes** (ranks 273–277, all five core rulebooks): Black
  Crusade and Only War use `initiative_roll_twice` in Python and Rust `start`
  to roll opening d20 initiative twice and keep the higher die; Dark Heresy,
  Deathwatch, and Rogue Trader apply `+4` untyped `initiative` (Improved
  Initiative / double Agility Bonus; Rogue Trader's Unnatural Agility
  multiplier stays open). GURPS uses Basic Speed +0.50 [10] (B17).
- **Chem Geld** (ranks 73–75: DH, DW, RT) and **Cold Hearted** (ranks 81–82:
  BC, OW): noncombat social-defense records preserving seduction immunity,
  edition-specific Charm resistance (`+4` Will / `+2` GURPS in Black Crusade
  vs `+2` / `+1` in the other four editions), and the acquisition cost (1
  Corruption Point in Black Crusade vs 1 Insanity Point in the other four).
  [Combat and social talent tests](../tests/test_40k_combat_social_talents.py)

## Hardy, Paranoia, Light Sleeper, and Jaded

Seventeen ranked 40K talents from `tr-40k-talents-queue.json` are bound in
[40k-endurance-awareness-talents.json](../scripts/importers/data/translated/40k-endurance-awareness-talents.json):

- **Hardy** (ranks 207–211, all five core rulebooks): applies
  `natural_healing_rate=2` (double 3.5e rest recovery, matching Autosanguine)
  and GURPS Rapid Healing [5] (B79); medical-treatment Lightly Wounded
  thresholds remain open in the receipts.
- **Paranoia** (ranks 354–356: BC, OW, RT): applies `+2` untyped `initiative`
  in Python and Rust and GURPS Danger Sense [15] + Basic Speed +0.25 [5];
  GM secret Perception rolls for hidden threats remain open in the receipts.
- **Light Sleeper** (ranks 278–282, all five core rulebooks): noncombat
  exploration record (`awake_while_asleep=true`) and GURPS Light Sleeper [1]
  Perk.
- **Jaded** (ranks 256–259: BC, DH, OW, RT): noncombat social/mental record
  (`mundane_horror_immune=true`) and GURPS Fearlessness 2 (Mundane horrors
  only, −20%) [4].
  [Endurance and awareness talent tests](../tests/test_40k_endurance_awareness_talents.py)

## Enemy, Meditation, and Prosanguine

Thirteen ranked 40K talents from `tr-40k-talents-queue.json` are bound in
[40k-downtime-social-talents.json](../scripts/importers/data/translated/40k-downtime-social-talents.json):

- **Enemy** (ranks 153–156: BC, DW, OW, RT): noncombat social record
  preserving Black Crusade's stackable `Enemy (X)` (−2 per rank / −10×X
  Fellowship) and Rogue Trader's Rival stacking (−4 / −20).
- **Meditation** (ranks 328–331: BC, DH, DW, OW): noncombat downtime utility
  record (10 minutes uninterrupted meditation + Will/Concentration DC 15 to
  remove 1 Fatigue rung; GURPS Meditation [2], B207).
- **Prosanguine** (ranks 376–380, all five core rulebooks): noncombat
  downtime cybernetic recovery record (10 minutes + Tech-Use heals 1d5
  Wounds at 4 HP/Wound; Black Crusade adds +1 per 2 DoS; DH/DW are 1/day;
  96–100 disables Autosanguine/Prosanguine for 7 days).
  [Downtime and social talent tests](../tests/test_40k_downtime_social_talents.py)

## Additional 40K gear and bionics

Fifteen ranked 40K gear entries from `tr-40k-gear-queue.json` are bound in
[40k-gear-bionics.json](../scripts/importers/data/translated/40k-gear-bionics.json):

- **Amasec** (ranks 3–4: DH, RT): noncombat mundane consumable records.
- **Bionic Heart** (ranks 24–26: DW, OW, RT): applies `+1` DR in Python and
  Rust (GURPS DR 1 Torso, 3 pts); Sprint burst and location/Pen distinctions
  remain open.
- **Cameleoline Cloak** (ranks 41–43: BC, DH, RT): applies `+4` `skill.hide`
  (GURPS `+2` Stealth); stationary ranged penalties remain open.
- **Cranial Armour** (ranks 53–55: BC, OW, RT): noncombat head-location
  implant records (`+1` Head AP; GURPS DR 1 Skull, 2 pts).
- **Multikey** (ranks 155–156: BC, DW): noncombat `technical` records with
  typed `check_mod` on `open lock` (`+4` in Black Crusade from `+20`
  Security; `+6` in Deathwatch from `+30` Security).
- **Subskin Armour** (ranks 231–232: OW, RT): applies `+2` DR in Python and
  Rust (GURPS DR 2 Torso/Arms/Legs, 6 pts); head exclusion and Pen
  interaction remain open.
  [Gear and bionics tests](../tests/test_40k_gear_bionics.py)

## Synskin and 40K utility gear

Sixteen ranked 40K gear entries from `tr-40k-gear-queue.json` are bound in
[40k-synskin-and-utility-gear.json](../scripts/importers/data/translated/40k-synskin-and-utility-gear.json):

- **Synskin** (ranks 235–238: BC, DH, OW, RT): light-armour chassis (`ac=2`,
  `max_dex=8`, `check_penalty=0`, `spell_failure=0`, AP 2 all locations) with
  `+2` `skill.hide` and `+2` `skill.move_silently` in Python and Rust;
  darksight/infravision invisibility and layering stay open.
- **Bionic Arm** (ranks 21–23: BC, DH, OW), **De-Tox** (ranks 71–73: DH, DW,
  OW), **Internal Reservoir** (ranks 121–122: BC, OW), **Recoil Gloves**
  (ranks 193–194: OW, RT), and **Sacred Unguents** (ranks 203–204: OW, RT):
  noncombat item records pinning edition availability/costs and naming
  craftsmanship variants, combat administration, Luminen charge tracking,
  handedness, and Jamming state in `omitted`.
  [Synskin and utility gear tests](../tests/test_40k_synskin_and_utility_gear.py)

## 40K fortitude and resolve talents

Twenty-five ranked 40K talent entries from `tr-40k-talents-queue.json` are
bound in [40k-fortitude-and-resolve-talents.json](../scripts/importers/data/translated/40k-fortitude-and-resolve-talents.json):

- **Strong Minded** (ranks 456–460, all five core rulebooks): binds passive
  `test_reroll.psychic_mind` in Python and Rust (GURPS Mind Shield 2, 8 pts);
  non-d100 3.5e Will-save reroll stays open.
- **Sound Constitution** (ranks 431–435, all five core rulebooks): noncombat
  `background` records (`+5` max HP per rank at 4–6 HP/Wound; GURPS Extra HP
  +1, 2 pts; edition stack caps preserved).
- **Iron Jaw** (ranks 251–255, all five core rulebooks): noncombat
  `test_modifier` records (Toughness/Fortitude check to shrug off Stunned;
  GURPS Hard to Subdue 2, 4 pts).
- **Iron Discipline** (ranks 246–250, all five core rulebooks) and **Into the
  Jaws of Hell** (ranks 241–245, all five core rulebooks): noncombat `social`
  command-aura records preserving edition differences (BC Heretic exclusion,
  OW Comrade double-roll/10 m aura, RT WPB cap, boarding Command `+10`, and
  `+5` voidship Morale).
  [Fortitude and resolve talent tests](../tests/test_40k_fortitude_resolve_talents.py)

## 40K martial and frenzy talents

Thirty-eight ranked 40K talent entries from `tr-40k-talents-queue.json` are
bound in [40k-martial-and-frenzy-talents.json](../scripts/importers/data/translated/40k-martial-and-frenzy-talents.json):

- **Frenzy** (ranks 176–180, all five core rulebooks): live full-round manual
  ability applying `+2 accuracy`, `+2 bonus`, `+2 fort`, `+2 will`, and
  `test_pass.fear` in Python and Rust (GURPS Berserk + High Pain Threshold,
  net 0 pts); BS/Int/Fel penalties, mandatory All-Out Attack, Parry/retreat
  prohibitions, and Pinning/Stunning/Fatigue immunities stay open.
- **Ambidextrous** (ranks 7–9: BC, OW, RT), **Battle Rage** (ranks 30–34, all
  five core rulebooks; preserving BC/OW Frenzy-control reroll), **Blademaster**
  (ranks 47–51, all five core rulebooks), **Hatred** (ranks 212–216, all five
  core rulebooks; preserving BC/OW Willpower retreat test), **Rapid Reaction**
  (ranks 398–402, all five core rulebooks), **Sprint** (ranks 437–441, all five
  core rulebooks), and **True Grit** (ranks 496–500, all five core rulebooks;
  preserving BC/OW `-TB` vs DH/DW/RT halve-rounding-up Critical Damage):
  noncombat records pinning exact edition rules and GURPS equivalents.
  [Martial and frenzy talent tests](../tests/test_40k_martial_frenzy_talents.py)

## 40K combat drugs, mobility, and cybernetics gear

Twenty-eight ranked 40K gear entries from `tr-40k-gear-queue.json` are bound
in [40k-drugs-and-cybernetics-gear.json](../scripts/importers/data/translated/40k-drugs-and-cybernetics-gear.json):

- **Frenzon** (ranks 93–95: DH, OW, RT) and **Slaught** (ranks 218–220: DH,
  OW, RT): live 1-dose consumable rules verified for Python–Rust parity
  (`Frenzon` applies `+2 accuracy/bonus/fort/will` and `test_pass.fear`;
  `Slaught` applies `+3 ref`, `+3 skill.spot`, and `+3 skill.listen`).
- **Stimm** (ranks 228–230: DH, OW, RT), **Obscura** (ranks 164–166: DH, OW,
  RT), **Spook** (ranks 225–226: DH, OW), **Jump Pack** (ranks 125–126: BC,
  DH IH), **Grav Chute** (ranks 103, 105–106: BC, OW, RT), **Mind Impulse
  Unit** (ranks 148–150: DH, OW, RT), **Cortex Implants** (ranks 51–52: DH,
  RT), and **Cybernetic Senses** (ranks 58–61: BC, DH, DW, OW): noncombat
  records pinning edition availability/costs, skill requirements, craftsmanship
  tiers, and GURPS Ultra-Tech equipment equivalents.
  [Drugs and cybernetics gear tests](../tests/test_40k_drugs_cybernetics_gear.py)

## WFRP Chaos mutations (Tome of Corruption batch 1)

Fifteen ranked WFRP mutations from `tr-wfrp-queue.json` (ranks 82–100) are
bound in [wfrp-chaos-mutations-batch1.json](../scripts/importers/data/translated/wfrp-chaos-mutations-batch1.json):

- **Fear 0–4 mutations** (`kind: "mutation"`): **Acid Excretion**, **Addiction**,
  **Additional Eye**, **Atrophy**, **Beak**, **Beast with a Thousand…**,
  **Bestial Appearance**, **Beweaponed Extremities**, **Bird’s Leg**, **Blood
  Lust**, **Blood Substitution**, **Breathe Fire**, **Burning Body**, and
  **Centauroid**, retaining all patron/main table SHA-256 receipts and verified
  through `translated.mutation_review(...)` with GURPS 4e equivalents.
- **Boneless** (rank 95, Fear 5, `kind: "noncombat"`): exceeds the `mutation`
  0–4 Fear schema cap; attaches directly to cards (`hobgoblin+tr-boneless`)
  with `+6` Wounds, `Move=1`, Contortionist, and GURPS Invertebrate +
  Double-Jointed + Extra HP.
  [WFRP Chaos mutations batch 1 tests](../tests/test_wfrp_chaos_mutations_batch1.py)

## D&D 5e wondrous items (batch 1)

Ten ranked D&D 5e magic items from `tr-5e-queue.json` (ranks 35–36, 40–47) are
bound in [5e-wondrous-items-batch1.json](../scripts/importers/data/translated/5e-wondrous-items-batch1.json)
in compliance with the binding `5e-conversion-dictionary.md` (3.5e MIC/DMG item
headers, no 5e rarity/attunement/advantage/bonus-action/proficiency wording,
and GURPS Gadget-limited treasure equivalents):

- **Amulet of Appearance** (rank 43, *Chains of Asmodeus*): live passive rule
  applying `test_pass.fear` in Python and Rust; poison immunity, cosmetic
  illusion, and cursed non-evil Material Plane redirection stay open.
- **Abyssal Band**, **Abyssal Bone Ring**, **Abyssal Ink**, **Abyssal Tattoo
  Ink**, **ALL-PURPOSE TOOL**, **Amulet of Betrayal**, **Amulet of Duplicity**,
  **AMULET OF THE DEVOUT**, and **Amulet of the Yugoloths**: noncombat item
  records pinning 3.5e slots, caster levels, flat poison resistance bands,
  roll-twice-take-higher/lower mechanics, swift actions, and daily charge
  budgets.
  [5e wondrous items batch 1 tests](../tests/test_5e_wondrous_items_batch1.py)

## Remaining 40K armour accessories (completes wh40krp_armour)

The final six real `wh40krp_armour` entries from `tr-40k-arms-queue.json`
(ranks 1, 5, 9, 10, 17, 21; rank 16 `Primitive Armour` is a table heading
without an independent entry) are bound in
[40k-armour-accessories.json](../scripts/importers/data/translated/40k-armour-accessories.json),
bringing `wh40krp_armour` to 24/24 real entries:

- **Advanced Helmet Systems** (rank 1, RT Core p. 139) and **Diagnostor
  Helmet** (rank 5, DW Core p. 166): bind passive `optical_darkvision` (plus
  `+2 skill.spot` on Advanced Helmet Systems) in Python and Rust.
- **Masking Screen** (rank 10, DW Core p. 166): live manual stealth-field
  rule applying `+6 skill.hide`, `+6 skill.move_silently`, `-2 skill.spot`,
  `-2 skill.listen`, and `20%` concealment in Python and Rust.
- **Mantle of the Fallen Wolf** (rank 9, DW *First Founding* pp. 101–102),
  **Salamanders’ Mantle** (rank 17, DW *First Founding* p. 101), and **Slither
  Boots** (rank 21, DH *The Inquisitor's Handbook* p. 152): noncombat records
  verified against the primary *First Founding* and *Inquisitor's Handbook*
  extracts.
  [40K armour accessories tests](../tests/test_40k_armour_accessories.py)

## AD&D 2e spells (Other editions batch 1)

Ten ranked AD&D 2e spells from `tr-other-queue.json` (ranks 146, 149–150,
153–157, 159–160; skipping rank 147 OCR column interleave and rank 148 OCR
fragment) are bound in
[ad2e-spells-batch1.json](../scripts/importers/data/translated/ad2e-spells-batch1.json):

- **Cloak of Insanity** (rank 156, *Menzoberranzan Boxed Set (2e)* p. 69):
  live 1-slot manual spell applying `test_pass.fear` and
  `test_pass.psychic_mind` in Python and Rust.
- **Air Tread**, **Berserk Fury**, **Blessing of Vhaeraun**, **Cling**,
  **Cloak of Dark Power**, **Cloak of Gaer**, **Conceal Item**, **Continual
  Faerie Fire**, and **Corpse Whisper**: noncombat spell records converting
  AD&D 2e parameters to 3.5e and GURPS 4e spell equivalents.
  [AD&D 2e spells batch 1 tests](../tests/test_ad2e_spells_batch1.py)

## 40K psychic utility, divination, and telepathy powers

Twelve ranked 40K psychic powers from `tr-40k-psychic-queue.json` (ranks
33–37, 39, 41–46) are bound in
[40k-psychic-utility-and-divination.json](../scripts/importers/data/translated/40k-psychic-utility-and-divination.json):

- **Awareness** (rank 39, DH Core p. 173): live manual psychic power applying
  `+4 skill.spot` and `+4 skill.listen` in Python and Rust; Threshold 9,
  Overbleed, sustained concentration, and mid-combat WPB Initiative stay open.
- **Astral Telepathy**, **Astrotelepathy**, **Augury** (DW, RT),
  **Auto-séance**, **Banishment** (DH *Ascension*, RT *Into the Storm*),
  **Barrier** (DH *Ascension*), **Bastion of the Imperium** (RT *The Navis
  Primer*), and **Beastmaster** (DH, RT): noncombat records pinning 3.5e
  psionic/spell equivalents and GURPS 4e Psionic Powers.
  [40K psychic utility and divination tests](../tests/test_40k_psychic_utility_divination.py)

## 40K mechadendrites and multi-book gear (batch 1)

Fifty-four ranked 40K gear entries from `tr-40k-gear-queue.json` are bound in
[40k-mechadendrites-and-gear-batch1.json](../scripts/importers/data/translated/40k-mechadendrites-and-gear-batch1.json):

- **Optical Mechadendrite** (4x: BC, DH, OW, RT; `+2 skill.spot`,
  `+2 skill.listen`, `optical_infravision`), **Chameleoline Cloak** (OW;
  `+4 skill.hide`), **Synthmuscle / Synthetic Muscle Grafts** (3x: BC, OW, RT;
  `+2 str`), and **Barrage** (2x: BC *Tome of Excess*, RT *Hostile
  Acquisitions*; 1-dose live `+4 accuracy/bonus/fort` combat drug): live rules
  verified in Python and Rust.
- **Ballistic / Manipulator / Utility / Medicae / Medicae-Torture
  Mechadendrites** (16x), **Demolition Charge** (4x), **Lascutter** (3x),
  **Ferric Lure Implants** (2x), **MIU Weapon Interface** (2x), **Mind Impulse
  Unit (MIU)** (BC), **Maglev Coils** (2x), **Narthecium** (2x), **Psychic
  Hood / Astartes Psychic Hood** (3x), **Volitor Implant** (2x), **De-tox**
  (RT), **Grav-chute** (DH *Ascension*), **Recoil Glove** (BC), **Synth-Skin**
  (DH *Inquisitor's Handbook*), and **Explosive Collar / Controller** (3x):
  noncombat records pinning exact source properties and GURPS Ultra-Tech
  equivalents.
  [40K mechadendrites and gear batch 1 tests](../tests/test_40k_mechadendrites_gear_batch1.py)

## 40K gear (batch 2: ranks 1–99)

Forty-six ranked 40K gear entries from `tr-40k-gear-queue.json` (ranks 1–99)
are bound in [40k-gear-batch2.json](../scripts/importers/data/translated/40k-gear-batch2.json):

- **Autosanguine** (OW Core), **Black Blood** (BC Core), **Augmented Senses**
  (RT Core), and **Dialogous Staff** (DH *Blood of Martyrs*): live passive
  rules (`natural_healing_rate=2`, `+2 skill.spot`, `+2 skill.listen`) verified
  in Python and Rust.
- Remaining 42 unique gear, cybernetic, relic, drug, and toxin items (`Accordion
  Wire` through `Glimmerstone`): noncombat records pinning exact sourcebook
  properties and GURPS 4e equipment equivalents.
  [40K gear batch 2 tests](../tests/test_40k_gear_batch2.py)

## 40K gear (batch 3: ranks 100–205)

Forty-six ranked 40K gear entries from `tr-40k-gear-queue.json` (ranks
100–205) are bound in [40k-gear-batch3.json](../scripts/importers/data/translated/40k-gear-batch3.json):

- **Night Cloak** (RT Core, `+4 skill.hide`) and **Interkeratic Implants**
  (RT *Hostile Acquisitions*, `photon_flash_immune=1`): live passive rules
  verified in Python and Rust.
- Remaining 44 unique gear, cybernetic, relic, drug, and tool items (`Golden
  Eye of Tzeentch` through `Sarissa`): noncombat records pinning sourcebook
  properties and GURPS 4e equipment equivalents.
  [40K gear batch 3 tests](../tests/test_40k_gear_batch3.py)

## 40K gear (batch 4: ranks 206–275 — completes 275/275 gear queue)

The final forty-six 40K gear entries from `tr-40k-gear-queue.json` (ranks
206–275) are bound in [40k-gear-batch4.json](../scripts/importers/data/translated/40k-gear-batch4.json),
bringing `tr-40k-gear-queue.json` to **275 / 275 (100% complete)**:

- **Sentinel Array** (DH *Ascension*, `optical_infravision`, `+4 skill.spot`,
  `+4 skill.listen`), **Vindicare Spy Mask** (DH *Ascension*,
  `optical_darkvision`, `optical_infravision`, `+4 skill.spot`), and
  **Vindicare Stealth Suit** (DH *Ascension*, `+6 skill.hide`, `+6
  skill.move_silently`): live passive rules verified in Python and Rust.
- Remaining 43 gear, cybernetic, relic, toxin, and Chapter wargear entries
  (`Seraphim Jump Pack` through `Witch Cage`): noncombat records pinning
  sourcebook properties and GURPS 4e equipment equivalents.
  [40K gear batch 4 tests](../tests/test_40k_gear_batch4.py)

## WFRP Old World Armoury gear (completes 53/53 wfrp_gear)

All fifty-three `wfrp_gear` entries from `tr-wfrp-queue.json` (ranks 29–81,
*Old World Armoury*) are bound in
[wfrp-old-world-armoury.json](../scripts/importers/data/translated/wfrp-old-world-armoury.json):

- **42 live weapons** (`kind: "weapon"`, e.g. `Claymore`, `Great Sword`,
  `Rapier`, `Longbow`, `Hochland Long Rifle`, `Orc Choppa`, `White Wolf
  Hammer`, `Halberd`) verified for Python–Rust strike parity.
- **Hide Armour** (`kind: "armour"`, `+3 AC`, `+4 Max Dex`, `-3 ACP`, `20%
  ASF`, primitive medium armour).
- **10 siege/snare/explosive items** (`Bellybow`, `Bolt Thrower`, `Oxybeles`,
  `Scorpion`, `Bola`, `Lasso`, `Net`, `Whip`, `Bomb`, `Incendiary`): noncombat
  records pinning crew, range, reload, snare, and blast metadata.
  [WFRP Old World Armoury tests](../tests/test_wfrp_old_world_armoury.py)

## WFRP Chaos mutations and gifts (batches 2–3 — completes wfrp_mutation)

All remaining 185 `wfrp_mutation` entries from `tr-wfrp-queue.json` (Chaos
mutations, Chapter 13 Rewards/Gifts of Chaos including all four `Cross-Breed`
patron-table receipts on pp. 172, 174, 175, and 177, plus *Night's Dark
Masters* Blood Gifts) are bound in
[wfrp-chaos-mutations-batch2.json](../scripts/importers/data/translated/wfrp-chaos-mutations-batch2.json)
and [wfrp-chaos-mutations-batch3.json](../scripts/importers/data/translated/wfrp-chaos-mutations-batch3.json),
bringing `wfrp_mutation` to **215 / 215 (100% complete)**:

- Every Fear 0–4 mutation (`kind: "mutation"`) passes
  `translated.mutation_review(...)` against all retained patron-table SHA-256
  receipts.
- Chaos Rewards/Gifts, Blood Gifts, and Fear 5+ mutations (`kind: "noncombat"`)
  attach directly in `fight.py` (verified on `hobgoblin+tr-cross-breed`).
  [WFRP Chaos mutations batches 2–3 tests](../tests/test_wfrp_chaos_mutations_batch2_3.py)

## WFRP creatures (completes 296/296 tr-wfrp-queue.json)

All remaining twenty-seven `wfrp_creature` entries from `tr-wfrp-queue.json`
(ranks 1–13, 15–28; rank 14 `Johann Schmidt` is in `proof.json`) are bound as
playable `kind: "creature"` combat sheets with GURPS 4e stat blocks in
[wfrp-creatures.json](../scripts/importers/data/translated/wfrp-creatures.json),
bringing `tr-wfrp-queue.json` to **296 / 296 (100% complete)**:

- Includes `Squig`, `Wight`, `Keeper Of Secrets`, `Pink Horror`, `Horrors Of
  Tzeentch`, `Kurgan Chaos Marauder`, `Goblin And Night Goblin`, `Hobgoblin`,
  `Ghost`, `Poltergeist`, `Sunworm`, `Zhthy’hl`, `Animated Weapon`, `Cavity
  Worm`, `Faction Militia (200)`, common NPCs, and animals/mounts (`Cat`,
  `Dog`, `Monkey`, `Raven`, `Pony` 2x, `Riding Horse` 2x).
- Verified for live Python–Rust combat parity (`squig-tr`, `wight-tr`).
  [WFRP creatures tests](../tests/test_wfrp_creatures.py)

## AD&D 2e psionics and remaining AD&D 2e spells (completes ad2e_psionic and ad2e_spell)

All 116 `ad2e_psionic` entries (*Complete Psionics Handbook (2e)*) and all 51
remaining `ad2e_spell` entries from `tr-other-queue.json` are bound in
[ad2e-psionics.json](../scripts/importers/data/translated/ad2e-psionics.json)
and [ad2e-spells-batch2.json](../scripts/importers/data/translated/ad2e-spells-batch2.json),
completing 100% of `ad2e_psionic` (116/116) and `ad2e_spell` (61/61):

- Each psionic power retains its 2e Power Score, Initial/Maintenance PSP cost,
  Range, 3.5e XPH PP conversion, and GURPS 4e *Psionic Powers* equivalent.
- Each spell retains its 2e School, Range, Duration, Saving Throw, 3.5e spell
  mapping, and GURPS *Magic* equivalent (with rank 148 OCR split fragment
  explicitly tagged).
  [AD&D 2e psionics and spells tests](../tests/test_ad2e_psionics_and_spells.py)

## Other editions completion (TEatD realms, wargame profiles, AD&D 2e monsters — 341/341)

All remaining 156 entries from `tr-other-queue.json` are bound in
[teatd-realms.json](../scripts/importers/data/translated/teatd-realms.json)
(55 `teatd_realm`),
[wargame-profiles.json](../scripts/importers/data/translated/wargame-profiles.json)
(46 `whfb_wargame` + 34 `wh40k_wargame`), and
[ad2e-planescape-monsters.json](../scripts/importers/data/translated/ad2e-planescape-monsters.json)
(21 playable `ad2e_monster` creature sheets), bringing `tr-other-queue.json`
to **341 / 341 (100% complete)**:

- Playable `ad2e_monster` sheets verified for Python–Rust combat parity
  (`facet-tr`).
- `teatd_realm` and `whfb_wargame`/`wh40k_wargame` noncombat records attach
  cleanly in `fight.py` (`hobgoblin+tr-calastar`, `hobgoblin+tr-beast-of-nurgle`).
  [Other editions completion tests](../tests/test_other_editions_completion.py)

## 40K adversaries and remaining 40K psychic powers (completes 386/386 tr-40k-psychic-queue.json)

All remaining 363 entries from `tr-40k-psychic-queue.json` are bound in
[40k-adversaries.json](../scripts/importers/data/translated/40k-adversaries.json)
(25 playable `wh40krp_adversary` creature sheets) and
[40k-psychic-batch1.json](../scripts/importers/data/translated/40k-psychic-batch1.json)
/ [40k-psychic-batch2.json](../scripts/importers/data/translated/40k-psychic-batch2.json)
(338 `wh40krp_psychic` powers), bringing `tr-40k-psychic-queue.json` to
**386 / 386 (100% complete)**:

- Playable 40K adversary sheets verified for Python–Rust combat parity
  (`deff-dread-tr`).
- All 338 psychic powers retain their source book/page, Action, Range,
  Sustained flag, Dark Heresy Threshold where present, 3.5e psionic/spell
  mapping, and GURPS 4e *Psionic Powers* equivalents.
  [40K psychic and adversaries completion tests](../tests/test_40k_psychic_and_adversaries_completion.py)

## D&D 5e completion (creatures, spells, items — completes 423/423 tr-5e-queue.json)

All remaining 403 entries from `tr-5e-queue.json` are bound in
[5e-creatures.json](../scripts/importers/data/translated/5e-creatures.json)
(33 rebuilt playable `dnd5e_creature` sheets),
[5e-spells.json](../scripts/importers/data/translated/5e-spells.json)
(72 `dnd5e_spell`), and
[5e-items-batch2.json](../scripts/importers/data/translated/5e-items-batch2.json)
/ [5e-items-batch3.json](../scripts/importers/data/translated/5e-items-batch3.json)
(298 `dnd5e_item`), bringing `tr-5e-queue.json` to **423 / 423 (100% complete)**:

- Every entry complies with the binding `5e-conversion-dictionary.md`
  (programmatically verified zero banned 5e vocabulary: no proficiency bonus,
  advantage/disadvantage, bonus action, short rest, or attunement labels;
  tier-band creature HP, MIC/DMG item headers, mapped damage types, and
  GURPS 4e equivalents).
- Rebuilt playable creatures verified for Python–Rust combat parity
  (`abyssal-sorcerer-tr`).
  [D&D 5e completion tests](../tests/test_5e_completion.py)

## Remaining 40K talents (completes 549/549 tr-40k-talents-queue.json)

All remaining 415 `wh40krp_talent` entries from `tr-40k-talents-queue.json`
are bound in
[40k-talents-batch1.json](../scripts/importers/data/translated/40k-talents-batch1.json)
and [40k-talents-batch2.json](../scripts/importers/data/translated/40k-talents-batch2.json),
bringing `tr-40k-talents-queue.json` to **549 / 549 (100% complete)**:

- Every entry pins its exact source book/page, prerequisites, tier, 3.5e
  category/feat equivalent, and GURPS 4e advantage/technique/perk equivalent.
- Verified against the private export and `fight.py` (`hobgoblin+tr-abhor-the-witch`).
  [40K talents completion tests](../tests/test_40k_talents_completion.py)

## Remaining 40K weapons (completes 492/492 real entries in tr-40k-arms-queue.json)

All remaining 441 `wh40krp_weapon` entries from `tr-40k-arms-queue.json`
(excluding rank 16 `Primitive Armour`, already documented as a table heading
without an independent entry) are bound as playable `kind: "weapon"` entries in
[40k-weapons-batch1.json](../scripts/importers/data/translated/40k-weapons-batch1.json)
and [40k-weapons-batch2.json](../scripts/importers/data/translated/40k-weapons-batch2.json),
completing **2,762 / 2,762 real distinct entries across all seven queues**
(2,760 in batch files + 2 in `proof.json`, plus 1 non-entry table heading):

- Every weapon parses its source Damage, Pen, Range, Class, and Primitive flag
  into a 3.5e weapon profile and GURPS 4e Ultra-Tech equipment note.
- Verified for Python–Rust strike parity on both melee (`Armoured Gauntlet`)
  and ranged (`Assault Flamer`) profiles.
  [40K weapons completion tests](../tests/test_40k_weapons_completion.py)

## Sprint 1: Weapon Quality Primitives & Source-Audited Weapon Promotion

Added `proven`, `stun_test` (with optional `on_damage`), and `snare` to strike profiles (`scripts/abilities.py`, `native/src/start/effects.rs`, `native/src/turn.rs`) and `drop_lowest`, `proven`, `stun_test`, `snare`, and optional single passive `side_rule` (`rules`) to translated weapons (`scripts/importers/translated.py`, `fight.py`, `native/src/bin/fight.rs`):

- Re-parsed all 483 weapons in [40k-weapons-batch1.json](../scripts/importers/data/translated/40k-weapons-batch1.json), [40k-weapons-batch2.json](../scripts/importers/data/translated/40k-weapons-batch2.json), and [wfrp-old-world-armoury.json](../scripts/importers/data/translated/wfrp-old-world-armoury.json) against the private source extract, promoting verified `Tearing`/`Impact` (`drop_lowest`), `Proven (X)` (`proven`), `Concussive`/`Shocking` (`stun_test`), `Snare (X)` (`snare`), `Armour Piercing` (`pen`), and `Balanced`/`Unbalanced`/`Defensive` passive `defense` modifiers while fixing OW/BC `Primitive (X)` die-cap flags and auditing remaining unimplemented weapon mechanics honestly.
- Bound count increased from **80** to **121** (+37 `wh40krp_weapon`, +4 `wfrp_gear`; **2,641** entries with open mechanics; 0 invalid, 0 source-mismatch).
- Verified with Python–Rust tape parity and `fight.py` CLI in [Sprint 1 weapon quality tests](../tests/test_weapon_qualities.py), [Old World Armoury tests](../tests/test_wfrp_old_world_armoury.py), and [40K weapons completion tests](../tests/test_40k_weapons_completion.py).

## Sprint 2: Conditions, Maximum HP & Frenzy Parry Mechanics

Implemented `max_hp` (initial/active max HP and current HP synchronization in `scripts/abilities.py`, `native/src/start.rs`, `native/src/start/effects.rs`, and `native/src/turn.rs`), `stun_resist` (`Iron Jaw` immediate Toughness check to negate `ffg_stun`), and `frenzied_no_parry` / `battle_rage` (active-defense Parry suppression while Frenzied unless mitigated by `Battle Rage`):

- Promoted `Sound Constitution` (5x) in [40k-fortitude-and-resolve-talents.json](../scripts/importers/data/translated/40k-fortitude-and-resolve-talents.json) to `max_hp: +5` (`omitted: []`), `Iron Jaw` (5x) to `stun_resist: 1` (`omitted: []`), `Battle Rage` (5x) in [40k-martial-and-frenzy-talents.json](../scripts/importers/data/translated/40k-martial-and-frenzy-talents.json) to `battle_rage: 1` (`omitted: []` for DH/DW/RT; BC/OW preserve their self-control Willpower reroll note), and added `frenzied_no_parry: 1` to `Frenzy` (5x) and `Frenzon` (3x in [40k-drugs-and-cybernetics-gear.json](../scripts/importers/data/translated/40k-drugs-and-cybernetics-gear.json)).
- Bound count increased from **121** to **134** (+13 `wh40krp_talent`; **2,628** entries with open mechanics; 0 invalid, 0 source-mismatch per `python scripts/importers/translated.py`).
- Verified with Python–Rust start/step parity and `fight.py` in [Sprint 2 condition tests](../tests/test_sprint2_conditions.py) plus updated [40K fortitude/resolve tests](../tests/test_40k_fortitude_resolve_talents.py), [40K martial/frenzy tests](../tests/test_40k_martial_frenzy_talents.py), and [40K drugs/cybernetics tests](../tests/test_40k_drugs_cybernetics_gear.py).

## Sprint 3: Per-Round Melee Miss Reroll & Fear Save Favor

Implemented `reroll_miss_per_round` (once-per-turn/round melee miss reroll reset on upkeep, matched byte-for-byte between `scripts/abilities.py` / `scripts/fused_round.py` and `native/src/start/effects.rs` / `native/src/turn.rs`) and extended `test_reroll.fear` to grant roll-twice-take-higher on saving throws carrying `"fear"` context:

- Promoted `Blademaster` (5x) in [40k-martial-and-frenzy-talents.json](../scripts/importers/data/translated/40k-martial-and-frenzy-talents.json) to `kind: "rule"` with `reroll_miss_per_round: 1` (`omitted: []` for Dark Heresy/Deathwatch table summaries; BC/OW/RT keep the bladed-weapon restriction note honestly).
- Promoted `Abyssal Bone Ring` in [5e-wondrous-items-batch1.json](../scripts/importers/data/translated/5e-wondrous-items-batch1.json) to `kind: "rule"` with `test_reroll.fear: 1` (keeping only passive Abyssal comprehension in `omitted`).
- Bound count increased from **134** to **136** (+2 `wh40krp_talent`; **2,626** entries with open mechanics; 0 invalid, 0 source-mismatch per `python scripts/importers/translated.py`).
- Verified with Python–Rust parity and `fight.py` in [Sprint 3 hook tests](../tests/test_sprint3_hooks.py), [40K martial/frenzy tests](../tests/test_40k_martial_frenzy_talents.py), and [5e wondrous items tests](../tests/test_5e_wondrous_items_batch1.py).

## Sprint 4: Noncombat Typed Effects & Honest Bound Audit

Populated structured `scripts/noncombat.py` `effects` (`proficiency`, `check_mod`, `sense`, `uses`, `charges`, `information`) across 41 verified noncombat records in `40k-talents-batch1.json`, `40k-talents-batch2.json`, `40k-gear-batch2/3/4.json`, `40k-mechadendrites-and-gear-batch1.json`, `5e-wondrous-items-batch1.json`, and `5e-items-batch2/3.json`:

- Promoted 16 pure Weapon Training and Mechadendrite Use entries to typed `proficiency` grants (`omitted: []`), plus pure noncombat gear/utilities (`Data-slate`, `Uplifting Primer`, `Laud Hailer`, `Abyssal Ink`, `Curtain of Spying`) and typed `check_mod` / `sense` / `charges` / `information` records (`Utility Mechadendrite`, `Medicae Mechadendrite`, `Master Chirurgeon`, `Unremarkable`, `Infused Knowledge`, `Astartes Omni-Tool`, `Axe-Rake`, `Spine Pick`, `Poi-Savant`, `Eyepatch of Sight`, `Lens of Perspicacity`).
- Bound count increased from **136** to **157** (+16 `wh40krp_talent`, +3 `wh40krp_gear`, +2 `dnd5e_item`; **2,605** entries with open mechanics; 0 invalid, 0 source-mismatch per `python scripts/importers/translated.py`).
- Verified in [Sprint 4 noncombat tests](../tests/test_sprint4_noncombat_audit.py), [40K talents completion tests](../tests/test_40k_talents_completion.py), [5e completion tests](../tests/test_5e_completion.py), and [5e wondrous items tests](../tests/test_5e_wondrous_items_batch1.py).

## Sprint 5: Composable Combat Spells, Psychic Powers, Psionics & Creature Signatures

Promoted direct-combat spells, psychic powers, and psionics onto existing zero-Rust engine ops (`energy`, `power_roll`, `d100_test`, `ffg_hit`, `mod`) and replaced synthetic placeholders on creature sheets with source-verified signature actions, resistances, immunities, and equipment:

- Promoted **22** D&D 5e combat spells in [5e-spells.json](../scripts/importers/data/translated/5e-spells.json) (preserving `5e-conversion-dictionary.md` vocabulary compliance), **21** 40K psychic powers in [40k-psychic-batch1.json](../scripts/importers/data/translated/40k-psychic-batch1.json) and [40k-psychic-batch2.json](../scripts/importers/data/translated/40k-psychic-batch2.json), **2** AD&D 2e High Magic/combat spells in [ad2e-spells-batch2.json](../scripts/importers/data/translated/ad2e-spells-batch2.json), and **3** AD&D 2e psionics in [ad2e-psionics.json](../scripts/importers/data/translated/ad2e-psionics.json).
- Upgraded **21 / 33** D&D 5e creatures in [5e-creatures.json](../scripts/importers/data/translated/5e-creatures.json) with real parsed attacks (`Necrotic Touch`, `Bite`, `Claw`, `Tail`, etc.), `Multiattack`, `half_damage`, and energy immunities, and **20 / 25** 40K adversaries in [40k-adversaries.json](../scripts/importers/data/translated/40k-adversaries.json) with real characteristics, AP armour, and parsed weapon profiles (e.g., `Twin-linked Burst Cannon` on `Heavy Gun Drone`).
- Verified with Python–Rust step parity and `fight.py` CLI in [Sprint 5 spells and creatures tests](../tests/test_sprint5_spells_and_creatures.py), [5e completion tests](../tests/test_5e_completion.py), [40K psychic/adversaries completion tests](../tests/test_40k_psychic_and_adversaries_completion.py), [AD&D 2e psionics and spells tests](../tests/test_ad2e_psionics_and_spells.py), and [Other editions completion tests](../tests/test_other_editions_completion.py).

## Current queue coverage

These batches cover 2,760 of the 2,763 distinct saved keys (plus the 2
original `proof.json` entries = **2,762 / 2,762 real entries**, with only
rank 16 `Primitive Armour` table heading excluded as a non-entry).
Of these 2,760 batch entries, 2,603 have an open mechanic recorded in
their receipts (2,605 including `proof.json`). The other 157 have no
recorded omission for the tested translation scope.
Each receipt describes any unfinished portion of its source rules.
The corpus coverage command reports `translated_partial` and includes
the receipt's unfinished mechanics in that row's `gap` field. The
installed and tested part remains available to the fight or scene loader.

| Saved queue | Distinct keys | Covered in these batches | Outside these batches |
|---|---:|---:|---:|
| 40K arms and armour | 493 | 491 | 2 (1 proof + 1 table heading) |
| 40K gear | 275 | 275 | 0 |
| 40K psychic powers and adversaries | 386 | 386 | 0 |
| 40K talents | 549 | 549 | 0 |
| D&D 5e | 423 | 423 | 0 |
| Other editions | 341 | 341 | 0 |
| WFRP | 296 | 295 | 1 (proof.json) |
| **Total** | **2,763** | **2,760** (**2,762** w/ proof) | **3** (2 proof + 1 table heading) |
