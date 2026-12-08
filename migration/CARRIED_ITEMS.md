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

## Stored and packed property

The dated sheet also supplies six possession facts that can be bound without choosing a scene loadout:

- the Dimensional Anchor Pendant is worn at the throat;
- the six soul-enhanced daggers are a six-piece brace stored in the heir-reserve vault outside the separately dated Unohana withdrawal;
- the Medallion from Between Planes is packed in a carried pouch rather than worn;
- Arik's half of the Linked Bags remains on his body, while the linked artifact record confirms that Selene received Selarial's half;
- the Boots of Temporal Displacement are a packed alternate while the original Sabatons remain worn; and
- the Mask of Varn is carried, with no more precise slot recorded.

The compiled inventory preserves the dagger brace as `quantity 6/6`, but that counter is non-executable. It does not supply ammunition to an attack profile, make the daggers available in a scene, authorize the Unohana loadout, or implement returning, silent flight or course correction. Possession records alone grant none of the other listed powers. The pendant's separately sourced forced-displacement defense is executable through the [planar-protection binding](PLANAR_DISPLACEMENT.md). The Mask's bonus is isolated in a [conditional worn overlay](CONDITIONAL_ATTRIBUTES.md), while cross-bag transfer, time displacement and visions remain unbound.

Several nearby rows are deliberately excluded from the default card:

- Last Door / blast core / Returning Sight belongs to a later commissioning horizon with its own selected inventory state;
- Second Landing / Open Wing remains unequipped after its cited tests, but the row does not record a default physical storage location; and
- Nightwind and the original Blast Scepter were transferred away from Arik.

A bounded search of the dated page found ammunition, potion and scroll references only in campaign-unit, historical encounter or separately assigned capture-kit material. None establishes an ammunition or consumable quantity and current location for Arik's default card. Those references therefore remain outside inventory rather than being promoted from narrative history into present availability.

## Dated operation overlays

The default vault state and a temporary operation loadout are both true at different checkpoints. `examples/characters/arik-unohana-inventory.json` is a source-backed overlay for the 7 September 2026 Unohana operation: it changes only the dagger brace from `stored` in the heir-reserve vault to `carried` in a belt roll. The base `6/6` quantity receipt survives recompilation.

Compiling the dated overlay does not mutate `arik.json`, create a dagger form, supply an attack profile, copy `quantity` into encounter resources or authorize the loadout at any other date. This is the reusable pattern for later operation cards: preserve default ownership in the base sheet and override only the explicitly dated possession/location facts.

## Linked-page reconciliation (7 December 2026)

The item pages and operation records linked from the dated level-20 sheet were read. Receipts follow the existing convention: SHA-256 of `<row label> | <cell sentence>` for table rows. Re-hashing the Dimensional Anchor Pendant row reproduces the stored receipt `b78cc3129bf8…`.

- **Added:** the Dodecahedron, carried in the Cloak of Wandering Thunder's inner pocket on the Stride ensemble (`78b1281ef2f1…`). It holds Lethrask's soul whole (`7ad6201475c7…`).
- **Recorded, not an encounter resource:** Lethrask is also the XP cup, `Cup: 259,200 − 10,950 = 248,250 left` by Kythorn 1497 DR (`779897c860b5…`). It is spent one level per monthly sip. It exceeds the inventory counter range and does not belong in combat, so it stays in campaign state.
- **Excluded:** the Sovereign glove blast core. Its 26/26 charges and Powerstrike 1/1 are dated 8 Hammer 1504 DR on the forward equipment branch. The level-20 sheet places the Last Door and blast core on a "completed later commissioning horizon" (`3f4d7f689462…`), so they are not backdated.
- **Conflicts resolved toward the dated sheet:**
  - The Pendant's and Boots' Notion location properties were last set on 3 February 2026 and only say "carried". The level-20 sheet's later rows stand.
  - An older operation reference says one Luck Blade Wish remains. The sheet's 29 October 2026 ruling of two protected Wishes stands.
  - The original Blast Scepter's own page records 35 charges in Shi'van's custody. It remains excluded from Arik's card either way.
- **Stored state on existing items:** Tempest's 54 souls (see [resource resets](RESOURCE_RESETS.md)), its two installed runes and one empty socket, and the Mask's recognition meter are descriptive. None is an expendable encounter counter.
- **Future, not present:** Sister's Revenge cigars are a 1506 design, unplayed.

No linked page establishes present ammunition or consumables.

## Remaining item work

The linked item pages are reconciled. The older operation reports (BS-I, EE and GEX series), the glove subpages and the Pale Name pages were not read item by item; their end-of-test states are historical, and the sheet repeats them under historical sections. An inventory record is not evidence that an item is usable, available in the current scene or approved for expenditure.

No campaign event, Wish use, item transfer or new combat form is created by this work.

## Inert items from the Codex

A Codex row of gear that no converter finds a combat rule in becomes an inert item record (`scripts/importers/inert_items.py`), and a sheet carries it as `inventory.<name> = {state, location, item}`. The record holds the row's name, family, edition, book and page, its cost, weight, availability and encumbrance cells, every structured field the export gives the row, and a pointer to the row's text in the private export (export, family, book, name and the text's SHA-256). No book text is in the repository: `inert_items.text(record)` reads it from the export at run time and checks the digest. An `item` record needs no URL receipt; `abilities.validate_inert_item` checks its shape, and a record with any other key (an effect, a rule) is refused.

This is D35E's `loot` item (`vendor/d35e/packs/items.db:1`: quantity, weight, price, carried and equipped, with no changes, damage or attack parts) and a GCS equipment row with no weapons or features. Like every inventory record it compiles no rule and no pool: the roster and the kernel run a fight with carried inert items exactly as without them (`tests/test_inert_items.py`).

A row converts only when at least one converter tags it as having no combat rule, no converter names a primitive it lacks or compiles it, the record carries every structured field, and the row's own text has a description (not only its table cells) that names no combat term. The last check is needed because the converters' "no combat rule" tags are triage: `codex_gurps3e` gives that tag to every item it has no hand entry for, and the 5e and Warhammer tags pass items that set an ability score, grant resistances, raise creatures or stun. The term list (`COMBAT_TEXT`) is deliberately wide; a row it refuses stays a gap. Weight and encumbrance are recorded, not summed: a load penalty is a combat rule the engine does not have, and the cells are in each source's own units.
