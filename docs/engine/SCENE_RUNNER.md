# Running spatial encounters

The shared roster accepts these optional settings in the same manifest as the compiled sheets. Distances are in feet. A saved checkpoint retains zones, held actions, recurring effects, resource balances and dropped items. Use roster.step for transactional declarations. A rejected step leaves the supplied checkpoint unchanged.

## Ground, flight and information

Add zones at the manifest root. Each zone has min and max coordinates, tags and optional inclusive start and end rounds. For example,

    {"min":[10,-5,0],"max":[12,5,20],"tags":["solid"],"start":2,"end":6}

Solid blocks passage and sight. Barrier blocks passage and hostile effects but permits sight. Opaque blocks sight even with true sight. Fog and dark obstruct ordinary sight. Darkvision handles dark within its range. The true_sight range also handles invisibility and fog under this implementation. Use opaque for ash that defeats enhanced sight. Overlapping rough sections double ground distance once. A conductive tag can satisfy an ability condition. No_teleport is spelled `no_teleport` in the manifest. It blocks crossing by Shadow Step.

Give an actor speed and fly. A mobility map may override these by current form. For example, `{"storm":{"fly":120}}`. A path lists successive destinations. The runner charges the sum of each segment’s fraction of its speed allowance. The toward declaration requests a destination and spends up to one allowance along a route around boxes. The planner compares corners and direct segments. Actors are points. The graph does not enforce wingspan, collision between bodies, turning radius, minimum forward speed, falling or ground support. A form change later in the same turn does not grant retroactive flight.

An actor's perceived list can restrict visible identities further. The known list records awareness without a fix. Use awareness(state, actor_id) for located coordinates and unlocated names. Never give the private checkpoint to an independent controller. The referee still decides discovery, loss of contact and whether a special sense pinpoints a creature.

## Actions and effects

- Set shadow_step on an actor. A shadow destination consumes the swift window and requires darkness at both ends. This interpretation permits intervening light. It does not grant the separate Sovereign movement option.
- Use a Ready trigger of @move to check at each declared waypoint. Include the actual crossing as a waypoint if it matters. Named main and swift triggers remain available.
- A stride declaration names a swift ability with stride enabled. It pays its normal costs and grants movement. Within one allowance the main action remains unrestricted. Beyond that, normal move-plus-standard limits apply.
- A dropped form is recorded at the owner’s position. Forms that require the same item can share an item name. Retrieve names the dropped form and spends movement within reach. No other form can conjure the dropped item. Theft, voluntary handoffs and contested pickup remain referee decisions.
- The spells map assigns level and concentration bonus by ability. Damage during a named Ready interruption tests d20 plus concentration against 10 plus damage plus level. A failed check consumes the listed pool cost and cancels the cast. This simplified rule covers interruption during casting. It does not maintain every concentration spell or reproduce individual slot-loss exceptions.
- Fields assigns a box to a successful ability. Use half for the three half-extents, rounds for duration, tags for properties and target true to center on the selected target. Requires_ground maps an ability to a required tag under its user at altitude zero. Manifest keys are lowercase.
- Sustain maps an ability to rounds, range and a list of later effects. Optional cl tests resistance once at activation. Optional sight requires continued visibility for subsequent pulses. The normal ability supplies the opening effect. Later effects occur at the start of the owner's subsequent turns, spend no extra action and retain their original target. A blocked pulse loses its time. Use only for already autonomous effects. Do not duplicate an SR check in the effects.
- Regeneration and regen_start supply capped own-turn healing. The independent Retsu fixture now uses this mechanism for Bankai. Shared round recovery remains a separate rule.
- In roster play, energy with radius affects enemies in range and respects intervening barriers. Center may be self or other. Secondary and limit permit a different packet for additional targets and cap the total. Targets resolve separately. This does not model friendly fire or a single shared damage roll.
- Contact riders and damaging-hit riders have separate windows. The hold effect establishes a contested link, timed pulse, escape DC and recharge. Trip permits a follow-up and costs the prone actor movement to stand. These are limited encounter procedures. The referee still handles contested ties, multiple participants, hand occupancy, forced movement and other grapple options.

## Reproduction boundaries

[The pit suite](PIT.md) uses the shared roster. [Historical playback](REPLAYS.md) retains its archived declarations and scenario controllers. The new primitives are available to future sheets through explicit mappings. There is no automatic inference of a spell’s missing rules from its name.
