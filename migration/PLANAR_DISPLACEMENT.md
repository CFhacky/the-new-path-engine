# Phase 4 planar-displacement protection

The dated [Arik level-20 sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) supplies one complete, narrow protection contract for the worn Dimensional Anchor Pendant:

- it prevents unwanted planar displacement;
- it does not prevent Arik's own voluntary transit; and
- Dark Prince Mass Teleport expressly bypasses it.

The same source says that radius, action and spell equivalent are not recorded. The implementation therefore grants no activation, aura, range, caster level, spell identity, dispel interaction or general teleport immunity.

## Sheet binding

`displacement_protections` is a sourced passive sheet field. Each record names a worn or integrated inventory item, the protected boundary, explicit bypass tags and a source receipt. Compilation fails if the item is absent, merely carried/stored, the receipt is malformed, the boundary is unsupported or the bypass list is invalid.

Arik's record binds the pendant to the `planar` boundary and the exact `dark_prince_mass_teleport` bypass. Removing the pendant from its worn state makes the card fail closed. Possession alone remains non-executable; this separate record is the evidence for the passive effect.

## Live resolver behavior

The roster now has a declarative `relocate` effect with an exact destination point, destination plane and boundary. It is spatial-only: the ordinary two-person non-spatial resolver rejects execution rather than silently ignoring relocation.

For a forced cross-plane relocation, the target's matching protection is checked after any declared SR/save handling and before position changes. A protection event retains the item and source receipt. A voluntary self-relocation bypasses the forced-displacement check. An effect with a bypass tag moves the target only when that tag exactly matches the protection's explicit bypass list.

Actors on different planes cannot see or measure ordinary encounter distance to one another. This is the minimum state required to prevent a successful planar relocation from leaving the actors falsely adjacent. It is not a general planar-travel model: plane-specific terrain, portals, planar traits, return routes and cross-plane senses remain outside this work.

## Controlled evidence

The live roster test uses the compiled Arik card and proves all three sourced paths:

1. an ordinary hostile planar relocation is blocked without moving Arik;
2. a Dark Prince-tagged mass teleport crosses the boundary and records the bypass; and
3. a generic wearer can voluntarily relocate itself while the same protection is active.

The test also proves cross-plane visibility separation, preservation of the source receipt and fail-closed compilation when Arik's pendant is no longer worn. These are engine tests only. They create no campaign event, destination, expenditure or approval.
