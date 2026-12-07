# Encounter handoff, reports and journal

`scripts/encounter_handoff.py` carries one encounter's committed result into the next encounter. It builds on the [combat log](COMBAT_LOG.md) traces and the [resource reset](RESOURCE_RESETS.md) boundary; it adds no rules.

## Handoff record

`committed(trace)` rebuilds the opening state from the trace's setup, checks that `combat_log.replay` finds no divergence, and re-declares the accepted attempts to rebuild the final state. That state must match the trace's `final_sha256`. `export` then writes a `new-path-encounter-handoff/1` record for each actor:

- **Injuries:** HP, maximum HP, nonlethal damage, crippled locations and anatomy flags. Turn counters, stances and pending critical windows belong to the encounter and are not carried.
- **Resources:** daily, manual and unresolved pools go through `resource_state.export`, so pool definitions and source receipts are checked when the record is loaded. Round, turn and encounter pools are reported as spent but not carried. The next encounter starts them at their maximum.
- **Equipment:** items left on the field come from `state["dropped"]`, with their squares.
- **Open effects:** statuses and timed modifiers still running at the close. Modifiers that last until the encounter ends are not open.
- **Source:** trace format, setup, opening and final digests, dice, turns, refused declarations and winner.

The engine does not heal, rest or advance time between encounters. [RESOURCE_RESETS](RESOURCE_RESETS.md) keeps that rule until campaign state has an elapsed-time owner.

## GM interventions and progression

`intervene` appends an entry labelled `authority: gm` with the GM's name and a reason. The kinds are:

- `adjust`: HP, nonlethal, crippled or fatigue.
- `award`: progression. It needs an amount and a source. Awards also go into `progression`.
- `recover` or `lose`: a left-behind item.
- `expire` or `keep`: an open effect.
- `ruling`: a decision with no state change.

Interventions never edit the committed result. `resolved` applies them to a copy, and the report shows both. The engine never computes XP or other awards.

## Loading the next encounter

`load(record, state, authority=..., same_field=False)` places the resolved record on a fresh `roster.start` state with the same actor IDs and sheets. It refuses the load in these cases:

- a different sheet, or a changed pool definition;
- an open effect with no `expire` or `keep` ruling;
- a left-behind item when the next encounter is on a new field, unless the GM has ruled `recover` or `lose`. On the same field the item stays on its square and must be retrieved;
- a lost item that is still on the sheet.

## Report and journal

`report` and `journal` render the same committed events: `combat_log.actions` over the trace. Both cite the same events fingerprint. The report has the committed result table, GM interventions, the result after interventions, progression and every action. The journal groups the same action lines by round and closes with the aftermath and the GM's notes. [`migration/handoff/`](handoff/) holds generated samples for `duel-0` and `opportunity-7`:

```
python scripts/encounter_handoff.py sample
python scripts/encounter_handoff.py export migration/combat_log/duel-0.trace.json
```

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
- **Report and journal:** for every control trace both cite the same events fingerprint and contain every action line. The committed samples match regeneration.

## Still open

- The engine never awards progression and never applies it to a sheet. XP enters only as a sourced GM award, and the sheet owner applies it.
- No rest, natural healing or daily reset runs between encounters. That needs an elapsed-time owner in campaign state.
- No actual-play record has been exported from a real session. The Retsu journal playback is private and stays out of Git, so the actual-play path is tested only with labelled test records.
- Summoned actors are marked but not carried. Their duration across encounters is unruled.
- `character_state.py` campaign sheets do not read handoff records yet.
