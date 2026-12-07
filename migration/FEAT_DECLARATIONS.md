# Phase 4 feat declarations

Use the existing turn plan in the roster or two-character resolver. Both declarations are optional, default to zero, require a passing named feat receipt and record its source hash. Recompile older sheets to obtain the new profile metadata. The automatic controller does not choose amounts yet.

## Arik

Supply `{"main":"narrow routine","power_attack":2}`. The exchange is declared before attacks and expires at the start of the next own turn. The ceiling is BAB. Ranged profiles ignore it. The melee attack penalty applies even when the damage factor is zero. Explicit categories are light (zero), unarmed, natural and one_hand (one), and two_hand (two). An unknown category rejects resolution so a changed form cannot silently inherit another profile’s multiplier.

The measured fixture identifies Monk unarmed and one-handed Narrow profiles. Mixed routines need each component classified. Talon and artifact categories remain unresolved. The seed 9 regression compares the same opening with and without the declaration. Attack falls by two and damage before DR rises from 14 to 16.

## Rilvyr

Supply `{"main":"Ordinary","expertise":3}`. Ordinary, Single and Reserve are explicitly marked melee attack actions. Prepared strikes do not automatically qualify. Activation follows Ready interruption checks. The ceiling is the lesser of five and BAB. The attack penalty and AC dodge bonus have equal magnitude. The bonus is suppressed during the implemented stun and learned Dexterity denial conditions. It does not raise native Dodge.

The source says the exchange lasts until the next action. The optional hybrid implementation uses the next own turn boundary, including intervening reactions in the current exchange. This interpretation requires review. Other sources of Dexterity denial and special opposed contests need separate coverage.

See [inventory](CHARACTER_INVENTORY.md) and tests/test_qualification_tactics.py. No character grant or encounter outcome changes campaign history.
