# Phase 4 Rilvyr racial spell-like cadence

The 3.5e drow racial rule states that dancing lights, darkness and faerie fire are each usable once per day. The repository now carries the short Open Game Content rule record in `scripts/races_srd35.json`, pinned to SHA-256 `3afc652ddbfc6178c213054788b22771d44e1cbc938d32e0504301898dd7cd41` and its [SRD source](https://www.d20srd.org/srd/monsters/elf.htm). `scripts/racial_traits.py` rejects a changed source roster, changed text, another system or an ability not granted by that record.

Rilvyr's existing Drow darkness, Dancing Lights and Faerie Fire pools now compile with `reset: day` and the same source receipt. This changes no encounter refill: day pools remain externally owned and never restore during combat. Existing activation, equivalent spell level, Concentration, field effect and opportunity-attack behavior remain separate receipts and tests.

The controlled test compiles all three pools, checks their exact cadence receipts and rejects an unsupported racial ability. The full suite and Phase 4 inventory exercise the mapping through ordinary sheet compilation. The measured adaptive-both Arik–Rilvyr regression remains 164–86 on seeds 5000–5249 because the new evidence changes cross-encounter ownership, not an in-encounter balance. This is proposed-opponent engineering evidence, not a campaign event or approval of the wider Rilvyr reconstruction.

The loader also checks the exact source URL and ordered grants. Editing a returned record cannot change later compilation.
