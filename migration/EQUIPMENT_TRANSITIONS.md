# Phase 4 equipment-transition provenance

Ownership, action cost and a successful form change are separate claims. A dated character record can establish that Arik possesses a weapon without deciding how quickly he draws it. A 3.5e action rule can establish timing without proving that the weapon is in his loadout. The compiled forms and live events now preserve both receipts.

## Verified bindings

| Item | Ownership evidence | Draw evidence | Stow evidence | Bound forms |
|---|---|---|---|---|
| Narrow Measure | [Arik level-20 sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04), dated claim that it is always carried, receipt `048499f26ff9` | Bundled SRD Quick Draw text: ordinary draw is a move action; a passing feat receipt makes it free | PH action table row `sheathe a weapon`: move action and provoking | `narrow`, `Narrow both` |
| Tempest | [Arik level-20 sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04), dated claim that it is a real held weapon, receipt `ae1c3dfaf424` | Bundled SRD Quick Draw text | PH action table row `sheathe a weapon` | `tempest`, `storm` |

The external receipts hash only the selected ownership statements, not the complete private pages. They identify the dated claim without copying the source corpus into this repository. The internal action receipts are recalculated from the bundled rule records and fail compilation if changed.

`Tempest` to `storm` and `narrow` to `Narrow both` are same-item transitions. They pay no draw or stow action. The compiler rejects a declared grip transition if the forms do not share an item. That proves the equipment identity condition; it does not establish every supernatural transformation cost.

## Runtime evidence

Live transition events now carry the item receipt and action receipt independently:

- Quick Draw records the qualifying feat receipt, the target item's ownership receipt and the ordinary draw-action receipt.
- A paid draw or stow records both the item and action receipt in `equipment_transition.actions`.
- An explicit `drop_item: true` replaces the current item's stow with the sourced free `drop an item` action. The spatial roster records the exact square, prevents reuse through an alias form and requires ordinary retrieval before the item can be held again.
- A provoking stow can still be interrupted before the form changes. No successful transition event is emitted after a lethal interruption.
- JSON sheet round-trips preserve all receipts. A changed Quick Draw or action-table hash fails closed.

## Still open

- The pages do not establish scabbard location, hands already occupied or the path for recovering a stowed weapon. Deliberate drop is now supported only when explicitly declared; the controller never chooses it automatically.
- Tempest's sentient objection to being sheathed is established narrative/mechanical material but is not yet an automatic ego contest in the resolver.
- Talons and Monk forms are body states, not held-item declarations. This work does not assign them a draw, stow or ownership receipt.
- Luck Blade possession and its protected two-Wish balance now use the separate [carried-item schema](CARRIED_ITEMS.md). It is not a combat form, and possession does not authorize a transition or activation. Other carried equipment remains item-by-item work.
- A source receipt proves provenance, not campaign expenditure, refreshed resources or an unplayed action.

No campaign event, item transfer or approval is created by this audit.
