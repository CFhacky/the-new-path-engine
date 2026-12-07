# Phase 4 Death Throes

## Ratified default binding (7 December 2026)

Owner ruling ("1 as suggested", [GM_RULINGS_REQUIRED.md](GM_RULINGS_REQUIRED.md#death-throes-scene-terms-7-december-2026)): every creature in the 30-foot burst that passes the presence, plane, distance and path checks, allies included and Arik excluded, makes a Reflex save against DC 10 + half Arik's Hit Dice + his Con modifier. A success halves the damage, with Evasion and Improved Evasion, and the odd point goes to fire.

    dict(save="ref", dc=10 + HD // 2 + (Con - 10) // 2, targets="burst", success="half", odd_to="fire")

The measured card has HD 20 (monk 11, rogue 7, warlock 2) and Con 16, so DC 23; the bound card's Con 22 gives DC 26. Both values come from the dated sheet fixture, which carries no separate receipt for them. `pit.ratified_death_throes` computes the binding, the pit binds it by default, and the roster resolves `targets: "burst"` as every actor except the source, in actor order. The kernel resolves the trigger the same way (`tests/test_native_pit.py`, `test_death_throes_replays`).

The measured regression below, with every 7 December ruling applied, returned Arik 221 and Rilvyr 29 with no pending bouts. Death Throes fired in 49 bouts, Immortal Essence in 93. `--omit-death-throes` restores the earlier omission for comparison: Arik 201 and 49 pending. The sections below are the history before the ruling.

Arik's dated level-20 sheet marks Death Throes live and establishes the complete automatic core: it triggers when he reaches 0 HP, uses a 30-foot burst, deals 10d6 split evenly between fire and negative energy, stabilizes him at 1 HP and can occur once per day. The base card records that as one shared 10d6 roll and a sourced daily pool. Immortal Essence resolves first, so its successful prevention leaves Arik above the Death Throes threshold.

The same source does not state a saving-throw category or DC. It says the GM sets the DC when it matters, and it does not identify a universal affected target set. The spatial resolver therefore requires a scene binding with save category, DC, explicit target IDs, `success` (half or negate) and `odd_to` (fire or negative). A missing or partial binding rejects the lethal resolution. Named targets are checked again at trigger time for presence, plane, 30-foot distance and clear burst path. Targets outside those conditions are recorded as excluded rather than silently replaced.

One save is rolled for each affected target and applies to both packets. Reflex bindings use the existing Evasion and Improved Evasion rules. Each damage packet still passes through the ordinary typed resistance, immunity, survival and hybrid-injury paths. The trigger spends its daily pool before resolving the burst and restores Arik to 1 HP before the packets. Its source receipt remains in the trigger event.

The controlled four-actor case proves the stated ordering, two affected targets, one out-of-range exclusion, one save per affected target, both typed packets, source receipt, stabilization and exhaustion after one use. Separate cases reject missing save authority and a partial binding. The existing non-spatial calibration and Arik–Rilvyr pit do not invent the absent values: they carry explicit omission reasons. In the measured adaptive-both pit regression on seeds 5000–5249, the outcome remains 164–86, Immortal Essence fires 125 times and the unresolved Death Throes binding is recorded as omitted in 86 bouts. These are unplayed engineering fixtures, not campaign events or a ruling on the missing save.

## Migration from the independent packet model

Recompile old sheets and rebuild saved scenes. Supply both new fields explicitly. The test choices have no campaign authority. The resolver stabilizes before reactions, rolls once, applies each save to the total, rounds halves down and assigns any remaining odd point to the declared type before resistances. Reflex evasion applies to half-on-success bindings. The event records the original roll and both choices. Old tapes with independent rolls need fresh recording.

Next, verify the missing scene declarations against a ruling before counting pit deaths as final. Independently audit the next unclassified sheet effect against its source. Retsu, dragon and native parity remain unverified by this change.

## Pit intake and outcome accounting

Run the measured regression from the repository root with a fresh private output directory.

    python examples/characters/pit.py "$OUT" --adaptive-v2 --seed 5000 --count 250 --cases measured:default:5

The default binds the ratified terms. Append `--omit-death-throes` to leave the trigger unresolved, as before the ruling. To test a different scene declaration, append `--death-throes "$PRIVATE_JSON"`. Pass the binding object directly with `save` (fort, ref or will), integer `dc`, `targets` (actor IDs), `success` (half or negate) and `odd_to` (fire or negative). This applies only to that run. The caller owns the authority of those inputs. A synthetic integration test exercises stabilization, the shared burst and the target receipt. It establishes no default; the ratified binding above is the default.

Use `outcomes_accounting_for_omissions` for mutually exclusive counts. Each record includes its scoped outcome and any omitted lethal triggers that actually arose. Legacy `results` preserves the original simulated winners and overlapping disarm subtotals for comparison. Keep outputs private.

Before the ruling, on 7 December the measured run returned 164 Arik outcomes and 86 pending lethal resolutions. Every apparent Rilvyr win reached the omitted trigger. This sample cannot establish a full-ability win rate. Other sheet gaps apply even to bouts without a lethal omission.

Across the same 250 tests Arik attempted 1,287 Dodges with 621 successes and 1,022 Parries with 904 successes. Of 2,247 Flurry attacks, 286 dealt damage. Stunning Fist was declared 1,476 times. Of those, 1,364 never triggered a save, 105 were saved and seven applied. The level-11 monk fixture does not qualify for level-15 Quivering Palm.
