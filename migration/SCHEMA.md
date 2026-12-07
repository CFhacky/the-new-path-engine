# Scheduler protocol 1

UTF-8 JSON, one request and response per line. Each request supplies the complete clock. Example

    {"version":1,"scope":"replay","state":{"order":["A","B"],"pending":["A","B"],"round":1,"ready":{},"opened":false},"action":{"op":"begin"}}

Order holds unique string IDs. Pending holds remaining ordinary actors in order. Round is unsigned. Ready maps actors to exact trigger strings. Begin expires that actor's declaration and returns its ID. Finish accepts optional ready text and returns null. Interrupt takes actor and event, consumes the matching declaration, moves the actor before the current actor and removes any remaining ordinary slot this round. It returns actor, before, event and ordinary=false.

Success contains state and result. Error contains error text. Retain the previous checkpoint on error. Only simulation and replay scopes are accepted. Callers must supply reachable states. The kernel checks structural invariants and never rolls dice.

## Proposed sheet contract

Record source ID, edition, revision, evidence location, original value, conversion rule, authority stamp, resolved value and dependencies per field. Abilities require eligibility, timing, costs, targets, effect sequence, stacking, expiry and test IDs. Distinguish absent, unresolved, unsupported and explicitly disabled. A run manifest should pin sheet hashes, engine revision, profile, scenario and dice source.
