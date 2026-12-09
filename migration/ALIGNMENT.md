# Alignment on cards and alignment-keyed effects

A creature card can name its alignment, and a creature-type match (`only`, `except`, `by_type`; see CREATURE_TYPES.md) can also test alignment. Both engines run the same gate: scripts/abilities.py (`Turn.creature_type_gate`, `target_matches`) and native/src/turn.rs (`creature_type_gate`, `target_matches`). tests/test_alignment.py checks that they match.

## Card field

```json
"alignment": "chaotic_evil"
```

The value is one of the nine OpenTemple `Alignment` names, lower-cased (vendor/opentemple/Core/Systems/D20/Alignment.cs:14-22): lawful_good, neutral_good, chaotic_good, lawful_neutral, true_neutral, chaotic_neutral, lawful_evil, neutral_evil, chaotic_evil. Any other value is refused as "invalid alignment". A card without `alignment` is legal until it meets an alignment-keyed effect.

## Match field

A match may carry `"alignments"`, a list drawn from lawful, chaotic, good, evil. Those are the component flags of OpenTemple `AlignmentExtensions` (vendor/opentemple/Core/Systems/D20/AlignmentExtensions.cs:33-51). A target matches the alignment part when its alignment sets any listed flag. A true_neutral target sets none.

A match with both a type part (`types`, `subtypes`) and an alignment part holds only when both parts hold. A match with one part tests only that part.

A target without `alignment`, or with `"unaligned"` (5e), sets none of the four flags: it is neutral on both axes and takes the same arm as true_neutral. The 3.5 alignment spells define that arm (HolySmite.cs:44-49), and 5e "unaligned" is neither good nor evil, lawful nor chaotic. A sheet's own alignment field ("LE", "lawful evil", "unaligned") is read into these names by sheets.card_alignment; the pf1 and 5e SRD layouts map it.

Neutral targets are reached through branch order. Holy Smite (vendor/opentemple/Scripts/Spells/HolySmite.cs:44-49) tests good first (unaffected), then evil, and leaves everything else, neutral included, to its last arm. In the engine that is `except {"alignments": ["good"]}`, then a `by_type` branch on evil, then the base effect.

## Refusals

- "creature type filter needs the target's creature type": a match with a type part meets a target without `type`.
- "card alignment" (native input guard): the target card's `alignment` is not one of the nine names. abilities.validate_alignment refuses such a card before a fight ("invalid alignment"), so the guard is not reached from a validated report. A malformed match is refused by abilities.validate_type_match ("invalid creature type match"); natively by "creature type match only/except" or "by_type branch".

The type check runs before the alignment check, over every match on the effect.

## Holy and unholy weapons

A holy, unholy, axiomatic or anarchic weapon is a profile with `"aligned_dice": [{"alignments": ["evil"], "value": "2d6"}]` (abilities ALIGNED_DICE). The dice apply only when the target's alignment sets a listed flag; a target without an alignment, or a true_neutral one, takes none. This follows vendor/opentemple/Core/Systems/D20/Conditions/ItemEffects.cs:1571-1586 (+2d6 to an evil victim).

Owner ruling (2026-12-09): such dice are "added before DR (3.5 RAW)". They join the weapon's damage and DR subtracts once from the total: the DR the base damage left comes off the dice (fused_round `extra_weapon_damage`). A critical hit does not multiply them. The strike event lists each applied entry with its roll (`aligned_dice`) and the extra damage before and after DR (`extra_weapon_damage`); the log line reads "+2d6 against evil (7) before DR".

The property also makes the weapon good-, evil-, lawful- or chaotic-aligned against DR (DMG v3.5 p. 225), which is the profile's `overcomes` (DR_BYPASS).

A wielder's `aligned_d6.<alignment>` modifier (Holy Strike, Unholy Strike: "any weapon you wield is treated as a holy weapon") adds that many d6 against the alignment to every weapon profile. The largest such modifier applies, and it does not stack with a profile entry for the same alignment.

Rider dice typed by the source (for example 5e radiant) stay typed `riders`. Untyped extra dice keyed on anything else are `extra_dice` (abilities EXTRA_DICE, owner ruling 2026-12-09: "yes, before DR (3.5 RAW)"). They join the weapon damage after the aligned dice, and DR subtracts once. An entry can be `living` (no dice against undead or constructs), `per_multiplier` (only on a confirmed critical, N x (multiplier - 1) dice) or `drain` (the wielder heals the roll, at most the extra damage that got past DR). Vicious (+2d6, and 1d6 to the wielder through an on_hit energy effect without a target), Vampiric, Consumptive and Maiming convert this way. Fiercebane still needs bane (bonuses against one creature type).

## Converters

- D35E bestiary: `data.details.alignment` (scripts/d35e_import.py).
- Codex 3.5 creatures: the `Alignment:` field of older blocks, or the alignment code before the size on newer blocks (scripts/importers/codex_dnd35_creature_lib/statblock.py). 5th-edition blocks read it from the size/type line (fifth.py).
- 5e SRD and Codex other editions: the `alignment` field (scripts/importers/dnd5e.py, codex_other_editions_lib).

scripts/importers/_alignment.py maps the text. A qualifier (always, usually, often) is dropped. Text that names no single alignment ("any", "any evil", two alignments) leaves the card without one and records an omitted note; such a card is neutral on both axes.

## Rows still blocked

The alignment spells need more than the filter. Their gap reasons name the next blocker:
- Holy Smite, Order's Wrath, Chaos Hammer, Unholy Blight: one save for both damage and a condition, plus half damage before the save on a neutral target.
- Holy, Unholy, Anarchic and Axiomatic Storm: doubled damage on aligned outsiders.
- Castigate and Weight Of Sin: an effect keyed on the target's alignment compared with the caster's.
- Bolt Of Glory: damage keyed on the target's native plane.
- Aligned Aura: an emanation that moves with the caster.
