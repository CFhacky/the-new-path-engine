# Encounter handoff, reports and journal

`scripts/encounter_handoff.py` carries one encounter's committed result into the next encounter. It builds on the [combat log](COMBAT_LOG.md) traces and the [resource reset](RESOURCE_RESETS.md) boundary; it adds no rules.

## Handoff record

`committed(trace)` rebuilds the opening state from the trace's setup, checks that `combat_log.replay` finds no divergence, and re-declares the accepted attempts to rebuild the final state. That state must match the trace's `final_sha256`. `export` then writes a `new-path-encounter-handoff/1` record for each actor:

- **Injuries:** HP, maximum HP, nonlethal damage, crippled locations and anatomy flags. Turn counters, stances and pending critical windows belong to the encounter and are not carried.
- **Resources:** daily, manual and unresolved pools go through `resource_state.export`, so pool definitions and source receipts are checked when the record is loaded. Round, turn and encounter pools are reported as spent but not carried. The next encounter starts them at their maximum.
- **Equipment:** items left on the field come from `state["dropped"]`, with their squares.
- **Open effects:** statuses and timed modifiers still running at the close. Modifiers that last until the encounter ends are not open.
- **Source:** trace format, setup, opening and final digests, dice, turns, refused declarations and winner.

Between-encounter healing requires an explicit GM intervention. [RESOURCE_RESETS](RESOURCE_RESETS.md) sets the authority boundary for elapsed time.

## GM interventions and progression

`intervene` appends an entry labelled `authority: gm` with the GM's name and a reason. The kinds are:

- `adjust`: HP, nonlethal, crippled or fatigue.
- `award`: progression. It needs an amount and a source. Awards also go into `progression`.
- `recover` or `lose`: a left-behind item.
- `expire` or `keep`: an open effect, including a summoned creature (`summoned`).
- `rest`: elapsed rest. It needs the hours and the character level, plus `bed` for complete bed rest. HP and nonlethal damage heal by `character_state.natural_healing` and `nonlethal_recovery`. These are the PH 146 rule that `character_state.py rest` already used: 1 HP per level per 8 hours, doubled for bed rest, and 1 nonlethal per level per hour. Daily and manual pools refill only when the GM names them in `restore`, so the GM is the elapsed-time owner. Nothing refills because a clock passed.
- `restore`: a GM records a completed repair or recharge of a manual `pool` with a `source`. The operation refills only that pool and applies no rest or healing.
- `ruling`: a decision with no state change.

For source-qualified Autosanguine, pass `system="GURPS"` to the `rest`
intervention with whole elapsed `hours`, `viable=True`, and a `source`
for the interval and confirmed survival. The B80 Slow Regeneration rate
restores 1 ordinary HP per 12 hours. A partial interval travels with the
matched trait in the handoff and appears in the report. Reaching full
health clears excess credit. The GURPS mode leaves nonlethal damage,
critical injury, fatigue, and resource pools as recorded. Ordinary GURPS
healing and the Rapid Healing HT bonus have their own resolution.

Interventions never edit the committed result. `resolved` applies them to a copy, and the report shows both. The engine never computes XP or other awards.

## Loading the next encounter

`load(record, state, authority=..., same_field=False)` places the resolved record on a fresh `roster.start` state with the same actor IDs and sheets. It refuses the load in these cases:

- a different sheet, or a changed pool definition;
- an open effect with no `expire` or `keep` ruling;
- a left-behind item when the next encounter is on a new field, unless the GM has ruled `recover` or `lose`. On the same field the item stays on its square and must be retrieved;
- a lost item that is still on the sheet;
- a summoned creature the GM let expire that still appears in the next encounter.

A translated force field uses a one-unit manual pool. Overload exhausts it in
the encounter. The next encounter opens without that field or its linked
modifiers. A sourced GM `restore` reinstates the effect by restoring that pool.
The handoff records the completed repair and applies its result. The GM
resolves the repair task and any check before recording the intervention.

## Character sheets

`apply_to_sheet(record, actor, sheet)` applies one actor's resolved result to a `character_state.py` sheet on a copy. It sets current HP, nonlethal damage and crippled locations, and adds awards: `CP` go to the CP ledger, other units to an `xp` ledger. Each ledger line names the encounter, the source and the GM. A sheet without an `authority` field is a campaign sheet, which only an actual-play record can change, and each record applies once per sheet. The returned sheet is for the GM to save; the module never writes a sheet itself.

## Report and journal

`report` and `journal` render the same committed events: `combat_log.actions` over the trace. Both cite the same events fingerprint. The report has the committed result table, GM interventions, the result after interventions, progression and every action. The journal groups the same action lines by round and closes with the aftermath and the GM's notes. [`migration/handoff/`](handoff/) holds generated samples for `duel-0` and `opportunity-7`:

```
python scripts/encounter_handoff.py sample
python scripts/encounter_handoff.py export migration/combat_log/duel-0.trace.json
```

Both commands replay the trace on the kernel turn by default, on one kernel process, and fail closed without a kernel executable before writing anything; `--python` replays it on the Python roster resolver instead. Both give the same files.

The sample interventions are labelled `fixture GM` and the award names itself as a demonstration. The control fixtures set HP above the sheet maximum (60 of 12 or 6), so the samples show `HP 43/12`. That is a fixture override, not a conversion.

## Authority

Records carry `authority`: `simulation`, `replay` or `actual-play`. `canon` is always `false`, and `canon_owner` is `Notion`.

- A record of one authority can't open an encounter of another, so simulation output can't seed actual play.
- `save` refuses `mirrors/notion/` and the vault path. It refuses an actual-play record anywhere inside the repository: that is mutable session state, and it belongs in Notion.
- The report and journal open with an authority banner. A simulation record says "do not enter it in Notion". An actual-play record says it is proposed for the GM to record in Notion, and is not canon until then.
- The module has no Notion client and writes nowhere but the path it is given.

This matches the kernel's own scopes: the native kernel accepts only `simulation` and `replay` requests.

## Evidence (7 December 2026)

`tests/test_encounter_handoff.py` uses the seven committed `migration/combat_log` traces and the control fixtures:

- Every control trace exports, and its record loads onto a fresh opening.
- **opportunity-7:** the Evoker spent three daily `slot1` slots. In the next encounter Magic Missile is refused for insufficient resources; the same opening without the handoff can cast.
- **duel-0:** H2's crippled leg and −1 HP carry.
- **duel-wounds-0:** H2's 22 nonlethal damage carries, so the next encounter opens already over. H1's round pool `grit` is reported as spent and restored to full.
- **pit-5001:** open haste and pearl modifiers block the load until each is ruled on. A kept modifier replaces the opening's copy of the same group.
- **Pit fight with Weapon Disarm (seed 1):** Arik's dropped Narrow Measure stays on its square on the same field and must be retrieved. On a new field it needs a ruling; once lost, the sheet must drop it.
- **Kernel replay:** a following encounter recorded from a loaded opening replays on the Rust kernel without divergence, for opportunity-7 and interrupt-7.
- **Rest:** eight hours at level 1 take H2 from 22 to 14 nonlethal, so the next duel no longer opens over. A night's rest that names `slot1` lets the Evoker cast Magic Missile again; without that ruling, the slots stay spent.
- **Summons:** a recorded Summon Monster I encounter (control fixtures, seed 4) marks the dire rat as `summoned`. Kept, it carries; expired, it may not appear in the next encounter.
- **Sheets:** an actual-play record (a labelled test record) sets HP, nonlethal and the crippled leg on a campaign sheet, and adds CP and XP once. A simulation record is refused for a campaign sheet.
- **Report and journal:** for every control trace both cite the same events fingerprint and contain every action line. The committed samples match regeneration.

## Real-session export (8 December 2026)

The private Retsu rehearsal journal of 8 September 2026 was located outside any Git repository. Its SHA-256 is `295cfe6c…d3c3`, which matches the pin in `examples/roster/rehearsal.py`. With `NEW_PATH_RETSU_JOURNAL` pointing at it, the journal-gated tests pass:

- `test_encounter_handoff.PrivateReplay`;
- `test_combat_log.Retsu`;
- the Retsu cases in `test_sensing`, with one unrelated skip: the saved SRD page.

The archived playback was exported with authority `replay`:

- **Replay:** the trace replays with no divergence. It has 112 events, 20 turns, no refused declarations, 230 retained dice and 3 actors. At the close it has no open effects, left-behind items or summons.
- **Saved outside Git:** the record, report and journal were written outside the repository. Writing the record inside it was refused ("replay records stay out of the repository").
- **Authority checks:** the record loads into a `replay` encounter with every HP carried. A `simulation` encounter refuses it, and so does a campaign `character_state` sheet.
- **Fingerprints:**
  - record SHA-256: `18acaff911acc91b84b89b2b0fd60858382a4bdafc4f3a781d474bad9e90a510`;
  - events: `7d2584ed201cdcb0bcccbcf1e635cfe063a245e4e37a53f816dec8fa8a9f0c65`;
  - opening state: `c5f484deb563…`;
  - final state: `1e4240198ae3…`.

No journal text, record, report or journal entry from it is in Git. Only these hashes and counts are.

The archived journal is a scripted playback of recorded dice, so the export is labelled `replay`, not `actual-play`. An `actual-play` record is produced the same way from a live table's trace. Its path is covered by the labelled test records above.
