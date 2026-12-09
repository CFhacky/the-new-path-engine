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

A holy weapon is a profile with a `by_type` branch on `{"alignments": ["evil"]}` whose effect is the profile plus the extra damage rider. This follows vendor/opentemple/Core/Systems/D20/Conditions/ItemEffects.cs:1571-1586 (+2d6 to an evil victim). A rider typed by the source (for example 5e radiant) converts. An untyped rider stays a gap, "needs primitive: untyped weapon damage rider (DR treatment awaits an owner ruling)", because no rule here says how it interacts with damage reduction.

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
