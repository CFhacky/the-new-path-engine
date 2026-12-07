# Scheduler protocol 1

UTF-8 JSON, one request and response per line. Each request supplies the complete clock. Example

    {"version":1,"scope":"replay","state":{"order":["A","B"],"pending":["A","B"],"round":1,"ready":{},"opened":false},"action":{"op":"begin"}}

Order holds unique string IDs. Pending holds remaining ordinary actors in order. Round is unsigned. Ready maps actors to exact trigger strings. Begin expires that actor's declaration and returns its ID. Finish accepts optional ready text and returns null. Interrupt takes actor and event, consumes the matching declaration, moves the actor before the current actor and removes any remaining ordinary slot this round. It returns actor, before, event and ordinary=false.

Success contains state and result. Error contains error text. Retain the previous checkpoint on error. Only simulation and replay scopes are accepted. Callers must supply reachable states. The kernel checks structural invariants and never rolls dice.

## Proposed sheet contract

Record source ID, edition, revision, evidence location, original value, conversion rule, authority stamp, resolved value and dependencies per field. Abilities require eligibility, timing, costs, targets, effect sequence, stacking, expiry and test IDs. Distinguish absent, unresolved, unsupported and explicitly disabled. A run manifest should pin sheet hashes, engine revision, profile, scenario and dice source.

## Additional version 1 requests

All requests retain version and scope. A tape request sends cursor, length, requested die size and face as [sides, value]. The caller owns the immutable tape. Rust returns the next cursor and value. Explicit closure sends null for requested and face and requires cursor equal to length. Close only at the end of the whole replay.

A critical request sends location, severity, packet, max_hp and no_brain. The result has the same consequence fields as fused_round. The optional backend applies within its context only. Rebuild the native binary before opting in. Older binaries lack the transition request.

A transition request supplies version, scope and a transition object with an op discriminator. See native/src/transitions.rs for typed fields. Select returns method, available parry, chosen rating and updated parry count. Gate, target and contest resolve defense access, penalties and the rolled outcome. Location returns null for an absent location so Python draws again. Damage applies a resolved packet. Cripple retains unique affected limbs. Apply and finish compute critical expiry against completed own turns. Python retains dice generation, action selection, packet construction, shared state and condition orchestration. The Python fallback is exercised against the same independent expectations in tests/test_transitions.py.
