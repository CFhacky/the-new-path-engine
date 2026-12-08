# Combat log and replayable trace

The live resolver's combat feedback is an acceptance requirement, approved by the project owner on 7 December 2026. `scripts/combat_log.py` records one execution once and renders two views of it:

1. **Readable combat log (Markdown).** Each action gets one short line. The line opens to a breakdown of the dice and their tape positions, to-hit modifiers and the AC threshold, the GURPS active defense, damage after DR and multipliers, Fury, reaction windows, costs, the choices that were legal or refused, and every state change. A rejected declaration also gets a line. Its breakdown shows the dice it drew and the pools it touched in the discarded copy, and confirms that the committed state did not change.
2. **Structured trace (JSON, `new-path-combat-trace/2`).** This holds the opening-state digest, the retained dice tape and every attempt in order. A rejected attempt keeps its reason, its dice and its discarded records. An accepted turn keeps one record per event, each with its tape cursor, its dice, its payload and its state changes. The trace also holds the final-state digest.

`replay` restarts from the opening state with the recorded dice as a retained tape (`state["tape"]`, `kernel_bridge.draw`), re-declares every attempt and compares the records in order. The first difference is reported with its attempt, event number, path and dice cursor. If a replayed turn fails partway, its records before the failure are compared first, so the report names the event whose outcome changed and not only the later tape mismatch. A rejected attempt replays on a copy against its own recorded dice. It must reproduce the same reason and must leave the committed state and cursor unchanged. Unused dice at the end are a divergence (`finish_tape`).

**Executable fingerprint and provenance.** `initial_sha256` and `final_sha256` hash the canonical JSON of the compiled state that the resolver runs on. They leave out the retained tape, the cursor and each sheet's raw input-file metadata (`inputs`, `catalog_inputs`, `overlay_input`, `layout_input`). Those raw SHA-256s cover file bytes, so the same sheet checked out with LF or CRLF line endings hashes differently. They stay in the trace's `provenance` block. Replay reports `raw_inputs_differ` when they change, but that is not a divergence. A real change to a compiled stat or rule still changes the fingerprint ([`tests/test_hybrid_dodge.py`](../tests/test_hybrid_dodge.py), `Fingerprint`). Format 2 replaced format 1, whose fingerprint included the raw hashes and made the interrupt sample diverge at cursor 0 on Linux CI.

The recorder runs on top of `event_trace.capture()`, so ordinary runs are unchanged. The live dice policy is preserved: a fight rolls from its seed or from a fresh `secrets` seed (`combat_log.live_seed`). The rolled faces are then the retained record. Replay never consults the seed.

## Sample and verification

[`combat_log/pit-5001.md`](combat_log/pit-5001.md) is the readable log for six turns of the measured, adaptive Arik and Rilvyr pit, seed 5001. [`combat_log/pit-5001.trace.json`](combat_log/pit-5001.trace.json) is the matching trace. The sample covers:

- **Attacks.** Hits, misses, a confirmed hit with damage after DR, and the Wall of Blades AC replacement on an attack roll.
- **Active defenses.** GURPS Dodge and Parry against hits, with retained 3d6 faces and the prior-parry penalty.
- **A reaction that spends a pool.** Arik's narrow response when hurt spends `return 1`. Rilvyr's Pearl of Black Doubt fires on each miss.
- **State changes.** Hit points, pools, modifiers with their expiry, spent abilities and reaction counts.
- **Two rejected declarations before Arik's first turn.** `{"main": "Rend"}` is refused for "holding target" before anything happens. `{"form": "storm", "main": "Rend"}` changes form first, which draws five dice and spends 9 HP, a soul and a call in the discarded copy, and is then refused for the same reason. Neither consumes a die from the tape: the cursor stays at 0. The accepted turn that follows starts at the same cursor, and the committed state is unchanged.

Verify:

```
python scripts/combat_log.py verify migration/combat_log/pit-5001.trace.json
```

The command rebuilds the opening state from the recorded setup, checks its digest, replays all 128 records against the 74 retained dice, and prints `{"diverged": false, "events": 128, "cursor": 74}`. To regenerate the committed files, run `python scripts/combat_log.py sample --python`. Both commands run on the kernel turn by default and fail closed without a kernel executable; `--python` replays or records on the Python roster resolver instead. The committed samples are the Python rollback's output. Without `--python` the kernel writes the same `.md` logs (apart from the verify command's path) and traces that equal the committed ones as data, but some trace mappings come out in the kernel's key order, so the committed `.trace.json` files are regenerated with `--python`.

[`combat_log/interrupt-7.md`](combat_log/interrupt-7.md) is a second sample, built from the independent control sheets. The hobgoblin readies its longsword against Magic Missile. The evoker's first declaration, a 60 ft move, is rejected. The evoker then takes a five-foot step and casts, the readied attack hits for 7, and the evoker's Concentration of 11 against DC 18 loses the spell. On the evoker's next turn Ray of Frost is rejected ("hybrid Dodge unresolved for Hobgoblin Warrior") instead of being resolved against an invented Dodge of 0, and the evoker swings its quarterstaff. Verify with `python scripts/combat_log.py verify migration/combat_log/interrupt-7.trace.json`.

[`combat_log/passing-0.md`](combat_log/passing-0.md) is a third sample. The hobgoblin readies against movement, and the evoker's straight move passes within 5 ft without ending there. The Ready fires at [7, 4, 0]. Verify with `python scripts/combat_log.py verify migration/combat_log/passing-0.trace.json`.

Two findings came from reading the logs, both in [CONTROL_FIXTURES.md](CONTROL_FIXTURES.md#spell-interruption-retsu-round-seven-mechanic-on-independent-sheets). First, converted sheets had no Dodge, and the resolver silently used 0; that Dodge is now tracked as unresolved, see [hybrid Dodge](CONTROL_FIXTURES.md#hybrid-dodge-basis). Second, flat-footedness is a declaration.

Tests ([`tests/test_combat_log.py`](../tests/test_combat_log.py)) check the following:

- The sample's contents and the rejection accounting.
- Every die appears exactly once, in tape order, in both the trace and the Markdown.
- A fresh live seed replays from its own dice.
- A changed die is reported at its own event and cursor.
- A changed rule is reported at the first event whose outcome differs.
- A surplus die and a changed rejected attempt both diverge.
- The committed sample still replays and still renders byte for byte.

## Retsu segment

`combat_log.retsu(journal)` records the scripted Retsu playback (`examples/roster/rehearsal.py`) from the private rehearsal journal. The journal's raw dice are the tape, so this is a recorded playback, not a live fight. Verified locally on 7 December 2026 with the journal at vault commit 2ec811b9:

- Twenty turns and 112 records replay against all 230 retained dice and end at the journal endpoint (Retsu −2 HP).
- A changed face at tape position 100 is reported in attempt 14, where the journal's own receipt check fails at cursor 107.

The segment covers Ready interrupts, movement and regeneration. The log and trace contain private campaign text, so they are not committed. Set `NEW_PATH_RETSU_JOURNAL` to the journal path to run the `Retsu` test, which is skipped otherwise. The dragon frozen checkout (5ecbbed) is not available locally, so no dragon segment has been recorded.

## Reference conventions

- **Temple+ roll history.** Temple+ (`TemplePlus/history.h`) declares typed roll-history entries: attack, damage, skill, saving throw, miscellaneous check, percent chance, opposed check and miscellaneous bonus. Each entry carries its roll result, its DC or defender roll and its bonus lists, and is addressed by a history ID from the UI line. The log follows the same split: a short line, with the itemized breakdown behind it. Only the header was read; the entry fields in `history.cpp` were not checked.
- **IESDP EFF v2 effect records.** These separate opcode, target type, parameters, timing mode, duration, dice count and size, and saving-throw type and bonus (https://gibberlings3.github.io/iesdp/file_formats/ie_formats/eff_v2.htm). In the trace, an effect record stays separate from the state change it causes. Modifiers are rendered with their `until` and `expiry` timing, so a reusable effect can be audited apart from the ability that applied it.
- **GemRB.** GemRB's message-window strings for attack-roll feedback were not located in the source read so far. No format is copied from them.

The hybrid rules, translations and dice policy are this project's own. The references shape only the presentation and the record layout.
