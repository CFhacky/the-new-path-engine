# Retained encounters used to check the shared engine

See [current replay results](REPLAYS.md) for the later shared resolver checks. The original checks below remain available.

## Provenance

[Bankai referee](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor/ARIK_RETSU_BANKAI_GM_REFERENCE.md) · [Independent Retsu referee](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor/ARIK_RETSU_AGENT_REHEARSAL_GM_RECORD.md) · [Dream and Sovereignty adjudications](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-stride-interdictor/ARIK_ABYSSAL_SOVEREIGNTY_AND_DREAM.md) · [Dragon rulings](https://github.com/CFhacky/campaign-development-vault/blob/2ec811b93ca8c3af5192a79327a40a1deee9aa43/projects/in-progress/arik-force-dragon/mature-adult-trials/RULINGS.md)

## What was checked

| Record | Verification |
|---|---|
| Corrected Bankai, round 36 | Decode the lossless journal, compare the published SHA-256 and read the endpoint. Includes the explicitly recovered original receipt. Arik 157/270, Retsu −23/295. This check draws no new dice. |
| Independent Retsu, rounds 5, 8 and 9 | Exercise the shared ability interpreter with recorded adaptation pairs 18/9, 17/13, 5/4 and Will +24 opposing DC 22. Confirm the lower die, three distinct calls, learning-round AC and a single eligible own-turn precision packet. Other attacks in this unit test are isolated. |
| Adult force dragon F002 | Run the frozen solo referee against its original tape. Five rounds, 371 dice, Arik 168/196 at combat end, 183 after recovery, dragon −16/877. |
| Three-actor intervention 003 | Run the frozen referee with its original seed and tape. Verify the source manifest and canonical result. Thirteen rounds, arrival in seven, 382 dice and 289 events. Arauthator escaped. |

Use Python 3.12 and a trusted campaign vault checkout at commit 5ecbbed07391500404e23cf183e9ea1e8152489f for the original dragon layout. Supply the Bankai base64 journal from the retrospective vault revision linked above. From the engine checkout run

    python scripts/verify_archived_fights.py --dragon-checkout ../historical-vault --bankai ../ARIK_RETSU_BANKAI_JOURNAL_2026-09-07.jsonl.gz.b64
    python -m unittest discover -s tests -v
    python examples/characters/run_surface.py ../pit-results --seed 0 --count 3000

## Corrections for new fights

* Dream spends a swift, soul and call. First committed own-turn attack against the target triggers its Will save. Learning applies for that round. A successful reader ends the call at the caller's next turn and can face a subsequent call. A failed reader keeps normal AC and can face a further affected round without another expenditure. The duel target has a total budget of three affected rounds. The caller gets the defense penalty against the target and suppresses eligible counters. Precision is rolled once on a qualifying own-turn melee contact when Dexterity was actually denied. Rilvyr retains Dexterity through Uncanny Dodge. The duel command handles two bodies. See ROSTER.md for the separate multi-actor runner.
* Storm Form confers critical immunity for the duration of the form. Sovereignty also favors the caster-level roll on spell resistance checks. Natural dice and native active defenses retain their separate procedures.
* The command trial selects Halt as its order and models ten target turns without actions on a failed save. Damage does not release the target. The former concession endpoint remains available when an encounter actually calls for surrender. The carrier can declare immunity to magical paralysis without gaining immunity to petrification.
* New surface profiles use the retained attack fatigue penalty, zero at rung zero, one at rung one, three from rung two onward. The Stormheart Arsenal is exempt. It has 160 feet of range. Its attack and damage each lose the close-range bonus beyond 30 feet. The runner defaults to adjacent opponents. A supplied distance_ft in encounter state enforces this range but does not simulate paths.
* These are dated encounters with different loadouts, levels, adjudications and starting resources. Keep their HP and historical results separate from the 232 and 312 HP pit sheets. The original fatigue treatment remains archived exactly as rolled.

The historical referees and the shared pit runner are different executables. Whole-fight verification of frozen dragons does not certify shared-runner support for walls, flight paths, three-body initiative, Aspect decisions or every archive interaction. The corrected Bankai record is a journal verification, not a new simulation of 36 rounds.
