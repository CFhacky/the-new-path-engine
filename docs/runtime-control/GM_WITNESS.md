# When a civilian gives evidence

Call `prepare_witness_statement` when exact wording can affect play. This can matter for a description spoken to a guard, an inventory tally or a written statement affecting somebody’s livelihood. The NPC still decides whether to cooperate, conceal something or lie. Keep the player’s actions and any transfer of an actual document in the scene.

## During play

1. On an established observation or report, use the existing `remember_scene` preview and confirmation. Record `kind: witness_evidence`, the source reference, and an evidence object. Each object has an observer, a stable topic for the particular occurrence, the occurrence tick, and a fact. The outer journal tick records when the witness learned it. Count incoming and outgoing cargo under separate topics. An absent detail stays absent.
2. When a statement is requested, call `prepare_witness_statement(lane, subject, at)` privately. The returned topic IDs are scoped to that witness, lane and time. Pass just the relevant IDs to compose source-backed clauses. The checker neither reveals them to the player nor seeks the witness's consent.
3. Pass the wording intended for the player in `draft`. A result of `revise_draft` lists every clause it cannot verify. Read the suggested wording or use the cited sources to adjudicate an equivalent phrasing by hand. Conflicting records with the same topic are withheld for review. A later report does not resolve them automatically.
4. If the person chooses to lie, preserve the difference between what was said and what the witness could substantiate. Receiving a document, signing it or acting on it are separate played events.

## If the paper already exists

When the scene actually establishes a signature, record the exact words, including a mistake or a deliberate lie. Use the existing journal with `kind: witness_document`, a source, and `document: {id, signer, change: {step: "sign", wording}}`. Subsequent changes require the latest event ID in `previous_event_id`. Use `amend` with the new wording, `deliver` with the recipient, or `return` with the person returning it. A signer cannot amend a document someone else still holds. An addendum is a separate document.

Pass its `document_id` and the relevant evidence topics to the statement checker. With no draft it checks the original wording. With a different draft it retains the original and flags the proposed alteration, even when the new words are supported. Preview cannot edit anything. Reading the journal at an earlier time still returns what the paper said and who held it then.

The current templates cover counts, directly observed details, and attributed paraphrases. Counts preserve the recorded noun, quantity, occasion, and descriptions. Only the recorded descriptions as a group, or the plain count, can be certified mechanically. A report's attribution cannot be removed. The checker accepts its controlled sentences with insignificant whitespace differences. It may return a valid paraphrase for manual review. An unverified clause is not proof of a lie. Elliptical wording, abbreviations with periods, free-form quotations and inference are outside this version. The tool trusts the source material that authorized GMs enter. It cannot authenticate an external reference or detect false information already recorded there.

## Try the published examples

From the repository root, build `cargo build --locked --release --manifest-path native/Cargo.toml --bin gm-scene`, then run `python scripts/demo_gm_witness.py`. The demo creates and disposes of its own test journal. [The return tally](../../examples/gm_tools/witness_return.json) contains a seal observed during loading and an unverified accusation. Run `python scripts/demo_gm_witness.py examples/gm_tools/witness_bell.json` for an unrelated case involving a bell, a roofer and an alleged fire. Each demo prints the original draft, rejected clauses, supported wording, source receipts and the result of checking the supported wording a second time.
