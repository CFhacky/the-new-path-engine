# Ownership and migration boundaries

Keep source ingestion, document parsing, authority checks, campaign controls, reporting and private archive access in Python. The inventory lists static dependencies by file. Regenerate with python migration/inventory.py > migration/INVENTORY.md after staging. Audit imports by path because examples modify sys.path.

The shared roster delegates scheduling through scripts/kernel_bridge.py. Python still checks perception, legal triggers and payment before interrupting. Rust receives the clock checkpoint and answers the combat decisions: attack roll and threat, the d20 test for confirmation, saves and spell resistance, defense selection and contest, damage after DR and the multiplier, typed damage after resistance, critical location and injury packets. Python applies the returned clock and results and still runs the turn loop, action expenditure, reactions and effect dispatch. `tests/test_native_combat.py` checks that whole fights match. A failed enclosing action still requires caller rollback. The process is synchronous and intended for trusted local callers.

## Target design

Compile each imported sheet once. Preserve source text, edition, dated actor identity, authority, applied conversions and conflicting alternatives. A ratified character exception overrides the dictionary for that actor. Follow AUTHORITY.md for current sources. Missing mandatory mechanics block certification. Keep optional assumptions in named experimental profiles.

Separate immutable compiled rules from mutable encounter state. Share immutable data across runs. Copy only changed resources, conditions, equipment, position and queued events. Resolve declared costs, reactions, rolls, effects and expiry in explicit order. Recheck legality after interrupts. Log before and after values with rule IDs.

Give the policy only observed information and its own resources. Record legal options, rejected prerequisites and reasons for selection. Separate public narration from referee traces. A restrained pit profile can decline a legal power. An unrestricted profile must still respect timing, knowledge and resources.
