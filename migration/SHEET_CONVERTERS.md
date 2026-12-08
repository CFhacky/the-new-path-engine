# Using converted entries on a sheet and in fights

Every converter in `scripts/importers/` is reachable from a character sheet and from `fight.py`.

## Run a fight

    python fight.py --list                       # every fighter: campaign, 666 D35E, 303 5e, 290 GURPS
    python fight.py arik troll                   # 3.5 (D35E bestiary)
    python fight.py arik 5e-adult-red-dragon     # 5e SRD monster
    python fight.py arik troll-gcs               # GURPS creature from the GCS library
    python fight.py my-sheet.json hobgoblin      # any sheet file
    python fight.py arik vs troll owlbear --count 20

## Give a sheet a converted ability

Under `abilities`, name the converter and the entry, with the same cast parameters the converter's compile function takes:

| Tag | Source | Params |
|---|---|---|
| `prc8_spell` | PRC8 spells (add `"family": "epic_spell"` for epic) | level, spell_level, concentration, cost, attack/dc |
| `psionic` | PRC8 psionic powers | level, power_level, concentration, augment, variant, attack/dc; sheet needs a `pp` pool |
| `maneuver` | PRC8 Tome of Battle | initiator_level, attack, dice, bonus, critical, multiplier, abilities |
| `prc8` | PRC8 mysteries, utterances, soulmelds, vestiges (`"family"` required) | level, dc, attack, cost, essentia |
| `templeplus` | TemplePlus and Spell Compendium spells | level, spell_level, concentration, cost, attack/dc |
| `5e_spell`, `5e_weapon` | 5e SRD | see scripts/importers/dnd5e.py compile_spell / compile_weapon |
| `gurps_trait`, `gurps_gear`, `gurps_skill`, `gurps_technique`, `gurps_spell` | GCS library | see scripts/importers/gcs_gurps.py compile_* |
| `d35e`, `opentemple` | earlier converters | unchanged |

Example: `examples/characters/controls/converted-mix.json` carries one entry from each 3.5 converter. `python fight.py examples/characters/controls/converted-mix.json hobgoblin` casts Scintillating Sphere in round 2.

The automatic fighter uses converted abilities in sheet order (top first) whenever they are legal and affordable. An entry the converter cannot compile is a sheet error naming the label and the reason. `python scripts/corpus_coverage.py --entries out.jsonl` lists every Codex row with its status and, for a row that does not convert, the exact gap.
