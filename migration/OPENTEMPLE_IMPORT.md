# OpenTemple import

The converter reads OpenTemple (github.com/GrognardsFromHell/OpenTemple), the C# port of the Temple of Elemental Evil engine with the Co8 and Temple+ content, vendored in `vendor/opentemple/` at upstream commit `07632977120a3c35dae0c3f8e755935112dc3eb8` (1 January 2023). `scripts/opentemple_vendor.py` copies 420 files unmodified and records the SHA-256 of each in `UPSTREAM.json`:

- `Scripts/Spells/*.cs`: the 397 `[SpellScript(id)]` classes the game loads (`Core/Config/GameConfig.cs` names the `Scripts` assembly; `VanillaScripts` is not referenced and adds no spell id), plus two helpers.
- `Core/Systems/D20/Conditions/SpellEffects.cs` and the callback files: the 261 `sp-*` ConditionSpecs and the dispatcher callbacks they register.
- `Core/Systems/Spells/WellKnownSpells.cs` (spell ids to names), `SpellSystem.cs` (the multi-target count formula), `SpellFileParser.cs`, the six `Data/rules/spells` overrides, and the script helpers that fix the semantics the converter relies on (`ScriptUtilities.cs` damage reduction constants, `ScriptExtensions.cs`, `D20CombatSystem.cs` ReflexSaveAndDamage, `BonusList.cs`).

Every read goes through `opentemple_import.read`, which refuses a file whose bytes no longer match the pinned digest.

## How the code is read

`scripts/opentemple_import.py` works on the C# source itself, deterministically, with no LLM translation:

- **Lexer and statement parser.** C# is tokenised (strings, verbatim and interpolated strings, comments) and each script's `OnSpellEffect` and `OnEndProjectile` bodies are parsed into blocks, `if`/`else` chains, loops and statements.
- **Dice.** Dice are tracked through local variables and reassignment: `Dice.D6`, `Dice.Parse("2d6")`, `new Dice(c, s, b)`, `Dice.Constant`, `.WithCount`, `.WithSides`, `.WithModifier`, and `Math.Min`/`Math.Max`, `+ - * /` and C# integer division over `spell.casterLevel`. The result is evaluated at the cast's caster level. A roll made in the script (`.Roll()`, `RandomRange`) or scaling on anything but caster level is a gap.
- **Branches.** Co8 module hacks (map ids, name ids, global flags, `Co8Settings`, party-leader checks, metamagic-rod lookups) take their default arm. The NPC-AI branch (`npc.type != ObjectType.pc && npc.GetLeader() == null`, the NPC-charms-a-party-member branch) is false: the caster is a party member. `&&` and `||` short-circuit on a decided operand, so Greater Heroism's NPC potion fallback (`... && spell.duration <= 0`) is skipped and its duration stays `10 * CL`. `GameSystems.Map.IsCurrentMapOutdoors()` takes the indoor arm, since the engine has no map or weather state, and the receipt lists the dropped outdoor arm (Call Lightning: 3d6, not 3d10 outdoors). `IsFriendly` splits an ally view from an enemy view. An arm gated on a creature type list that includes undead (`IsMonsterCategory(undead) || ...plant || ...ooze`) becomes a creature-type branch (`only`, `except` or `by_type`, [CREATURE_TYPES.md](CREATURE_TYPES.md)) when the arms join at the sample caster levels. Otherwise it is left out and listed as omitted (`creature type branches not joined`), and an effect of the kept arm on another creature carries `except` the left-out types (Mass Inflict Wounds and Circle Of Doom: `except: {types: [undead]}`). Positive and negative energy damage map to the engine energies `positive` and `negative`. `SavingThrowSpell` arms give the save type and what a success does, `PerformTouchAttack ... D20CAF.HIT` arms give a touch attack. Any other branch around an effect is a gap.
- **Values set in branches.** Both arms of an undecided `if` run on their own copy of the local variables. A variable the arms leave different is a caster-level ladder when the condition compares the caster level (`if (CL >= 12) bonus = 5; else if (CL >= 9) bonus = 4; ...`, also `CL >= 3 && CL <= 4`), evaluated at the cast's caster level; otherwise it is a gap (`branch-dependent value`, or `creature type condition` when the condition is on a creature type). No arm's value is taken by source order.
- **Effects.** `ReflexSaveAndDamage` (not behind a touch attack: Sunbeam and Meteor Swarm, which gate it on `PerformTouchAttack`, are a `touch attack with a saving throw` gap) is Reflex against the DC with its `D20SavingThrowReduction` (Half becomes `half`, None a negating save, Quarter a gap). A `SavingThrowSpell` whose failed arm deals full damage and whose saved arm deals `DAMAGE_REDUCTION_HALF` becomes a save for half; with nothing on a success the save negates. A touch-gated `DealSpellDamage` is a touch attack profile. `HealFromSpell` on a living ally is a heal (`HealSubdual` of the same dice is nonlethal, which the engine does not track).
- **Conditions.** `AddCondition("sp-...", spellId, duration, arg3, ...)` on an ally resolves through the ConditionSpec: its `AddHandler` calls are parsed and each bonus handler is read through `BONUS_CALLBACKS`, a table of the callbacks' own semantics (engine stat, bonus type, value from the handler constant or from condition argument 3 or 4, the `bonus.mes` lines that negate it, the lines that gate it). A test checks every tabled bonus type against the vendored callback body. A `GetDefenderConcealmentMissChance` handler that adds a flat miss chance (`sub_100C5BE0`, Blur and Displacement) becomes the engine's `concealment` modifier. A handler of a type the engine lacks (damage absorption, speed, ...) is a gap only when its callback does something: one that only floats text or plays particles (sp-Shield's `TakingDamage` callback `sub_100CA4A0` spawns `sp-Shield-hit`) is skipped. Same-type bonuses keep the best and stacking types (untyped, dodge, circumstance) add, as `BonusList.cs` does. The duration is the script's `spell.duration` expression.
- **Ability scores.** `StatLevel_callback_SpellModifier` (bonus type 12, value from condition argument 3), `ReduceAbilityModifier`, `EnlargeStatLevelGet`, `EntangleAttributeMalus` and the two stat callbacks that read argument 2 become `mod` on `str` ... `cha` (`ABILITY_CALLBACKS`), with the `bonus.mes` gates the callbacks check. The derived values follow migration/D35E_IMPORT.md "Ability scores".
- **Condition damage.** A ConditionSpec whose only effect is damage on add (Magic Missile: `new Dice(1, 4, 1)` Force in `MagicMissileOnAdd`) is that damage, and the missile count is `SpellSystem.PickerArgsFromSpellEntry`'s decoding of the vendored `max_Target: -511`.
- **ConditionSpecs as modifiers.** Each `sp-*` spec whose handlers include an engine bonus also converts alone into an encounter-long modifier, its condition arguments taken from the first spell script that adds it.

OpenTemple carries no spell rules data: level, school, range, area and spell resistance live in ToEE's `rules/spells/*.txt` inside the game's .dat archives, which are not in the repository. These fields come from the vendored D35E record joined by name (with an alias table for 3.0 names, `Greater X` against `X, Greater` and wizard possessives), and the receipt names that record and its digest. So range, area size and spell resistance agree with the D35E conversion by construction; dice, damage type, save and delivery are OpenTemple's own.

What the engine cannot represent is never guessed. An entry that cannot convert carries one tag; a conversion that leaves part of the source out is **partial** and lists each part in its receipt's `omitted`. Gate-dependent bonuses are left out (fear-only saves, alignment- or creature-type-gated AC and saves, weapon-only enhancement). The one conditional bonus kept is the morale bonus OpenTemple suppresses under Calm Emotions, which no engine effect applies; it is listed as omitted suppression.

## Using it

A sheet binds a converted spell with the same cast contract as `scripts/combat_spells.py` and the D35E import:

    "Fireball": {"opentemple": "Fireball",
      "params": {"level": 7, "spell_level": 3, "concentration": 10, "cost": {"slot3": 1}, "dc": 16}}

and a condition as an encounter-long modifier:

    "Shield of Faith": {"opentemple": "sp-Shield of Faith", "params": {"level": 6}}

`scripts/abilities.py` resolves the binding next to the D35E one, and the compiled ability runs on the Python reference and the Rust kernel alike. A converted spell compiles as a manual cast (`d35e_import.casting_rule`, the same rule the D35E spells and the transcription spells on the stock evoker use): it fires when a plan names it, as the parity test below does with `{"main": "OT Fireball"}`. `fight.py`'s own approach and adaptive policy do not choose manual casts, and its fixed roster has no sheet that binds OpenTemple spells, so a stock `python fight.py` fight does not cast them yet. A condition binding compiles as an initial (`"time": "initial"`) encounter-long modifier, applied without a plan.

## Verification

`tests/test_opentemple_import.py`:

- pins the upstream commit and re-hashes every vendored file;
- checks dice tracing, refusal of script-side rolls, the Co8 default arm, the Magic Missile count formula and every bonus callback row against its source;
- compiles every converted and partial spell onto the evoker control sheet and plays its first turn against the control hobgoblin for 3 seeds on the Python reference and the Rust kernel, requiring identical logs and states; does the same for every converted condition held by both units;
- compares Fireball, Burning Hands, Cure Light Wounds, Magic Missile, Ray of Frost and Cone of Cold with the D35E conversion and `scripts/combat_spells.py`, and pins the disagreements below as findings;
- checks this report against the converter.

## Coverage

<!-- generated: python scripts/opentemple_import.py --markdown -->
| Source | Entries | Converted | Partial | Source gap | Engine gap |
|---|---:|---:|---:|---:|---:|
| conditions | 261 | 17 | 29 | 21 | 194 |
| spells | 397 | 21 | 27 | 80 | 269 |

| Rank | Missing primitive | Entries blocked | Examples |
|---:|---|---:|---|
| 1 | status query | 73 | Chill Touch; Command; Confusion; Dispel Chaos |
| 2 | persistent area | 61 | Acid Fog; Bless Water; Cloudkill; Consecrate |
| 3 | script branch | 54 | Analyze Dweomer; Antidote; Bestow Curse; Blindness Deafness |
| 4 | on-add side effect | 38 | Endure Elements; Guidance; Heal; Neutralize Poison |
| 5 | summon outside SummonMonsterBase | 25 | Flaming Sphere; Giant Vermin; Greater Planar Ally; Lesser Planar Ally |
| 6 | death effect | 20 | Ahobm; Banishment; Blasphemy; Circle Of Death |
| 7 | buff on an ally at range | 13 | Animal Growth; Bless; Enlarge; Fear |
| 8 | damage reduction or absorption | 12 | Protection From Arrows; Protection From Chaos; Protection From Evil; Protection From Good |
| 9 | modifier on an enemy | 11 | Bane; Crushing Despair; Dimensional Anchor; Doom |
| 10 | speed modifier | 10 | Expeditious Retreat; Longstrider; sp-Expeditious Retreat; sp-Frog Tongue Swallowing |
| 11 | status: invisible | 10 | Improved Invisibility; Invisibility; sp-Dust of Disappearance; sp-Improved Invisibility |
| 12 | unmapped bonus callback | 8 | Greater Magic Fang; Magic Fang; Prayer; sp-Bestow Curse Rolls |
| 13 | action limit | 7 | sp-Bestow Curse Actions; sp-Calm Animals; sp-Gust of Wind; sp-Heat Metal |
| 14 | missing condition | 7 | Contagion; Elixir Of Hiding; Elixir Of Sneaking; Elixir Of Vision |
| 15 | spell immunity | 7 | Magic Circle Against Chaos; Magic Circle Against Evil; Magic Circle Against Good; Magic Circle Against Law |
| 16 | temporary hit points | 7 | Divine Power; False Life; Virtue; sp-Desecrate Hit Undead |
| 17 | per-round effect | 6 | sp-Chill Metal; sp-Cloudkill-Damage; sp-Control Plants Entangle Pre; sp-Entangle Off |
| 18 | status: charmed | 6 | Charm Monster; Charm Person; Charm Person Or Animal; Control Undead |
| 19 | concentration duration | 5 | Animal Trance; Calm Emotions; sp-Animal Trance; sp-Calm Emotions |
| 20 | damage type magic | 5 | Blight; Chaos Hammer; Holy Smite; Orders Wrath |
| 21 | script loop | 5 | Fire Storm; Frozen Breath; Goodberry; Ice Breath Weapon |
| 22 | touch attack with a saving throw | 5 | Inflict Critical Wounds; Inflict Light Wounds; Inflict Moderate Wounds; Inflict Serious Wounds |
| 23 | area healing of allies | 4 | Healing Circle; Mass Cure Critical Wounds; Mass Cure Moderate Wounds; Mass Cure Serious Wounds |
| 24 | damage on add | 4 | sp-Harm; sp-Ice Storm Hit; sp-Magic Missile; sp-Repel Vermin Hit |
| 25 | held touch charge | 4 | Shocking Grasp; sp-Hold Touch Spell; sp-Magic Circle Inward; sp-Shocking Grasp |
| 26 | applies outside combat only | 3 | Glibness; Wall Of Fire; sp-Glibness |
| 27 | bonus of zero | 3 | Eyebite; sp-Endurance; sp-Owls Wisdom |
| 28 | healing outside the spell damage system | 3 | Greater Vigor; Lesser Vigor; Vigor |
| 29 | item condition | 3 | sp-Greater Magic Weapon; sp-Keen Edge; sp-Magic Weapon |
| 30 | skipped for some ability queries | 3 | Eagles Splendor; Mass Eagles Splendor; sp-Eagles Splendor |
| 31 | spell resistance modifier | 3 | Spell Resistance; sp-Protection From Magic; sp-Spell Resistance |
| 32 | status: fleeing | 3 | sp-Emotion Fear; sp-Emotion Friendship; sp-Emotion Hate |
| 33 | unmapped skill callback | 3 | Find Traps; sp-Control Plants Tracking; sp-Find Traps |
| 34 | bonus spent on one attack | 2 | True Strike; sp-True Strike |
| 35 | casting time 1 minute | 2 | Break Enchantment; Raise Dead |
| 36 | casting time 10 minute | 2 | Clairaudience Clairvoyance; Heroes Feast |
| 37 | dispatcher ReflexThrow | 2 | Fire Shield; sp-Fire Shield |
| 38 | fog concealment as a condition (the engine's fog is a cloud zone) | 2 | sp-Fog Cloud Hit; sp-Obscuring Mist Hit |
| 39 | miss chance against ranged attacks only | 2 | Entropic Shield; sp-Entropic Shield |
| 40 | signal handler | 2 | Sanctuary; sp-Sanctuary |
| 41 | size change | 2 | Righteous Might; sp-Righteous Might |
| 42 | summon | 2 | Summon Monster IV; sp-Animate Dead |
| 43 | area template ray | 1 | Lightning Bolt |
| 44 | attack roll with an area | 1 | Polar Ray |
| 45 | branch-dependent value | 1 | Sunburst |
| 46 | buff duration not traced | 1 | Mass Heal |
| 47 | casting time 3 round | 1 | Restoration |
| 48 | condition argument missing | 1 | sp-Magic Vestment |
| 49 | creature type condition | 1 | Bolt Of Glory |
| 50 | dice count | 1 | Avasculate |
| 51 | dice not traced | 1 | Searing Light |
| 52 | multiple damage effects | 1 | Inflict Minor Wounds |
| 53 | script-side roll | 1 | sp-Potion of charisma |
| 54 | several effects under a creature type branch | 1 | Reduce Animal |
| 55 | spell resistance on a melee touch attack | 1 | Magic Stone |
| 56 | untyped damage | 1 | Horrid Wilting |

Parts left out of partial conversions (each entry counted once per part, listed in its receipt's `omitted`):

| Rank | Omitted part | Entries | Examples |
|---:|---|---:|---|
| 1 | unmapped bonus callback | 13 | sp-Animal Growth; sp-Chaos Hammer; sp-Control Plants Entangle; sp-Entangle On |
| 2 | suppressed by Calm Emotions: not modelled | 11 | Aid; Greater Heroism; Heroism; sp-Aid |
| 3 | creature initiative set just after the caster's (SummonMonsterBase.cs:47); the engine's creature arrives at the start of the caster's next turn | 10 | Summon Monster I; Summon Natures Ally I; Summon Natures Ally II; Summon Natures Ally III |
| 4 | creature type branches not joined | 9 | Circle Of Doom; Cure Critical Wounds; Cure Light Wounds; Cure Minor Wounds |
| 5 | undead branch | 9 | Circle Of Doom; Cure Critical Wounds; Cure Light Wounds; Cure Minor Wounds |
| 6 | fear saves only | 6 | Aid; sp-Aid; sp-Bane; sp-Bless |
| 7 | speed modifier | 6 | sp-Control Plants Entangle; sp-Entangle On; sp-Haste; sp-Potion of Haste |
| 8 | action limit | 5 | sp-Chaos Hammer; sp-Control Plants Entangle; sp-Entangle On; sp-Slow |
| 9 | persistent area | 5 | sp-Control Plants Entangle; sp-Entangle On; sp-Ghoul Touch Stench Hit; sp-Mind Fog Hit |
| 10 | signal handler | 5 | Aid; sp-Aid; sp-Control Plants Entangle; sp-Death Knell |
| 11 | status query | 5 | sp-Cause Fear; sp-Control Plants Entangle; sp-Entangle On; sp-Fear |
| 12 | temporary hit points | 5 | Aid; Greater Heroism; sp-Aid; sp-Death Knell |
| 13 | dispatcher GetAttackDice | 4 | sp-Animal Growth; sp-Enlarge; sp-Reduce; sp-Reduce Animal |
| 14 | size change | 4 | sp-Animal Growth; sp-Enlarge; sp-Reduce; sp-Reduce Animal |
| 15 | ability score modifier | 3 | Tree Shape; sp-Animal Growth; sp-Tree Shape |
| 16 | concentration duration | 3 | Tree Shape; sp-Rage; sp-Tree Shape |
| 17 | damage reduction or absorption | 2 | sp-Animal Growth; sp-Solid Fog Hit |
| 18 | extra attack | 2 | sp-Haste; sp-Potion of Haste |
| 19 | outdoor arm | 2 | Call Lightning; Call Lightning Storm |
| 20 | spell immunity | 2 | Greater Heroism; sp-Greater Heroism |
| 21 | status: fleeing | 2 | sp-Emotion Despair; sp-Emotion Hope |
| 22 | dispatcher BaseCasterLevelMod | 1 | sp-Death Knell |
| 23 | fog concealment as a condition (the engine's fog is a cloud zone) | 1 | sp-Solid Fog Hit |
| 24 | rider condition sp-Call Lightning | 1 | Call Lightning |
| 25 | rider condition sp-Call Lightning Storm | 1 | Call Lightning Storm |
| 26 | rider condition sp-Shout | 1 | Shout |
| 27 | rider condition sp-Sound Burst | 1 | Sound Burst |
| 28 | unless the bearer has Freedom of Movement | 1 | sp-Slow |

| Source gap | Entries |
|---|---:|
| no rules metadata | 37 |
| no combat handler | 34 |
| no effect in the spell script | 22 |
| joined rules record lists no components | 7 |
| no script supplies the condition arguments | 1 |

Spell scripts joined by name to a D35E rules record: 302 of 397; 95 have none.

Cross-check with the D35E conversion and scripts/combat_spells (caster levels 3, 9, 17):

- Burning Hands: OpenTemple's NPC branch sweeps a 150 degree arc, wider than a 90 degree cone
- Magic Missile CL3: D35E refuses (source: delivery only in description); OpenTemple converts
- Magic Missile CL9: D35E refuses (source: delivery only in description); OpenTemple converts
- Magic Missile CL17: D35E refuses (source: delivery only in description); OpenTemple converts

Converted conditions: sp-Barkskin, sp-Blur, sp-Bulls Strength, sp-Cats Grace, sp-Displacement, sp-Divine Favor, sp-Doom, sp-Flare, sp-Foxs Cunning, sp-Mage Armor, sp-Potion of Enlarge, sp-Potion of glibness, sp-Potion of hiding, sp-Potion of sneaking, sp-Resistance, sp-Shield, sp-Shield of Faith.

Partial conditions: sp-Aid, sp-Animal Growth, sp-Bane, sp-Bless, sp-Cause Fear, sp-Chaos Hammer, sp-Control Plants Entangle, sp-Death Knell, sp-Emotion Despair, sp-Emotion Hope, sp-Enlarge, sp-Entangle On, sp-Fear, sp-Ghoul Touch Stench Hit, sp-Greater Heroism, sp-Haste, sp-Heroism, sp-Magic Stone, sp-Mind Fog Hit, sp-Potion of Haste, sp-Potion of heroism, sp-Potion of super-heroism, sp-Rage, sp-Reduce, sp-Reduce Animal, sp-Slow, sp-Solid Fog Hit, sp-Tree Shape, sp-Unholy Blight.

Converted spells: Acid Splash, Barkskin, Blur, Bulls Strength, Burning Hands, Cats Grace, Cone Of Cold, Delayed Blast Fireball, Displacement, Disrupt Undead, Divine Favor, Endurance, Fireball, Foxs Cunning, Mage Armor, Magic Missile, Owls Wisdom, Ray Of Frost, Resistance, Shield, Shield Of Faith.

Partial spells: Aid, Call Lightning, Call Lightning Storm, Circle Of Doom, Cure Critical Wounds, Cure Light Wounds, Cure Minor Wounds, Cure Moderate Wounds, Cure Serious Wounds, Greater Heroism, Heroism, Mass Inflict Critical Wounds, Mass Inflict Moderate Wounds, Mass Inflict Serious Wounds, Shout, Sound Burst, Summon Monster I, Summon Natures Ally I, Summon Natures Ally II, Summon Natures Ally III, Summon Natures Ally IV, Summon Natures Ally IX, Summon Natures Ally V, Summon Natures Ally VI, Summon Natures Ally VII, Summon Natures Ally VIII, Tree Shape.
<!-- end generated -->
