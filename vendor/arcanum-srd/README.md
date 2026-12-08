# Arcanum — SRD 3.5e Content Pack

Content pack for the [Arcanum](https://github.com/severeon/Arcanum) D&D 3.5e desktop app.

This pack contains entities (classes, feats, spells, magic items, monsters, skills, deities, etc.) extracted from the Wizards of the Coast **System Reference Document v3.5** under the Open Game License v1.0a.

## Layout

```
manifest.yaml          Pack metadata (id, version, dependencies)
entities/              MDX entity files, organized by entity_type
schemas/               JSON schemas describing entity shapes
chunks/                Source chunks the entities were built from
layouts/               Per-entity-type layout descriptors
styling/               Pack-scoped style overrides
```

## Using

Clone into the Arcanum app's `content/packs/` directory:

```sh
cd <arcanum-checkout>/content/packs
git clone https://github.com/severeon/arcanum-srd-3.5e.git srd-3.5e
```

The pack id (`srd-3.5e`) is set in `manifest.yaml` and is what Arcanum loads — the on-disk directory name should match it.

## License

The SRD content in this pack is distributed under the
[Open Game License v1.0a](https://media.wizards.com/2016/downloads/SRD-OGL_V1.1.pdf).
The pack tooling, schemas, and layouts are MIT.
