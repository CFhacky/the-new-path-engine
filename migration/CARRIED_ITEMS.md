# Phase 4 carried-item state

Possession, an executable equipment package, a held-weapon form and a spendable combat resource are separate claims. The sheet schema now has an `inventory` object for the first of these. An inventory record requires a state, physical location and one or more source receipts. It may also preserve finite counters, but those counters are deliberately outside the resolver's `pools` object.

## Luck Blade binding

The dated [Arik level-20 sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) establishes all of the following without requiring a new campaign ruling:

- Arik owns and carries the Luck Blade.
- It is worn at his belt.
- It retains two Wishes at the live boundary, and those Wishes are protected.
- Good Fortune permits one reroll a day; the reroll stands.
- Possession supplies a +1 luck bonus to saving throws.

The compiled Arik card now records the blade as `carried` at `belt`, with `wishes` at `2/2` and `protected: true`. The selected statements are represented by SHA-256 receipts; the private source body is not copied into the repository.

Good Fortune is a separate executable rule backed by a one-point `luck` pool with a verified `day` cadence. It was previously injected only by pit setup even though the dated character sheet grants it generally. The base sheet now owns the rule and the pit consumes that compiled definition. Restricted exhibition modes may explicitly exclude Luck without altering the source card.

The supplied Fortitude, Reflex and Will totals are left unchanged. The dated sheet already supplies those ratified totals and separately identifies the possession bonus; adding another point would risk counting the blade twice.

## Runtime boundary

`inventory` does not compile abilities, create forms or populate encounter `left` balances. In particular:

- the two Wishes are not a combat pool;
- encounter, turn, round and day reset code cannot refill or spend them;
- the external resource-state adapter does not export them;
- possession does not create a draw, stow, attack, Wish or portal-key action;
- no unplayed Retsu restoration, Every Door expenditure or other activation is authorized.

Malformed receipts, unsupported record fields and counters outside `0..max` fail sheet validation. JSON recompilation preserves the record exactly. Controlled tests also prove that a carried-only item adds no rule and that Arik's live unit has `luck` but no `wishes` balance.

## Other dated possession states

The same dated sheet explicitly says that the Cloak of Wandering Thunder is worn and that its four persona anchors are carried in fitted cases. The inventory therefore also preserves the Cloak plus the Crown of Living Lightning, Staff of the Unmarked Road, Obsidian Signet Ring and Compass of New Paths.

These records establish location and possession only. They do not execute Sequential Shifting, attune an anchor, grant all four personas at once, convert the Cloak's remaining 5e mechanics or establish an action for opening a fitted case.

## Default and integrated systems

The default Original Pauldrons / Sabatons are recorded as worn default armor pieces. Stormheart and the Lambda substrate use the distinct `integrated` state: the dated sheet calls Stormheart an integrated personal system rather than a removable stone, and calls Lambda a second skin rather than armor.

These records do not grant the listed resistances, wings, leap, command effects, kick die, Raiton, Haste, Form, Mana-Edge or concealment effects. Those mechanics remain separate executable-grant work. The Stride articulated torso is explicitly an alternate frame and is intentionally absent from the default inventory.

## Remaining item work

This pass binds only the selected dated possession statements above. Other stored property, ammunition, consumables and campaign assets still require item-by-item source reconciliation. An inventory record is not evidence that an item is usable, available in the current scene or approved for expenditure.

No campaign event, Wish use, item transfer or new combat form is created by this work.
