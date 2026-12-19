# Referee playtests

Use a disposable copy of the whole project. The recorded outcomes are simulations. They grant no discoveries, injuries, money or authority in live play. All four runners use the [New Path engine at the tested revision](https://github.com/CFhacky/the-new-path-engine/tree/d525236db0ab51ff0bf6c4735bc87e06ff184c3d). Set `NEW_PATH_ROOT` to the absolute path of that checkout or use the Windows NewPathGM installation. Run with Python 3.13, assertions enabled, from the Demiurge project folder.

1. [Eight watches](../books/00-start.md) · 11 recorded paths, 88 turns including shared openings. Run `python -B playtests/watches/verify.py`. For a fresh game run `python -B playtests/watches/wolf.py`. The interactive text comes from the revised chapters.
2. [Dispatch and research](../books/09-agents.md) · Run `python -B playtests/dispatch/trial.py`. Check eight delegated powers, forty message cutoffs, recorded dice and the study complication. The referee chose subsequent recovery and witness actions.
3. [Expedition maps](../books/10-contacts.md) and [round ledger](Road_Ledger.md) · Run `python -B playtests/melee/verify.py`. This rewrites the four journey logs and 3,200 stress results. The earlier withdrawal comparison is retained as evidence.
4. [Crossings, rescue and divine combat](../books/11-crossfire.md) · Run `python -B playtests/crossfire/replay.py`. This reads the melee journey log directly and rewrites three results files. The 10,200 trials comprise 4,800 crossings, 400 stair encounters and 5,000 duels. Stream zero is a worked example. The numbered streams supply the statistics.
5. Compare the resulting records with Git. The proof files for the short game end at turn eight and include the entire preceding history. The separate grant generator requires a fresh output location. Run it only in a scratch directory with an empty proof folder.

The native hybrid resolver, the selected spell profiles and the limited 3.5 comparison use different procedures. Scripted tactics leave human choices, unrestricted spell use and post-battle rescue open. Keep the original seeds when comparing fixes. Use a separate branch for new outcomes.

## Rescue after a fall (Claude review, separate from the recorded runs)

- [rescue/rescue.py](rescue/rescue.py): replays the recorded crossings and plays out a rescue of every carrier who fell. Run `python -B playtests/rescue/rescue.py`.
- [rescue/summary.json](rescue/summary.json), [rescue/results_by_job.json](rescue/results_by_job.json), [rescue/results.json](rescue/results.json)

## Short campaign

- [watches/grant.py](watches/grant.py)
- [watches/proof/bad/08.json](watches/proof/bad/08.json)
- [watches/proof/chase/08.json](watches/proof/chase/08.json)
- [watches/proof/deserters/08.json](watches/proof/deserters/08.json)
- [watches/proof/first/08.json](watches/proof/first/08.json)
- [watches/proof/free/08.json](watches/proof/free/08.json)
- [watches/proof/GM.json](watches/proof/GM.json)
- [watches/proof/grant.json](watches/proof/grant.json)
- [watches/proof/leave/08.json](watches/proof/leave/08.json)
- [watches/proof/pit/08.json](watches/proof/pit/08.json)
- [watches/proof/ruin/08.json](watches/proof/ruin/08.json)
- [watches/proof/silk/08.json](watches/proof/silk/08.json)
- [watches/proof/vent/08.json](watches/proof/vent/08.json)
- [watches/proof/wolf/08.json](watches/proof/wolf/08.json)
- [watches/verify.py](watches/verify.py)
- [watches/wolf.json](watches/wolf.json)
- [watches/wolf.py](watches/wolf.py)

## Orders and research

- [dispatch/dice.json](dispatch/dice.json)
- [dispatch/dispatch.json](dispatch/dispatch.json)
- [dispatch/snag.json](dispatch/snag.json)
- [dispatch/study.json](dispatch/study.json)
- [dispatch/trial.py](dispatch/trial.py)

## Tactical trials

- [melee/early.json](melee/early.json)
- [melee/journeys.json](melee/journeys.json)
- [melee/road.py](melee/road.py)
- [melee/seed.txt](melee/seed.txt)
- [melee/stress.json](melee/stress.json)
- [melee/verify.py](melee/verify.py)

## Ranged and divine combat

- [crossfire/counts.json](crossfire/counts.json)
- [crossfire/fire.py](crossfire/fire.py)
- [crossfire/plays.json](crossfire/plays.json)
- [crossfire/profiles.json](crossfire/profiles.json)
- [crossfire/seed.txt](crossfire/seed.txt)
- [crossfire/replay.py](crossfire/replay.py)
