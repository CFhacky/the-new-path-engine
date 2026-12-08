# Creature-type target restriction

An effect can apply only to some creature types, skip some creature types, or use a different effect for some creature types. Both engines run the same gate: scripts/abilities.py (`Turn.creature_type_gate`) and native/src/turn.rs (`creature_type_gate`). tests/test_creature_type.py checks that they match.

## Card field

```json
"type": {"type": "undead", "subtypes": ["evil", "extraplanar"]}
```

`type` is one of the 17 OpenTemple `MonsterCategory` names (vendor/opentemple/Core/Systems/D20/MonsterCategory.cs:3-20): aberration, animal, beast, construct, dragon, elemental, fey, giant, humanoid, magical_beast, monstrous_humanoid, ooze, outsider, plant, shapechanger, undead, vermin. `subtypes` lists lowercase snake-case names and may be empty. A card without `type` is legal until it meets a filtered effect.

## Effect fields

Any targeted effect, a profile included, may carry these fields:

| Field | Shape | Meaning |
|---|---|---|
| `only` | `{"types": [...], "subtypes": [...]}` | The effect applies only to a target that matches. |
| `except` | same | The effect does not apply to a target that matches. |
| `by_type` | `[{"types": [...], "subtypes": [...], "effect": {...}}, ...]` | The first branch that matches replaces the whole effect on that target. A target that matches no branch takes the base effect. |

A target matches when its type is listed or any of its subtypes is listed. This is the same any-of test as TemplePlus `checkCategoryType` (spell_utils.py:284).

Order of the checks for each target:
1. Reflection and immunity.
2. `only`, then `except`. If either one excludes the target, the log records `{"actor": j, "unaffected": "only"|"except"}`. No dice are rolled, and no spell resistance or save is attempted.
3. `by_type`. The log records `{"actor": j, "by_type": n}`, and the branch effect then resolves on the same target.
4. Spell resistance, the save, then the effect itself.

Rules for a branch:
- A branch keeps the parent's target.
- It carries its own `sr` and `ray_cl`. Spell resistance is not inherited.
- A profile's branches must be profiles, and a non-profile effect's branches must not be.
- A branch cannot be a guard, summon, dismiss, disarm or dream_call effect.
- A branch cannot carry its own radius, cone, reflect tag or type filters.

On an area effect, the filter is checked for each target. A profile is gated against the opponent before its attack roll.

Profile `damage_kind` now also accepts `positive` and `negative` (OpenTemple DamageType.cs:22,25). The converters emit these as `energy` kinds for cure and inflict spells that harm undead.

## Refusals

| Case | Python | Kernel |
|---|---|---|
| A target card has no `type` and meets a filter | `ValueError: creature type filter needs the target's creature type` | the same reject text |
| `by_type` on a cone | `by_type cannot ride a cone: one roll covers every target` | unsupported `by_type on a cone` |
| A filter on guard, summon, dismiss or disarm | `creature type filters need a targeted effect` | unsupported |
| A bad card type or match list | `invalid creature type` / `invalid creature type match` | unsupported `card creature type` / `creature type match <key>` |

## Converters

- **D35E** (scripts/d35e_import.py): `creature_card` copies `data.attributes.creatureType` into `type.type`, mapped from D35E's camelCase names (config.js:1225-1241). It splits `details.type` on commas for `subtypes`. A subtype token that is not a name is refused.
- **TemplePlus** (scripts/importers/templeplus.py): `checkCategoryType`, `isLivingCreature`, `is_category_type` and `is_category_subtype` on the target fork the trace. A fork whose one side does nothing becomes `only` or `except`. A fork with two different effects becomes `by_type`.
- **PRC8 spells** (scripts/importers/prc8_spells.py): `MyPRCGetRacialType(oTarget) == RACIAL_TYPE_X` maps when X is both a racialtypes.2da label and an OpenTemple category. Humanoid race rows stay a gap.
- **OpenTemple** (scripts/opentemple_import.py): undead arms on `IsMonsterCategory` now join into `by_type` or `only`. A creature-type value join is still a gap.
