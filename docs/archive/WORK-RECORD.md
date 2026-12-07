# New Path Engine work archive

December 7, 2026. This branch records the work at main commit [2ebccbd](https://github.com/CFhacky/the-new-path-engine/commit/2ebccbd3f8fc064dc366fc37dca115cc6d4f85ea). Phase 4 remains open. The acceptance criterion is a complete sourced Arik and Rilvyr sheet-to-fight workflow with verified actions and tactical decisions. The implementation uses Python for encounter orchestration and most ability effects.

| Work | GitHub evidence |
| --- | --- |
| Import preexisting Codex mappings and execute supported maneuvers | [#78](https://github.com/CFhacky/the-new-path-engine/pull/78), [#79](https://github.com/CFhacky/the-new-path-engine/pull/79), [#80](https://github.com/CFhacky/the-new-path-engine/pull/80), [#81](https://github.com/CFhacky/the-new-path-engine/pull/81) |
| Retrieval and named-condition handling | [#82](https://github.com/CFhacky/the-new-path-engine/pull/82), [#83](https://github.com/CFhacky/the-new-path-engine/pull/83) |
| Disarm and weapon-loss transitions | [#84](https://github.com/CFhacky/the-new-path-engine/pull/84), [#85](https://github.com/CFhacky/the-new-path-engine/pull/85), [#86](https://github.com/CFhacky/the-new-path-engine/pull/86), [#87](https://github.com/CFhacky/the-new-path-engine/pull/87) |
| Rust ability eligibility, costs, disarm, Power Attack and injury transitions. Scoped pit restraint and unarmed opportunities | [#88](https://github.com/CFhacky/the-new-path-engine/pull/88) |
| Acceptance criteria and current coverage | [Checklist](../../migration/MILESTONE_CHECKLIST.md), [Phase status](../../migration/STATUS.md), [Continuation](../../migration/CONTINUATION.md), [Character inventory](../../migration/CHARACTER_INVENTORY.md) |

PR #88 passed 294 local tests with six private-source skips and the four separately executed historical checks. Thirty paired pit bouts matched 3,401 checkpoints. Two controlled nonlethal knockouts matched eleven additional checkpoints. Those runs used scoped fixtures.

## Unmerged workspace

[Repertoire-WIP.patch](Repertoire-WIP.patch) preserves the eight local modified or new files against the archive base. It includes a proposed Warblade preparation import, the dated preparation data and the unfinished Rust acquisition validator. The last build failed with Rust E0282 because the maps in the new validator needed type annotations. The Python import reported ready for the scoped example before the native validator work. The combined patch is work in progress. The reverse application check passed against the archived workspace.

The complete character coverage, all-native simulation, the full-ability pit test, a sourced native unarmed Parry and separately verified D&D 4e and Pathfinder imports remain open.

## Conversation

[Chat-Transcript.md.fernet](Chat-Transcript.md.fernet) contains encrypted transcript passages. The partial transcript marks missing history. Use the separately delivered key file and Python's cryptography package to decrypt the GitHub copy.

```python
from pathlib import Path
from cryptography.fernet import Fernet

key = Path("New-Path-Engine-Archive-Key.txt").read_bytes().strip()
archive = Path("Chat-Transcript.md.fernet").read_bytes().strip()
Path("New-Path-Engine-Transcript.md").write_bytes(Fernet(key).decrypt(archive))
```

## Supplied Markdown

[Chat-Pasted-Markdown.md.fernet](Chat-Pasted-Markdown.md.fernet) preserves the supplied Markdown byte for byte, including formatting, links and interface markers. It begins with the PRs #40–42 report. The same key decrypts both files. To recover the supplied file, use the command above with this encrypted filename and a different output path.
