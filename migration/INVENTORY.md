# Python dependency inventory

Static imports only. Dynamic loading and runtime file reads require separate review.

### codex/build_codex.py

build_codex.py — assemble THE PATH ENGINE CODEX, a single-file offline browser

Imports __future__, argparse, base64, collections, glob, gzip, json, os, pathlib, re

### examples/characters/exhibition.py

Generate optional rehearsal inputs beside a copy of the original two-card manifest.

Imports argparse, copy, json, pathlib, sys, transcribed

### examples/characters/pit.py

Expanded, explicitly scoped pit comparisons using the shared roster.

Imports abilities, argparse, collections, copy, itertools, json, math, pathlib, roster, sheets, surface, sys, transcribed

### examples/characters/run_surface.py

Run the dated exhibition suite from a new output directory, retaining every input.

Imports argparse, csv, json, pathlib, shutil, subprocess, surface, sys

### examples/characters/surface.py

Dated level-20 regression configurations. See CHARACTERS.md for assumptions.

Imports argparse, copy, exhibition, json, pathlib

### examples/roster/bankai.py

Continuous HP reconstruction for the corrected historical branch.

Imports base64, gzip, json, pathlib, replay_journal, sys, verify_archived_fights

### examples/roster/rehearsal.py

Scripted historical playback only. Declared statistics and GM decisions come from the journal.

Imports json, pathlib, replay, replay_journal, sys

### examples/roster/replay.py

Historical fragments only. Minimal cards expose exactly what each excerpt needs.

Imports abilities, json, pathlib, roster, sheets, sys

### migration/benchmark.py

Reproducible simulation baseline. Excludes imports, compilation and report rendering.

Imports argparse, cProfile, hashlib, json, pathlib, pit, platform, pstats, statistics, sys, time

### migration/compare_pits.py

Require complete Python/native equality for the scoped pit fixtures.

Imports .divergence, argparse, collections, divergence, json, pathlib, pit, sys

### migration/compare_rehearsal.py

Compare complete private rehearsal histories with both schedulers.

Imports .divergence, divergence, pathlib, rehearsal, sys

### migration/compare_save.py

Check whether holding the last reaction helps Rilvyr.

Imports collections, pathlib, pit, sys

### migration/decision_audit.py

Count actual uses and reasons across the held-out duels, including zero-use rules.

Imports collections, json, pathlib, pit, sys

### migration/divergence.py

Keep private first-difference evidence outside the repository.

Imports contextlib, hashlib, json, pathlib, subprocess, tempfile, traceback

### migration/inventory.py

Run from the checkout root after staging new modules.

Imports ast, pathlib, subprocess

### migration/preparation_audit.py

Inventory rules across pit configurations and count decision evidence by configuration.

Imports collections, itertools, json, pathlib, pit, sys, tempfile

### migration/sheet_audit.py

Generate a reproducible Phase 4 inventory from the actual compiled pit sheets.

Imports collections, pathlib, pit, sys

### migration/stun_duration.py

Compare two duration interpretations without changing campaign rules.

Imports collections, pathlib, pit, sys

### migration/stun_timing.py

Reproduce a paired, hypothetical comparison of Stunning Fist timing.

Imports collections, pathlib, pit, sys

### migration/tactical_trials.py

Paired simulation with per-actor policy switches and an optional full trace.

Imports argparse, collections, json, pathlib, pit, sys

### scripts/abilities.py

Declarative tabletop abilities over fused_round. No evaluation of sheet code.

Imports .event_trace, .fused_round,skill_check,transcribed,qualification,tactics,field_spells, .sheets, copy, dataclasses, event_trace, field_spells, fused_round, qualification, random, re, secrets, sheets, skill_check, tactics, transcribed

### scripts/ad2e_monster_harvest.py

ad2e_monster_harvest.py — AD&D 2e monsters, vision-transcribed (labelled).

Imports __future__, argparse, dataclasses, json, pathlib, sys, typing

### scripts/ad2e_psionics_harvest.py

ad2e_psionics_harvest.py — collate AD&D 2nd-edition psionic powers (labelled).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/ad2e_spells_harvest.py

ad2e_spells_harvest.py — collate AD&D 2nd-edition spells (labelled).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/canon_table.py

canon_table.py -- the Eusebian layer: one event, every witness, addresses kept apart.

Imports __future__, argparse, json, pathlib, re, sys, tempfile, typing, verse_address

### scripts/character_state.py

character_state.py — persistent character sheet + active buff engine

Imports argparse, json, math, os, secrets, sys, typing

### scripts/characters.py

Compile, inspect and run portable character sheets. See CHARACTERS.md.

Imports .abilities,sheets,rule_sources, abilities, argparse, collections, hashlib, json, pathlib, rule_sources, sheets

### scripts/combat_registry.py

combat_registry.py — session-local combat state registry

Imports argparse, json, os, secrets, sys, tempfile, typing

### scripts/conditions.py

conditions.py — D&D 3.5e condition reference / lookup

Imports argparse, dataclasses, json, sys, typing

### scripts/creature_harvest.py

creature_harvest.py — collate creature stat blocks for translation.

Imports __future__, argparse, dataclasses, json, os, pathlib, re, sys, tempfile, typing

### scripts/deferred_dice.py

deferred_dice.py -- local roller for Deferred Dice & World-Move cash-ins

Imports argparse, datetime, re, secrets, sys, typing

### scripts/dnd5e_creature_harvest.py

dnd5e_creature_harvest.py — collate D&D 5e monster stat blocks.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/dnd5e_item_harvest.py

dnd5e_item_harvest.py — collate D&D 5e magic items (labelled system: D&D 5e).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/dnd5e_spell_harvest.py

dnd5e_spell_harvest.py — collate D&D 5e spells (labelled system: D&D 5e).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/edition_import.py

Source normalization. No character-specific branches. Preserve the source in the report.

Imports copy, re

### scripts/encounter.py

Ordered turns and resumable state for Talent Catalog 37ce821484b081d3ab92fb245a10f9a1.

Imports .fused_round,skill_check, argparse, contextlib, dataclasses, fused_round, json, random, secrets, skill_check

### scripts/epic_feat_harvest.py

epic_feat_harvest.py — D&D 3.5 epic feats and description spans.

Imports PIL, __future__, argparse, collections, dataclasses, fitz, hashlib, io, json, pathlib, pytesseract, re, sys, typing

### scripts/epic_item_harvest.py

epic_item_harvest.py — the D&D 3.5 epic magic items (Epic Level Handbook, Ch. 4).

Imports PIL, __future__, argparse, collections, dataclasses, fitz, hashlib, io, json, pathlib, pytesseract, re, sys, typing

### scripts/epic_monster_harvest.py

epic_monster_harvest.py — the D&D 3.5 epic monsters (Epic Level Handbook, Ch. 6).

Imports PIL, __future__, argparse, collections, dataclasses, fitz, hashlib, io, json, pathlib, pytesseract, re, sys, typing

### scripts/epic_spell_harvest.py

epic_spell_harvest.py — the D&D 3.5 epic spells (Epic Level Handbook, Chapter 2).

Imports PIL, __future__, argparse, collections, dataclasses, fitz, hashlib, io, json, pathlib, pytesseract, re, sys, typing

### scripts/event_trace.py

Opt-in event snapshots. Ordinary runs retain their plain event lists.

Imports contextlib, contextvars, dataclasses, functools, json

### scripts/feat_harvest.py

feat_harvest.py — collate D&D 3.5e feats into a translator-ready index.

Imports __future__, argparse, dataclasses, json, os, pathlib, re, sys, tempfile, typing

### scripts/feat_lookup.py

feat_lookup.py -- D&D 3.5e feat reference

Imports argparse, json, os, re, sys, typing

### scripts/field_spells.py

Scoped SRD field and personal effects for roster encounters.

Imports functools, hashlib, json, pathlib, re

### scripts/find_compilations.py

Local discovery only. Emit paths, evidence labels and counts without book text.

Imports .rule_sources, argparse, collections, json, os, pathlib, re, rule_sources, zipfile

### scripts/fused_round.py

fused_round.py — FUSED combat engine resolver (see COMBAT.md for state and replay)

Imports argparse, contextlib, contextvars, copy, dataclasses, json, random, re, secrets, sys, typing

### scripts/gurps3e_creature_harvest.py

gurps3e_creature_harvest.py — collate GURPS *3rd-edition* creature stat blocks.

Imports __future__, argparse, collections, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps3e_item_harvest.py

gurps3e_item_harvest.py — collate GURPS *3rd-edition* MAGIC ITEMS.

Imports __future__, argparse, collections, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps3e_spell_harvest.py

gurps3e_spell_harvest.py — collate GURPS *3rd-edition* spells.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps_conditions.py

gurps_conditions.py — GURPS 4e condition / state reference

Imports argparse, dataclasses, json, math, sys, typing

### scripts/gurps_creature_harvest.py

gurps_creature_harvest.py — collate GURPS 4e creature stat blocks.

Imports __future__, argparse, collections, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps_gear_harvest.py

gurps_gear_harvest.py — collate source-bounded GURPS gear tables.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps_magic_harvest.py

gurps_magic_harvest.py — collate the GURPS Magic spell list.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps_skill_harvest.py

gurps_skill_harvest.py — collate GURPS 4e skills and their exact descriptions.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/gurps_technique_harvest.py

gurps_technique_harvest.py — collate the GURPS 4e Martial Arts techniques.

Imports __future__, argparse, collections, dataclasses, hashlib, json, pathlib, re, sys, typing

### scripts/gurps_trait_harvest.py

gurps_trait_harvest.py — collate the GURPS 4e advantage/disadvantage lists.

Imports __future__, argparse, dataclasses, hashlib, json, pathlib, re, sys, typing

### scripts/initiative.py

Ordinary turns and declared Ready windows. JSON state, no combat side effects.

Imports none

### scripts/item_harvest.py

item_harvest.py — collate magic item stat blocks for translation.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, tempfile, typing

### scripts/kernel_bridge.py

Scoped scheduler selection for simulations and archived replays.

Imports .fused_round,initiative, contextlib, contextvars, fused_round, initiative, json, subprocess

### scripts/maneuver_harvest.py

maneuver_harvest.py — collate Tome of Battle maneuvers and stances.

Imports __future__, argparse, dataclasses, difflib, itertools, json, pathlib, re, sys, tempfile, typing

### scripts/monster_lookup.py

monster_lookup.py — D&D 3.5e monster stat block finder

Imports argparse, os, re, sys, typing

### scripts/mystery_harvest.py

Harvest D&D 3.5e shadow-magic fundamentals and mysteries from Tome of Magic.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/notion_novel_bind.py

notion_novel_bind.py -- clean a Notion page dump into markdown and bind an EPUB.

Imports __future__, argparse, html, json, pathlib, re, sys, tempfile, typing, uuid, verse_address, xml.etree.ElementTree, zipfile

### scripts/pc_add.py

pc_add.py — put a character-file PC into a combat registry in one command

Imports argparse, json, os, subprocess, sys

### scripts/personality_roll.py

personality_roll.py — social/personality resolution engine

Imports argparse, dataclasses, json, secrets, sys, typing

### scripts/power_harvest.py

power_harvest.py — collate psionic power blocks for translation.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, tempfile, typing

### scripts/prepare_party.py

Compile a roster in one call. Source documents and role decisions stay local.

Imports .characters,sheets, argparse, characters, json, pathlib, sheets, time

### scripts/prestige_batch_b_verify.py

Validate isolated Prestige Full-Text Batch B artifacts.

Imports __future__, argparse, json, pathlib, re

### scripts/prestige_class_harvest.py

prestige_class_harvest.py — D&D 3.0/3.5 prestige classes from the Dragon

Imports __future__, argparse, collections, dataclasses, hashlib, json, pathlib, sys, typing

### scripts/prestige_fulltext_batch_a_verify.py

Offline acceptance checks for the isolated prestige-class Batch A candidate.

Imports __future__, json, pathlib, re

### scripts/prestige_fulltext_batch_c_verify.py

Structural acceptance checks for isolated prestige full-text Batch C.

Imports __future__, argparse, json, pathlib, re

### scripts/prestige_fulltext_batch_d_verify.py

Offline acceptance checks for the isolated prestige-class Batch D candidate.

Imports __future__, json, pathlib, re

### scripts/prestige_fulltext_batch_e_verify.py

Offline acceptance checks for the isolated prestige-class Batch E payload.

Imports __future__, hashlib, json, pathlib, re

### scripts/prestige_ocr_locator.py

Render scanned prestige-class pages into auditable OCR locator artifacts.

Imports PIL, __future__, argparse, collections, fitz, hashlib, io, json, pathlib, pytesseract, shutil, sys

### scripts/prose_gate.py

prose_gate.py — pre-delivery prose validator for The New Path campaign.

Imports argparse, collections, re, sys

### scripts/qualification.py

Check acquisition history independently of the current preparation.

Imports .transcribed, copy, functools, re, transcribed

### scripts/realm_map.py

realm_map.py -- Regno Kao folio roller: area maps for the warp realms of

Imports __future__, argparse, contextlib, html, io, json, math, os, pathlib, re, secrets, sys, tempfile, typing, xml.etree.ElementTree

### scripts/reference_audit.py

Audit every committed reference family from one explicit registry.

Imports __future__, argparse, collections, json, pathlib, re, subprocess, sys

### scripts/reocr.py

reocr.py — re-OCR a PDF into clean text, replacing a corrupt OCR extraction.

Imports PIL, __future__, argparse, fitz, io, pathlib, pytesseract, shutil, sys, typing

### scripts/replay_dragon.py

Run a trusted frozen dragon referee with New Path resolving its strikes.

Imports dataclasses, engine, fused_round, json, pathlib, run_record, sys

### scripts/replay_journal.py

Recalculate individual declarations. Automatic adjudications remain recorded inputs.

Imports .fused_round, argparse, base64, collections, copy, fused_round, gzip, hashlib, json, pathlib

### scripts/resume_card.py

Validate or generate The New Path campaign resume-card Markdown.

Imports __future__, argparse, dataclasses, datetime, pathlib, re, typing

### scripts/roster.py

Seeded multi-actor encounters on the shared character resolver.

Imports .abilities,characters,kernel_bridge,terrain, .event_trace, abilities, argparse, characters, copy, dataclasses, event_trace, json, kernel_bridge, math, pathlib, random, terrain

### scripts/rule_sources.py

Edition-specific source evidence for sheet compilation. Never executes source text.

Imports argparse, base64, collections, gzip, hashlib, importlib.util, json, pathlib, re, sys

### scripts/session_open.py

session_open.py -- Session Start Protocol dice layer (Arik surface campaign)

Imports argparse, datetime, io, json, os, secrets, statistics, sys, tempfile, typing

### scripts/sheets.py

New Path sheet compiler. Conversion dictionary 3b7e821484b0812a84aec9dc36ae34cc.

Imports .edition_import, copy, edition_import, hashlib, json, pathlib, re, xml.etree, zipfile

### scripts/skill_check.py

skill_check.py -- non-combat skill/task resolution reference & roller

Imports argparse, contextlib, contextvars, json, random, secrets, sys, typing

### scripts/soulmeld_harvest.py

soulmeld_harvest.py — collate the D&D 3.5 incarnum soulmelds (Magic of Incarnum).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/spell_harvest.py

spell_harvest.py — collate D&D 3.5e spells into a browsable index.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, tempfile, typing

### scripts/spell_lookup.py

spell_lookup.py — D&D 3.5e spell reference

Imports argparse, json, os, re, sys, typing

### scripts/tactics.py

Deterministic priorities based on the acting character's state and legal actions.

Imports none

### scripts/teatd_realm_harvest.py

teatd_realm_harvest.py -- The End and the Death warp-realm index (system: WH40K Novel).

Imports __future__, argparse, bisect, json, pathlib, re, sys, tempfile, typing

### scripts/term_harvest.py

term_harvest.py — harvest affixes and terms from the sourcebook corpus.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys

### scripts/terrain.py

Continuous 3-D boxes. Distances are feet. Boundary contact blocks solid geometry.

Imports heapq, itertools, math

### scripts/transcribed.py

Reviewed 3.5 adapters. Call only for abilities already granted on a sheet.

Imports .rule_sources, copy, functools, hashlib, json, pathlib, rule_sources

### scripts/udrp_delve.py

udrp_delve.py -- UDRP dungeon-leg roller (dungeons and delves)

Imports argparse, json, os, secrets, sys, tempfile, typing

### scripts/utterance_harvest.py

Harvest D&D 3.5 truename utterances from Tome of Magic.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/verify_archived_fights.py

Read-only historical verification. Use the checkouts documented in PRECEDENTS.md.

Imports argparse, base64, collections, gzip, hashlib, json, pathlib, subprocess, sys

### scripts/verse_address.py

verse_address.py -- the Stephanus layer: a stable address grid over a book.

Imports __future__, argparse, hashlib, json, pathlib, re, sys, tempfile, typing

### scripts/vestige_harvest.py

vestige_harvest.py — collate the D&D 3.5 pact-magic vestiges (Tome of Magic).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wfrp_creature_harvest.py

wfrp_creature_harvest.py — collate Warhammer Fantasy Roleplay (WFRP) creatures.

Imports __future__, argparse, collections, dataclasses, json, pathlib, re, sys, typing

### scripts/wfrp_gear_harvest.py

wfrp_gear_harvest.py — collate WFRP 2e ARMS & ARMOUR (system: WFRP).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wfrp_mutation_harvest.py

Harvest CHAOS MUTATIONS and GIFTS OF THE CHAOS GODS from Warhammer Fantasy

Imports argparse, json, pathlib, re, sys

### scripts/wh40k_wargame_harvest.py

wh40k_wargame_harvest.py  --  THE NEW PATH ENGINE reference-layer harvester.

Imports fitz, json, math, os, re, statistics, sys

### scripts/wh40krp_adversary_harvest.py

wh40krp_adversary_harvest.py — collate Warhammer 40,000 Roleplay adversaries.

Imports __future__, argparse, collections, dataclasses, json, pathlib, re, sys, typing

### scripts/wh40krp_armour_harvest.py

wh40krp_armour_harvest.py — collate WH40K Roleplay armour (system: WH40K Roleplay).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wh40krp_forcefield_harvest.py

wh40krp_forcefield_harvest.py — collate WH40K Roleplay FORCE FIELDS.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wh40krp_gear_harvest.py

wh40krp_gear_harvest.py — collate WH40K Roleplay GEAR (system: WH40K Roleplay).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wh40krp_psychic_harvest.py

wh40krp_psychic_harvest.py — collate Warhammer 40,000 Roleplay psychic powers.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wh40krp_talent_harvest.py

wh40krp_talent_harvest.py — collate Warhammer 40,000 Roleplay TALENTS.

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/wh40krp_weapon_harvest.py

wh40krp_weapon_harvest.py — collate WH40K Roleplay weapons (system: WH40K Roleplay).

Imports __future__, argparse, dataclasses, json, pathlib, re, sys, typing

### scripts/whfb_wargame_harvest.py

whfb_wargame_harvest.py  --  THE NEW PATH ENGINE reference-layer harvester.

Imports fitz, hashlib, json, math, os, re, statistics, sys

### tests/test_catalog.py

See implementation.

Imports json, pathlib, tempfile, test_characters, unittest, unittest.mock

### tests/test_characters.py

Anonymous rule tests and scoped Arik/Rilvyr calibration fixtures.

Imports abilities, characters, copy, edition_import, json, pathlib, sheets, sys, tempfile, unittest, zipfile

### tests/test_divergence.py

See implementation.

Imports contextlib, json, migration.divergence, pathlib, scripts, tempfile, types, unittest

### tests/test_initiative.py

See implementation.

Imports initiative, pathlib, sys, unittest

### tests/test_live_ready.py

See implementation.

Imports json, test_roster, unittest

### tests/test_native_scheduler.py

See implementation.

Imports copy, itertools, os, pathlib, random, scripts, scripts.fused_round, shutil, subprocess, test_rule_sources, unittest

### tests/test_openings.py

See implementation.

Imports exhibition, json, sys, test_characters, unittest, unittest.mock

### tests/test_pale_name_source_recovery.py

Regression tests: Pale Name fiends must survive sourcebook harvesting.

Imports importlib.util, pathlib, sys, unittest

### tests/test_pit.py

See implementation.

Imports itertools, pathlib, pit, sys, unittest

### tests/test_precedents.py

Retained rehearsal and owner-ruling regressions; no campaign-state writes.

Imports test_surface, unittest, unittest.mock

### tests/test_qualification_tactics.py

See implementation.

Imports copy, json, pathlib, pit, qualification, roster, sys, tempfile, terrain, transcribed, unittest, unittest.mock

### tests/test_reference_integrity.py

See implementation.

Imports __future__, importlib.util, json, pathlib, sys, tempfile, unittest

### tests/test_resume_card.py

See implementation.

Imports __future__, importlib.util, pathlib, re, sys, unittest

### tests/test_roster.py

See implementation.

Imports copy, json, pathlib, replay, roster, sys, test_characters, unittest

### tests/test_rule_sources.py

See implementation.

Imports base64, gzip, json, pathlib, scripts, tempfile, unittest

### tests/test_scene.py

See implementation.

Imports json, terrain, test_live_ready, test_roster, unittest

### tests/test_shared_encounter.py

Part IX regression tests using anonymous, synthetic participants.

Imports encounter, fused_round, json, pathlib, skill_check, sys, unittest

### tests/test_surface.py

See implementation.

Imports json, surface, sys, test_characters, unittest, unittest.mock

### tests/test_transcribed.py

See implementation.

Imports copy, find_compilations, json, pathlib, tempfile, test_characters, test_openings, transcribed, unittest, unittest.mock, zipfile

### tests/test_transitions.py

Independent boundary expectations for both implementations.

Imports os, pathlib, scripts, shutil, subprocess, unittest, unittest.mock

