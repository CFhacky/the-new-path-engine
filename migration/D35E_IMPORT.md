# D35E import

The converter reads the D35E community SRD (github.com/landryan/FVTT_D35E_Community_SRD), vendored in `vendor/d35e-community/` at upstream commit `a8012b8fd4fb899114a1c4be57fcc764ce1c44fa` (main, 22 March 2026). It uses the same Foundry D35E item schema as the system's own packs but carries more structured data: more damage formulas, buff links on 207 spells, and a summon pack of 224 creatures. Upstream stores one JSON file per Foundry document. `scripts/d35e_vendor.py` rebuilds each pack as NeDB lines, the layout the converter reads, without changing any field value. It inlines embedded items and table results and renames `system` to `data`. It drops 35 folder documents, which are UI only. In the summon pack, 330 item ids are keyed under another actor upstream; those resolve to that file's document. `UPSTREAM.json` records the commit and the SHA-256 of every rebuilt pack. `bestiary.db` (62 MB) is stored as `bestiary.db.gz`. The upstream repository has no licence file. Its README accepts only OGL SRD content, and the OGL text is in `vendor/d35e/OGL.txt`. The owner vendored it regardless of licence.

The D35E system's own packs (github.com/Rughalt/D35E, master `54b36da4d194ab732c8a03d6762a468c362f2b08`, 17 January 2022) stay in `vendor/d35e/` as the earlier source, together with their LICENSE.txt, OGL.txt and CREDITS.md. Compared with them, the community source adds Aid, Magic Vestment, Shatter and Sound Burst, plus 198 converted summon creatures. It loses Ghoul, which has no attack items there. Haste and Slow now carry speed changes, which the engine cannot apply yet. The loader refuses any pack whose bytes no longer match the pinned digest.

`scripts/d35e_import.py` converts the records into the engine's existing rule and effect definitions (scripts/abilities.py). It does not interpret prose and uses no LLM translation. It reads only structured fields:

- **Roll formulas.** A parser for Foundry roll syntax handles `@cl`, `@sl`, `@critMult` and `@item.level`, the functions `min`, `max`, `floor`, `ceil`, `round` and `abs`, and dice with a computed count such as `(min(10, @cl))d6`. It evaluates the formula at the cast's caster level to engine dice text (`NdS+K`). Other variables, such as `@abilities.str.mod`, and mixed dice pools are reported as gaps, not guessed.
- **Damage parts and types.** It reads the label, or the newer `energy-<type>` id when the label is blank.
- **Save line.** `Reflex half` sets the save and the half flag. A save that `negates` sets the save without half. `partial` is a gap.
- **Measured templates.** A circle becomes a radius burst centred on the target in range, or on the caster when the range is touch or personal. A cone becomes the engine's cone.
- **Range units.** Close, medium, long, feet, touch and personal.
- **Durations.** Fixed or per-level rounds, minutes and hours.
- **Actions.** `rsak` and `msak` become touch attack profiles. A ray takes SR through `ray_cl`. `heal` becomes a self heal. `spellsave` becomes energy with a save.
- **Buffs.** A spell's `specialActions` that create a `commonbuffs` record bring that buff's `changes` in as `mod` effects. Attack maps to `accuracy`, damage to `bonus`, the AC subtypes to `ac`, saves to `fort`, `ref` and `will`, and ability scores to `str` ... `cha` (see "Ability scores"), each lasting the spell's duration.

Converted spells use the same cast contract as `scripts/combat_spells.py`: explicit caster level, spell level, Concentration, a slot cost, and an attack bonus or save DC when the spell needs one. A sheet asks for one like this:

    "Fireball": {"d35e": "Fireball",
      "params": {"level": 7, "spell_level": 3, "concentration": 10, "cost": {"slot3": 1}, "dc": 16}}

Compilation records a receipt with the pack, commit and a digest of the D35E record.

One record is complete only up to a caster level. D35E stores Scorching Ray as a single 4d6 ray, and the extra rays are prose, so casts above caster level 6 are refused (`COMPLETE_TO_LEVEL`). Upstream data errors are not patched. For example, Delayed Blast Fireball's damage is `(@cl)` with a size-0 template, and it fails as damage over a duration.

## Verification

`tests/test_d35e_import.py`:

- checks every vendored pack against its pinned digest
- unit-tests the formula parser
- cross-checks the D35E conversion against the existing hand-written adapters at caster levels 3, 9 and 17. Cure Light and Cure Serious Wounds, Burning Hands, Cone of Cold and Ray of Frost produce identical effect fields.
- compiles every converted spell onto the evoker control sheet. For three seeds it plays the caster's first turn against the control hobgoblin on the Python reference and on the Rust kernel, and requires identical logs and states.

All 22 converted spells match. The test also runs in the Windows kernel workflow.

## Codex binding

`scripts/corpus_coverage.py` reports a converted spell as `d35e_converted` when its D&D 3.5 `SRD 3.5` Codex spell row had no adapter. `scripts/codex_bindings.py` offers the same spells as bind candidates when a sheet lists the feature and supplies cast parameters. It requires exactly one matching SRD 3.5 spell row, and existing adapters keep priority.

All 22 converted spells match exactly one registry row. Thirteen of them were not executable before: Aid, Barkskin, Divine Favor, Fireball, Heal, Mage Armor, Magic Vestment, Resistance, Scorching Ray, Shatter, Shield, Shield of Faith and Sound Burst. The other nine already had SRD adapters and now have a second, agreeing source. Five Epic Level Handbook feat rows also become executable through converted D35E feats (see below). The checked-in registry's 3.5 spell family now reads 19 source matches, 13 D35E conversions, 573 rows awaiting an adapter and 1,264 rows without full text. Moving to the community source made 6 more Codex rows executable: Aid, Magic Vestment, Shatter and Sound Burst, plus the creature rows Celestial Lion and Fiendish Dire Rat through the summon pack. That brings the total from 336 to 342.

## Feats, common buffs and conditions

A feat's or common buff's `changes` become an `initial` rule of `mod` effects lasting the encounter. A buff formula that reads `@item.level` takes the record's own level, or the sheet's `level` parameter. A sheet opts in explicitly:

    "Epic Reflexes": {"d35e": "Epic Reflexes", "pack": "feats"},
    "Barkskin (active)": {"d35e": "Barkskin", "pack": "commonbuffs", "params": {"level": 12}}

Feats are never bound automatically. A sheet's saves and AC may already include a feat, and binding it again would count it twice. Coverage counts the five epic feats that the Codex lists under the Epic Level Handbook. The SRD saves feats already had adapters.

Common buffs are the state a spell leaves behind, not the spell itself, so they do not bind to Codex spell rows. D35E data is taken as it stands. For example, its "Guidance - Skill Bonus" buff records a save bonus.

The parity test gives each converted feat and buff to both the evoker and the hobgoblin, then plays the hobgoblin's opening attack on both engines.

D35E conditions are journal pages with no structured payload. Eight are bound by name to the engine state that already represents them: `flat_footed`, `prone`, `staggered`, `stun`, `unconscious`, `invisible`, the `hold` grapple and `entangled` (abilities.Turn.entangle). A test checks that each key exists in both the Python reference and native/src/turn.rs. This is a name binding, not a proof of every clause of the condition.

The other 30 go through severeon/arcanum-srd-3.5e (commit `5bdf50cf8ed979b607985bc208f0a424c88170d7`, 8 May 2026), which codes 36 of the 38 SRD conditions as operation lists such as `{op: Add, path: combat.ac, value: -2}`. `vendor/arcanum-srd/` holds the 38 condition files, the operation and constraint schemas and the README, unmodified with a SHA-256 each. It also holds `conditions.json`, the frontmatter without the machine-written `enrichment` block, derived by `scripts/arcanum_vendor.py`. Upstream has no licence file, and its README claims OGL; it is vendored on the owner's decision.

A condition converts to encounter modifiers when every operation is an `Add` to AC, attack rolls, saves, skills or ability checks. Each value must also be confirmed by the SRD sentence in D35E's journal for that condition, because arcanum's lists contain errors. That check rejects four: Sickened is coded as −2 AC, but the SRD says −2 on attacks, weapon damage, saves, skills and ability checks; Deafened is coded as −4 Will, but the SRD says −4 initiative; Fascinated is coded as −4 on Strength- and Dexterity-based skills, but the SRD says −4 on skill checks made as reactions; Panicked is coded the same way, but the SRD says −2 on all skill checks. Dazed, Dazzled, Energy Drained and Frightened convert (Dazed as the engine's `dazed` modifier: arcanum's "no actions" plus the journal's "no penalty to AC"). Shaken stays refused on arcanum's `abilities.*.score −2`, which the SRD does not state. Every other condition has at least one operation the engine lacks: ability scores, speed, losing the Dexterity bonus to AC, action restrictions, or a state flag. Each is tagged with its first such operation, and those tags count in the ranked table.

## Skill and ability-check modifiers

A `mod` effect may name `skill.<name>`, `skill.*`, `check.<ability>` or `check.*` (`abilities.MODS`; the names are `skill_check.SKILL_NAMES`). A skill name is D35E's English label casefolded, with spaces and parentheses as `_` (`listen`, `move_silently`, `knowledge_arcana`, `use_magic_device`; config.js:765-815, lang/en.json:227-271 and 889-892), plus PRC8's `truespeak` and `martial_lore`. An unknown name is refused when the sheet compiles, as `ValueError("unknown modifier")` (`abilities.validate_effect`). A state that already carries one (a unit modifier, or a rule's `mod` effect) runs on the Python reference, which never reads it; the kernel hands such a turn back as `Unsupported("modifier stat <stat>")` rather than raising a ValueError the reference would not raise.

D35E change targets map as follows (`d35e_import.change_stats`, entity.js:454-598 and 673-683):

| D35E change | Engine stat |
|---|---|
| `skill` / `skill.<key>` | `skill.<name>` |
| `skills` / `skills` | `skill.*` |
| `skills` / `<ability>Skills` | one `skill.<name>` per skill keyed to that ability (template.json:608) |
| `skills` / `perfSkills`, `craftSkills`, `profSkills`, `knowSkills` | Perform, Craft, Profession, the Knowledge skills (entity.js:536-580) |
| `abilityChecks` / `allChecks` | `check.*` |
| `abilityChecks` / `<ability>Checks` | `check.<ability>` |

PCGen `BONUS:SKILL|<labels>|n` uses the same labels; `LIST` is refused as "feat or ability choice" and `TYPE.<x>` as "skill group by PCGen type". The arcanum paths `skills.<name>.check`, `skills.*.check`, `skills.*.str_based.check`, `skills.*.dex_based.check` and `abilities.*.check` map the same way, each confirmed against the SRD text.

Wherever the turn rolls a skill or an ability check, the roll adds the named stat and the `*` stat, the way D35E adds every subtarget's consolidated change into one `changeBonus` (entity.js:3058-3059, 3100):

- Concentration: casting interruption, a 1-round casting, Insightful Strike's d20 + Concentration damage and, in the reference only, the Nightmare Blade gate.
- Tumble, Listen (the observer) and Move Silently (the creature heard).
- Ability checks: the trip contest (the attacker's Strength check; the defender's better of Strength and Dexterity) and the escape from a hold (Strength). A grapple check is not an ability check.

Skill changes never reach ability checks and check changes never reach skills (rollAbilityTest, entity.js:5740). A roll's event gains `skill_mod` or `check_mod` (and `opposed_check_mod` for the trip defender) only when the total is not zero.

### Bonus types

A `mod` effect may carry `bonus`, its bonus type. The modifiers active on one stat consolidate across every source the way D35E's `_parseChange` does (entity.js:338-346, called for each change subtarget at 1788-1810; `abilities.mod_total`, `Turn::mod_sum` in turn.rs): `untyped`, `dodge` and `penalty` add, and any other type keeps its highest bonus and its lowest penalty. Heroism (+2 morale on skills) and Greater Heroism (+4 morale) together give +4, not +6. A modifier without `bonus` is untyped, so rules without bonus types sum as before. D35E consolidates each subtarget on its own and then adds the subtargets, so a change on a subtarget that is not the whole of the engine stat (`mattack`, `aac`, `allSavingThrows`, `dexSkills`, ...) carries `<type>/<subtarget>` (`d35e_import.change_bonus`) and consolidates apart from the plain type. `d35e_import` and `other_editions` emit bonus types; the other converters (OpenTemple, TemplePlus, PRC8, PCGen LST) do not yet, so their modifiers add across sources. OpenTemple's `BonusList.cs` rule (circumstance also stacks; the largest magnitude wins) is applied only within one condition (`opentemple_import.mod_terms`).

### Common buffs that are conditions

A common buff named after a D35E condition (Blinded, Dazzled, Stunned and the others in the conditions pack) carries only part of the condition in its `changes`: Dazzled's are the Search and Spot penalties, without the −1 on attack rolls its own description states, and Blinded's are thirteen skill penalties, without the −2 AC, the lost Dexterity bonus or half speed. Such a buff, and a spell that creates it, compiles as the condition (`d35e_import.condition_buff`): Dazzled gives accuracy −1 and the two skill penalties, Blinded is refused with the condition's own reason ("loses Dexterity bonus to AC"), and a condition bound to engine state (Stunned, Invisible) is refused as "source: condition bound to engine state".

## Ability scores

An ability-score change is an ordinary `mod` record (scripts/abilities.py `ABILITIES`):

- `{op: "mod", stat: "str"|"dex"|"con"|"int"|"wis"|"cha", value: N}` adds N to the score (dice allowed, as for any `mod`). The D35E converter keeps rolled changes out: `1d6` and `-1d6` alike are refused as `dice modifier` (Touch of Idiocy, Weaken), never read as 0.
- `{op: "mod", stat: "<ability>_set", value: N}` replaces the score (D35E change type `replace`, module/actor/entity.js:2990-2992): total = N + the added changes. N is a whole number, 0 or more, and cannot be halved. Several replacements keep the highest (`_parseChange`, :323-350).

Cards carry fused totals, so each derived value moves by the change in the ability modifier, `max(-5, floor((score - 10) / 2))` (:2999-3004 `modDiffs`), against the card's base `attributes`:

| Score | Derived values (both engines) | D35E source |
|---|---|---|
| Str | melee attack, damage (profile `ability_terms`); the trip and hold attacker's total (`bonus`, as CMB) and the holder's escape DC (as CMD); the escapee's total, the trip defense and the hold defense (card `grapple` or BAB + Str); disarm | item/entity.js:2445-2450, 2616-2619; actor :3041-3048 |
| Dex | AC and touch AC (capped by card `max_dex`; while the defender loses Dexterity only a negative modifier counts), Reflex, ranged attack, trip, initiative (initial rules, Python start only) | actor :1991-2003, :3051, :3054-3056 |
| Con | Fortitude; max HP by delta x `hd`, current HP moved by the same amount and capped by the new maximum, reversed when the change ends (`con_hp` on the unit) | actor :776-779, :2008-2014 |
| Wis | Will | config.js:61-65 |
| Int | Warblade Battle Clarity / Cunning | |

A profile records the abilities its fused attack and damage used as `ability_terms: {attack, damage, halves}`; `halves` is the damage multiplier x 2 (a negative modifier is never multiplied). Natural attacks roll at x1 primary, x0.5 secondary and x1.5 as the only natural attack: rollDamage starts from 1 (item/entity.js:2601-2607) and reads the item's `damageMult` only through the attack dialog, which omits that field for natural attacks (templates/apps/attack-roll-dialog.html:299); the -1 every bestiary natural attack carries is read only by rollEffect (:2550). Other attacks keep the item's `damageMult`. The bestiary converter writes it. A profile without it takes Strength in melee and Dexterity at range for the attack roll, and its damage is refused as `missing damage ability` while Strength is changed. A modifier whose base score (or, for Constitution, `hd`) is missing is refused as `missing base score` in both engines, never defaulted to 10. The hand control sheets carry no scores, so test_d35e_import checks that refusal (spells on both engines; initial modifiers at start, which only the reference runs) and tests/test_ability_scores.py plays every converted D35E score entry on bestiary cards in both engines.

D35E's own Helpless and Paralyzed set flags that zero the modifier and skip the recompute (:1110-1131, :1818-1863); the SRD gives Dexterity 0 a -5 modifier, which the replacement form follows. Arcanum's Set Dex 0 / Str 0 (Helpless, Paralyzed) and Set Con 0 (Dead) need a helpless or dead state the engine does not have, so those conditions are refused as `helpless state` / `dead state`. An arcanum `Add` to a score must appear in the SRD sentence with its sign (Ability Drained's -1 placeholder is refused). Penalty-type changes lower the score by their absolute value (:389-409); `buff_effects` still groups changes per source, not by bonus type. Racial and template changes are already folded into bestiary scores: applied as rules to a bestiary card they count twice.

## Bestiary

`creature_card(name, defense=...)` builds an engine sheet card from a D35E bestiary record:

- **Stored totals:** HP, AC, touch AC, saves, BAB, initiative and spell resistance.
- **Energy resistance and immunity:** go into the sheet's `resistance`.
- **Each melee attack item:** becomes a `profile`. The attack and damage arithmetic is a port of D35E's own NPC `rollAttack` and `rollDamage` (module/item/entity.js at the pinned commit). It covers:
  - ability modifier, size, BAB, and the general and melee bonuses
  - enhancement, masterwork, the −4 non-proficient penalty and energy drain
  - the secondary natural attack penalty (−5, or −2 with Multiattack)
  - damage ability multipliers: ×0.5 for secondary attacks, ×1.5 for a lone primary natural attack, and the item's two-handed multiplier
  - `sizeRoll` and `sizeNaturalRoll` damage, ported from `lib.js` and `config.js`
  - extra energy damage parts, which become riders
- **Each full-attack item:** becomes a full-round rule of those profiles, each swung `count` times with D35E's `[0] + attackParts` offsets.

The card leaves two things to the caller:

- **Hybrid Parry (`defense`).** D35E has none, and no general 3.5-to-GURPS defense conversion is approved ([GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md)). The caller supplies a sourced value, or a labelled fixture.
- **Coverage review.** `reviewed` stays false until someone checks the card.

Everything else in the record is listed under `omitted`, following the control-sheet convention, and counted in the second table above:

- damage reduction
- flight, swim and climb speeds
- breath weapons and other save-based attacks
- spell-like abilities
- ranged and carried-weapon attacks
- vulnerability, regeneration and fast healing

D35E stores DR on the type or feat item's `damageReduction`, and the converter reads it from there. The sheet's `dr` field is the hybrid armor DR, so 3.5 DR with a bypass is never folded into it.

The parity test compiles every converted creature in the bestiary and summon packs with the fixture defense 10. It plays the creature's first attack, and its full attack, against the control hobgoblin on both engines. That is 1,570 turns, all identical.

D35E's statblocks are a game system's reconstruction and do not always agree with the printed book:

- **Dire Rat.** Will is +1 (base 0, Wis +1), against the control sheet's MM1 +3. Its bite is +1, because D35E lists no Weapon Finesse and attacks with Strength, against MM1 +4.
- **Ogre.** The greatclub is +7, against MM1 +8. D35E omits Weapon Focus.
- **Owlbear.** D35E marks the claws secondary and the bite primary, the reverse of MM1.

The converter takes the record as it stands. A creature used in a campaign scene still needs the coverage review the `reviewed` flag stands for.

**Codex binding.** A creature binds only to rows from the SRD's books: MM1, and the Epic Level Handbook rows under both its family spellings. Same-named creatures from other books are different statblocks. 289 MM1 and ELH creature rows and 33 epic monster rows become `d35e_converted`.

## The other packs

Every pack goes through the same routing, which looks at a record's structured content rather than its pack:

- **Spell-type records** (spell-like abilities, psionic powers and class spells) use the spell converter. A sheet names the pack: `{"d35e": "...", "pack": "spell-like-abilities", "params": {...}}`.
- **Any record with `changes`** uses the modifier converter. That covers magic items, enhancements, racial features, templates and class abilities. Many of these fail on ability-score, skill or speed modifiers.
- **Weapon and attack records** outside a creature become a `profile` for a wielder. The sheet supplies the attack total and damage bonus: `"params": {"attack": 7, "damage_bonus": 4}`. This follows the control sheets' weapon convention, using the record's Medium dice, threat range, multiplier and handedness. Ranged weapons, enhanced weapons and weapons with extra damage are tagged.
- **Armor** is tagged. The engine has no maximum Dexterity or armor check penalty, and a sheet's AC total already includes worn armor.
- **Records that hold no combat rule** are counted as source gaps by kind: loot, materials, damage-type definitions, class progressions, roll tables, journals, macros and scenes.

The kernel parity test runs every converted record from every pack. Spells are cast by the evoker. Modifiers are held by both units. Weapons and natural attacks are swung by the hobgoblin.

## PCGen typed bonuses

PCGen's 3.5 Revised SRD data (github.com/PCGen/pcgen, `data/35e/wizards_of_the_coast/rsrd`, commit `63468e8795d5be72c9df6ef0b9d023b5408fdb56`, 4 December 2026) is vendored unmodified in `vendor/pcgen-rsrd/`: 100 files, 6.5 MB. Its OGL.txt and PCGen's LGPL licence sit beside it, and `UPSTREAM.json` pins a SHA-256 per file. `scripts/pcgen_lst.py` reads the LST format. Each line is a name followed by tab-separated `TOKEN:value` fields. `X.MOD` lines add to X, `X.COPY=Y` copies X to Y, and `X.FORGET` drops X. Files are merged in path order.

PCGen is joined by name and used only where the D35E record has nothing:

- **Spells.** A spell with no damage and no linked common buff that has changes takes PCGen's `TEMPBONUS` lines.
- **Feats.** A feat with no `changes` takes PCGen's `BONUS` lines.

Each bonus becomes a D35E-style change row. The rows then go through the same modifier mapping and range rules as D35E's own buffs:

| PCGen bonus | Engine stat |
|---|---|
| `COMBAT\|TOHIT` | accuracy |
| `COMBAT\|AC` | ac |
| `COMBAT\|DAMAGE` (melee and ranged together) | bonus |
| `SAVE\|ALL/Fortitude/Reflex/Will` | fort, ref, will |
| `DR\|-` (damage reduction with no bypass; epic Damage Reduction) | dr (abilities DR_MOD) |

A bonus with a `PRE` prerequisite, a `%CHOICE`, a PCGen variable (for example `PowerAttackMax` or `FeatDodgeBonus`), or a target the engine has no stat for is tagged, never guessed. The receipt records the PCGen commit and a digest of the merged tokens.

What this adds is small, and the reason is measurable. Three spells now convert: Armor of Darkness, Epic Mage Armor and Foresight. Foresight is a new executable Codex row, which brings the total from 342 to 343. Another 24 spells and 53 feats move from "effect only in description" to a named engine gap. Most of these are ability-score, skill, hit point, speed and size bonuses, plus PCGen variables. The sweep's estimate of 60 to 110 new damage spells from PCGen `DESC` formulas does not hold up. Every spell with a damage formula in PCGen already has one in the D35E community data, except 17. Those 17 are walls, Hit Dice-limited effects (fascinate, kill or destroy a number of HD), weapon riders or summons, and none of them fits an existing damage primitive. Monster DR waits on the owner ruling about 3.5 DR bypass (see the Bestiary section). Spell resistance already comes from D35E.

## Results

The tables between the generated markers come from `python scripts/d35e_import.py --markdown`. A test fails when they drift from the converter.

A **source gap** is an entry whose effect exists only in the description. D35E carries no structured payload for it, so no engine primitive would unlock it without reading prose. An **engine gap** is a structured field with no engine operation. Each failing entry is tagged with the first gap it hits, so unlocking a primitive can expose a later one.

<!-- generated: python scripts/d35e_import.py --markdown -->
| Pack | Entries | Converted | Source gap | Engine gap |
|---|---:|---:|---:|---:|
| armors-and-shields | 18 | 1 | 0 | 17 |
| bestiary | 645 | 598 | 29 | 18 |
| class-abilities | 136 | 1 | 105 | 30 |
| classes | 33 | 0 | 31 | 2 |
| commonauras | 11 | 4 | 5 | 2 |
| commonbuffs | 263 | 70 | 161 | 32 |
| conditions | 38 | 12 | 7 | 19 |
| damage-types | 22 | 0 | 22 | 0 |
| documentation | 3 | 0 | 3 | 0 |
| enhancements | 88 | 0 | 74 | 14 |
| feats | 388 | 33 | 299 | 56 |
| item-roll-tables | 4 | 0 | 4 | 0 |
| itembuffs | 2 | 2 | 0 | 0 |
| items | 133 | 2 | 131 | 0 |
| magic-items | 637 | 34 | 518 | 85 |
| materials | 17 | 0 | 17 | 0 |
| minion-classes | 4 | 0 | 0 | 4 |
| minions | 12 | 0 | 12 | 0 |
| natural-attacks | 14 | 11 | 0 | 3 |
| powers | 441 | 8 | 406 | 27 |
| racial-abilities | 43 | 1 | 31 | 11 |
| racial-hd | 15 | 0 | 10 | 5 |
| racialfeatures | 32 | 11 | 1 | 20 |
| roll-tables | 47 | 0 | 47 | 0 |
| sample-chars | 11 | 0 | 11 | 0 |
| sample-macros | 18 | 0 | 18 | 0 |
| scenes | 1 | 0 | 1 | 0 |
| spell-like-abilities | 62 | 3 | 50 | 9 |
| spell-school-domain | 43 | 2 | 41 | 0 |
| spellItems | 7 | 0 | 2 | 5 |
| spells | 674 | 50 | 387 | 237 |
| srd-rules | 4 | 0 | 4 | 0 |
| summon | 224 | 198 | 26 | 0 |
| summoning-roll-tables | 46 | 0 | 46 | 0 |
| templates | 11 | 0 | 0 | 11 |
| traps | 1 | 0 | 1 | 0 |
| weapons-and-ammo | 84 | 49 | 5 | 30 |

| Rank | Missing primitive | Entries blocked | Examples |
|---:|---|---:|---|
| 1 | buff on an ally at range | 103 | Animal Growth; Animate Rope; Bane; Bear's Endurance, Mass |
| 2 | armor item (max Dex and check penalty) | 48 | Absorbing Shield; Adamantine Breastplate; Antimagic Armor; Armor of Arrow Attraction |
| 3 | ranged weapon attack | 42 | Acorns; Adamantine Dagger; Assassin's Dagger; Blowgun |
| 4 | speed modifier | 42 | Boots of Striding and Springing; Burst; Dwarf, Deep; Dwarf, Hill |
| 5 | weapon enhancement or extra damage | 34 | Chaosbringer; Everwhirling Chain; Finaldeath; Flame Tongue |
| 6 | buff without changes | 30 | Blink; Comprehend Languages; Delay Poison; Disrupting Weapon |
| 7 | hit point or miscellaneous modifier | 23 | Backstabber; Desecrate (Enemy, Alter); Desecrate (Enemy, No Alter); Displacement |
| 8 | PCGen variable bonus | 21 | Automatic Quicken Spell; Automatic Silent Spell; Automatic Still Spell; Blinding Speed |
| 9 | spell resistance modifier | 16 | Celestial Creature; Diamond Soul; Elf, Drow; Familiar Spell Resistance |
| 10 | casting time 10 minute | 13 | Fire Trap; Heroes' Feast; Mark of Justice; Mnemonic Enhancer |
| 11 | damage over a duration | 13 | Acid Arrow; Acid Fog; Call Lightning; Chaos Hammer |
| 12 | formula variable @enhancement | 12 | Ability Bonus (Cha); Ability Bonus (Con); Ability Bonus (Dex); Ability Bonus (Int) |
| 13 | power points | 12 | Dromite; Duergar; Elan; Goblin, Blue |
| 14 | physical damage from a spell | 11 | Blight; Crystal Shard; Destruction; Disintegrate |
| 15 | save-based special attack | 11 | Breath Weapon (Cone); Breath Weapon (Ray); Centipede Swarm; Corrupting Gaze |
| 16 | PCGen formula variable | 10 | Immovability; Jump; Precognition, Defensive; Precognition, Defensive |
| 17 | damage type negative energy | 9 | Chill Touch; Harm; Inflict Critical Wounds; Inflict Critical Wounds, Mass |
| 18 | attack damage type Touch | 8 | Caller in Darkness; Dread Wraith; Phane; Shadow of the Void |
| 19 | attack action special | 7 | Bardic Music; Burst; Defensive Stance; Mind Blade |
| 20 | duration ending on first use | 7 | False Life; Guidance; Magic Stone; Moment of Prescience |
| 21 | formula syntax | 6 | Holy Smite; Incorporeal Touch; Paladin Mount; Shadow |
| 22 | hit point modifier | 6 | Construct*; Epic Toughness; Toad Familiar; Toughness |
| 23 | attack action other | 5 | Detect Evil; Detect Good; Psychic Strike; Remove Disease |
| 24 | area healing of allies | 4 | Cure Critical Wounds, Mass; Cure Light Wounds, Mass; Cure Moderate Wounds, Mass; Cure Serious Wounds, Mass |
| 25 | casting time 1 immediate | 4 | Empty Mind; Empty Mind; Grip of Iron; Mental Barrier |
| 26 | casting time 1 minute | 4 | Dweomer of Transference; Minor Creation; Prying Eyes; Prying Eyes, Greater |
| 27 | conditional bonus | 4 | Epic Speed; Float; Form of Doom; Two-Weapon Defense |
| 28 | dice modifier | 4 | Ray of Enfeeblement; Touch of Idiocy; Touch of Idiocy; Weaken |
| 29 | modifier attack.babattack | 4 | Divine Power; Divine Power; Transformation; Transformation |
| 30 | swarm damage | 4 | Bat Swarm; Locust Swarm; Rat Swarm; Ruin Swarm |
| 31 | untyped damage | 4 | Horrid Wilting; Horrid Wilting; Inflict Moderate Wounds, Mass; Inflict Serious Wounds, Mass |
| 32 | attack action msak | 3 | Greater Shadow; Produce Flame (Melee); Quivering Palm |
| 33 | feat or ability choice | 3 | Epic Spellcasting; Improved Psicrystal; Psicrystal Affinity |
| 34 | formula variable @classes.soulknife.level | 3 | Mind Blade (Bastard Sword, Melee); Mind Blade (Longsword, Melee); Mind Blade (Sword, Melee) |
| 35 | loses Dexterity bonus to AC | 3 | Blinded; Blinded; Cowering |
| 36 | modifier PCGen COMBAT.SECONDARYATTACKS | 3 | Greater Two-Weapon Fighting; Improved Two-Weapon Fighting; Perfect Two-Weapon Fighting |
| 37 | modifier psionic. | 3 | Ring of Epic Psionics VI; Ring of Epic Psionics VII; Ring of Epic Psionics VIII |
| 38 | action restriction | 2 | Disabled; Petrified |
| 39 | attack action heal | 2 | Lay on Hands; Wholeness of Body |
| 40 | attack damage type negative | 2 | Corrupting Touch; Lich Touch Attack |
| 41 | casting time 24 hour | 2 | Hallow; Hallow |
| 42 | damage type negative levels | 2 | Energy Drain; Enervation |
| 43 | duration 1 min./level (D) for a creature; 1 hour/level (D) for an object | 2 | Metamorphosis; Metamorphosis, Greater |
| 44 | duration 1d4+1 rounds | 2 | Irresistible Dance; Maddening Scream |
| 45 | formula variable @abilities.cha.mod | 2 | Dark Blessing; Divine Grace |
| 46 | grapple modifier | 2 | Improved Grapple; Legendary Wrestler |
| 47 | helpless state | 2 | Helpless; Paralyzed |
| 48 | initiative modifier | 2 | Improved Initiative; Superior Initiative |
| 49 | modifier PCGen COMBAT.TOHIT-PRIMARY | 2 | Multiweapon Fighting; Two-Weapon Fighting |
| 50 | modifier spells.spells.spellbooks.primary.spells.spell6.bonus | 2 | Ring of Epic Wizardry VI; Ring of Epic Wizardry VII |
| 51 | multiple damage parts | 2 | Ice Storm; Storm of Vengeance |
| 52 | negative ability score replacement | 2 | Skeleton; Zombie |
| 53 | partial save | 2 | Shout; Shout, Greater |
| 54 | ability score modifier | 1 | Shaken |
| 55 | area buff of allies | 1 | Invisibility Sphere |
| 56 | area template cube | 1 | Fire Storm |
| 57 | area template ray | 1 | Lightning Bolt |
| 58 | attack action rsak | 1 | Produce Flame (Ranged) |
| 59 | attack action spellsave | 1 | Sunbeam |
| 60 | attack damage type Ability Damage | 1 | Draining Touch |
| 61 | attack damage type fire | 1 | Flame Blade |
| 62 | attack roll with an area | 1 | Polar Ray |
| 63 | buff level formula | 1 | Aid |
| 64 | casting time 1  | 1 | Energy Ray |
| 65 | casting time 1 full | 1 | Crown Of Glory |
| 66 | casting time 1 hour | 1 | Antipathy |
| 67 | casting time 3 full | 1 | Regenerate |
| 68 | casting time free | 1 | Feather Fall |
| 69 | condition flag ability_damaged | 1 | Ability Damaged |
| 70 | condition flag combat.attack | 1 | Nauseated |
| 71 | condition flag combat.checked | 1 | Checked |
| 72 | condition flag combat.dying | 1 | Stable |
| 73 | condition flag combat.grappled | 1 | Pinned |
| 74 | condition flag combat.immune_nonmagical_attack | 1 | Incorporeal |
| 75 | condition flag prone | 1 | Knocked Down |
| 76 | condition flag state.turned | 1 | Turned |
| 77 | damage type fire/divine | 1 | Flame Strike |
| 78 | dead state | 1 | Dead |
| 79 | duration 1 round./level (D) | 1 | Expansion |
| 80 | duration 10 min./level or until used | 1 | Fire Seeds |
| 81 | duration 1d4+1 rounds (apparent time); see text | 1 | Time Stop |
| 82 | duration Concentration +1 hour/ level (D) | 1 | Mirage Arcana |
| 83 | duration Instantaneous and 1 hour; see text | 1 | Assimilate |
| 84 | duration Instantaneous/10 minutes per HD of subject; see text | 1 | Death Knell |
| 85 | duration One day/level | 1 | Gentle Repose |
| 86 | duration Permanent | 1 | Temporal Stasis |
| 87 | fast healing | 1 | Fast Healing |
| 88 | flat attack damage | 1 | Gibbering Mouther |
| 89 | formula variable @classes.dwarvenDefender.level | 1 | Dwarven Defender |
| 90 | formula variable @classes.monk.level | 1 | Monk |
| 91 | formula variable @classes.psicrystal.level | 1 | Psicrystal |
| 92 | formula variable @classes.wizardFamiliar.level | 1 | Wizard Familiar |
| 93 | formula variable @item.levels | 1 | Animal Companion |
| 94 | missing common buff | 1 | Hide from Undead |
| 95 | modifier PCGen COMBAT.TOHIT-SECONDARY | 1 | Multiattack |
| 96 | modifier PCGen COMBAT.TOHIT-SHORTRANGE | 1 | Point Blank Shot |
| 97 | modifier PCGen COMBAT.TOHIT.Finesseable | 1 | Weapon Finesse |
| 98 | modifier PCGen DC.FEATBONUS | 1 | Heighten Spell |
| 99 | modifier PCGen DOMAIN.NUMBER | 1 | Bonus Domain |
| 100 | modifier PCGen RANGEMULT.PROJECTILE | 1 | Far Shot |
| 101 | modifier PCGen SITUATION.Concentration=Cast defensively | 1 | Combat Casting |
| 102 | modifier PCGen SITUATION.Swim=Avoid taking nonlethal fatigue damage | 1 | Endurance |
| 103 | modifier PCGen SLOTS.LIST | 1 | Additional Magic Item Space |
| 104 | modifier PCGen SPELLKNOWN.%LIST | 1 | Spell Knowledge |
| 105 | modifier PCGen VISION.Darkvision | 1 | Improved Darkvision |
| 106 | modifier PCGen WEAPONPROF=%LIST.DAMAGE | 1 | Epic Weapon Specialization |
| 107 | modifier attack. | 1 | Frightened (Scare) |
| 108 | modifier prestigeCl.arcaneCl | 1 | Bonus Arcane Spellcaster Level |
| 109 | modifier prestigeCl.divineCl | 1 | Bonus Divine Spellcaster Level |
| 110 | modifier spells.spells.spellbooks.primary.spells.spell5.bonus | 1 | Ring of Epic Wizardry V |
| 111 | modifier spells.spells.spellbooks.primary.spells.spell8.bonus | 1 | Ring of Epic Wizardry VIII |
| 112 | modifier spells.spells.spellbooks.primary.spells.spell9.bonus | 1 | Ring of Epic Wizardry IX |
| 113 | ranged healing of allies | 1 | Heal, Mass |
| 114 | set of combat.ac | 1 | Dying |
| 115 | skill group by PCGen type | 1 | Epic Reputation |
| 116 | spell resistance on a melee touch attack | 1 | Shocking Grasp |
| 117 | spell slot modifier | 1 | Improved Spell Capacity |
| 118 | summon: the caster has no control over the summoned swarm | 1 | Summon Swarm |
| 119 | turn undead | 1 | Extra Turning |

Features left out of converted creatures (each creature counted once per feature, listed in its card's `omitted`):

| Rank | Missing primitive | Creatures |
|---:|---|---:|
| 1 | damage reduction | 366 |
| 2 | movement mode fly | 269 |
| 3 | save-based special attack | 258 |
| 4 | movement mode swim | 161 |
| 5 | spells and spell-like abilities | 121 |
| 6 | energy vulnerability | 105 |
| 7 | carried weapon item | 86 |
| 8 | movement mode climb | 83 |
| 9 | fast healing | 48 |
| 10 | full attack: ranged weapon attack | 41 |
| 11 | ranged weapon attack | 41 |
| 12 | attack type misc | 29 |
| 13 | attack action other | 20 |
| 14 | regeneration | 16 |
| 15 | ranged touch special attack | 5 |
| 16 | full attack: ranged touch special attack | 4 |
| 17 | full attack: attack type misc | 2 |
| 18 | attack type racialAbility | 1 |
| 19 | creature subtype Augmented Magical Beast | 1 |
| 20 | creature subtype Evil Chaotic or Lawful | 1 |
| 21 | creature subtype Outsider (Evil | 1 |
| 22 | full attack: more than 64 swings with one profile | 1 |
| 23 | movement mode burrow | 1 |
| 24 | resistance damage-healing | 1 |
| 25 | resistance damage-repair | 1 |
| 26 | resistance energy-divine | 1 |
| 27 | resistance energy-negative | 1 |
| 28 | resistance energy-positive | 1 |

Converted armors-and-shields: Tower Shield.

Converted bestiary: 598 creatures (see `--json`).

Converted class-abilities: Nature Sense.

Converted classes: none.

Converted commonauras: Desecrate (Ally, Alter), Desecrate (Ally, No Alter), Prayer - Allies, Prayer - Enemies.

Converted commonbuffs: Aid, Alertness (Familiar), Alertness (Psicrystal), Animal Growth, Animal Growth (Gargantuan to Colossal), Animal Growth (Huge to Gargantuan), Animal Growth (Large to Huge), Animal Growth (Medium to Large), Animal Growth (Small to Medium), Animal Growth (Tiny to Small), Augmented Summon, Bane, Barkskin, Bat Familiar, Bear's Endurance, Bless, Bull's Strength, Cat Familiar, Cat's Grace, Cloak of Chaos, Dazzled, Death Knell, Defensive Stance, Defensive Stance Winded, Disguise Self, Divine Favor, Doom, Eagle's Splendor, Enlarge Person, Enraged, Fatigue, Fox's Cunning, Frightened (Cause Fear), Guidance - Attack Bonus, Guidance - Save Bonus, Guidance - Skill Bonus, Heroes' Feast, Heroism, Heroism, Greater, Inertial Armor, Inspire Courage, Inspire Greatness, Inspire Heroics, Lizard Familiar, Lullaby, Mage Armor, Magic Vestment, Mind Fog - Effect, Outburst, Owl's Wisdom, Pain, Panicked (Eyebite), Panicked (Fear), Prayer (Negative), Prayer (Positive), Rat Familiar, Raven Familiar, Reduce Animal, Reduce Person, Resistance, Righteous Might (Negative), Righteous Might (Positive), Shaken (Fear), Shaken (Scare), Shield, Shield Other, Shield of Faith, Sickened (Eyebite), Snake Familiar, Weasel Familiar.

Conditions bound to engine state: Entangled, Flat-Footed, Grappling, Invisible, Prone, Staggered, Stunned, Unconscious.

Conditions converted to encounter modifiers: Dazed, Dazzled, Energy Drained, Frightened.

Conditions not executable, with the first arcanum operation the engine lacks: Ability Damaged (condition flag ability_damaged); Ability Drained (source: arcanum disagrees with SRD text); Blinded (loses Dexterity bonus to AC); Blown Away (source: arcanum condition without operations); Checked (condition flag combat.checked); Confused (source: arcanum condition without operations); Cowering (loses Dexterity bonus to AC); Dead (dead state); Deafened (source: arcanum disagrees with SRD text); Disabled (action restriction); Dying (set of combat.ac); Exhausted (speed modifier); Fascinated (source: arcanum disagrees with SRD text); Fatigued (speed modifier); Helpless (helpless state); Incorporeal (condition flag combat.immune_nonmagical_attack); Knocked Down (condition flag prone); Nauseated (condition flag combat.attack); Panicked (source: arcanum disagrees with SRD text); Paralyzed (helpless state); Petrified (action restriction); Pinned (condition flag combat.grappled); Shaken (ability score modifier); Sickened (source: arcanum disagrees with SRD text); Stable (condition flag combat.dying); Turned (condition flag state.turned).

Converted damage-types: none.

Converted documentation: none.

Converted enhancements: none.

Converted feats: Acrobatic, Agile, Alertness, Animal Affinity, Armor Skin, Athletic, Autonomous, Damage Reduction, Deceitful, Deft Hands, Diligent, Epic Fortitude, Epic Prowess, Epic Reflexes, Epic Will, Great Charisma, Great Constitution, Great Dexterity, Great Fortitude, Great Intelligence, Great Strength, Great Wisdom, Improved Natural Armor, Investigator, Iron Will, Lightning Reflexes, Magical Aptitude, Negotiator, Nimble Fingers, Persuasive, Psionic Affinity, Self-Sufficient, Stealthy.

Converted item-roll-tables: none.

Converted itembuffs: Rod of Viper (Viper's Head), Tome of Undestanding Bonus.

Converted items: Climber’s kit, Thieves’ tools masterworked.

Converted magic-items: Adamantine Battleaxe, Axe of the Dwarvish Lords, Boots of Elvenkind, Bracers of Armor +1, Bracers of Armor +2, Bracers of Armor +3, Bracers of Armor +4, Bracers of Armor +5, Bracers of Armor +6, Bracers of Armor +7, Bracers of Armor +8, Bracers of Defenselessness, Bracers of Epic Armor +11, Bracers of Epic Armor +12, Bracers of Epic Armor +13, Bracers of Epic Armor +14, Bracers of Epic Armor +15, Cloak of Elvenkind, Cloak of Epic Resistance +10, Cloak of Epic Resistance +6, Cloak of Epic Resistance +7, Cloak of Epic Resistance +8, Cloak of Epic Resistance +9, Cloak of Resistance +1, Cloak of Resistance +2, Cloak of Resistance +3, Cloak of Resistance +4, Cloak of Resistance +5, Gauntlets of Fumbling, Luck Blade, Masterwork Cold Iron Longsword, Quarterstaff of Alacrity, Robe of Eyes, Stone of Good Luck (Luckstone).

Converted materials: none.

Converted minion-classes: none.

Converted minions: none.

Converted natural-attacks: Bite, Claw, Gore, Hoof, Slam, Slap, Sting, Tail, Talon, Tentacle, Wing.

Converted powers: Chameleon, Elfsight, Force Screen, Foresight, Inertial Armor, Shapechange, Steadfast Perception, Ubiquitous Vision.

Converted racial-abilities: Chitin (No Type).

Converted racial-hd: none.

Converted racialfeatures: Aasimar, Elf, Grey, Elf, High, Elf, Wild, Elf, Wood, Goblin, Half-Elf, Half-Orc, Kobold, Orc, Tiefling.

Converted roll-tables: none.

Converted sample-chars: none.

Converted sample-macros: none.

Converted scenes: none.

Converted spell-like-abilities: Cure Serious Wounds, Disguise Self, Force Screen.

Converted spell-school-domain: Artifice Domain, Community Domain.

Converted spellItems: none.

Converted spells: Acid Splash, Aid, Alter Self, Armor Of Darkness, Barkskin, Bear's Endurance, Bull's Strength, Burning Hands, Cat's Grace, Cone of Cold, Cure Critical Wounds, Cure Light Wounds, Cure Minor Wounds, Cure Moderate Wounds, Cure Serious Wounds, Disguise Self, Divine Favor, Eagle's Splendor, Epic Mage Armor, Find Traps, Fireball, Foresight, Fox's Cunning, Heal, Heroism, Heroism, Greater, Mage Armor, Magic Vestment, Owl's Wisdom, Polymorph, Ray of Frost, Reduce Animal, Resistance, Righteous Might, Scorching Ray, Shapechange, Shatter, Shield, Shield of Faith, Sound Burst, Summon Monster I, Summon Nature's Ally I, Summon Nature's Ally II, Summon Nature's Ally III, Summon Nature's Ally IV, Summon Nature's Ally IX, Summon Nature's Ally V, Summon Nature's Ally VI, Summon Nature's Ally VII, Summon Nature's Ally VIII.

Converted srd-rules: none.

Converted summon: 198 creatures (see `--json`).

Converted summoning-roll-tables: none.

Converted templates: none.

Converted traps: none.

Converted weapons-and-ammo: Armor Spikes, Bastard Sword, Battleaxe, Bayonet, Dire Flail, Dwarven Urgrosh, Dwarven Waraxe, Falchion, Flail, Gauntlet, Glaive, Gnome Hooked Hammer, Greataxe, Greatclub, Greatsword, Guisarme, Halberd, Handaxe, Heavy Flail, Heavy Mace, Heavy Pick, Kama, Kukri, Lance, Light Mace, Light Pick, Longspear, Longsword, Morningstar, Nunchaku, Orc Double Axe, Punching Dagger, Quarterstaff, Ranseur, Rapier, Sap, Scimitar, Scythe, Shield Spikes (Heavy), Shield Spikes (Light), Shortsword, Siangham, Sickle, Spiked Chain, Spiked Gauntlet, Two-Bladed Sword, Unarmed Strike, Warhammer, Whip.
<!-- end generated -->

## Reading the spell numbers

D35E is far less structured than its pack sizes suggest. Of 673 spells, 608 have actionType `other`, only 45 carry damage parts, and 27 link a common buff. The remaining 601 hold their effect only in the description: save-or-condition, summoning, divination, terrain and the like. Converting those needs either a prose reader (ruled out here) or per-spell transcription of the kind `combat_spells.py` already does.

For the engine, the high-value structured gaps are:

- applying a buff to an ally at range, which needs an ally target for `mod` (the engine's `other` means opponent)
- negative-energy damage that heals undead
- damage that repeats over a duration
