# Arik encounter regression report

These are isolated historical rehearsals. Keep each dated sheet, adjudication and resource balance separate from campaign play and the pit trials.

| Encounter | Coverage | Outcome |
|---|---|---|
| Independent Retsu | Inherited opening, rounds 3–9 on the live scheduler. All 230 faces, 34 strikes, seven checks or saves and one other roll matched. | Arik and Aspect share 270 HP. Retsu reaches −2. Bankai ends. Her subsequent fate is unresolved. |
| Corrected Bankai | Inherited opening through round 36. Continuous HP reconstruction, 300 strikes, 12 checks or saves and five other rolls. All 1,005 faces matched, including 20 in the recovered receipt. | Arik 157/270. Retsu −23/295. |
| F002 | Five rounds, 371 dice, 18 shared strikes. Complete serialized result matches. | Arik 168/196 at combat end and 183 after recovery. Adult force dragon −16/877. |
| Intervention 003 | Thirteen rounds, 382 dice, 289 events, 18 shared strikes. Complete serialized result matches. | Arauthator arrives in seven and escapes at 313 HP. Adult force dragon −12. Arik 196/196. |

## What the replay establishes

In the independent rehearsal, the Aspect’s round-three receipt and Arik’s round-seven interrupt use live Ready. Retsu heals to 216 before casting. She parries Narrow and finishes her cast. Arik has no second ordinary turn in seven. He acts first in eight. Retsu returns to 295 after healing. In nine Arik’s third strike deals 94 plus 10 Fury. He withholds the fourth. Bankai restores 20, bringing her to 211. The Aspect’s ordinary volley takes her to 149, 51 and −2. The script preserves the recorded decision to allow Retsu to continue after the neck injury. Current critical suppression rules could change a fresh fight.

The scenario supplies declared statistics, decisions and scripted bundles. It groups post-turn Sovereign strikes with preceding actions, uses explicit healing and treats the handoff as a timing event. The neutral carrier cards dispatch historical bundles through the scenario override. They are unsuitable for fresh simulations. No automatic search, inventory transfer, spell planning or independent judgment is inferred. Retsu knows another body exists but lacks a location. Active searching remains unexplored.

The separate Bankai reconstruction inserts the recovered round-31 receipt in logical order. It checks incoming HP at each strike, applies recalculated damage, Fury, Overflow and scheduled healing, and compares reported HP checkpoints. Its positions, available abilities, timing and automatic rulings remain inherited. Neither journal rerolls the inherited opening. Across both journals 131 automatic declarations remain supplied. The journal verifier compares attack and confirmation outcomes, defense success, damage, Fury, reported strike HP and location/severity dice where present. It does not reproduce every descriptive field.

Both dragon runs substitute New Path strike resolution inside the original scenario controllers. Their source manifests, dice and full result comparisons remain enabled. Historical defense bounds, reduced Dodge and deferred injury belong to that adapter. The frozen scenarios still control flight paths, terrain, spells, knowledge, policy, injury timing and victory. A standalone generic roster cannot yet reproduce either dragon scenario unaided.

## Fresh runs without the historical controllers

`migration/encounter_repro.py` plays the Retsu encounter from its archived round-three entry with no plan, bundle or decision from the archive: Arik's compiled bound card against Retsu's own sheet (`examples/characters/retsu.json`, Key 2 from her NPC page; values the page marks pending are used as written), both adaptive, on the shared roster. Its `OMITTED` list names what the fresh run lacks (the Aspect and its volley, Arik's 270-HP operation sheet, Air Walk, Spiritual Weapon, flight). On seeds 5000–5023 (8 December 2026):

| Measure against the archive | Fresh runs |
|---|---|
| Retsu defeated (archive: yes, −2) | 24/24 (95% 0.86–1.00) |
| Arik untouched (archive: 270/270) | 20/24 (0.64–0.93) |
| Retsu heals once (archive: one heal) | 0/24 (0.00–0.14): her policy holds the heal until a quarter of her maximum, and Arik takes her from above it to below 0 in one turn |
| Ends within the archived seven rounds | 24/24, in 2–4 rounds |

On the archived dice (private journal, `NEW_PATH_RETSU_JOURNAL`) the fresh run diverges at once: it uses 1 of the 230 retained faces before it asks for a die the archive did not roll. The kernel turn plays the same fresh bouts.

`migration/encounter_repro.py force_dragon` plays the F002 situation (fresh resources, 140 ft apart) with Arik's compiled measured card against the published adult force dragon (`examples/characters/force-dragon.json`, SRD 3.5 epic, with the archived translation's Parry 17 and Dodge 13). It has its full natural routine and one breath (the 1d4-round recharge is not modelled, so it breathes at most once, first in sheet order); every spell the archived dragon cast (time stop, haste, mirror image, true seeing, spell turning, forcecage) and its flight are omitted (`DRAGON_OMITTED`). On seeds 5000–5023 Arik never wins (0/24, 0.00–0.14; archive: Arik in five rounds at 168/196, dragon −16/877). Against AC 64 and DR 15 his measured card deals 14–35 damage before the dragon kills him in 5–10 rounds; the archived Arik fought with Storm Form, Tempest and the adapter's defense bounds. The archived dragon dice stay in the frozen vault run, so only outcomes are compared. The kernel turn plays the same fresh bouts.

`migration/encounter_repro.py intervention` adds Arauthator (`examples/characters/arauthator.json`, the archived test reconstruction, labelled not canonical) entering 360 ft off in the archived arrival round seven. Each of the three fights for itself; the driver only closes each on its nearest visible enemy. On seeds 5000–5023 the force dragon wins every run in 13–21 rounds: it never falls (0/24; archive: −12), Arik is never untouched (0/24; archive: 196/196), and Arauthator fights and falls every time instead of escaping (escapes 0/24; archive: escaped at 313). The archived withdrawal and knowledge rules were the controller's, which the fresh run does not have. The kernel turn plays the same three-way bouts. [Tests](tests/test_encounter_repro.py)

## Reproduce

Use a trusted campaign-development-vault checkout at 5ecbbed07391500404e23cf183e9ea1e8152489f for dragons. These commands execute that checkout’s Python. Obtain the two journals from [the retrospective project](https://github.com/CFhacky/campaign-development-vault/tree/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor). Preserve original bytes. Run each command from the engine root using Python 3.12. Substitute local paths.

    python -m unittest discover -s tests
    python scripts/replay_journal.py reviews/AGENT_REHEARSAL_RAW_2026-09-08.jsonl
    python examples/roster/rehearsal.py reviews/AGENT_REHEARSAL_RAW_2026-09-08.jsonl
    python scripts/replay_journal.py ARIK_RETSU_BANKAI_JOURNAL_2026-09-07.jsonl.gz.b64
    python examples/roster/bankai.py ARIK_RETSU_BANKAI_JOURNAL_2026-09-07.jsonl.gz.b64
    python scripts/replay_dragon.py ../historical-vault/projects/in-progress/arik-force-dragon
    python scripts/replay_dragon.py ../historical-vault/projects/in-progress/arik-force-dragon/intervention

The external journals and frozen checkout are separate dependencies. Unit tests run without them. The next portability work is to move scenario state and automatic rulings into reusable abilities, beginning with spell interruption, movement triggers and independent sensing. All three now run on the independent control sheets ([controls](migration/CONTROL_FIXTURES.md)). The historical Retsu sensing is still unresolved, so the rehearsal keeps its declared knowledge.

## Run all four checks

From a trusted checkout, build the native scheduler and supply the two journal files, frozen dragon directory and kernel executable in that order.

    cargo build --locked --manifest-path native/Cargo.toml
    python migration/check_histories.py "$RETSU" "$BANKAI" "$DRAGONS" native/target/debug/new-path-kernel

Both journals are under the retrospective project's reviews directory. Keep the frozen vault layout intact, including the System Translator scripts and the Malenia data directory. Dragon controllers execute Python from that checkout. Use only trusted inputs.

The command runs every case even after a failure, emits aggregate results and exits nonzero if any child fails or expected counts change. Run the individual commands above privately for diagnostics. Keep local divergence files private.

Verified against the pinned histories after PR 63. Independent Retsu matched 230 faces and 132 scheduler checkpoints. Bankai reconstructed 1,005 faces. F002 matched five rounds and 371 faces. Intervention matched thirteen rounds and 382 faces. Both dragon controllers verified their stored results with 18 shared strikes each. Only independent Retsu compares schedulers. Scripted decisions remain historical inputs.
