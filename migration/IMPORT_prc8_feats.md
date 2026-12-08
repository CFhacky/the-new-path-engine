# PRC8 feat import

`scripts/importers/prc8_feats.py` reads the Player Resource Consortium 8 feat data vendored in `vendor/prc8/` (github.com/Jaysyn904/PRC8 at commit `0942a8bc1e1a329801bba28310e2b0af211a3c1a`, pinned file by file in `vendor/prc8/UPSTREAM.json`). It produces two things for the 3.5 `feat` and `epic_feat` Codex families:

- machine-checkable prerequisites
- engine rules for the feats whose PRC scripts map onto existing engine effects

It is a plug-in under `scripts/importers/`, so `scripts/corpus_coverage.py` picks it up without changes. The work is deterministic code over the vendored 2DA tables and NWScript. No prose is read for rules. The custom TLK supplies display names only.

## Sources

| File | Used for |
|---|---|
| `2das/feat.2da` (26,448 rows; 17,494 named, 16,171 of them by the custom TLK) | prerequisite columns and SPELLID |
| `2das/skills.2da`, `2das/classes.2da` | names of the skills and classes the prerequisite columns point at |
| `2das/spells.2da` | ImpactScript of an activated feat |
| `tlk/prc8_consortium.tlk.xml` | display names (a custom strref is 0x01000000 plus the XML id) |
| `include/*.nss` `const int FEAT_X = n;` | the row each FEAT_ constant names |
| `include/prc_inc_function.nss` `EvalPRCFeats` and every script it reaches | passive feat effects |
| every vendored `.nss` | where else a feat is tested |

Every read checks the file against its pinned SHA-256.

Base-game rows point at `dialog.tlk`, which is not vendored. Their names come from the `Constant` column: `FEAT_IRON_WILL` becomes "Iron Will". Two NWN names differ from the SRD names and are mapped explicitly: `FEAT_EXPERTISE` is Combat Expertise and `FEAT_IMPROVED_EXPERTISE` is Improved Combat Expertise.

feat.2da's own `Constant` column is stale for many PRC rows. For example, rows 5173 (Legendary Wrestler) and 5315 (Double Wand Wielder) both say `FEAT_SMITE_UNDEAD`. The `const int` definitions in the include headers decide which constant names a row. The column is used only for base-game rows, whose constants live in the unvendored `nwscript.nss`.

## Matching Codex rows

A row matches by normalised name, in three tiers. The first tier with a hit wins:

1. **Exact name.**
2. **Family name.** The name without a trailing parenthesised choice, rank number or roman numeral. For example, "Weapon Focus (Longsword)", "Epic Toughness 1" and "Great Strength I" all match on their family name.
3. **Without "Epic".** For `epic_feat` only, the family name with a leading "Epic" removed, as in `FEAT_EPIC_GREAT_STRENGTH_1`.

Some feats have one row per choice, such as a weapon, skill or rank. For those, the row's prerequisites keep only the fields that every choice shares. The fields that vary are listed under `choice_dependent`. A family's gap is the tag most of its rows share.

Of 1,372 feat and epic feat rows without an adapter, 417 match a PRC feat. The other 955 have no PRC feat of that name. Many are OCR-cased splatbook feats that the PRC does not implement, such as Death Blow, Combat Reflexes, Precise Shot and Mage Slayer.

## Prerequisites (priority one)

`prerequisites(row)` reads these columns:

| Column | Output key | Meaning |
|---|---|---|
| `MINSTR` to `MINCHA` | `abilities` | minimum ability scores |
| `MINATTACKBONUS` | `bab` | minimum base attack bonus |
| `MINSPELLLVL` | `spell_level` | minimum spell level |
| `PREREQFEAT1/2` | `feats` | all of these feats, by name |
| `OrReqFeat0-4` | `any_feat` | one of these feats |
| `REQSKILL`/`ReqSkillMinRanks` and the second pair | `skills` | minimum ranks |
| `MinLevel` with `MinLevelClass` | `class_level` | a class level, or `character_level` without a class |
| `MaxLevel` | `max_character_level` | maximum character level |
| `MinFortSave` | `base_fort` | minimum base Fortitude save |
| `PreReqEpic` | `epic` | epic feat |

A minimum of 99 is how NWN marks a feat that cannot be picked at level-up. It becomes `selectable: false`, not a score of 99.

`check_prerequisites(prereq, card, feats)` returns checks in the same shape as `qualification.feat_audit`: a requirement and a status of pass, fail or review. It compares ability scores, BAB, owned feats, purchased `skill_ranks` (never skill totals) and class levels. `codex_prerequisites(edition, family, book, name)` gives the prerequisites for one Codex row.

318 of the 417 matched rows carry prerequisites: 262 feat rows and 56 epic feat rows. The others have no prerequisite columns set.

## Effects (priority two)

Feat effects come from three places:

- **Passive sites.** These are found by walking every function reachable from `EvalPRCFeats`. That includes `ExecuteScript` targets (four hops at most) and calls to functions in the same file. An `if` that tests `GetHasFeat(FEAT_X)` is a site for X. Its body is read statement by statement. Local int and effect variables are tracked, and nested conditions and early-return guards are labelled as conditional.
- **Activated feats.** If the row has a SPELLID, the converter reads that spells.2da row's ImpactScript `main()`.
- **Hooks.** These are feats that are only tested inside rule code. The converter finds the function that tests the feat and reads its accumulators: `if (GetHasFeat(C)) VAR += N`, and also `int b = GetHasFeat(C); ... if (b) VAR += N`. A mapped function and variable converts. Any other function is named by topic.

The idiom tables in `prc8_feats_lib/effects.py` are code, not per-feat rules:

| NWScript | Engine |
|---|---|
| `SetCompositeBonus(o, tag, N, ITEM_PROPERTY_AC_BONUS)`, `EffectACIncrease(N)` | `mod ac N` |
| `ITEM_PROPERTY_ATTACK_BONUS`, `EffectAttackIncrease(N)` | `mod accuracy N` |
| `ITEM_PROPERTY_SAVING_THROW_BONUS_SPECIFIC` with `IP_CONST_SAVEBASETYPE_*`, `EffectSavingThrowIncrease(SAVING_THROW_*, N)` | `mod fort/ref/will N` |
| `EffectDamageIncrease(DAMAGE_BONUS_N, physical type)` | `mod bonus N` |
| the Decrease and `DECREASED_` forms | the same stats, negative |
| `EffectLinkEffects`, `SupernaturalEffect`, `ExtraordinaryEffect`, `TagEffect`, `UnyieldingEffect` | pass through |
| `include/prc_inc_combat.nss::GetAttackBonus` `iFeatBonus += N` under an unconditional feat test | `mod accuracy N` |

A passive feat compiles to an `initial` rule of `mod` effects lasting the encounter, summed per stat. This is the same shape as D35E feats. A statement with no mapping raises `Unsupported` with a tag, and the first tag is the row's gap. Some tags name a missing engine primitive, such as `needs primitive: unknown skill Lore` or `needs primitive: save bonus against a descriptor`. Others name an idiom the converter does not read, such as `needs idiom: script state read elsewhere` or `needs idiom: PerformAttackRound`. The rest name a source fact, such as `source: effect hard-coded in the NWN engine (no script)`.

**Toggle feats.** abilities.py already has the Power Attack and Combat Expertise trade-offs. The player declares them each turn as `power_attack` and `expertise`, and the engine certifies the SRD feat through `audit_feats`. The PRC rows `FEAT_POWER_ATTACK` and `FEAT_EXPERTISE` are radial toggles of the same rules, so they map to those declarations. `opt_in(card, "Power Attack")` adds the feat to `audit_feats`. The engine already caps Power Attack at the card's BAB, the cap the PRC uses. `opt_in` does not set `per_swing_power_cap`, because that field grants per-swing declarations and the PRC Power Attack is a mode that lasts the whole round. Combat Expertise is declared with a named melee attack action (`melee_attack_action: true`), as abilities.py requires. Improved Combat Expertise is not mapped, because the engine caps Expertise at 5.

**No auto-binding.** Following D35E, feats are never bound automatically, because a sheet's totals may already include them. A sheet opts in with `opt_in(card, name)` or by putting `sheet_ability(name)` in `abilities`. `codex_converted` returns false for a row D35E already converts, such as the ELH Epic Prowess row.

## Verification

`tests/test_import_prc8_feats.py` covers the following:

- **Sources and naming.** Pinned sources, 2DA and TLK parsing, the stale-constant rule and the name tiers.
- **Prerequisites.** Prerequisite checks, including that a skill total is never read as ranks, that a minimum of 99 means not selectable, and choice-dependent families.
- **Parsing and idioms.** The statement parser, every idiom mapping, and named gaps for skill, alignment-versus, descriptor-save, energy-damage and ability-modifier effects.
- **Every Codex row.** Each feat and epic feat row in the registry converts, names its gap, or is unmatched.
- **Every PRC row.** Each of the 17,494 named rows converts or names a tagged gap.
- **Kernel parity.** This runs for every converted feat: the three distinct Codex feats plus the one other PRC row that converts, Dodge Bonus +4. Each is tested over three seeds on the Python reference and the Rust kernel, with identical logs and states required.
  - Modifier feats are held by both the evoker and the hobgoblin, and the hobgoblin attacks.
  - Toggle feats are declared by a hobgoblin with fixture attributes Str 13 and Int 13, so the SRD audit certifies them.

There are fewer than 30 converted entries, so all of them are tested.

## Results

`python scripts/corpus_coverage.py`, before and after, for the target families (D&D 3.5):

| Family | Status | Before | After |
|---|---|---:|---:|
| feat | source_matches_adapter | 21 | 21 |
| feat | needs_adapter | 89 | 87 |
| feat | missing_full_text | 1,134 | 1,132 |
| feat | **prc8_feats_converted** | 0 | **4** |
| epic_feat | d35e_converted | 5 | 5 |
| epic_feat | missing_full_text | 149 | 149 |
| epic_feat | **prc8_feats_converted** | 0 | **0** |

These four rows are new and executable:

- Power Attack (SRD 3.5)
- Combat Expertise (SRD 3.5)
- Power Attack (Complete Warrior)
- Epic Prowess (Complete Warrior)

With skill modifiers in the engine (`skill.<name>`, mapped from skills.2da by `_skill_ids.prc8`), feat effects of the form `EffectSkillIncrease`/`ITEM_PROPERTY_SKILL_BONUS` now convert. Four more Codex rows are executable: Magical Aptitude, Persuasive and Track (SRD 3.5) and Combat Manifestation (Expanded Psionics Handbook). corpus_coverage counts prc8_feats_converted 4 to 6; the other two are already counted under an earlier status. Track carries the PRC script's +1 Listen, Search and Spot, which is the PRC's feat, not the SRD's Survival tracking. An NWN-only skill such as Lore (Obscure Lore) is refused as `needs primitive: unknown skill Lore`.

The ELH Epic Prowess row was already executable through D35E. Prerequisites are emitted for 318 rows, 262 feat and 56 epic feat. 413 rows (353 feat, 60 epic feat) record a PRC gap, and 955 have no PRC feat of their name.

The number of conversions is small because of how the PRC implements feats. Of 17,494 named PRC feat rows, only two map to flat modifiers the engine has (Epic Prowess and Dodge Bonus +4), and two more map to the engine's trade-off toggles (Power Attack and Combat Expertise). Most PRC feats are not bonuses applied to the character. Instead, rule code tests `GetHasFeat` while it computes something the engine has no stat for, such as a grapple check, a spell DC, spell penetration, essentia or an extra off-hand attack. The rest are scripted actions, such as reserve feats, `PerformAttackRound` and spellbook casts. The feats the 3.5 SRD defines as flat bonuses (Toughness, Great Fortitude, Great Strength and similar) are hard-coded in the NWN engine and have no script to convert.

### Top gap reasons (rows in the two families)

| Rows | Gap |
|---:|---|
| 58 | needs idiom: script state read elsewhere (mostly the Complete Mage reserve-feat framework, `ReserveFeatsRunning`) |
| 37 | source: effect hard-coded in the NWN engine (no script) |
| 28 | source: no script tests this feat |
| 26 | needs idiom: feat tested inside rule code |
| 20 | needs idiom: computed value (ability-modifier swaps, draconic feat counts, metamagic flags) |
| 18 | needs primitive: incarnum essentia |
| 16 | needs idiom: feat tested inside an event or class script |
| 14 | source: only prerequisite enforcement and menus test this feat |
| 13 | needs idiom: bonus feat grant |
| 11 | needs idiom: PerformAttackRound |
| 9 | needs primitive: spellcasting hook (metamagic, components, failure) |
| 9 | needs primitive: psionic power modifier |
| 9 | source: feat scripts apply no effect |
| 8 | needs idiom: conditional bonus inside the PRC attack round |
| 8 | needs primitive: combat-maneuver check modifier |
| 7 | needs idiom: statement |
| 5 | source: impact script not vendored |
| 5 | needs primitive: charge modifier |
| 5 | needs idiom: AssignCommand |
| 4 | needs idiom: condition on a script variable |
| 2 | needs primitive: skill modifier (the prc_inc_skills.nss hook, not an effect) |

Running over all 17,494 named PRC rows, the largest buckets are:

- `NewSpellbookSpell` (5,928): feats that cast a class spellbook spell.
- Feats tested inside rule code (1,795).
- No script (1,355).
- SPELLID without an impact script (985).
- `UsePower` (879).
- Script state (670).

## Notes for other converters

- PRC8's feat.2da `Constant` column is not reliable for PRC rows. Resolve constants from `include/*_const.nss` by value.
- A PRC impact script lives in `scripts/`, `spells/`, `newspellbook/`, `psionics/`, `epicspellscripts/` or `racescripts/`. Look in all of them.
- `SetCompositeBonus` is sometimes called with its type and subtype swapped in the source, for example `DeformSkin` and `HeavyLithoderms` in prc_feats.nss. It is reported as `source: SetCompositeBonus type and subtype swapped`, not guessed.
- `prc8_feats_lib/nss.py` is a small, reusable NWScript statement and call reader, and `prc8_feats_lib/source.py` reads pinned PRC files. A PRC spells or class-feature converter can reuse both.
- New engine primitives would unlock the most rows in this order:
  - save bonuses against a descriptor (fear, poison, death)
  - combat-maneuver check modifiers
  - spell DC and penetration modifiers
  - initiative and hit point modifiers
  
  Several of these already exist as sheet totals (`initiative`, `save_context`) but not as effects.
