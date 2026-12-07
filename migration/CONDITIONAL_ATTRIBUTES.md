# Phase 4 conditional attributes

The dated [Arik level-20 sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) establishes two distinct Mask of Varn states. The default card carries the mask and remains at Charisma 20. While the mask is worn, Charisma becomes 22, its d20 modifier becomes +6 and each genuinely Charisma-keyed number rises by one. The Pale Name is inherent and does not depend on the mask.

## Source-bound overlay

`examples/characters/arik-mask-of-varn-worn.json` is a conditional import, not a new default loadout. It changes the mask from carried to worn, changes the raw Charisma score from 20 to 22 and binds that adjustment to the complete dated source row. The source does not record a don or doff action or a more precise worn slot, so the overlay supplies neither.

The reusable `attribute_adjustments` contract records the equipped item, attribute, base score, bonus, effective score, d20 modifier delta and source receipt. Compilation fails when the item is not worn or integrated, the arithmetic disagrees, the effective score is absent, the modifier delta is wrong, the receipt is malformed or the same item/attribute pair is declared twice.

## Runtime boundary

The effective raw score is immediately available to resolver code that actually derives a value from `attributes.cha`. The selected Arik card contains precomputed saves, attacks and other totals without a complete declaration of which ones are Charisma-keyed. Those totals are left unchanged instead of receiving an indiscriminate +1. The generated Phase 4 audit exposes that boundary.

Controlled compilation proves that the default remains carried/Charisma 20, the worn overlay becomes worn/Charisma 22 with a +1 keyed delta, and both the worn state and effective score are required. The default and overlay retain identical compiled rules and supplied save totals. No encounter action, campaign event, approval or permanent sheet change is created.
