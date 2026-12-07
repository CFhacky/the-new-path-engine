# New Path Engine continuing work

## Visibility and interrupted actions

Use sheet transcription `Invisibility` or `Invisibility, Greater` with caster level in `params.level`. These recipes cover self only. Ordinary concealment ends on hostile action before resolution. Greater persists. True sight, outlining, expiry and loss of a readied target are tested. Pit pursuit respects loss of sight. Set roster state `preserve_concealment` to a list of actor IDs to suppress automatic actions that would reveal them. Explicit orders override it. Default reactions may reveal the actor.

The Arik fixture borrows the spell for testing only. Verify actual activation, concentration and duration separately before binding character powers. Next test timed flight expiry above ground and independent visibility sources. Keep outstanding work below open. Local checks passed 167 tests with one private corpus skip, 230 replay faces and 30 paired pit comparisons. These comparisons measure implementation agreement only.


Start from current main. Check open branches and PRs before changing files. Continue unfinished work without asking for routine approval. Update this record with tested changes, failures, remaining work and the next executable test. A merged PR is a checkpoint. Keep working while independent tasks remain.

## Last verified state

PR 21 added qualification checks, optional tactical choices and paired trials. See [coverage](ABILITY_AND_TACTICS.md) and [actual decisions](DECISIONS_IN_PLAY.md). PR 22 moved pit field definitions into reproducible sheet inputs. Both characters now retain field definitions and spell receipts after reload. A regression casts Silence through the roster after removing redundant actor metadata. Regenerate older pit exports from their original scenario inputs. Missing source recipes cannot be recovered from an old placeholder effect alone.

The following pass moved composed ability source hashes into sheet inputs and checks reconstructed evidence, training, fields and spell receipts on reload. Regenerate older exports if they fail the stronger stale-file check. Local verification covered 280 sheet round trips across both dated profiles, both stances and all 35 preparations, plus 30 Python/native comparisons. The suite discovered 166 tests, with 165 passing and one private corpus skip. Keep Rust on PATH for differential tests. No campaign outcomes changed.

## Next executable work

1. Next implement the missing visibility lifecycle in roster combat. Check the dated activation and concentration sources for Cloak of Shadows and One with Shadows. Independently test target loss, movement, expiry, true sight, Faerie Fire and Ready interruption with generic fixtures. Continue into flight expiry and safe landing adjudication. Preserve source uncertainty.
2. Audit every feature against dated sheets. Track grant, compilation, prerequisites, legal windows, actual use and effect independently. Make missing mechanics explicit in generated reports. Test manual options in constructed scenarios. Never enable a power merely to raise its use count.
3. Expand the tactical environment. Test caster movement, expiring flight, awareness, sustained effects and resource sharing. Compare alternative policies on fresh seeds. Preserve private observations. Reproduce decision counts and investigate every unexplained divergence.
4. Extend source adapters and Rust resolution according to ROADMAP.md. Keep Python defaults until parity and timing justify promotion. Test the Retsu and dragon archives when accessible. Record skips explicitly.
5. Continue locating the separate fourth-edition and Pathfinder transcriptions. Check actual edition labels and local Codex exports before writing duplicate material. Preserve original source authority. Keep private book text outside Git.

Unresolved campaign judgments must remain explicit. See GM_RULINGS_REQUIRED.md and the limitations in ABILITY_AND_TACTICS.md. Work around individual uncertainties. Never mark the full project complete while an executable requirement remains untested.
