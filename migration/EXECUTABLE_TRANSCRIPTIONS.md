# Executable transcriptions, first release

The shared sheet validator now expands seven explicitly selected 3.5 rules. The pit uses the same adapters. Each mapping pins a digest of its source row in scripts/transcribed_sources.json. A changed, duplicate or missing row stops compilation of these mappings until reviewed. Python caches the verified rows for the process lifetime. Restart after updating sources.

## What each mapping does

| Ability | Input and behavior | Evidence |
|---|---|---|
| Stunning Fist | Derives daily uses, round limit and Fortitude DC. Pays on declaration. A damaging hit checks immunity before the save. | Bundled SRD feat text and campaign stun effects |
| Pearl of Black Doubt | Active stance adds stacking AC after eligible melee misses until the next start | Tome of Battle p. 64 |
| Moment of Perfect Mind | Before a Will save, substitute the supplied Concentration check | p. 64 |
| Insightful Strike | Main action uses a Concentration check for the damage profile | p. 63 |
| Greater Insightful Strike | Doubles that check | p. 64 |
| Iron Heart Focus | Offers the prepared reroll after a failed save | p. 68 |
| Wall of Blades | On a would-hit event, compare current AC with the supplied attack roll | p. 70 |

The six manoeuvre records contain index metadata, including timing, book locations and prerequisites. Their effects reuse campaign interpretations. Full book text was unavailable for independent comparison. The compiler records source digests and prerequisites. The input sheet must establish acquisition, legal preparation, stance selection and eligible profiles. The compiler does not award anything by name.

## Authoring another sheet

Use an explicit 35 or hybrid target. Add this entry under abilities, include its label in the policy, and provide the normal preparation budget.

    "Focus": {"transcription": "Iron Heart Focus"}

Moment of Perfect Mind takes params.concentration. Wall of Blades takes params.attack. Both Insightful variants take attack and concentration, with optional critical and confirm. Pearl assumes the stance is already selected. Normal action timing, exhaustion and recovery use the shared resolver.

For a qualifying melee profile add the following inside its effect object before compilation.

    "declare": {"transcription": "Stunning Fist", "monk_bonus": true}

The monk grant is an explicit fixture assumption. Ordinary acquisition uses false and checks Dexterity, Wisdom, BAB and Improved Unarmed Strike. Supply class levels and Wisdom. Existing current pool balances survive expansion. An incompatible pool maximum or cadence blocks compilation. The daily and once-per-round pools carry the pinned Stunning Fist receipt. `day` is an external cadence: it does not refill on a turn or round boundary, and the importing sheet or campaign-state owner must preserve `current` until a real day/rest reset is established. Recompile after permanent statistic changes.

Compile with scripts/characters.py as usual. The generated report includes executable source receipts. The optional --references lookup remains available for broader research. A source match alone never activates an ability.

## What changed for Arik and Rilvyr

Arik's Monk 11, Rogue 7, Warlock 2 and Wisdom 18 produce 13 attempts per day and DC 24. The old fixture supplied both numbers directly. A declared use remains spent on a miss or immune target. Explicit stun immunity and critical immunity, including temporary forms, now suppress the save. Encode creature-specific immunity in effect_immunities as stun when relevant. Creature type inference, automatic item drops and full stunned condition consequences remain outstanding. Talon eligibility remains the existing scenario assumption.

Rilvyr's default preparation uses the Focus, Wall and Greater mappings plus the existing Surge implementation. Pearl is the starting stance. Moment and ordinary Insightful are available in alternative preparations. Concentration +31, attack +30 and the selected critical interpretation remain fixture inputs. Preparation and reaction budgets retain existing hybrid rules.

The adapters replace scenario constants and duplicate definitions. These characters already used earlier versions of these abilities. No extra copies or free actions were added. No campaign events were played.

## Validation

149 tests discovered locally, 148 passed and one private corpus test skipped. New checks cover scaling, ordinary prerequisites, compilation, source drift, edition rejection, immunity and discovery. Existing tests cover all 70 preparation and stance combinations, declaration expenditure, saves and expiry.

The 300 scoped comparisons in migration/compare_pits.py matched between Python and the optional Rust backend. Aggregate output matched migration/pit_parity.jsonl byte for byte. The measured sample remained 48 wins for Arik and 52 for Rilvyr. Neither regression fixture gained an immunity that changes those outcomes.

## Locating additional compilations

The accessible Engine registry, repository searches, campaign notes and available exports did not establish the location of the D&D fourth-edition or Pathfinder compilations. The generated offline Codex and local OCR tree are excluded from Git. This environment has no mounted copy of the owner's Windows sourcebook drive.

From the Engine checkout on a machine with those files, the following optional discovery command inventories paths and edition labels locally.

    python scripts/find_compilations.py codex/build "I:\Sourcebooks" > compilation_inventory.jsonl

It reads Codex JSON or embedded HTML, searches names and the first 64 KiB of common text formats, and checks ZIP member names. It emits no book passages. Filename and text hints need review, particularly GURPS 4e and other games with fourth editions. A missing root stops the scan. A negative result cannot exclude unlabelled material or other formats.

## Batch coverage and the first instant-spell group

Run the inventory from the Engine root.

    python scripts/corpus_coverage.py --entries ./local-coverage.jsonl
    python scripts/corpus_coverage.py --export codex/build/engine_data.json

The inventory scans all registered families and accepts local Codex JSON or HTML exports. It separates matching full-text evidence, matching metadata for existing adapters, changed sources, full text awaiting an adapter, and missing full text. An adapter match proves source identity. The selected sheet still needs legal acquisition, parameters and a live effect test. Keep the optional per-entry file local.

The 18,352-row checked-in registry had 39 full-text adapter matches, 10 metadata adapter matches, 1,129 rows with full text awaiting an adapter, and 17,174 rows whose full text was unavailable via this registry reader. The spell family has 605 bundled SRD texts. Eighteen match existing spell adapters, including the eight below. A private Codex export can improve text coverage. No independently labelled D&D 4e or Pathfinder source rows were available in this registry.

| Group | Entries | Live scope |
|---|---|---|
| Cure wounds | Minor, Light, Moderate, Serious, Critical | Willing living caster. Standard action. Native dice and capped caster-level bonus. |
| Instant ranged touch damage | Acid Splash, Ray of Frost, Polar Ray | One enemy. Range scales with caster level. Rays check SR where the source calls for it. Damage uses the typed base packet, ordinary hybrid active defenses and native critical resolution. |

Add a learned or prepared spell to a 3.5 or hybrid sheet as follows.

    "Cold ray": {
      "transcription": "Ray of Frost",
      "params": {
        "level": 5, "spell_level": 0, "concentration": 8,
        "attack": 6, "cost": {"arcane_slots": 1}
      }
    }

Define that pool on the sheet. Choose the attack total, spell level and Concentration from the casting source. Compilation supplies the roster's casting metadata. A conflicting scene override is rejected. A self cure omits the attack parameter and the actor declares `living: true`. Costs, interruption and verbal suppression use the ordinary roster paths. Components and acquisition remain sheet authority. The cure scope excludes healing allies and attacking undead. No spell is granted to either pit character by this batch.

Next extend the spell families with shared save and target contracts. Multi-missile effects need one resistance check per target with separately accounted packets. Geometry and target eligibility need their own fixtures before publishing area spell mappings.

### Packet volleys

Magic Missile compiles one to five force packets from caster level. The current binding sends all missiles to one visible enemy. It checks range and line of effect, spends the casting resource, and makes one SR check before rolling separate damage packets. Declare verified Shield protection with the `magic missile` effect immunity. Split targeting and automatic Shield casting remain open.

### Damage cones

Burning Hands and Cone of Cold use the same area resolver. Supply the casting save DC. Select a visible actor to establish the aim direction. The point model uses a 90-degree cone and treats solid or barrier geometry as blocking. The caster is outside the target set. Both allies and opponents inside the cone receive the same damage roll, with separate SR and Reflex checks. The live tests verify an allied save, an opponent's SR, and exclusion by range, rear angle and cover. This scope covers creatures. Object ignition, grid templates and free point aiming remain open.

### Diamond Mind save counters from Windows OCR

The Windows Codex text for Tome of Battle pp. 62 and 64 was used to implement Action Before Thought, Mind Over Body, and Diamond Defense. Compilation records the OCR digest and the index receipt separately. Action Before Thought replaces a Reflex save with Concentration. Mind Over Body does the same for Fortitude. The replacement keeps the skill check's natural-one behavior. Diamond Defense adds the supplied initiator level to one actual saving throw. The usual save face rules still apply. Declare `concentration` or `initiator_level` in the spell-style `transcription` parameters. Diamond Defense requires at least initiator level 15.

All three use prepared immediate reactions before the roll. The tests use live targeted consequences and retained faces, including wrong save types and natural ones. The compiled adapters do not add these maneuvers to the selected characters. No OCR passages are bundled.

### Four Diamond Mind weapon strikes from the existing Codex

Emerald Razor and the Sapphire, Ruby and Diamond Nightmare Blades now bind from the original Windows export. The adapters use the sheet's declared weapon dice, attack total, damage bonus, critical profile and optional Power Attack category. The Nightmare Blades also take the declared Concentration bonus. The importer verifies the manual's book and page and a digest of the existing OCR text. No source prose is bundled.

Emerald Razor uses touch AC while the hybrid damage resolver still applies armor DR. A Nightmare Blade makes one Concentration check against the target's effective AC before its attack. Failure takes −2 and uses ordinary damage. Successful Sapphire reduces AC for Dexterity denial on this strike alone unless the sheet records retained Dexterity, then adds an unmultiplied 1d6 subject to remaining armor. Ruby and Diamond apply ×2 and ×4 to the ordinary damage packet. Critical multipliers add their increments, so a confirmed ×2 critical on Diamond uses ×5. The engine's established armor ordering and injury rules remain in use.

Prepared expenditure, hit and miss, natural-one Concentration checks and additive critical multipliers are tested. No existing sheet acquires a new maneuver.

### One-attack dodge and Concentration damage from the original Codex

Zephyr Dance spends one prepared immediate reaction to grant +4 dodge AC against the incoming attack. It cannot grant that dodge bonus while the resolver marks dodge AC unavailable. The modifier lives only in that attack's window. The live test checks that an otherwise successful attack misses, and that a flat-footed defender with denied dodge receives no bonus and spends no reaction.

Insightful Strike and Greater Insightful Strike now use the Concentration result as their full pre-armor damage. The replacement excludes ordinary damage modifiers, precision dice and damage riders. The live test adds +11 ordinary damage to the attacker and checks that the two maneuvers still deal exactly the check result and twice that result. The existing hybrid armor, critical and injury rules stay in place. Private Codex hashes now verify all three source entries.

### Existing Wall of Blades and Pearl of Black Doubt bindings

The original Codex text now supplies exact receipts for both historical maneuvers. Wall of Blades checks the incoming attack window, rejects denied Dexterity and respects tracked disarm and weapon-hand impairment. The supplied attack bonus represents the declared held weapon. The stated counter retains the higher of ordinary AC and the counter roll. Alternate weapon selection after item loss remains a sheet or scene binding.

Pearl of Black Doubt gains +2 dodge AC on a qualifying melee attack that misses chassis AC, including reach beyond five feet. Ranged attacks do not qualify. Bonuses accumulate in a distinct modifier group and expire at the start of the owner's next turn. Turning off the stance removes the bonuses. The hybrid active-defense layer still follows the ordinary attack resolution.

The measured 250-bout pit audit retains 164 scoped Arik outcomes and 86 unresolved lethal outcomes. All remain unplayed. No new item, resource or ability was granted.

### Quicksilver Motion can spend its move on retrieval

The existing Codex entry grants an extra move action, including ordinary opportunities. Set `stride` to the prepared maneuver and `retrieve` to the dropped form. With no ordinary travel using the extra move, the pickup uses it and leaves the full attack available. The pickup provokes before it changes equipment. When actual travel uses the extra move, a pickup still needs the normal move.

The live test traces swift expenditure, the opportunity, the pickup and both attacks in order. It also rejects issuing the maneuver without a supported move and attempting the same pickup and full attack without the extra move. The existing Codex text hash is pinned. This adds retrieval alongside travel. Other move actions need their own integration.

### Iron Heart Surge condition choice

An explicit main action can specify `purge_group` from the maneuver's compiled eligible effect list. The resolver removes that active effect only. An absent or disallowed choice never falls back to a different group. Without an explicit choice the current ordered policy still applies. The live roster checks both selection and rejection, then verifies the attack bonus expires at the end of the next own turn. The scenario's supported purge groups remain unchanged.
