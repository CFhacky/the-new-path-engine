# Spellcasting modifiers, metamagic and dice riders

Both engines (scripts/abilities.py and native/src/turn.rs) read these fields
the same way; tests/test_spellcasting_mods.py replays each on one tape
through `roster.step` and the kernel turn and compares logs and states.

## Spell tags

A compiled spell or power carries `"spell": [tags]` on each effect with a
save DC, a spell resistance check or a ray caster level. Tags are the class
of magic (`arcane`, `divine`, `psionic`), the school or discipline, the
subschool and the descriptors (`abilities.SPELL_TAGS`). The Codex 3.5 spell
and power tables record them under `"tags"`
(`python -m scripts.importers._spell_tags <export>` reads the school line of
the private export and writes only tag names).

## Modifier stats

| Stat | Adds to |
|---|---|
| `spell_dc` | the save DC of every tagged effect the unit casts |
| `spell_dc.<tag>` | the save DC of effects carrying that tag |
| `spell_penetration` | the caster level check against spell resistance |
| `spell_penetration.<tag>` | the same, for effects carrying that tag |
| `initiative` | the unit's initiative, from initial rules |

They are ordinary `mod` effects: bonus types consolidate as for any other
stat (`mod_total`). An SR event carries `penetration` when it is nonzero.

## Dice on energy, heal and mod effects

* `"empower": true` adds half the rolled dice (not the flat bonus).
* `"maximize": true` with `empower`: the dice maximum plus half the rolled
  dice (SRD 3.5 Empower Spell, "the separate benefits of each feat"). A
  maximized spell without Empower is compiled to an integer.
* A `mod` value `"-NdS+K"` rolls and lowers the stat by the total: ability
  damage and drain.

## Metamagic

`scripts/metamagic.py` alters a compiled rule (empower, maximize, extend,
enlarge, widen, quicken, silent, heighten, energy substitution, twin, save DC,
penetration) and reports the slot increase. A sheet entry asks for it:

    {"codex_spell": "Delayed Blast Fireball", "book": "SRD 3.5", "family": "spell",
     "metamagic": [{"feat": "Empower Spell", "book": "SRD 3.5"}],
     "params": {"level": 13, "spell_level": 9, ...}}

The feat rows come from the Codex feat table (kind `metamagic`);
compile_sheet_entry checks that `spell_level` equals the spell's level plus
the feats' increases. An alteration with nothing to act on is refused, never
faked. Still Spell (somatic components) and Twin Spell (one roll applied to
both instances) stay gapped.

## Fighting them

    python fight.py codex-feat-empower-spell vs hobgoblin --seed 3
    python fight.py codex-feat-epic-power-penetration vs hobgoblin --seed 5
    python fight.py codex-spell-moonfire vs hobgoblin

`scripts/importers/_codex_fighters.py` lists every converted Codex spell and
fieldable feat as a fighter on the hobgoblin control.
