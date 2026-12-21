"""Seeded multi-actor encounters on the shared character resolver."""

import argparse, contextlib, json, math, random
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

if __package__:
    from . import event_trace
    from . import abilities as a, characters as cli, kernel_bridge as clock, sensing, terrain
else:
    import event_trace
    import abilities as a, characters as cli, kernel_bridge as clock, sensing, terrain
require = a.require


class Body(a.f.Defender):
    # Keep the common HP track live even inside nested callbacks.
    def __getattribute__(self, k):
        if k in ("hp", "nonlethal") and "track" in vars(self):
            return self.track[int(k == "nonlethal")]
        return super().__getattribute__(k)

    def __setattr__(self, k, v):
        if k == "hp" and "watch" in vars(self):
            # "carry": what temporary hit points took of this packet
            # (Turn.absorb); it is damage dealt all the same.
            lost = self.hp - v + vars(self).pop("carry", 0)
            if lost > 0:
                self.watch.append(lost)
        if k in ("hp", "nonlethal") and "track" in vars(self):
            self.track[int(k == "nonlethal")] = v
        else:
            super().__setattr__(k, v)


class Pools(dict):
    def __getitem__(self, k):
        return self.shared[k][k] if k in self.shared else super().__getitem__(k)

    def __setitem__(self, k, v):
        if k in self.shared:
            self.shared[k][k] = v
        else:
            super().__setitem__(k, v)


def point(p):
    require(
        isinstance(p, list)
        and len(p) == 3
        and all(type(x) in (int, float) and math.isfinite(x) for x in p),
        "expected finite [x,y,z]",
    )
    return p


def range_entry(a, b, centre, radius):
    """Earliest fraction of segment a→b within ``radius`` of ``centre``."""
    if radius == math.inf:
        return 0.0
    d = [y - x for x, y in zip(a, b)]
    f = [x - c for x, c in zip(a, centre)]
    A = sum(v * v for v in d)
    B = 2 * sum(u * v for u, v in zip(f, d))
    C = sum(v * v for v in f) - radius * radius
    if C <= 1e-9:
        return 0.0
    if A == 0:
        return None
    disc = B * B - 4 * A * C
    if disc < 0:
        return None
    t = (-B - math.sqrt(disc)) / (2 * A)
    return t if 0 <= t <= 1 else None


def tumble_surface(zones, origin, destination):
    require(terrain.clear(zones, origin, destination, {"deep_bog"}), "cannot Tumble in deep bog")
    tags = terrain.tags(zones, destination)
    modifiers = a.skill_check.TUMBLE_DCS["modifiers"]
    result = {}
    for family in ("obstructed", "slippery"):
        for severity in ("severely", "lightly"):
            tag = severity + "_" + family
            if tag in tags:
                result[tag] = next(
                    v for k, v in modifiers.items() if k.startswith(tag.replace("_", " "))
                )
                break
    if "sloped" in tags:
        result["sloped"] = modifiers["sloped or angled"]
    return result


def sheet_tumble(card):
    """Only explicit d20 totals qualify. Native Acrobatics is a separate scale."""
    if card.get("system") not in ("35", "hybrid"):
        return None
    matches = [v for k, v in card.get("skills", {}).items() if k.strip().casefold() == "tumble"]
    require(len(matches) <= 1, "ambiguous Tumble totals")
    total = matches[0] if matches else None
    if total is not None:
        a.integer(total)
    return total


SENSING_SOURCE = "DMG 3.5 p.296 Invisibility; receipts in scripts/sensing_pins.json"


def ordinary_melee(rule):
    return (
        rule["time"] == "main"
        and not rule.get("cost")
        and len(rule["effects"]) == 1
        and rule["effects"][0].get("op") == "profile"
        and not rule["effects"][0].get("ranged")
    )


def per_actor(value, actors, allowed, default, message):
    """A setting for every actor, or a mapping of actor IDs to their own value.

    Owner rulings, 7 December 2026: the tactical revision (skill tier) and the
    caution step are set per fighter in the fight setup. A single value keeps
    the old form; a mapping becomes one entry per actor, in actor order.
    """
    if not isinstance(value, dict):
        require(value in allowed and not isinstance(value, bool), message)
        return value
    names = [x["id"] for x in actors]
    require(set(value) <= set(names), message)
    require(all(v in allowed and not isinstance(v, bool) for v in value.values()), message)
    return [value.get(k, default) for k in names]


def familiarize(state, familiar):
    """Prior knowledge of a specific opponent, as if already inspected.

    ``familiar`` maps an actor ID to the IDs of opponents it knows (owner
    ruling, 7 December 2026: familiarity is knowledge of the specific
    opponent; Arik and Rilvyr have none of each other).
    """
    names = [x["id"] for x in state["actors"]]
    require(
        isinstance(familiar, dict)
        and set(familiar) <= set(names)
        and all(isinstance(v, list) and set(v) <= set(names) - {k} for k, v in familiar.items()),
        "unknown familiar actor",
    )
    for k, known in familiar.items():
        u = state["units"][names.index(k)]
        for other in known:
            j = names.index(other)
            card, target = state["sheets"][j]["card"], state["units"][j]
            u.setdefault("assessed", {})[str(j)] = a.knowledge(
                card,
                card.get("forms", {}).get(target.get("form"), {}),
                target["native"].get("critical_immune"),
                sum(m["value"] for m in target["mods"] if m["stat"] == "sovereignty"),
            )


def start(reports, actors, seed=0, scoped=False, zones=None, opening="declared"):
    """``opening="initiative"`` derives the opening flat-footed state (PH
    p.137, ``opening_receipt``): every creature is flat-footed until its first
    regular turn, which clears it. ``"declared"`` keeps the per-actor
    ``flat_footed`` scene declaration."""
    require(opening in ("declared", "initiative"), "opening is declared or initiative")
    zones = deepcopy(zones or [])
    terrain.validate(zones)
    actors = deepcopy(actors)
    n = len(actors)
    require(n >= 2 and len(reports) == n, "one sheet per actor")
    # A persistent area's caster is one of the actors (the kernel's zone
    # record check refuses any other owner).
    require(all(z.get("owner", 0) < n for z in zones), "invalid persistent area")
    names = [x["id"] for x in actors]
    require(
        len(set(names)) == n and all(isinstance(k, str) and k for k in names),
        "unique actor IDs required",
    )
    require(len({x["team"] for x in actors}) > 1, "need opposing teams")
    units = [a.unit(r) for r in reports]
    for i, x in enumerate(actors):
        if opening == "initiative":
            require("flat_footed" not in x, "flat_footed is derived from initiative")
            units[i]["flat_footed"] = True
        if x.get("flat_footed"):
            require(x["flat_footed"] is True, "flat_footed must be boolean")
            units[i]["flat_footed"] = True
        if "dodge_override" in x:
            # A fixture assumption, not a conversion: it must say so.
            o = x["dodge_override"]
            require(
                isinstance(o, dict) and set(o) == {"value", "label"}
                and type(o["value"]) is int and o["value"] >= 0
                and isinstance(o["label"], str) and o["label"].strip(),
                "dodge_override needs an integer value and a label",
            )
            units[i]["dodge_override"] = dict(o)
        if "dodge_target" in x:
            require(
                any(
                    row["name"].casefold() == "dodge" and row["status"] == "pass"
                    for row in reports[i].get("feat_checks", [])
                ),
                "requires qualified Dodge",
            )
            target = x["dodge_target"]
            require(
                target in names and actors[names.index(target)]["team"] != x["team"],
                "invalid Dodge opponent",
            )
            units[i]["dodge_target"] = names.index(target)
        for label, field in reports[i].get("fields", {}).items():
            existing = x.setdefault("fields", {}).setdefault(label, deepcopy(field))
            require(existing == field, "conflicting field " + label)
        for label, casting in reports[i].get("castings", {}).items():
            existing = x.setdefault("spells", {}).setdefault(label, deepcopy(casting))
            require(isinstance(existing, dict) and all(existing.get(key) == value for key, value in casting.items()),
                    "conflicting casting data " + label)
        require(scoped or reports[i]["coverage"] != "scoped", "use --scoped for restricted sheets")
        require(
            not set(x)
            - set(
                "flat_footed dodge_target living languages id team sheet position plane speed fly reach occupied_half disarm_profiles disarm_size counter_disarm arrival exit shared_hp shared_pools ranges standard opportunity perceived sight true_sight darkvision invisible mobility shadow_step tumble requires_ground spells regeneration regen_start fields sustain known lethal_bindings omitted_lethal_triggers summoned_by dodge_override audible senses thermal_signature".split()
            ),
            "unknown actor option",
        )
        for field, allowed in (
            ("perceived", names),
            ("standard", [k for k, v in reports[i]["rules"].items() if v["time"] == "main"]),
        ):
            values = x.get(field, [])
            require(
                isinstance(values, list) and all(v in allowed for v in values), "invalid " + field
            )
        opportunity = x.get("opportunity")
        if opportunity == "auto":
            # Ordinary 3.5 threat: a creature with exactly one ordinary melee
            # profile makes its attacks of opportunity with it. Several
            # profiles or forms need an explicit declaration.
            melee = [k for k, v in reports[i]["rules"].items() if ordinary_melee(v)]
            require(
                len(melee) == 1 and not reports[i]["card"].get("forms"),
                "automatic opportunity needs exactly one ordinary melee profile",
            )
            opportunity = x["opportunity"] = melee[0]
        if opportunity is not None:
            opportunity_names = (
                list(opportunity.values())
                if isinstance(opportunity, dict)
                else [opportunity]
            )
            require(
                isinstance(opportunity, (str, dict))
                and all(
                    isinstance(v, str) and v in reports[i]["rules"]
                    for v in opportunity_names
                ),
                "invalid opportunity profile",
            )
            if isinstance(opportunity, dict):
                require(
                    opportunity
                    and set(opportunity) <= set(reports[i]["card"].get("forms", {})) | {"*"},
                    "invalid opportunity form",
                )
            for name in opportunity_names:
                require(
                    ordinary_melee(reports[i]["rules"][name]),
                    "opportunity requires one ordinary melee profile",
                )
        require(
            isinstance(x.get("languages", []), list)
            and all(isinstance(v, str) and v for v in x.get("languages", [])),
            "invalid languages",
        )
        point(x["position"])
        require(
            isinstance(x.get("plane", "material"), str) and bool(x.get("plane", "material").strip()),
            "invalid actor plane",
        )
        require(
            "solid" not in terrain.tags(terrain.active(zones, 1), x["position"]), "inside solid"
        )
        for k in ("sight", "true_sight", "darkvision", "shadow_step", "regeneration"):
            if k in x:
                a.integer(x[k], 0)
        for k in ("audible", "thermal_signature"):
            if k in x:
                require(type(x[k]) is bool, k + " must be boolean")
        if "senses" in x:
            sensing.validate_senses(x["senses"])
        if "occupied_half" in x:
            point(x["occupied_half"])
            require(all(v > 0 for v in x["occupied_half"]), "invalid occupied half extents")
        if "tumble" in x:
            a.integer(x["tumble"])
        profiles = x.get("disarm_profiles", {})
        require(isinstance(profiles, dict), "invalid disarm profiles")
        for name, profile in profiles.items():
            form = reports[i]["card"].get("forms", {}).get(name, {})
            require(
                isinstance(profile, dict) and set(profile) <= {"attack", "grip", "locked"}
                and profile.get("grip") in ("light", "one_hand", "two_hand")
                and type(profile.get("locked", False)) is bool
                and form.get("item") and "disarmed" in form.get("lost", {}),
                "disarm profile needs a held weapon and a tracked loss form",
            )
            a.integer(profile.get("attack"))
        if profiles or "disarm_size" in x:
            a.integer(x.get("disarm_size"), -4, 4)
        require(type(x.get("counter_disarm", False)) is bool, "invalid disarm counter policy")
        for k in ("requires_ground", "spells", "fields", "sustain"):
            require(set(x.get(k, {})) <= set(reports[i]["rules"]), "unknown scene ability")
        concentration_actions = {
            name
            for name, rule in reports[i]["rules"].items()
            if rule.get("provokes")
            in ("cast a spell (1 action casting time)", "use spell-like ability")
        }
        require(
            concentration_actions <= set(x.get("spells", {})),
            "provoking magic requires concentration data",
        )
        cone_rules = [
            effect for rule in reports[i]["rules"].values() for effect in rule["effects"]
            if effect.get("cone") or effect.get("line")
        ]
        for effect in cone_rules:
            for other, report in enumerate(reports):
                if other != i:
                    target = report["card"]
                    require(effect.get("save") is None or effect["save"] in target.get("saves", {}),
                            "cone or line requires a save total on all possible targets")
                    require(not effect.get("sr") or "sr" in target,
                            "cone or line requires explicit SR")
        for spec in x.get("spells", {}).values():
            a.integer(spec["level"], 0)
            a.integer(spec["concentration"])
            if "armor_casting" in spec:
                facts = spec["armor_casting"]
                require(isinstance(facts, dict) and set(facts) == {"tradition", "somatic", "source"}
                        and facts["tradition"] in ("arcane", "bard", "divine")
                        and type(facts["somatic"]) is bool
                        and isinstance(facts["source"], str) and bool(facts["source"].strip()),
                        "invalid sourced armour spellcasting facts")
        for spec in x.get("fields", {}).values():
            require(all(v >= 0 for v in point(spec["half"])), "negative extent")
            a.integer(spec["rounds"], 1)
        for name, spec in x.get("sustain", {}).items():
            require(
                reports[i]["rules"][name]["time"] in ("main", "swift"), "sustain needs an action"
            )
            a.integer(spec["rounds"], 1)
            a.integer(spec["range"], 0)
            if "cl" in spec:
                a.integer(spec["cl"], 0)
            for e in spec["effects"]:
                a.validate_effect(e, reports[i]["card"].get("pools", {}), direct_cast=False)
        if "exit" in x:
            point(x["exit"])
        if "known" in x:
            require(set(x["known"]) <= set(names), "unknown identity")
        if "regen_start" in x:
            a.integer(x["regen_start"], 1)
        a.integer(x.get("arrival", 1), 1)
        if "summoned_by" in x:
            caster = x["summoned_by"]
            require(
                caster in names and caster != x["id"]
                and actors[names.index(caster)]["team"] == x["team"]
                and "arrival" not in x and "summoned_by" not in actors[names.index(caster)],
                "invalid summoner",
            )
            require(
                any(
                    e["op"] == "summon"
                    for rule in reports[names.index(caster)]["rules"].values()
                    for e in rule["effects"]
                ),
                "summoner has no summoning rule",
            )
        for rule in reports[i]["rules"].values():
            for e in rule["effects"]:
                if e["op"] == "dismiss":
                    ended = reports[i]["rules"].get(e["rule"], {}).get("effects", [])
                    require(any(x["op"] == "summon" for x in ended),
                            "dismissal names no summoning rule")
        for k in ("speed", "fly", "reach"):
            a.integer(x.get(k, 0), 0)
        for name, radius in x.get("ranges", {}).items():
            require(name in reports[i]["rules"], "unknown ranged action")
            a.integer(radius, 0)
        triggers = reports[i]["card"].get("lethal_triggers", {})
        bindings = x.get("lethal_bindings", {})
        omissions = x.get("omitted_lethal_triggers", {})
        require(
            isinstance(bindings, dict)
            and isinstance(omissions, dict)
            and set(bindings) <= set(triggers)
            and set(omissions) <= set(triggers)
            and not set(bindings).intersection(omissions),
            "invalid lethal trigger scene scope",
        )
        for trigger_name, binding in bindings.items():
            require(
                isinstance(binding, dict)
                and set(binding) == {"save", "dc", "targets", "success", "odd_to"}
                and binding["success"] in ("half", "negate")
                and binding["odd_to"] in triggers[trigger_name]["kinds"]
                and binding["save"] in {"fort", "ref", "will"},
                "lethal trigger needs GM-supplied save, DC, targets, success and odd_to",
            )
            a.integer(binding["dc"], 0)
            # "burst": every creature in the radius but the source, allies
            # included (owner ruling, 7 December 2026).
            require(
                binding["targets"] == "burst"
                or (
                    isinstance(binding["targets"], list)
                    and len(binding["targets"]) == len(set(binding["targets"]))
                    and all(target in names for target in binding["targets"])
                ),
                "invalid lethal trigger targets",
            )
            burst = [name for name in names if name != names[i]]
            for target in burst if binding["targets"] == "burst" else binding["targets"]:
                saves = reports[names.index(target)]["card"].get("saves", {})
                require(binding["save"] in saves, "missing lethal target save")
        require(
            all(isinstance(reason, str) and reason.strip() for reason in omissions.values()),
            "lethal trigger omission needs a reason",
        )
        if "shared_hp" in x:
            j = names.index(x["shared_hp"])
            require(
                j != i and actors[j]["team"] == x["team"] and "shared_hp" not in actors[j],
                "invalid HP owner",
            )
            for k in ("hp", "max_hp"):
                require(units[i]["native"][k] == units[j]["native"][k], "shared HP totals differ")
        for k, owner in x.get("shared_pools", {}).items():
            j = names.index(owner)
            require(
                j != i
                and actors[j]["team"] == x["team"]
                and k not in actors[j].get("shared_pools", {}),
                "invalid pool owner",
            )
            require(
                k in units[i]["left"]
                and k in units[j]["left"]
                and reports[i]["card"]["pools"][k] == reports[j]["card"]["pools"][k],
                "pool definitions differ",
            )
        for j, y in enumerate(actors):
            if y["team"] != x["team"]:
                cli.check_pair([reports[i], reports[j]], scoped)
    bonus = [a.initiative(x, u) for x, u in zip(reports, units)]
    rng = random.Random(f"{seed}/initiative")
    rolls = [
        max(rng.randint(1, 20), rng.randint(1, 20))
        if any(m["stat"] == "initiative_roll_twice" and m["value"] > 0 for m in u["mods"])
        else rng.randint(1, 20)
        for u in units
    ]
    order = sorted(
        range(n),
        key=lambda i: (
            rolls[i] + bonus[i],
            bonus[i],
            rng.random(),
        ),
        reverse=True,
    )
    # A summoned creature acts on its summoner's turn, immediately after it.
    for i, x in enumerate(actors):
        if "summoned_by" in x:
            order.remove(i)
            order.insert(order.index(names.index(x["summoned_by"])) + 1, i)
    summons = {x["id"]: dict(by=x["summoned_by"], state="pending")
               for x in actors if "summoned_by" in x}
    return dict(
        actors=actors,
        **({"zones": zones} if zones else {}),
        **({"summons": summons} if summons else {}),
        sheets=deepcopy(reports),
        units=units,
        seed=seed,
        index=0,
        score=[0] * n,
        initiative=rolls,
        order=order,
        winner=None,
        escaped=[],
    )


class Turn(a.Turn):
    def __init__(self, state):
        super().__init__(state)
        self.people = state["actors"]
        self.ids = [x["id"] for x in self.people]
        self.round = 1 + state["index"] // len(self.u)
        self.d = [Body(**u["native"]) for u in self.u]
        for d, u in zip(self.d, self.u):
            d.track = [d.hp, d.nonlethal]
            u["left"] = Pools(u["left"])
            u["left"].shared = {}
        for i, x in enumerate(self.people):
            if "shared_hp" in x:
                self.d[i].track = self.d[self.ids.index(x["shared_hp"])].track
            for k, owner in x.get("shared_pools", {}).items():
                self.u[i]["left"].shared[k] = self.u[self.ids.index(owner)]["left"]
        self.target = None
        self.timeline = state.get("timeline")
        self.declaration = None
        if self.timeline:
            self.round = self.timeline["round"]
            self.i = self.ids.index(self.timeline["pending"][0])
        self.watch_castings()

    def absorb(self, j, amount):
        """abilities.Turn.absorb; what the temporary hit points take rides
        with the packet's hit point loss into a watched caster's damage."""
        left = super().absorb(j, amount)
        if left != amount and "watch" in vars(self.d[j]):
            self.d[j].carry = amount - left
        return left

    def watch_castings(self):
        for key, record in self.s.get("summons", {}).items():
            if record["state"] == "casting" or self.held(key):
                self.d[self.ids.index(record["by"])].watch = []
        for i, unit in enumerate(self.u):
            boon = unit.get("weapon_boon", {})
            if boon.get("until", 0) > self.round and boon.get("concentration") is not None:
                self.d[i].watch = []

    def weapon_boon_rider(self, i, rule, effect):
        boon = self.u[i].get("weapon_boon")
        if not boon or boon["until"] <= self.round or not self.alive(i) or self.helpless(i):
            return None
        forms = self.c[i].get("forms", {})
        item = self.form(i).get("item")
        if (boon["item"] != item or not rule.get("forms")
                or any(forms[form].get("item") != item for form in rule["forms"])
                or any(key in effect for key in ("spell", "touch", "damage_kind", "check_bonus"))):
            return None
        return {k: boon[k] for k in ("kind", "value", "hit_effect", "mind_affecting") if k in boon}

    def weapon_boon_contact(self, i, j, effect):
        """A Thunder Boon hit displaces its target along the incoming ground line."""
        if not self.displace_ground(i, j, 5, {"thunder_push": 5}):
            return False
        reach = effect.get("max_range", math.inf) if effect.get("ranged") else self.people[i].get("reach", 5)
        return self.distance(i) > reach

    def displace_ground(self, i, j, feet, details):
        """Push on the source–target ground line and apply genuine area entry."""
        if not self.present(j):
            return False
        attacker, origin = self.people[i]["position"], self.people[j]["position"]
        length = math.dist(attacker, origin)
        event = dict(actor=i, target=j, origin=list(origin), **details)
        if (not length or attacker[2] or origin[2] or not self.same_plane(i, j)
                or any(k in self.u[j] for k in ("held_by", "holding", "entangled"))):
            self.events.append(dict(event, reason="unresolved forced movement"))
            return False
        destination = [round(end + feet * (end - start) / length, 3) for start, end in zip(attacker, origin)]
        try:
            self.occupied_passages(j, origin, [destination], False)
        except ValueError:
            self.events.append(dict(event, reason="occupied forced route"))
            return False
        if not terrain.clear(self.zones, origin, destination, {"solid", "barrier"}) or any(
            k != j and self.present(k) and self.same_plane(j, k) and self.people[k]["position"] == destination
            for k in range(len(self.people))
        ):
            self.events.append(dict(event, reason="blocked forced route"))
            return False
        self.people[j]["position"] = destination
        self.events.append(dict(event, destination=destination))
        self.enter_areas(j, origin, destination)
        return True

    def telekinetic_knockback(self, i, j, spec):
        if not self.present(j):
            return
        if spec["large_target_exception"] and "telekinetic knockback" in self.c[j].get("effect_immunities", []):
            self.events.append(dict(actor=i, target=j, telekinetic_knockback="immune"))
            return
        metres = self.die(5)
        if self.displace_ground(i, j, metres * 3.28, {"telekinetic_knockback": metres}):
            self.u[j]["prone"] = True
            self.events.append(dict(actor=j, prone=True, source="telekinetic knockback"))

    def weapon_boon_maximum(self, j, event):
        """Necrotic Boon uses this strike's settled damage against a distinct HP track."""
        damage = event.get("damage_dealt", 0) + event.get("fury", {}).get("bonus_damage", 0)
        if damage <= 0:
            return
        w = self.d[j]
        before = w.max_hp
        unit = self.u[j]
        result = dict(damage=damage, before=before)
        if self.people[j].get("shared_hp") or any(x.get("shared_hp") == self.ids[j] for x in self.people):
            result["reason"] = "shared HP maximum"
        elif event.get("nonlethal_damage"):
            result["reason"] = "nonlethal damage"
        elif damage >= min(before, before - unit.get("con_hp", 0)):
            result["reason"] = "maximum would reach zero"
        else:
            w.max_hp -= damage
            unit["permanent_hp_loss"] = unit.get("permanent_hp_loss", 0) + damage
            result["after"] = w.max_hp
        event["necrotic_boon"] = result

    def maintain_weapon_boons(self):
        for i, unit in enumerate(self.u):
            boon = unit.get("weapon_boon")
            if not boon:
                continue
            reason = None
            if self.round >= boon["until"]:
                reason = "duration"
            elif boon["concentration"] is not None and (not self.alive(i) or self.helpless(i)):
                reason = "incapacitated"
            elif boon["concentration"] is not None:
                for damage in getattr(self.d[i], "watch", []):
                    dc = 10 + damage + boon["level"]
                    skill_mod = self.skill_mod(i, "concentration")
                    total = self.die(20) + boon["concentration"] + skill_mod
                    event = dict(actor=i, concentration=total, dc=dc, maintained=boon["rule"])
                    self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
                    if total < dc:
                        reason = "concentration"
                        break
            if reason:
                del unit["weapon_boon"]
                self.events.append(dict(actor=i, weapon_boon_ended=boon["rule"], reason=reason))

    def held(self, key):
        """A creature its caster is still concentrating on: active, within
        the concentration rounds (its last ``concentration`` rounds are the
        linger after the limit, when nobody concentrates), and not yet
        released (SUMMON_CONCENTRATION)."""
        record = self.s.get("summons", {}).get(key)
        return bool(
            record and record["state"] == "active" and record.get("concentration") is not None
            and record["from"] <= self.round < record["until"] - record["concentration"]
        )

    def release_summons(self, i, key, reason):
        """The caster stops concentrating: the creature stays the summoning
        rule's ``concentration`` rounds more, within its limit."""
        record = self.s["summons"][key]
        record["until"] = min(record["until"], self.round + record["concentration"])
        record["concentration"] = None
        self.events.append(dict(actor=i, released=key, until=record["until"], reason=reason))

    def release_concentration(self):
        """OpenTemple's sp-Concentrating ends when its caster is killed
        (SpellEffects.cs:68 SIG_Killed) or takes an action that breaks
        concentration (SpellEffectCallbacks2.cs:4369-4407, OnSequenceConcentrating):
        casting a spell or attacking, which TemplePlus flags because
        "active concentration requires a standard action", not moving
        (D20ActionDef.cs:842-849). Here: a main-time rule its caster fires
        on its own turn."""
        acted = any(
            e.get("actor") == self.i and "ability" in e and e.get("time") == "main"
            for e in self.events
        )
        for key, record in self.s.get("summons", {}).items():
            if not self.held(key):
                continue
            i = self.ids.index(record["by"])
            if not self.alive(i):
                self.release_summons(i, key, "killed")
            elif i == self.i and acted:
                self.release_summons(i, key, "action")

    def held_concentration(self):
        """Damage to a concentrating caster: a Concentration check against
        DC 10 + damage + spell level, failure ending its concentration on
        every creature it holds (SpellEffectCallbacks.cs:4047-4066,
        ConcentratingOnDamage2)."""
        for key, record in self.s.get("summons", {}).items():
            if not self.held(key):
                continue
            i = self.ids.index(record["by"])
            spell = self.people[i]["spells"][record["rule"]]
            for damage in vars(self.d[i]).pop("watch", []):
                dc = 10 + damage + spell["level"]
                skill_mod = self.skill_mod(i, "concentration")
                total = self.die(20) + spell["concentration"] + skill_mod
                event = dict(actor=i, concentration=total, dc=dc, maintained=record["rule"])
                self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
                if total < dc:
                    for other, held in self.s["summons"].items():
                        if held["by"] == record["by"] and self.held(other):
                            self.release_summons(i, other, "concentration")
                    break

    def casting_concentration(self):
        """Damage while a 1-round casting is under way: DC 10 + damage + spell
        level. A failure loses the casting and every creature it brings."""
        self.release_concentration()
        for key, record in self.s.get("summons", {}).items():
            if record["state"] != "casting":
                continue
            i = self.ids.index(record["by"])
            spell = self.people[i]["spells"][record["rule"]]
            for damage in vars(self.d[i]).pop("watch", []):
                dc = 10 + damage + spell["level"]
                skill_mod = self.skill_mod(i, "concentration")
                total = self.die(20) + spell["concentration"] + skill_mod
                event = dict(actor=i, concentration=total, dc=dc, interrupted=record["rule"])
                self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
                if total < dc:
                    for other, lost in self.s["summons"].items():
                        if lost["by"] == record["by"] and lost["state"] == "casting":
                            lost["state"] = "failed"
                            self.events.append(dict(actor=i, summon_failed=other, reason="concentration"))
                    break
        self.held_concentration()
        self.watch_castings()

    def die(self, n):
        if "tape" not in self.s:
            return super().die(n)
        value = clock.draw(self.s, n)
        self.dice.append([n, value])
        return value

    def owns_pool(self, i, key):
        return key not in self.people[i].get("shared_pools", {})

    def alive(self, i):
        return (
            self.d[i].hp > 0 and not self.u[i]["conceded"] and self.ids[i] not in self.s["escaped"]
            and self.summoned(i)
        )

    def summoned(self, i):
        """An unsummoned, failed or expired creature is not in the encounter."""
        record = self.s.get("summons", {}).get(self.ids[i])
        return record is None or (
            record["state"] == "active" and record["from"] <= self.round < record["until"]
        )

    def summon(self, i, e):
        """The casting brings the first ``count`` pending creatures declared
        for this caster (SUMMON_COUNT; one by default), in the encounter's
        summons order; fewer when fewer are left."""
        pending = [k for k, v in self.s.get("summons", {}).items()
                   if v["by"] == self.ids[i] and v["state"] == "pending"]
        require(pending, "no declared creature to summon")
        # The rule that fired (abilities.Turn.fire names it), else the
        # sheet's first summoning rule.
        rule = e.get("_rule") or next(n for n, r in self.rules[i].items()
                                      if any(x["op"] == "summon" for x in r["effects"]))
        count = 1
        if "count" in e:
            count = a.roll(e["count"])
            self.events.append(dict(actor=i, summon_count=count))
        for key in pending[:count]:
            record = self.s["summons"][key]
            record.update(state="casting", rule=rule, **{"from": self.round + 1},
                          duration=e["duration"])
            if "concentration" in e:
                record["concentration"] = e["concentration"]
            self.events.append(dict(actor=i, summoning=key, arrives=record["from"]))
        self.d[i].watch = []

    def dismiss(self, i, e):
        """End the caster's active creature from rule ``e["rule"]``: the first
        in the encounter's summons order that is present and within range."""
        active = [k for k, v in self.s.get("summons", {}).items()
                  if v["by"] == self.ids[i] and v.get("rule") == e["rule"]
                  and self.summoned(self.ids.index(k)) and v["state"] == "active"]
        require(active, "no active summons to dismiss")
        near = [k for k in active if self.same_plane(i, self.ids.index(k)) and math.dist(
            self.people[i]["position"], self.people[self.ids.index(k)]["position"]) <= e["range"]]
        require(near, "dismissal out of range")
        record = self.s["summons"][near[0]]
        record.update(state="dismissed", until=self.round)
        self.events.append(dict(actor=i, dismissed=near[0]))

    def complete_summons(self, i):
        for key, record in self.s.get("summons", {}).items():
            if record["by"] != self.ids[i] or record["state"] != "casting":
                continue
            if record["from"] > self.round:
                continue
            if self.present(i) and not self.disabled(i):
                record.update(state="active", until=record["from"] + record["duration"]
                              + (record.get("concentration") or 0))
                self.events.append(dict(actor=i, summoned=key, until=record["until"]))
            else:
                record["state"] = "failed"
                self.events.append(dict(actor=i, summon_failed=key))

    def present(self, i):
        return self.alive(i) and self.people[i].get("arrival", 1) <= self.round

    @property
    def zones(self):
        return terrain.active(self.s.get("zones", []), self.round)

    def outlined(self, j):
        return any(m["group"] == "faerie fire" for m in self.u[j]["mods"])

    def optical_range(self, i, j):
        """Light-enhancing optics see the scene, thermal optics see heat contrast."""
        visible_light = self.best_mod(i, "optical_darkvision")
        if not self.people[j].get("thermal_signature", a.living(self.c[j])):
            return visible_light
        return max(visible_light, self.best_mod(i, "optical_infravision"))

    def concealment(self, i, j):
        """The miss chance on i's strike at j. Total when located but unseen;
        else the highest of: 20 when an obscuring zone lies between them
        within 5 feet, j's concealment modifiers unless outlined (both
        ignored by an attacker that sees through them, ``sees_through``),
        and 20 in shadowy terrain unless outlined or ordinary shadows are
        in range of the attacker's optics. Keep magical concealment.
        Concealment does not stack (TemplePlus to_hit_processing.py:120-123)."""
        if not self.sees(i, j) and self.pinpointed(i, j):
            return 50  # total concealment: located but unseen (DMG 3.5 p.296)
        chance = 0
        if not self.sees_through(i, j):
            if self.obscured(i, j):
                chance = terrain.OBSCURED_CHANCE
            if not self.outlined(j):
                chance = max(chance, a.mod_concealment(self.u[j]["mods"]))
        if self.outlined(j):
            return chance
        tags = terrain.tags(self.zones, self.people[j]["position"])
        optical_range = self.optical_range(i, j)
        ignores_shadows = (
            optical_range and "magical_darkness" not in tags
            and math.dist(self.people[i]["position"], self.people[j]["position"]) <= optical_range
        )
        return max(chance, 20 if "shadowy" in tags and not ignores_shadows else 0)

    def sees_through(self, i, j):
        """i's true sight reaches j, or a seeing sense (blindsight) finds it:
        fog and concealment modifiers give j nothing against i (OpenTemple
        SpellEffectCallbacks2.cs:707-722, 3776-3783 skip a true-seeing
        attacker; D20CombatSystem.cs:1107-1110 blindsight)."""
        return (math.dist(self.people[i]["position"], self.people[j]["position"])
                <= self.people[i].get("true_sight", -1)) or self.sense_sees(i, j)

    def obscured(self, i, j):
        """An obscuring zone meets the line from i to j, 5 feet or less long
        (terrain.OBSCURING; beyond that the zone blocks sight)."""
        a_, b_ = self.people[i]["position"], self.people[j]["position"]
        return (i != j and math.dist(a_, b_) <= terrain.OBSCURED_REACH
                and not terrain.clear(self.zones, a_, b_, {terrain.OBSCURING}))

    def fogbound(self, at, speed):
        """A movement speed from point ``at``: 5 feet at most inside solid fog
        (terrain.SOLID_FOG)."""
        if terrain.SOLID_FOG in terrain.tags(self.zones, at):
            return min(speed, terrain.SOLID_FOG_SPEED)
        return speed

    def pinpointed(self, i, j):
        """``i`` knows ``j``'s square: a fix valid until ``j`` moves, or a locating sense."""
        if i != j and self.sense_locates(i, j):
            return True
        fix = self.s.get("fixes", {}).get(self.ids[i], {}).get(self.ids[j])
        return fix is not None and fix == list(self.people[j]["position"])

    # Special senses (SRD 3.5). A sense comes from the sheet (``senses``) or
    # the scene actor; an unpublished sense must state its source and what it
    # determines.
    def senses(self, i):
        out = dict(self.c[i].get("senses", {}))
        out.update(self.people[i].get("senses", {}))
        return out

    def sensing_active(self):
        return bool(self.s.get("hearing")) or any(self.senses(k) for k in range(len(self.ids)))

    def within_sense(self, i, j, name):
        spec = self.senses(i).get(name)
        return bool(spec) and self.same_plane(i, j) and math.dist(
            self.people[i]["position"], self.people[j]["position"]) <= spec["range"]

    def line_of_effect(self, i, j):
        return terrain.clear(self.zones, self.people[i]["position"], self.people[j]["position"],
                             {"solid"})

    def recent(self, j):
        """``j``'s activity record from the last round, if any."""
        record = self.s.get("activity", {}).get(self.ids[j])
        if record and record["index"] > self.s["index"] - len(self.u):
            return record
        return None

    def sense_locates(self, i, j):
        if not self.present(j):
            return False
        for name, spec in self.senses(i).items():
            if not self.within_sense(i, j, name):
                continue
            if name == "blindsense" and self.line_of_effect(i, j):
                return True
            if name == "tremorsense":
                record = self.recent(j)
                grounded = self.people[i]["position"][2] == 0 and self.people[j]["position"][2] == 0
                if grounded and record and record.get("physical"):
                    return True
            if name == "scent" and math.dist(self.people[i]["position"],
                                             self.people[j]["position"]) <= sensing.SCENT_PINPOINT:
                return True
            if name not in sensing.PUBLISHED and spec["determines"] in ("location", "sight") and (
                not spec.get("line_of_effect") or self.line_of_effect(i, j)
            ):
                return True
        return False

    def sense_sees(self, i, j):
        for name, spec in self.senses(i).items():
            if not self.within_sense(i, j, name):
                continue
            # Temple+ CanSeeWithBlindsight: range only, no line-of-effect test
            # (the SRD blindsight text names none either).
            if name == "blindsight":
                return True
            if name not in sensing.PUBLISHED and spec["determines"] == "sight" and (
                not spec.get("line_of_effect") or self.line_of_effect(i, j)
            ):
                return True
        return False

    def listen(self, i):
        """Free Listen check each round against unseen enemies (SRD Invisibility)."""
        for j in self.enemies(i):
            if self.sees(i, j) or self.sense_locates(i, j) or not self.same_plane(i, j):
                continue
            record = self.recent(j)
            kind = sensing.activity_kind(record)
            if kind is None:
                continue  # no audible sound since the observer's last turn
            event = dict(actor=i, listen=self.ids[j], source=sensing.SOURCE)
            bonus = self.sheet_skill(i, "Listen")
            ms_bonus = None if kind == "combat" else self.sheet_skill(j, "Move Silently")
            if bonus is None or (kind != "combat" and ms_bonus is None):
                missing = "Listen" if bonus is None else "Move Silently"
                self.events.append(dict(event, result="unresolved", missing=missing))
                continue
            move_silently = None
            if kind != "combat":
                face = self.die(20)
                ms_mod = self.skill_mod(j, "move_silently")
                move_silently = dict(face=face, bonus=ms_bonus, total=face + ms_bonus + ms_mod)
                if ms_mod:
                    move_silently["skill_mod"] = ms_mod
            a_, b_ = self.people[i]["position"], self.people[j]["position"]
            obstacles = [
                tag for z in self.zones if terrain.interval(a_, b_, z)
                for tag in z["tags"] if tag in sensing.OBSTACLES
            ]
            parts = sensing.listen_dc(kind, move_silently["total"] if move_silently else 0,
                                      math.dist(a_, b_), obstacles)
            face = self.die(20)
            skill_mod = self.skill_mod(i, "listen")
            total = face + bonus + skill_mod
            result = ("pinpointed" if total >= parts["dc"] + sensing.PINPOINT_MARGIN
                      else "detected" if total >= parts["dc"] else "not heard")
            event = dict(event, **parts, move_silently=move_silently, obstacles=obstacles,
                         roll=face, bonus=bonus, listen_total=total, result=result)
            self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
            if result == "not heard":
                continue
            self.aware(i, j)
            self.s.setdefault("heard", {}).setdefault(self.ids[i], {})[self.ids[j]] = dict(
                index=self.s["index"], bearing=sensing.bearing(a_, b_), sense="hearing")
            if result == "pinpointed":
                self.s.setdefault("fixes", {}).setdefault(self.ids[i], {})[self.ids[j]] = list(b_)

    def aware(self, i, j):
        known = self.people[i].setdefault("known", [])
        if self.ids[j] not in known:
            known.append(self.ids[j])

    def notice(self, i, note_scent=False):
        """Presence from scent and presence or direction senses, at the start of a turn."""
        for j in self.enemies(i):
            if self.sees(i, j):
                continue
            for name, spec in self.senses(i).items():
                presence = name == "scent" or (
                    name not in sensing.PUBLISHED and spec["determines"] in ("presence", "direction")
                    and (not spec.get("line_of_effect") or self.line_of_effect(i, j))
                )
                if not presence or not self.within_sense(i, j, name):
                    continue
                if self.ids[j] not in self.people[i].get("known", []):
                    self.events.append(dict(actor=i, sensed=self.ids[j], sense=name,
                                            located=False, source=spec.get("source", sensing.SOURCE)))
                self.aware(i, j)
                direction = (name == "scent" and note_scent) or (
                    name != "scent" and spec["determines"] == "direction")
                if direction:
                    a_, b_ = self.people[i]["position"], self.people[j]["position"]
                    self.s.setdefault("heard", {}).setdefault(self.ids[i], {})[self.ids[j]] = dict(
                        index=self.s["index"], bearing=sensing.bearing(a_, b_), sense=name)
                    self.events.append(dict(actor=i, direction=self.ids[j], sense=name,
                                            bearing=sensing.bearing(a_, b_)))

    def record_activity(self, i, log):
        x = self.people[i]
        mine = [e for e in log.get("events", []) if e.get("actor") == i]
        fired = [e["ability"] for e in mine if "ability" in e]
        feet = sum(e.get("feet", 0) for e in mine if "move" in e)
        self.s.setdefault("activity", {})[self.ids[i]] = dict(
            index=self.s["index"],
            feet=feet,
            speed=self.land_speed(i, self.travel(i), haste=False),
            combat=bool(fired),
            speaking=any(self.rules[i].get(n, {}).get("verbal") for n in fired),
            physical=bool(fired or feet),
            silent=x.get("audible") is False,
        )

    def perceives(self, i, j):
        return self.sees(i, j) or self.pinpointed(i, j)

    def declares_unaware(self, observer, attacker):
        facts = self.people[observer]
        identity = self.ids[attacker]
        previous_fixes = self.s.get("fixes", {}).get(self.ids[observer], {})
        return ("perceived" in facts and identity not in facts["perceived"]
                and identity not in facts.get("known", [])
                and identity not in previous_fixes
                and not self.sense_locates(observer, attacker)
                and not self.sense_sees(observer, attacker))

    def struck(self, i, j, event, effect):
        """An unseen attacker's hit reveals it to the creature struck.

        DMG 3.5 p.296: the creature struck knows the attacker's location
        until it moves; with reach over 5 ft it learns only the general
        location. Ranged attacks are treated as reach over 5 ft.
        """
        if i == j or self.sees(j, i) or not self.present(j):
            return
        if not event.get("hit_chassis") or event.get("defended"):
            return
        close = not effect.get("ranged") and self.people[i].get("reach", 5) <= 5
        if close:
            position = list(self.people[i]["position"])
            self.s.setdefault("fixes", {}).setdefault(self.ids[j], {})[self.ids[i]] = position
            self.events.append(dict(actor=j, pinpointed=self.ids[i], position=position,
                                    source=SENSING_SOURCE))
        else:
            known = self.people[j].setdefault("known", [])
            if self.ids[i] not in known:
                known.append(self.ids[i])
            self.events.append(dict(actor=j, sensed=self.ids[i], located=False,
                                    source=SENSING_SOURCE))

    def sees_unsettling_source(self, j, source):
        return not 0 <= source < len(self.people) or self.sees(j, source, visual_only=True)

    def sees(self, i, j, *, visual_only=False):
        if i == j:
            return True
        if not self.same_plane(i, j):
            return False
        hidden = bool(self.people[j].get("invisible") or self.mod(j, "invisible"))
        if self.ids[j] not in self.people[i].get("perceived", self.ids):
            return False
        if not visual_only and self.sense_sees(i, j):
            return True
        return terrain.visible(
            self.zones,
            self.people[i],
            dict(self.people[j], invisible=hidden and not self.outlined(j)),
            self.optical_range(i, j),
        )

    def enemies(self, i):
        # 40K Shock Table 131-140: a creature attacking wildly treats every
        # other creature as a foe until it snaps out (abilities.shock_row).
        wild = self.mod(i, "wild_attack") > 0
        return [
            j
            for j in self.s["order"]
            if self.present(j) and (self.people[j]["team"] != self.people[i]["team"]
                                    or (wild and j != i))
        ]

    def done(self):
        teams = {x["team"] for i, x in enumerate(self.people)
                 if self.alive(i) and self.d[i].nonlethal_condition() != "unconscious"}
        if len(teams) > 1:
            return False
        self.s["winner"] = next(iter(teams), "draw")
        return True

    def other(self, i):
        if getattr(self, "pair", None) and i in self.pair:
            return self.pair[i]
        return self.target if i == self.i else self.i

    def same_plane(self, i, j):
        return self.people[i].get("plane", "material") == self.people[j].get(
            "plane", "material"
        )

    def distance(self, i):
        if not self.same_plane(i, self.other(i)):
            return math.inf
        return math.dist(self.people[i]["position"], self.people[self.other(i)]["position"])

    def pair_distance(self, i, j):
        if not self.same_plane(i, j):
            return math.inf
        return math.dist(self.people[i]["position"], self.people[j]["position"])

    def target_engaged_in_melee(self, i, j):
        return any(
            k != j
            and self.present(k)
            and self.people[k]["team"] == self.people[i]["team"]
            and self.opportunity_rule(k)
            and self.sees(k, j)
            and math.dist(self.people[k]["position"], self.people[j]["position"])
            <= self.people[k].get("reach", 5)
            for k in range(len(self.people))
        )

    def learned_against(self, i, j, dream):
        # A target condition can persist for another actor. The caller's personal
        # counter suppression and precision packet remain on the caller alone.
        return any(
            d.get("engaged") and d.get("learned")
            for u in self.u
            for d in [u.get("dreams", {}).get(self.ids[j], {})]
        )

    def dream_rounds(self, i, j):
        owner = self.people[i].get("shared_hp", self.ids[i])
        return sum(
            self.u[k].get("dreams", {}).get(self.ids[j], {}).get("used", 0)
            for k, x in enumerate(self.people)
            if x.get("shared_hp", self.ids[k]) == owner
        )

    def end_ordinary_invisibility(self, i, reason):
        mods = self.u[i]["mods"]
        kept = [m for m in mods if not (m["stat"] == "invisible" and m["group"] == "invisibility")]
        if len(kept) != len(mods):
            self.u[i]["mods"] = kept
            self.events.append(dict(actor=i, expired="invisibility", reason=reason))

    def profile(self, i, e):
        self.end_ordinary_invisibility(i, "attack")
        dream = self.u[i].get("dream", {})
        if not dream.get("engaged") and self.dream_rounds(i, self.other(i)) >= 3:
            dream["active"] = False
        return super().profile(i, e)

    def after_drop(self, i, j, e, bonus):
        if e.get("ranged") or self.disabled(i) or not self.present(i):
            return
        feats = {
            row["name"].casefold(): row["sha256"]
            for row in self.s["sheets"][i].get("feat_checks", [])
            if row["status"] == "pass"
        }
        if "cleave" not in feats or self.ids[i] in self.s.get("decline_cleave", []):
            return
        if self.u[i].get("cleave_used") and "great cleave" not in feats:
            return
        if any(
            e.get(k)
            for k in ("once", "contact", "on_hit", "ray_cl", "scale", "check_bonus", "touch", "nightmare")
        ):
            self.events.append(
                dict(actor=i, cleave_skipped="special profile requires a separate ordinary attack")
            )
            return
        x = self.people[i]
        origin = x["position"]
        reach = min(x.get("reach", 5), e.get("max_range", float("inf")))
        candidates = [
            k
            for k in self.enemies(i)
            if k != j
            and self.sees(i, k)
            and math.dist(origin, self.people[k]["position"]) <= reach
            and terrain.clear(self.zones, origin, self.people[k]["position"], {"solid", "barrier"})
        ]
        if not candidates:
            return
        k = min(
            candidates,
            key=lambda n: (math.dist(origin, self.people[n]["position"]), self.s["order"].index(n)),
        )
        feat = "great cleave" if self.u[i].get("cleave_used") else "cleave"
        self.u[i]["cleave_used"] = True
        self.events.append(
            dict(
                actor=i,
                cleave=feat,
                source=feats[feat],
                dropped=self.ids[j],
                next_target=self.ids[k],
                bonus=bonus,
            )
        )
        extra = dict(e, offsets=[0], _cleave_bonus=bonus)
        for key in ("_spent_slot", "paid_slot", "extra_slots", "flurry_slots"):
            extra.pop(key, None)
        prior = getattr(self, "pair", None), self.target
        dreams = [u.get("dream") for u in self.u]
        try:
            self.pair = {i: k, k: i}
            self.bind(i, k)
            self.profile(i, extra)
            return True
        finally:
            self.pair, self.target = prior
            for unit, dream in zip(self.u, dreams):
                if dream is None:
                    unit.pop("dream", None)
                else:
                    unit["dream"] = dream

    def breaks_concealment(self, i, name):
        effects = self.rules[i][name]["effects"]
        return any(
            e["op"] == "profile"
            or (e.get("target") == "other" and e["op"] != "inspect_resistance")
            or e.get("radius")
            for e in effects
        )

    def eligible(self, i, name):
        j = self.other(i)
        if (
            not self.present(i)
            or j is None
            or not self.present(j)
            or (i != j and not self.perceives(i, j))
        ):
            return self.reject("no perceived target")
        x = self.people[i]
        r = self.rules[i][name]
        if r.get("needs_sight") and i != j and not self.sees(i, j):
            return self.reject("requires sight of the target")
        if (
            self.ids[i] in self.s.get("preserve_concealment", [])
            and not self.window.get("manual")
            and any(
                m["stat"] == "invisible" and m["group"] == "invisibility" for m in self.u[i]["mods"]
            )
            and self.breaks_concealment(i, name)
        ):
            return self.reject("preserving concealment")
        if r.get("spoken_command") and (
            self.people[j].get("living") is not True
            or not set(x.get("languages", [])).intersection(self.people[j].get("languages", []))
            or "silent" in terrain.tags(self.zones, self.people[j]["position"])
        ):
            return self.reject("requires living listener and shared audible language")
        if any(e["op"] == "disarm" for e in r["effects"]) and not self.disarm_available(i, j):
            return self.reject("disarm requires two equipped melee weapons in reach")
        if r.get("living_self") and x.get("living") is not True:
            return self.reject("requires a living caster")
        if r.get("verbal") and "silent" in terrain.tags(self.zones, x["position"]):
            return self.reject("verbal component suppressed")
        tag = x.get("requires_ground", {}).get(name)
        if name in x.get("sustain", {}) and self.distance(i) > x["sustain"][name]["range"]:
            return self.reject("sustain range")
        if tag and (x["position"][2] != 0 or tag not in terrain.tags(self.zones, x["position"])):
            return self.reject("terrain")
        hostile = any(
            e.get("target") == "other" or e["op"] in ("profile", "guard") for e in r["effects"]
        )
        if i == j and (
            hostile
            or name in x.get("sustain", {})
            or x.get("fields", {}).get(name, {}).get("target")
            or r["time"] not in ("swift", "main", "start", "end")
            or not getattr(self, "self_actions", False)
        ):
            return self.reject("requires opponent")
        if hostile and not terrain.clear(
            self.zones, x["position"], self.people[j]["position"], {"barrier"}
        ):
            return self.reject("barrier")
        if (
            getattr(self, "moved", False)
            and i == self.i
            and r["time"] == "main"
            and name != getattr(self, "charge_attack", None)
            and name not in x.get("standard", [])
        ):
            return self.reject("movement restriction")
        if self.dream_rounds(i, j) >= 3 and any(e["op"] == "dream_call" for e in r["effects"]):
            return self.reject("dream limit")
        if i == self.i and r["time"] == "main" and self.d[i].nonlethal_condition() == "staggered":
            if name != getattr(self, "charge_attack", None) and (
                getattr(self, "moved", False) or name not in x.get("standard", [])
            ):
                return self.reject("staggered: one move or standard action")
        if getattr(self, "moved", False) and i == self.i and r.get("lock_prepared"):
            return self.reject("moved before recovery")
        dist = self.distance(i)
        limit = x.get("ranges", {}).get(name)
        if limit is not None and dist > limit:
            return self.reject("ability range")
        for e in r["effects"]:
            if e.get("cone") and self.people[j]["position"] == x["position"]:
                return self.reject("cone requires a nonzero direction")
            if e.get("line") and self.people[j]["position"] == x["position"]:
                return self.reject("line requires a nonzero direction")
            if e["op"] in ("energy", "area", "test", "native_check", "quick_contest") and "max_range" in e and (
                dist > e["max_range"] or not terrain.clear(
                    self.zones, x["position"], self.people[j]["position"], {"solid", "barrier"}
                )
            ):
                return self.reject("spell range or blocked path")
            if e["op"] == "profile" and dist > e.get(
                "max_range", limit if limit is not None else x.get("reach", 5)
            ):
                return self.reject("profile range")
            if e["op"] == "guard" and dist > x.get("reach", 5):
                return self.reject("guard range")
        return super().eligible(i, name)

    @contextlib.contextmanager
    def paired(self, i, j):
        """A damage-over-time tick: the source and its target face each other,
        as a burst's targets do (Turn.effect)."""
        old = getattr(self, "pair", None)
        self.pair = {i: j, j: i}
        try:
            yield
        finally:
            self.pair = old

    def bind(self, i, j):
        self.target = j
        for actor, other in ((i, j), (j, i)):
            key = self.ids[other]
            self.u[actor]["dream"] = self.u[actor].setdefault("dreams", {}).setdefault(key, {})

    def travel(self, i):
        x = self.people[i]
        travel = dict(x.get("mobility", {}).get(self.u[i].get("form"), {}))
        speeds = [m["value"] for m in self.u[i]["mods"] if m["stat"] == "flight"]
        travel["fly"] = a.fly_speed(max([travel.get("fly", x.get("fly", 0)), *speeds]),
                                    self.u[i]["mods"])
        return travel

    def under_ceiling(self, i, points):
        """40K Hoverer: flight "only up to 2 metres" above the ground (DW
        core 13681-13685): no point of the route above the card's
        hover_ceiling (feet)."""
        ceiling = self.c[i].get("hover_ceiling")
        if ceiling is None:
            return
        require(not any(isinstance(p, list) and len(p) == 3 and isinstance(p[2], (int, float))
                        and p[2] > ceiling for p in points), "a hoverer flies no higher than its ceiling")

    def land_speed(self, i, travel, haste=True):
        """The land speed after "speed" modifiers and haste (abilities.SPEED_MOD)."""
        x = self.people[i]
        return a.land_speed(travel.get("speed", x.get("speed", 0)), self.u[i]["mods"], haste)

    def expire(self, i, at):
        flying = self.travel(i)["fly"]
        super().expire(i, at)
        self.check_landing(i, flying)

    def catfall_distance(self, i):
        mode = self.mod(i, "catfall")
        disabled = self.disabled(i)
        if not mode or (mode == 1 and disabled):
            return 0
        dex = a.score_modifier(a.effective_score(self.c[i], self.u[i]["mods"], "dex"))
        # FFG's Agility Bonus is its tens digit. A target-system modifier of
        # zero anchors the 30s characteristic band.
        agility_bonus = max(0, dex + 3)
        reduction = round(agility_bonus / 0.3048) if mode >= 2 else 0
        record = dict(actor=i, catfall=mode, automatic=reduction)
        if mode == 1:
            roll = self.die(20)
            total = roll + dex + self.check_mod(i, "dex")
            degrees = max(0, min(10, 1 + (total - 15) // 2))
            reduction = round(agility_bonus * degrees / 0.3048)
            record.update(roll=roll, total=total, dc=15, degrees=degrees)
        elif not disabled:
            tumble = self.people[i].get("tumble", sheet_tumble(self.c[i]))
            if tumble is not None:
                roll = self.die(20)
                total = roll + tumble + self.skill_mod(i, "tumble") + 2
                reduction += 10 if total >= 15 else 0
                record.update(roll=roll, total=total, dc=15, tumble=True)
        self.events.append(dict(record, reduction=reduction))
        return reduction

    def check_landing(self, i, flying):
        origin = self.people[i]["position"]
        if not flying or self.travel(i)["fly"] or origin[2] <= 0:
            return
        ground = [*origin[:2], 0]
        require(
            terrain.clear(self.zones, origin, ground, {"solid", "barrier"}),
            "flight lost above an obstruction; resolve landing surface",
        )
        slow = (
            self.c[i].get("slow_fall_ft", 0)
            if "wall_contact" in terrain.tags(self.zones, origin) and not self.disabled(i)
            else 0
        )
        policy = self.s.get("fall_policy")
        catfall = 0 if policy == "safe" else self.catfall_distance(i)
        effective = max(0, origin[2] - slow - catfall)
        dice = min(20, int(effective // 10))
        require(
            not dice or policy in ("physical_d6", "safe"),
            "flight lost aloft; select scenario fall_policy physical_d6 or safe",
        )
        self.people[i]["position"] = ground
        self.events.append(
            dict(
                actor=i,
                fall=origin[2],
                slow_fall=min(origin[2], slow),
                effective_drop=effective,
                landing=ground,
                policy=policy,
                dice=dice if policy == "physical_d6" else 0,
            )
        )
        if dice and policy == "physical_d6":
            self.effect(i, dict(op="energy", kind="physical", value=f"{dice}d6"))

    def charge_rule(self, i, name):
        """The single ordinary melee rule whose first strike can end a charge."""
        rule = self.rules[i].get(name, {}) if isinstance(name, str) else {}
        effects = rule.get("effects", [])
        return (
            rule.get("time") == "main" and len(effects) == 1
            and effects[0].get("op") == "profile" and not effects[0].get("ranged")
            and type(effects[0].get("accuracy")) is int
            and not effects[0].get("paid_slot")
            and not any(rule.get(key) for key in ("cost", "prepared", "manual", "full_round"))
            and rule.get("seconds", 1) == 1 and "casting" not in self.u[i]
        )

    def charge_route(self, i, plan):
        """Validate a ground charge before spending movement or rolling dice (SRD Charge)."""
        require(
            plan["charge"] is True and "move" in plan
            and not set(plan) & {"path", "toward", "stride", "shadow", "withdraw", "tumble",
                                 "form", "retrieve", "exit", "ready", "expertise", "note_scent"},
            "charge needs one straight move and a melee attack",
        )
        main = plan.get("main")
        require(self.charge_rule(i, main), "charge requires an ordinary melee attack")
        target = plan.get("target")
        require(target in self.ids, "charge requires a visible enemy")
        j = self.ids.index(target)
        require(j in self.enemies(i) and self.sees(i, j), "charge requires a visible enemy")
        origin = self.people[i]["position"]
        dest = point(plan["move"])
        goal = self.people[j]["position"]
        reach = self.people[i].get("reach", 5)
        gap = math.dist(origin, goal)
        distance = gap - reach
        require(
            not any(p[2] for p in (origin, dest, goal)) and distance >= 10 - 1e-9
            and abs(math.dist(origin, dest) - distance) <= 1e-6
            and abs(math.dist(dest, goal) - reach) <= 1e-6,
            "charge must move at least 10 feet to the nearest space in reach",
        )
        require(
            "entangled" not in self.u[i] and not any("Leg" in limb for limb in self.d[i].crippled)
            and terrain.clear(self.zones, origin, dest, {"solid", "barrier", "solid_fog"}
                              | (set() if self.c[i].get("crawler") else {"rough"})),
            "charge path is obstructed",
        )
        for k, person in enumerate(self.people):
            if k in (i, j) or not self.alive(k) or not self.same_plane(i, k):
                continue
            centre = person["position"]
            require(
                math.dist(origin, centre) + math.dist(centre, dest) > distance + 1e-6,
                "charge path is occupied",
            )
            half = person.get("occupied_half")
            if half:
                box = dict(min=[c - h for c, h in zip(centre, half)],
                           max=[c + h for c, h in zip(centre, half)])
                span = terrain.interval(origin, dest, box)
                require(not span or span[0] == span[1], "charge path is occupied")
        self.charge_attack = main
        self.effect(i, dict(op="mod", stat="ac", value=-2, until="start", group="charge.ac"))
        self.events.append(dict(actor=i, charge=target, attack_bonus=2 + self.mod(i, "charge_accuracy")))

    def prepare_action(self, plan):
        i = self.i
        x = self.people[i]
        spent = False
        for key in ("dodge_target", "flanking"):
            if key not in plan:
                continue
            require(plan[key] in self.ids, "unknown designated opponent")
            j = self.ids.index(plan[key])
            require(j in self.enemies(i) and self.sees(i, j), "unavailable designated opponent")
            if key == "dodge_target":
                source = self.feat_receipt(i, "Dodge")
                self.u[i]["dodge_target"] = j
                self.events.append(dict(actor=i, dodge_target=self.ids[j], source=source))
            else:
                self.flanking_pair = (i, j)
                self.events.append(dict(actor=i, adjudicated_flank=self.ids[j]))
        if a.immobile(self.u[i]) or "holding" in self.u[i]:
            require(not set(plan).intersection({"path", "move", "shadow"}), "held movement")
        if self.u[i].get("prone", False):
            require(
                not set(plan).intersection({"path", "move", "retrieve"}), "standing spends move"
            )
            if not self.provoke_action(i, "stand up from prone")[0]:
                self.events.append(dict(actor=i, cancelled="stand up from prone"))
                return True
            self.u[i].pop("prone", None)
            self.moved = True
            spent = not x.get("standard")
            self.events.append(dict(actor=i, stood=True))
        travel = self.travel(i)
        if self.d[i].nonlethal_condition() == "staggered":
            require(not ("stride" in plan), "staggered: extra move action unavailable")
        if "toward" in plan:
            require(
                not set(plan).intersection({"move", "path", "shadow", "stride"}), "choose one route"
            )
            require(
                not a.immobile(self.u[i]) and "holding" not in self.u[i] and not self.moved,
                "movement unavailable",
            )
            speed = self.land_speed(i, travel)
            fly = travel.get("fly", x.get("fly", 0))
            if "entangled" in self.u[i]:
                # SRD Entangled: half speed.
                speed, fly = speed / 2, fly / 2
            self.under_ceiling(i, [plan["toward"]])
            plan["path"] = terrain.advance(
                self.zones,
                x["position"],
                point(plan["toward"]),
                self.fogbound(x["position"], speed),
                self.fogbound(x["position"], fly),
                ceiling=self.c[i].get("hover_ceiling"),
            )
        stride = plan.get("stride")
        stride_used_for_route = False
        if stride:
            require(
                set(plan).intersection({"path", "move", "retrieve"}),
                "extra move requires movement or retrieval",
            )
            require(
                stride in self.rules[i]
                and self.rules[i][stride].get("stride")
                and self.rules[i][stride]["time"] == "swift"
                and plan.get("swift", "pass") == "pass",
                "invalid extra move",
            )
            j = (
                self.ids.index(plan["target"])
                if "target" in plan
                else next((j for j in self.enemies(i) if self.sees(i, j)), None)
            )
            require(j is not None and j in self.enemies(i), "stride target")
            self.bind(i, j)
            self.paying_stride = True
            require(self.fire(i, "swift", stride), "stride interrupted")
            self.paying_stride = False
            plan["swift"] = "pass"
        if "shadow" in plan:
            dest = point(plan["shadow"])
            origin = x["position"]
            require(
                self.swift and plan.get("swift", "pass") == "pass" and x.get("shadow_step", 0) > 0,
                "swift unavailable",
            )
            require(math.dist(origin, dest) <= x["shadow_step"], "shadow distance")
            require(
                all("dark" in terrain.tags(self.zones, p) for p in (origin, dest)),
                "requires darkness",
            )
            require(
                not terrain.tags(self.zones, dest).intersection({"solid", "barrier"}),
                "blocked destination",
            )
            require(terrain.clear(self.zones, origin, dest, {"no_teleport"}), "teleport blocked")
            self.swift = False
            plan.pop("swift", None)
            x["position"] = list(dest)
            self.events.append(dict(actor=i, shadow=dest, origin=origin))
        if "move" in plan or "path" in plan:
            require(not ("path" in plan and "move" in plan), "choose one route")
            withdraw = plan.get("withdraw", False)
            tumble = plan.get("tumble", False)
            require(type(withdraw) is bool and type(tumble) is bool, "movement mode flag")
            require(not (withdraw and tumble), "choose withdrawal or Tumble")
            charge = "charge" in plan
            if charge:
                self.charge_route(i, plan)
            if withdraw or tumble:
                require(self.d[i].nonlethal_condition() != "staggered", "staggered: full-round movement")
                require(not stride and "form" not in plan, "full-round movement conflict")
                require(plan.get("main", "pass") in ("pass", "auto"), "full-round movement")
                require(
                    not any("Leg" in limb for limb in self.d[i].crippled),
                    "impaired movement mode",
                )
            if tumble:
                require("tumble" in x or sheet_tumble(self.c[i]) is not None, "missing Tumble skill")
            route = plan.get("path", [plan.get("move")])
            require(isinstance(route, list) and route, "empty route")
            self.under_ceiling(i, route)
            origin = x["position"]
            distance = budget = 0
            passages = self.occupied_passages(i, origin, route, tumble)
            # Passage replaces the ordinary avoidance roll against the same opponent.
            provoked = set(passages)
            checked = set()
            route_distance = sum(
                terrain.cost(self.zones, a, b, rough=not self.c[i].get("crawler"))
                for a, b in zip([origin, *route[:-1]], route)
            )
            order = plan.get("tumble_order", [])
            require(
                isinstance(order, list)
                and all(isinstance(name, str) and name in self.ids for name in order)
                and len(order) == len(set(order))
                and (tumble or "tumble_order" not in plan),
                "invalid Tumble tie order",
            )
            priority = {self.ids.index(name): rank for rank, name in enumerate(order)}
            accelerated = plan.get("accelerated_tumble", False)
            limit = 2 if withdraw or charge else 1 + bool(stride)
            if charge and self.d[i].nonlethal_condition() == "staggered":
                limit = 1
            if tumble:
                limit = 1 if accelerated else 0.5
            for segment, dest in enumerate(route):
                point(dest)
                prev = x["position"]
                for m in self.u[i]["mods"]:
                    source = m["value"]
                    if (m["stat"] != "frightened_source" or source == i or not 0 <= source < len(self.people)
                            or not self.present(source) or not self.same_plane(i, source)):
                        continue
                    fear_at = self.people[source]["position"]
                    towards = sum((a - f) * (b - a) for a, b, f in zip(prev, dest, fear_at)) < -1e-9
                    require(not towards, "frightened creature cannot move closer to its source")
                mode = "fly" if dest[2] or prev[2] else "speed"
                speed = (self.land_speed(i, travel) if mode == "speed"
                         else travel.get(mode, x.get(mode, 0)))
                if "entangled" in self.u[i]:
                    speed = speed / 2
                speed = self.fogbound(prev, speed)
                feet = terrain.cost(self.zones, prev, dest, rough=not self.c[i].get("crawler"))
                require(speed or not feet, "unavailable movement")
                budget += feet / (speed or 1)
                distance += feet
                require(budget <= limit + 1e-10, "movement exceeds speed")
                check = None
                if tumble:
                    check = dict(
                        priority=priority, checked=checked,
                        penalty=10 if accelerated else 0,
                        surface=tumble_surface(self.zones, prev, dest),
                    )
                protected = withdraw and segment == 0
                if feet and route_distance > 5:
                    if not protected:
                        self.provoke_movement(i, prev, provoked, check)
                        if self.movement_interrupted(i, prev):
                            return True
                entries = {j: t for j, (n, t) in passages.items() if n == segment}
                if feet and (route_distance > 5 or entries):
                    if self.crossed_threats(i, prev, dest, provoked, check, entries, route_distance > 5):
                        self.moved = True
                        return True
                if self.timeline and feet and self.ready_crossing(i, prev, dest):
                    return True
                x["position"] = list(dest)
                if self.enter_areas(i, prev, dest) and self.movement_interrupted(i, x["position"]):
                    self.moved = True
                    return True
                if self.timeline:
                    self.target = i
                    if not self.before_action(i, "move", "@move"):
                        return True
            require(budget <= limit + 1e-10, "movement exceeds speed")
            stride_used_for_route = bool(stride and distance > 5)
            spent = bool(distance and (withdraw or tumble)) or (
                distance > 5 and (not stride or budget > 1 + 1e-10)
            )
            self.moved = spent
            if charge:
                spent = False
            elif spent:
                standard = x.get("standard", [])
                if withdraw or tumble:
                    spent = True
                else:
                    require(
                        plan.get("main", "pass") in ("pass", "auto", *standard),
                        "action requires stationary turn",
                    )
                    spent = not standard
            self.events.append(
                dict(
                    actor=i,
                    origin=origin,
                    move=dest,
                    feet=distance,
                    spent_main=spent,
                    withdrawal=withdraw,
                    tumbled=tumble,
                )
            )
        if "retrieve" in plan:
            name = plan["retrieve"]
            drops = self.s.get("dropped", {}).get(self.ids[i], {})
            require(
                name in drops and math.dist(x["position"], drops[name]) <= x.get("reach", 5),
                "item unavailable",
            )
            require(not self.moved and "form" not in plan, "retrieval spends move")
            require(self.c[i]["forms"][name].get("limb") not in self.d[i].crippled, "impaired")
            if not self.provoke_action(i, "pick up an item")[0]:
                self.events.append(dict(actor=i, cancelled="pick up an item"))
                return True
            del drops[name]
            if "disarmed" in self.u[i]["statuses"]:
                self.u[i]["statuses"].remove("disarmed")
            self.change(i, name, "retrieved")
            if stride and not stride_used_for_route:
                self.events.append(dict(actor=i, extra_move="retrieve", source=stride))
            else:
                self.moved = True
                spent = not x.get("standard")
                require(
                    plan.get("main", "pass") in ("pass", "auto", *x.get("standard", [])),
                    "retrieval spends move",
                )
        if plan.get("exit"):
            require(
                not set(plan).intersection({"target", "form", "swift", "main"}),
                "exit ends this turn",
            )
            require(x.get("exit") == x["position"], "exit point not reached")
            self.s["escaped"].append(self.ids[i])
            self.events.append(dict(escaped=self.ids[i]))
            return True
        enemies = [j for j in self.enemies(i) if self.sees(i, j)]
        if "target" in plan:
            # A declared target may be unseen but pinpointed; it is never
            # chosen automatically.
            require(
                plan["target"] in self.ids
                and (self.ids.index(plan["target"]) in enemies
                     or (self.ids.index(plan["target"]) in self.enemies(i)
                         and self.pinpointed(i, self.ids.index(plan["target"])))),
                "target unavailable",
            )
            j = self.ids.index(plan["target"])
        elif enemies:
            j = min(enemies, key=lambda k: math.dist(x["position"], self.people[k]["position"]))
        else:
            require("target" not in plan, "no visible opponent")
            self.self_actions = any(plan.get(k, "pass") != "pass" for k in ("main", "swift"))
            if not self.self_actions:
                return True
            j = i
        self.bind(i, j)
        self.events.append(dict(actor=i, target_id=self.ids[j], distance=self.distance(i)))
        if self.moved and self.d[i].nonlethal_condition() == "staggered":
            require(plan.get("main", "auto") in ("auto", "pass") and not self.declaration,
                    "staggered: move already spent")
            return True
        return spent

    def opportunity_rule(self, i):
        spec = self.people[i].get("opportunity")
        if isinstance(spec, dict):
            return spec.get(self.u[i].get("form"), spec.get("*"))
        return spec

    def provoke_threats(
        self, mover, origin, provoked, reason, conditional=False, tumble=None, candidates=None
    ):
        """Resolve one opportunity per threatening enemy for one provoking action."""
        passage = reason == "failed occupied Tumble"
        action = {"provokes_aoo": True} if passage else a.skill_check.ACTIONS_TABLE.get(reason)
        require(
            action
            and (
                action["provokes_aoo"] is True or conditional and action["provokes_aoo"] == "varies"
            ),
            "unverified provoking action",
        )
        damage = []
        enemies = self.enemies(mover)
        if tumble is not None:
            priority = tumble["priority"]
            enemies = sorted(enemies, key=lambda j: priority.get(j, len(priority)))
        for attacker in enemies:
            if candidates is not None and attacker not in candidates:
                continue
            if attacker in provoked or not self.present(attacker):
                continue
            reach = self.people[attacker].get("reach", 5)
            if math.dist(self.people[attacker]["position"], origin) > reach + 1e-9:
                continue
            name = self.opportunity_rule(attacker)
            if not name or not self.sees(attacker, mover):
                continue
            unit = self.u[attacker]
            source = unit.get("opportunity_source")
            if unit.get("flat_footed") and not source:
                continue
            if not unit.get("opportunity_left", 0) or self.disabled(attacker):
                continue
            rule = self.rules[attacker][name]
            if rule.get("forms") and unit.get("form") not in rule["forms"]:
                continue
            if rule.get("provokes") == "attack (unarmed)":
                try:
                    self.feat_receipt(attacker, "Improved Unarmed Strike")
                except ValueError:
                    continue
            attack = dict(rule["effects"][0], offsets=[0], _opportunity=True)
            blocker = self.power_blocker(attacker, {"effects": [attack]})
            if blocker:
                self.events.append(
                    dict(actor=attacker, target=mover, opportunity_skipped=name, reason=blocker)
                )
                continue
            # Check each eligible opponent once per move, even on success.
            provoked.add(attacker)
            if tumble is not None:
                if self.tumble_roll(mover, attacker, origin, tumble, 15):
                    continue
            unit["opportunity_left"] -= 1
            prior = self.target
            dreams = [u.get("dream") for u in self.u]
            hp = self.d[mover].hp
            nonlethal = self.d[mover].nonlethal
            soaked = self.soaked[mover]
            try:
                self.bind(attacker, mover)
                self.events.append(
                    dict(
                        actor=attacker,
                        opportunity_attack=name,
                        provoked_by=self.ids[mover],
                        provoked_by_action=reason,
                        origin=list(origin),
                        action_source=(
                            a.skill_check.TUMBLE_DCS["source"]
                            if passage
                            else a.skill_check.ACTIONS_TABLE["_source"]
                        ),
                        remaining=unit["opportunity_left"],
                        source=source,
                    )
                )
                self.profile(attacker, attack)
            finally:
                self.target = prior
                for entry, dream in zip(self.u, dreams):
                    if dream is None:
                        entry.pop("dream", None)
                    else:
                        entry["dream"] = dream
            # TEMP_HP: damage the mover's temporary hit points took is dealt.
            damage_taken = (hp - self.d[mover].hp + self.d[mover].nonlethal - nonlethal
                            + self.soaked[mover] - soaked)
            if damage_taken > 0:
                damage.append(damage_taken)
            if not self.present(mover) or self.disabled(mover) or self.done():
                return damage
        return damage

    def movement_interrupted(self, mover, point):
        return (
            not self.present(mover)
            or self.disabled(mover)
            or self.done()
            or self.people[mover]["position"] != point
        )

    def occupied_passages(self, mover, origin, route, tumble):
        passages = {}
        for enemy in self.enemies(mover):
            actor = self.people[enemy]
            half = actor.get("occupied_half")
            if not half or not self.same_plane(mover, enemy):
                continue
            center = actor["position"]
            box = dict(
                min=[x - h for x, h in zip(center, half)], max=[x + h for x, h in zip(center, half)]
            )

            def inside(p):
                return all(abs(x - y) < h for x, y, h in zip(p, center, half))

            require(not inside(origin), "movement starts inside enemy space")
            require(not inside(route[-1]), "cannot end inside enemy space")
            for n, (start, end) in enumerate(zip([origin, *route[:-1]], route)):
                span = terrain.interval(start, end, box)
                if not span or span[0] == span[1]:
                    continue
                mid = sum(span) / 2
                if not inside([x + mid * (y - x) for x, y in zip(start, end)]):
                    continue
                require(tumble, "occupied enemy passage requires Tumble")
                if enemy in passages:
                    require(inside(start), "repeated occupied entry needs separate movement")
                    continue
                passages[enemy] = (n, span[0])
        return passages

    def tumble_roll(self, mover, enemy, origin, check, base):
        dc = base + 2 * len(check["checked"]) + sum(check["surface"].values())
        check["checked"].add(enemy)
        face = self.die(20)
        actor = self.people[mover]
        sheet_bonus = sheet_tumble(self.c[mover])
        bonus = actor.get("tumble", sheet_bonus)
        skill_mod = self.skill_mod(mover, "tumble")
        total = face + bonus + skill_mod - check["penalty"]
        event = (
            dict(
                surface=check["surface"],
                speed_penalty=check["penalty"],
                actor=mover,
                opponent=self.ids[enemy],
                origin=list(origin),
                face=face,
                tumble=total,
                base_dc=base,
                dc=dc,
                success=total >= dc,
                bonus=bonus,
                sheet_bonus=sheet_bonus,
                bonus_source="scene" if "tumble" in actor else "sheet",
                source=a.skill_check.TUMBLE_DCS["source"],
            )
        )
        self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
        return total >= dc

    def ready_crossing(self, i, start, end):
        """Fire movement-triggered Ready where the mover first comes in range.

        A waypoint check alone misses a mover whose straight segment passes
        within a holder's range but ends outside it. Returns True when the
        movement is interrupted.
        """
        fired = set()
        while True:
            best = None
            for key, held in self.s["held"].items():
                if held["against"] != self.ids[i] or held["when"] != "@move" or key in fired:
                    continue
                j = self.ids.index(key)
                if not self.present(j):
                    continue
                t = range_entry(start, end, self.people[j]["position"],
                                  held.get("within", math.inf))
                if t is not None and t < 1 and (best is None or t < best[0]):
                    best = (t, key)
            if best is None:
                return False
            t, key = best
            fired.add(key)
            self.people[i]["position"] = [a + t * (b - a) for a, b in zip(start, end)]
            self.target = i
            if not self.before_action(i, "move", "@move"):
                return True

    def crossed_threats(self, mover, start, end, provoked, check, entries, ordinary):
        times = dict(entries)
        for enemy in self.enemies(mover):
            if not ordinary or enemy in provoked:
                continue
            actor = self.people[enemy]
            fraction = terrain.crossed_reach_exit(
                start, end, actor["position"], actor.get("reach", 5)
            )
            if fraction is not None:
                times[enemy] = fraction
        priority = check["priority"] if check else {}
        order = sorted(
            self.enemies(mover), key=lambda j: (times.get(j, 2), priority.get(j, len(priority)))
        )
        for enemy in order:
            if enemy not in times or not self.present(enemy):
                continue
            fraction = times[enemy]
            point = [a + fraction * (b - a) for a, b in zip(start, end)]
            self.people[mover]["position"] = list(point)
            local = (
                None
                if check is None
                else dict(check, surface=tumble_surface(self.zones, start, point))
            )
            if enemy in entries:
                if self.tumble_roll(mover, enemy, point, local, 25):
                    continue
                self.events.append(
                    dict(actor=mover, passage_stopped=self.ids[enemy], position=list(point))
                )
                self.provoke_threats(
                    mover, point, set(), "failed occupied Tumble", candidates={enemy}
                )
                return True
            self.provoke_threats(
                mover, point, provoked, "move more than 5 feet", tumble=local, candidates={enemy}
            )
            if self.movement_interrupted(mover, point):
                return True
        return False

    def provoke_movement(self, mover, origin, provoked, tumble=None):
        self.provoke_threats(mover, origin, provoked, "move more than 5 feet", tumble=tumble)

    def provoke_action(self, actor, reason, conditional=False):
        damage = self.provoke_threats(
            actor, self.people[actor]["position"], set(), reason, conditional
        )
        active = self.present(actor) and not self.disabled(actor) and not self.done()
        return active, damage

    def pay_transition_actions(self, i, steps, spent_main):
        """Pay explicit move/main equipment costs inside the spatial turn."""
        for step in steps:
            if step["operation"] == "drop":
                require(step["action"] == "free", "drop must be a free action")
                self.s.setdefault("dropped", {}).setdefault(self.ids[i], {})[
                    self.u[i]["form"]
                ] = list(self.people[i]["position"])
                continue
            if step["operation"] == "stow" and not self.provoke_action(i, "sheathe a weapon")[0]:
                self.events.append(dict(actor=i, cancelled="sheathe a weapon"))
                self.transition_interrupted = True
                return True
            self.moved, spent_main = a.pay_action(
                step["action"], self.d[i].nonlethal_condition() == "staggered",
                bool(self.moved), bool(spent_main))
        return spent_main

    def change(self, i, name, reason):
        forms = self.c[i].get("forms", {})
        item = forms.get(name, {}).get("item", name)
        require(
            all(
                forms[k].get("item", k) != item
                for k in self.s.get("dropped", {}).get(self.ids[i], {})
            ),
            "retrieve item before switching",
        )
        flying = self.travel(i)["fly"]
        super().change(i, name, reason)
        if name in self.people[i].get("disarm_profiles", {}) and "disarmed" in self.u[i]["statuses"]:
            self.u[i]["statuses"].remove("disarmed")
        self.check_landing(i, flying)

    def lost(self, i, status):
        if status == "disarmed" and status in self.form(i).get("lost", {}):
            self.s.setdefault("dropped", {}).setdefault(self.ids[i], {})[self.u[i]["form"]] = list(
                self.people[i]["position"]
            )
        super().lost(i, status)

    def round_start(self):
        if self.timeline:
            return self.timeline["pending"] == self.timeline["order"]
        return super().round_start()

    def fire(self, i, w, chosen=None):
        if i == self.i and w == "main" and self.declaration:
            self.s["held"][self.ids[i]] = deepcopy(self.declaration)
            self.events.append(dict(actor=i, ready=self.declaration))
            return True
        return super().fire(i, w, chosen)

    def begin_effects(self, i, name):
        x = self.people[i]
        card = self.c[i]
        chance = card.get("armor_spell_failure", 0)
        casting = x.get("spells", {}).get(name, {}).get("armor_casting", {})
        if (chance and casting.get("somatic") and casting["tradition"] != "divine"
                and not (casting["tradition"] == "bard" and card.get("armor_category") == "light")):
            roll = self.die(100)
            failed = roll <= chance
            self.events.append(dict(actor=i, spell_failure=name, chance=chance, roll=roll, failed=failed))
            if failed:
                return False
        if self.breaks_concealment(i, name):
            self.end_ordinary_invisibility(i, name)
        spec = x.get("sustain", {}).get(name)
        if spec:
            j = self.other(i)
            if "cl" in spec:
                face = self.die(20)
                if self.mod(i, "sovereignty"):
                    face = max(face, self.die(20))
                sr = self.sr(j)
                self.events.append(dict(actor=i, spell=name, roll=face, cl=spec["cl"], sr=sr))
                if not a.f.d20_success(face, face + spec["cl"], sr, False):
                    return False
            if spec["rounds"] > 1:
                self.u[i].setdefault("ongoing", []).append(
                    dict(name=name, target=j, left=spec["rounds"] - 1)
                )
        field = x.get("fields", {}).get(name)
        if field:
            if name == "Darkness" and "magical_darkness" not in field["tags"] and any(
                self.mod(k, "optical_darkvision") or self.mod(k, "optical_infravision")
                for k in range(len(self.u))
            ):
                field = dict(field, tags=[*field["tags"], "magical_darkness"])
            self.lay_zone(i, self.other(i) if field.get("target") else i, field)
        return True

    def lay_zone(self, i, at, field, **extra):
        """A field's zone on creature ``at``, from this round for the field's
        rounds; ``extra`` adds a persistent area's owner and effects."""
        center = self.people[at]["position"]
        half = field["half"]
        zone = dict(
            min=[v - h for v, h in zip(center, half)],
            max=[v + h for v, h in zip(center, half)],
            tags=list(field["tags"]),
            start=self.round,
            end=self.round + field["rounds"] - 1,
        )
        if "radius" in field:
            zone["radius"] = field["radius"]
        zone.update(extra)
        terrain.validate([zone])
        self.s.setdefault("zones", []).append(zone)
        self.events.append(dict(actor=i, created=zone))
        return len(self.s["zones"]) - 1

    def area(self, i, e):
        """A persistent area of effect (abilities.validate_area): a zone fixed
        where it is cast that applies its effects to each enemy inside it now
        and at each of its caster's later turn starts while it lasts."""
        radius = e["radius"]
        at = self.other(i) if e.get("center") == "other" else i
        # Stored in the kernel's (sorted) key order, so the zone a turn lays
        # reads the same from either engine.
        effects = json.loads(json.dumps(e["effects"], sort_keys=True))
        occupant = e.get("pulse") == "occupant"
        field = dict(half=[radius] * 3, rounds=e["rounds"], tags=e.get("tags", []), radius=radius)
        if not effects:
            # A cloud (abilities.validate_area): its tags only, no owner or pulse.
            self.lay_zone(i, at, field)
            return
        extra = {"pulse": "occupant"} if occupant else {}
        if "enter" in e:
            extra["enter"] = e["enter"]
        if "drift" in e:
            extra.update(drift=e["drift"], away=list(self.people[i]["position"]))
        if "seek" in e:
            extra["seek"] = e["seek"]
        index = self.lay_zone(
            i, at, field,
            owner=i, effects=effects, **extra,
        )
        if not occupant:
            self.area_tick(i, index)

    def area_tick(self, i, index, only=None):
        """Each enemy of the owner inside the area with a clear line from its
        centre (the burst's targets, roster.Turn.effect), nearest first, takes
        each of the area's effects in turn. With ``only`` (an occupant's turn
        start) just that creature, and nothing is recorded when it is not
        inside."""
        zone = self.s["zones"][index]
        center = [(l + h) / 2 for l, h in zip(zone["min"], zone["max"])]
        targets = [
            j for j in self.enemies(i)
            if (only is None or j == only)
            and math.dist(center, self.people[j]["position"]) <= zone["radius"]
            and terrain.clear(self.zones, center, self.people[j]["position"], {"solid", "barrier"})
        ]
        if only is not None and not targets:
            return
        targets.sort(key=lambda j: math.dist(center, self.people[j]["position"]))
        self.events.append(dict(actor=i, area=index, targets=[self.ids[j] for j in targets]))
        self.area_apply(i, index, targets)

    def area_apply(self, i, index, targets):
        """Each target, in turn, takes each of the area's effects from its
        owner ``i`` while it is present."""
        zone = self.s["zones"][index]
        prior = getattr(self, "pair", None)
        try:
            for j in targets:
                for effect in zone["effects"]:
                    if self.present(j):
                        self.pair = {i: j, j: i}
                        if effect["op"] == "entangle" and "rounds" not in effect:
                            # It lasts while the area does (Turn.entangle_tick).
                            effect = dict(effect, zone=index)
                        super().effect(i, effect)
        finally:
            self.pair = prior

    def enter_areas(self, i, prev, dest):
        """A move segment from ``prev`` to ``dest`` that carries creature
        ``i`` into an entry area of a present enemy from outside it: the
        owner applies the area's effects to ``i`` (abilities.validate_area
        ``enter``), once per area and creature for "turn" in this turn. The entry point
        needs a clear line from the area's centre, as a pulse's targets do.
        Returns whether any area acted."""
        entered = self.__dict__.setdefault("entered_areas", set())
        acted = False
        for index, zone in enumerate(self.s.get("zones", [])):
            owner = zone.get("owner")
            mode = zone.get("enter")
            if (
                mode is None or not zone["start"] <= self.round <= zone["end"]
                or not self.present(owner) or i not in self.enemies(owner) or not self.present(i)
                or (mode == "turn" and (index, i) in entered)
            ):
                continue
            center = [(l + h) / 2 for l, h in zip(zone["min"], zone["max"])]
            if math.dist(center, prev) <= zone["radius"]:
                continue
            span = terrain.interval(prev, dest, zone)
            if span is None:
                continue
            at = [a_ + span[0] * (b - a_) for a_, b in zip(prev, dest)]
            if not terrain.clear(self.zones, center, at, {"solid", "barrier"}):
                continue
            entered.add((index, i))
            acted = True
            self.events.append(dict(actor=owner, area=index, entered=self.ids[i]))
            self.area_apply(owner, index, [i])
        return acted

    def move_area(self, i, index):
        """A drifting or seeking area moves along the ground before it acts
        at its owner's turn start (abilities.validate_area)."""
        zone = self.s["zones"][index]
        center = [(l + h) / 2 for l, h in zip(zone["min"], zone["max"])]
        here = [center[0], center[1], 0]
        if "drift" in zone:
            toward = zone["away"]
            length = math.dist(here, [toward[0], toward[1], 0])
            if not length:
                return
            scale = zone["drift"] / length
            # Away from where the caster stood: the far side of the centre.
            offset = [center[0] - toward[0], center[1] - toward[1]]
        else:
            living = [j for j in range(len(self.people))
                      if self.present(j) and self.people[j].get("living") is True]
            if not living or any(
                math.dist(center, self.people[j]["position"]) <= zone["radius"] for j in living
            ):
                return
            j = min(living, key=lambda j: math.dist(center, self.people[j]["position"]))
            spot = self.people[j]["position"]
            length = math.dist(here, [spot[0], spot[1], 0])
            if not length:
                return
            scale = min(zone["seek"], length) / length
            offset = [spot[0] - center[0], spot[1] - center[1]]
        step = [offset[0] * scale, offset[1] * scale, 0.0]
        zone["min"] = [v + d for v, d in zip(zone["min"], step)]
        zone["max"] = [v + d for v, d in zip(zone["max"], step)]
        self.events.append(dict(actor=i, area=index,
                                moved=[(l + h) / 2 for l, h in zip(zone["min"], zone["max"])]))

    def start_effects(self, i):
        pending = self.u[i].pop("ongoing", [])
        for entry in pending:
            j = entry["target"]
            if not self.present(i) or not self.present(j):
                continue
            self.bind(i, j)
            spec = self.people[i]["sustain"][entry["name"]]
            if (
                self.distance(i) <= spec["range"]
                and terrain.clear(
                    self.zones,
                    self.people[i]["position"],
                    self.people[j]["position"],
                    {"solid", "barrier"},
                )
                and (not spec.get("sight") or self.sees(i, j))
            ):
                self.events.append(dict(actor=i, ongoing=entry["name"], target=j))
                for effect in spec["effects"]:
                    if self.present(j) and not self.done():
                        self.effect(i, effect)
            entry["left"] -= 1
            if entry["left"] and self.present(j):
                self.u[i].setdefault("ongoing", []).append(entry)
        self.target = None
        # Each persistent area this actor laid in an earlier round and that
        # lasts into this one acts again, and each "occupant" area of a
        # present enemy that lasts this round acts on this actor if it is
        # inside, in the order they were laid.
        for index, zone in enumerate(self.s.get("zones", [])):
            owner = zone.get("owner")
            if owner is None:
                continue
            if (owner == i and zone["start"] < self.round <= zone["end"]
                    and ("drift" in zone or "seek" in zone)):
                self.move_area(i, index)
            if zone.get("pulse") == "occupant":
                if owner != i and self.present(owner) and zone["start"] <= self.round <= zone["end"]:
                    self.area_tick(owner, index, only=i)
            elif owner == i and zone["start"] < self.round <= zone["end"]:
                self.area_tick(i, index)

    def before_action(self, i, w, name):
        if i == self.i and w in ("main", "swift", "move"):
            rule = self.rules[i].get(name, {})
            reason = rule.get("provokes")
            exemption = rule.get("opportunity_exemption")
            if reason and exemption:
                try:
                    source = self.feat_receipt(i, exemption)
                except ValueError:
                    source = None
                if source:
                    self.events.append(
                        dict(
                            actor=i,
                            opportunity_exemption=exemption,
                            action=reason,
                            source=source,
                        )
                    )
                    reason = None
            if reason:
                active, damage = self.provoke_action(i, reason, bool(exemption))
                if not active:
                    self.events.append(dict(cancelled=name, actor=i, reason="opportunity"))
                    return False
                for amount in damage:
                    if not self.concentration_check(i, name, amount):
                        return False
        if not self.timeline or i != self.i or w not in ("main", "swift", "move"):
            return True
        original = self.target
        hp, soaked = self.d[i].hp, self.soaked[i]
        for key in self.timeline["order"].copy():
            held = self.s["held"].get(key)
            if not held or held["against"] != self.ids[i] or held["when"] != name:
                continue
            j = self.ids.index(key)
            if not self.present(j) or self.disabled(j) or not self.sees(j, i):
                continue
            if math.dist(self.people[j]["position"], self.people[i]["position"]) > held.get(
                "within", math.inf
            ) + 1e-9:
                continue
            self.bind(i, j)
            old = self.window, self.lock, self.pending_recovery
            self.window = {"manual": True}
            self.lock = self.pending_recovery = False
            try:
                action = held["action"]
                if not self.eligible(j, action):
                    continue
                self.events.append(dict(interrupt=clock.interrupt(self.timeline, key, name)))
                del self.s["held"][key]
                super().fire(j, "main", action)
            finally:
                self.window, self.lock, self.pending_recovery = old
                self.bind(i, original)
            if self.done() or not self.present(i) or self.disabled(i) or not self.present(original):
                self.events.append(dict(cancelled=name, actor=i))
                return False
            damage = hp - self.d[i].hp + self.soaked[i] - soaked
            hp, soaked = self.d[i].hp, self.soaked[i]
            if damage > 0 and not self.concentration_check(i, name, damage):
                return False
            if w == "move":
                if a.immobile(self.u[i]) or self.u[i].get("prone"):
                    return False
                continue
            old_manual = self.window.get("manual", False)
            self.window["manual"] = True
            legal = self.eligible(i, name)
            self.window["manual"] = old_manual
            if not legal:
                self.events.append(dict(cancelled=name, actor=i))
                return False
        return True

    def concentration_check(self, i, name, damage):
        spell = self.people[i].get("spells", {}).get(name)
        if not spell:
            return True
        dc = 10 + damage + spell["level"]
        skill_mod = self.skill_mod(i, "concentration")
        total = self.die(20) + spell["concentration"] + skill_mod
        event = dict(actor=i, concentration=total, dc=dc, interrupted=name)
        self.events.append(dict(event, skill_mod=skill_mod) if skill_mod else event)
        if total >= dc:
            return True
        for pool, n in self.rules[i][name].get("cost", {}).items():
            self.u[i]["left"][pool] -= n
        self.events.append(dict(actor=i, cancelled=name, reason="concentration"))
        return False

    def opposing_windows(self, i):
        if not self.present(i):
            return
        for j in self.enemies(i):
            self.bind(i, j)
            self.fire(j, "opponent_end")

    @event_trace.traced
    def run(self, plan):
        self.moved = False
        self.charge_attack = None
        plan = dict(plan)
        require(
            not set(plan)
            - {
                "toward",
                "charge",
                "stride",
                "path",
                "retrieve",
                "shadow",
                "target",
                "move",
                "exit",
                "form",
                "main",
                "swift",
                "ready",
                "dodge_target",
                "flanking",
                "power_attack",
                "expertise",
                "purge_group",
                "withdraw",
                "tumble",
                "tumble_order",
                "accelerated_tumble",
                "drop_item",
                "note_scent",
                "escape_snare",
            },
            "unknown declaration",
        )
        i = self.i
        self.complete_summons(i)
        require(self.present(i) or not plan, "absent actor cannot declare actions")
        require("charge" not in plan or "move" in plan, "charge requires a move")
        main = plan.get("main", "auto")
        if main == "auto":
            main = self.u[i].get("casting", {}).get("rule")
        if isinstance(main, str) and self.rules[i].get(main, {}).get("full_round"):
            require(
                not set(plan) & {"move", "stride", "toward", "path", "shadow", "exit", "retrieve"},
                "full-round casting excludes movement",
            )
        require(type(plan.get("accelerated_tumble", False)) is bool, "invalid acceleration flag")
        if plan.get("accelerated_tumble"):
            require(
                plan.get("tumble") and ("move" in plan or "path" in plan),
                "acceleration requires a tumbling route",
            )
        if "tumble_order" in plan:
            require(
                plan.get("tumble") and ("move" in plan or "path" in plan),
                "Tumble tie order requires a tumbling route",
            )
        if "form" in plan:
            require(
                plan["form"] not in self.s.get("dropped", {}).get(self.ids[i], {}),
                "retrieve dropped form first",
            )
        if "ready" in plan:
            r = plan["ready"]
            require(
                isinstance(r, dict)
                and set(r)
                in ({"against", "when", "action"}, {"against", "when", "action", "within"}),
                "bad Ready",
            )
            require("main" not in plan and not plan.get("exit"), "Ready spends main")
            require(r["against"] in self.ids, "unknown trigger actor")
            j = self.ids.index(r["against"])
            require(j != i and self.present(j) and self.sees(i, j), "unavailable trigger actor")
            require(
                r["when"] == "@move"
                or self.rules[j].get(r["when"], {}).get("time") in ("main", "swift"),
                "invalid trigger",
            )
            require(
                r["action"] in self.people[i].get("standard", [])
                and r["action"] in self.c[i].get("policy", self.rules[i]),
                "Ready needs standard action",
            )
            if "within" in r:
                a.integer(r["within"], 0)
            self.declaration = r
            plan = dict(plan, main="auto")
            if not self.timeline:
                self.timeline = clock.start([self.ids[k] for k in self.s["order"]], self.round)
                self.timeline["pending"] = self.timeline["order"][self.s["index"] % len(self.ids) :]
                self.s.update(timeline=self.timeline, held={})
        if self.timeline:
            key = clock.begin(self.timeline)
            if self.s["held"].pop(key, None):
                self.events.append(dict(expired=key))
        for u in self.u:
            u.pop("dream", None)
        for dream in self.u[i].get("dreams", {}).values():
            if dream.get("engaged"):
                dream.update(
                    active=not dream["learned"] and dream["used"] < 3,
                    engaged=False,
                    precision=False,
                )
        regen = self.people[i].get("regeneration", 0)
        # abilities REGENERATION_BYPASS: the kinds that hurt since the last turn.
        stopped = self.u[i].pop("hurt_kinds", None)
        if regen and self.present(i) and self.round >= self.people[i].get("regen_start", 1):
            if stopped:
                self.events.append(dict(actor=i, regeneration=0, stopped=", ".join(stopped)))
            else:
                amount = min(regen, self.d[i].max_hp - self.d[i].hp)
                self.d[i].hp += amount
                self.events.append(dict(actor=i, regeneration=amount))
        note_scent = plan.pop("note_scent", False)
        if note_scent:
            require(note_scent is True and "scent" in self.senses(i), "no scent to note")
            require(not set(plan) & {"move", "path", "toward", "stride", "shadow", "retrieve"},
                    "noting a scent's direction is a move action")
        if self.present(i) and self.sensing_active():
            self.notice(i, note_scent)
            if self.s.get("hearing"):
                self.listen(i)
        log = super().run(plan)
        if self.sensing_active():
            self.record_activity(i, log)
        with a.f.using_dice(self.die):
            self.maintain_weapon_boons()
            self.casting_concentration()
        if self.timeline:
            held = self.s["held"].get(self.ids[i])
            require(
                not self.declaration or held or log.get("skipped") or self.done(),
                "Ready requires available main",
            )
            clock.finish(self.timeline, held["when"] if held else None)
            self.s["order"] = [self.ids.index(k) for k in self.timeline["order"]]
        balances = [{k: u["left"][k] for k in u["left"]} for u in self.u]
        for u, d, b in zip(self.u, self.d, balances):
            u.pop("dream", None)
            u["left"] = b
            u["native"] = asdict(d)
        self.done()
        log.update(round=self.round, id=self.ids[i])
        return log

    def cone_effect(self, caster, effect, shape="cone"):
        """A cone, or a line (LINE_AREA, shape "line"): every present
        creature but the caster in it, in turn order, one damage roll."""
        aim = self.people[self.other(caster)]["position"]
        origin = self.people[caster]["position"]
        if shape == "line":
            width = effect.get("line_width", terrain.LINE_WIDTH)
            def within(o, t, p, n):
                return terrain.within_line(o, t, p, n, width)
        else:
            within = terrain.within_cone
        targets = [
            j for j in self.s["order"]
            if j != caster and self.present(j) and self.same_plane(caster, j)
            and within(origin, aim, self.people[j]["position"], effect[shape])
            and terrain.clear(self.zones, origin, self.people[j]["position"], {"solid", "barrier"})
        ]
        value = a.effect_value(effect)
        self.events.append({"actor": caster, shape: effect[shape], "damage_roll": value,
                            "targets": [self.ids[j] for j in targets]})
        packet = dict(effect, value=value)
        packet.pop(shape)
        packet.pop("line_width", None)
        prior = getattr(self, "pair", None)
        try:
            for j in targets:
                self.pair = {caster: j, j: caster}
                super().effect(caster, packet)
        finally:
            self.pair = prior

    def held_disarm_profile(self, actor):
        unit = self.u[actor]
        if "disarmed" in unit.get("statuses", []) or "Arm/Weapon Hand" in self.d[actor].crippled:
            return None
        return self.people[actor].get("disarm_profiles", {}).get(unit.get("form"))

    def disarm_available(self, attacker, defender):
        first, second = self.people[attacker], self.people[defender]
        return (
            attacker != defender and self.present(attacker) and self.present(defender)
            and not self.disabled(attacker) and self.sees(attacker, defender)
            and math.dist(first["position"], second["position"]) <= first.get("reach", 5)
            and terrain.clear(self.zones, first["position"], second["position"], {"solid", "barrier"})
            and self.held_disarm_profile(attacker) is not None
            and self.held_disarm_profile(defender) is not None
            and "disarmed" not in self.form(defender).get("protected", [])
        )

    def disarm_feat(self, actor):
        try:
            return self.feat_receipt(actor, "Improved Disarm")
        except ValueError:
            return None

    def disarm_contest(self, attacker, defender, feat, counter=False):
        scale = self.people[attacker]["disarm_size"] - self.people[defender]["disarm_size"]
        grip = {"light": -4, "one_hand": 0, "two_hand": 4}
        attack = self.held_disarm_profile(attacker)
        defense = self.held_disarm_profile(defender)
        # A disarm is a melee attack roll: Strength's delta (SRD Disarm).
        accuracy = [self.mod(i, "accuracy") - self.u[i].get("expertise", 0) + self.ability(i, "str")
                    for i in (attacker, defender)]
        faces = [self.die(20), self.die(20)]
        backend = a.f._transition_backend.get()
        if backend:
            (attack_bonus, defend_bonus), success = backend(
                "disarm_contest", attacks=[attack["attack"], defense["attack"]],
                grips=[attack["grip"], defense["grip"]], size_difference=scale,
                accuracy=accuracy, improved=bool(feat), locked=bool(defense.get("locked")),
                faces=faces)
        else:
            attack_bonus = attack["attack"] + grip[attack["grip"]] + 4 * max(0, scale)
            defend_bonus = defense["attack"] + grip[defense["grip"]] + 4 * max(0, -scale)
            attack_bonus += accuracy[0] + (4 if feat else 0)
            defend_bonus += accuracy[1] + (10 if defense.get("locked") else 0)
            success = faces[0] + attack_bonus > faces[1] + defend_bonus
        self.events.append(dict(
            actor=attacker, target=defender, disarm="counter" if counter else "attempt",
            faces=faces, bonuses=[attack_bonus, defend_bonus], improved_disarm=feat, success=success,
        ))
        if success:
            self.u[defender].setdefault("statuses", []).append("disarmed")
            self.lost(defender, "disarmed")
        return success

    def disarm(self, attacker, defender):
        feat = self.disarm_feat(attacker)
        if not feat:
            damage = self.provoke_threats(
                attacker, self.people[attacker]["position"], set(), "disarm foe", candidates={defender}
            )
            if damage or not self.disarm_available(attacker, defender):
                self.events.append(dict(actor=attacker, target=defender, disarm="interrupted"))
                return
        if self.disarm_contest(attacker, defender, feat):
            return
        if not feat and self.people[defender].get("counter_disarm") and self.disarm_available(defender, attacker):
            self.disarm_contest(defender, attacker, self.disarm_feat(defender), counter=True)

    def effect(self, i, e):
        if e["op"] == "weapon_boon":
            name = e.get("_rule")
            require(isinstance(name, str) and bool(name.strip()), "a weapon boon must be cast directly")
            form = self.form(i)
            item = form.get("item")
            require(item and form.get("item_source"), "weapon boon requires a sourced equipped weapon")
            self.u[i]["weapon_boon"] = dict(item=item, rule=name, until=self.round + e["rounds"],
                                           kind=e["kind"], value=e["value"], level=e["level"],
                                           concentration=e["concentration"])
            for label in ("hit_effect", "mind_affecting"):
                if label in e:
                    self.u[i]["weapon_boon"][label] = e[label]
            if e["concentration"] is not None:
                self.d[i].watch = []
            self.events.append(dict(actor=i, weapon_boon=name, item=item, kind=e["kind"], value=e["value"]))
            return
        if e["op"] == "summon":
            self.summon(i, e)
            return
        if e["op"] == "dismiss":
            self.dismiss(i, e)
            return
        if e["op"] == "disarm":
            target = self.other(i)
            if self.disarm_available(i, target):
                self.disarm(i, target)
            return
        if e["op"] == "energy" and "cone" in e:
            self.cone_effect(i, e)
            return
        if e["op"] == "energy" and "line" in e:
            self.cone_effect(i, e, "line")
            return
        if e["op"] == "area":
            self.area(i, e)
            return
        if e["op"] in ("energy", "frighten") and "radius" in e:
            primary = self.other(i)
            frightening = e["op"] == "frighten"
            center = self.people[primary if frightening or e.get("center") == "other" else i]["position"]
            old = getattr(self, "pair", None)
            blast = e.get("weapon_blast")
            if blast or frightening:
                # Contact bursts can reach allies as well as opponents.
                candidates = [j for j in self.s["order"] if self.present(j) and self.same_plane(i, j)]
            else:
                candidates = self.enemies(i)
            targets = sorted(
                candidates,
                key=lambda j: (j != primary, math.dist(center, self.people[j]["position"])),
            )
            count = 0
            shared = None
            try:
                for j in targets:
                    pos = self.people[j]["position"]
                    if math.dist(center, pos) > e["radius"] or not terrain.clear(
                        self.zones, center, pos, {"solid", "barrier"}
                    ):
                        continue
                    if blast and self.force_field_miss(i, j, ranged=True):
                        continue
                    self.pair = {i: j, j: i}
                    if frightening:
                        self.frighten(i, j, e["dc"])
                        continue
                    sub = dict(e)
                    sub.pop("radius")
                    sub.pop("weapon_blast", None)
                    if blast == "shared":
                        if shared is None:
                            shared = a.effect_value(e)
                        sub["value"] = shared
                        sub.pop("empower", None)
                        sub.pop("maximize", None)
                    elif j != primary:
                        sub["value"] = e.get("secondary", e["value"])
                    super().effect(i, sub)
                    count += 1
                    if count >= e.get("limit", 999):
                        break
            finally:
                self.pair = old
            return
        super().effect(i, e)
        if e["op"] == "dream_call":
            self.u[i]["dreams"][self.ids[self.other(i)]] = self.u[i]["dream"]

    def frighten(self, i, j, dc):
        card = self.c[j]
        if (set(card.get("effect_immunities", ())) & {"fear", "frightened", "mind_affecting"}
                or card.get("type", {}).get("type") in ("undead", "construct", "ooze", "plant", "vermin")):
            self.events.append(dict(actor=j, immune="fear"))
            return
        if self.save(j, "will", dc, ("fear",)):
            return
        group = f"frightened.{i}"
        unit = self.u[j]
        unit["mods"] = [m for m in unit["mods"] if m["group"] != group]
        expiry = a.mod_expiry(unit["turns"], 1, "end", False)
        unit["mods"].append(dict(stat="frightened_source", value=i, group=group, until="end", expiry=expiry))
        self.events.append(dict(actor=i, frightened=j, expires_at_own_turn_end=expiry))

    def lethal_trigger(self, j):
        available = [
            (name, spec)
            for name, spec in self.c[j].get("lethal_triggers", {}).items()
            if self.u[j]["left"][spec["pool"]] > 0
        ]
        if not available:
            return
        require(len(available) == 1, "multiple lethal triggers need explicit ordering")
        name, spec = available[0]
        omissions = self.people[j].get("omitted_lethal_triggers", {})
        if name in omissions:
            self.events.append(
                dict(
                    actor=j,
                    lethal_trigger_omitted=name,
                    reason=omissions[name],
                    source=spec["source"],
                )
            )
            return
        binding = self.people[j].get("lethal_bindings", {}).get(name)
        require(binding is not None, "lethal trigger requires scene binding: " + name)
        pool = spec["pool"]
        self.u[j]["left"][pool] -= 1
        self.d[j].hp = spec["stabilize"]
        burst = a.roll(spec["burst"])
        origin = self.people[j]["position"]
        affected = []
        excluded = []
        old = getattr(self, "pair", None)
        try:
            targets = binding["targets"]
            if targets == "burst":
                targets = [x for x in self.ids if x != self.ids[j]]
            for target_id in targets:
                k = self.ids.index(target_id)
                position = self.people[k]["position"]
                if (
                    (k != j and not self.present(k))
                    or not self.same_plane(j, k)
                    or math.dist(origin, position) > spec["radius"]
                    or not terrain.clear(self.zones, origin, position, {"solid", "barrier"})
                ):
                    excluded.append(target_id)
                    continue
                # A summoned creature can join the burst after the scene check.
                require(binding["save"] in self.c[k].get("saves", {}), "missing lethal target save")
                self.pair = {j: k, k: j}
                saved = self.save(k, binding["save"], binding["dc"])
                evade = False
                halve = saved
                if binding["success"] == "half" and binding["save"] == "ref" and not self.evasion_blocked(k):
                    improved = self.mod(k, "improved_evasion") > 0
                    evade = saved and (improved or self.mod(k, "evasion") > 0)
                    halve = saved or improved
                if evade:
                    self.events.append(dict(actor=k, effect="evasion", value=0))
                elif not (saved and binding["success"] == "negate"):
                    total = burst // (2 if halve else 1)
                    for kind in spec["kinds"]:
                        value = total // 2 + (total % 2 if kind == binding["odd_to"] else 0)
                        if not value:
                            continue
                        super().effect(
                            j,
                            dict(
                                op="energy",
                                target="other",
                                kind=kind,
                                value=value,
                            ),
                        )
                affected.append(target_id)
        finally:
            self.pair = old
        self.events.append(
            dict(
                actor=j,
                lethal_trigger=name,
                burst=burst, success=binding["success"], odd_to=binding["odd_to"],
                pool=pool,
                radius=spec["radius"],
                save=binding["save"],
                dc=binding["dc"],
                affected=affected,
                excluded=excluded,
                stabilized=spec["stabilize"],
                source=spec["source"],
            )
        )

    def relocate(self, i, j, effect):
        origin = list(self.people[j]["position"])
        origin_plane = self.people[j].get("plane", "material")
        destination = list(effect["destination"])
        destination_plane = effect["destination_plane"]
        require(
            effect["boundary"] == "planar" and destination_plane != origin_plane,
            "planar relocation must cross a plane boundary",
        )
        bypass = effect.get("bypass_protection")
        if not effect.get("voluntary", False):
            protection = next(
                (
                    spec
                    for spec in self.c[j].get("displacement_protections", [])
                    if spec["boundary"] == effect["boundary"] and bypass not in spec["bypass"]
                ),
                None,
            )
            if protection:
                self.events.append(
                    dict(
                        actor=j,
                        protected_displacement=protection["item"],
                        boundary=effect["boundary"],
                        attempted_by=i,
                        source=protection["source"],
                    )
                )
                return False
        self.people[j]["position"] = destination
        self.people[j]["plane"] = destination_plane
        self.events.append(
            dict(
                actor=i,
                target=j,
                relocated=self.ids[j],
                origin=origin,
                destination=destination,
                origin_plane=origin_plane,
                destination_plane=destination_plane,
                voluntary=effect.get("voluntary", False),
                bypass_protection=bypass,
            )
        )
        return True


def awareness(state, actor):
    visible = observation(state, actor)
    observer = next(x for x in state["actors"] if x["id"] == actor)
    t = Turn(deepcopy(state))
    i = t.ids.index(actor)
    fixed = {
        t.ids[j]: list(t.people[j]["position"])
        for j in range(len(t.ids))
        if t.ids[j] not in visible and t.present(j) and t.pinpointed(i, j)
    }
    # Heard or smelled "over there somewhere" since the observer's last turn.
    direction = {
        k: v["bearing"]
        for k, v in state.get("heard", {}).get(actor, {}).items()
        if v["index"] > state["index"] - len(state["units"]) and k not in visible and k not in fixed
    }
    return dict(
        located=visible,
        pinpointed=fixed,
        direction=direction,
        unlocated=sorted(set(observer.get("known", [])) - set(visible) - set(fixed) - set(direction)),
    )


def observation(state, actor):
    """Public positions only. Never expose another sheet or future arrival."""
    t = Turn(deepcopy(state))
    i = t.ids.index(actor)
    require(t.present(i), "observer unavailable")
    return {
        t.ids[j]: list(x["position"])
        for j, x in enumerate(t.people)
        if t.present(j) and (i == j or t.sees(i, j))
    }


def step(state, plan=None):
    new = deepcopy(state)
    log = Turn(new).run(plan or {})
    if new.get("summons") and new["winner"] is None:
        # A summons can expire at the next turn's round boundary and leave a
        # side with nobody present; settle the encounter before that turn.
        probe = Turn(deepcopy(new))
        if probe.done():
            new["winner"] = probe.s["winner"]
    return new, log


def run(path, rounds, seed, scoped, *, python=False):
    """Run a manifest to a winner or the round limit: ``dict(events, final)``.

    Every turn runs on the Rust kernel turn (``kernel_bridge.turn``) in a
    kernel session; a missing kernel raises ``kernel_bridge.KernelMissing``
    and a state outside the kernel's slice raises
    ``kernel_bridge.Unsupported``, with no Python fallback. ``python=True``
    is the explicit rollback to the Python roster resolver."""
    require(rounds > 0, "positive round limit required")
    data = json.loads(path.read_text(encoding="utf8"))
    actors = data["actors"]
    state = start(
        [cli.load(path.parent / x["sheet"]) for x in actors],
        actors,
        seed,
        scoped,
        data.get("zones"),
    )
    # Absent means next_target_end (owner ruling, 7 December 2026); "current"
    # is the paired comparison.
    if "stun_duration" in data:
        require(data["stun_duration"] in ("current", "next_target_end"), "unknown stun duration")
        state["stun_duration"] = data["stun_duration"]
    if "fall_policy" in data:
        require(data["fall_policy"] in ("physical_d6", "safe"), "unknown fall policy")
        state["fall_policy"] = data["fall_policy"]
    if "preserve_concealment" in data:
        names = data["preserve_concealment"]
        require(
            isinstance(names, list) and set(names) <= set(x["id"] for x in actors),
            "unknown concealed actor",
        )
        state["preserve_concealment"] = names
    if "decline_cleave" in data:
        names = data["decline_cleave"]
        require(
            isinstance(names, list) and set(names) <= set(x["id"] for x in actors),
            "unknown decline_cleave actor",
        )
        state["decline_cleave"] = names
    if "reserve_save" in data:
        names = data["reserve_save"]
        require(
            isinstance(names, list) and set(names) <= set(x["id"] for x in actors),
            "unknown reserve_save actor",
        )
        state["reserve_save"] = [i for i, x in enumerate(actors) if x["id"] in names]
    if "delay_stun" in data:
        names = data["delay_stun"]
        require(
            isinstance(names, list) and set(names) <= set(x["id"] for x in actors),
            "unknown delay_stun actor",
        )
        state["delay_stun"] = [i for i, x in enumerate(actors) if x["id"] in names]
    if "adaptive" in data:
        names = data["adaptive"]
        require(
            isinstance(names, list) and set(names) <= set(x["id"] for x in actors),
            "unknown adaptive actor",
        )
        state["adaptive"] = [i for i, x in enumerate(actors) if x["id"] in names]
    if "tactics_revision" in data:
        state["tactics_revision"] = per_actor(
            data["tactics_revision"], actors, (1, 2), 1, "unsupported tactical revision"
        )
    if "caution" in data:
        state["caution"] = per_actor(data["caution"], actors, (-1, 0), 0, "unsupported caution")
    if "familiar" in data:
        familiarize(state, data["familiar"])
    if data.get("trace_choices"):
        state["trace_choices"] = True
    history = []
    plans = data.get("plans", {})
    if python:
        for _ in range(rounds * len(actors)):
            turn = Turn(state)
            if turn.round > rounds:
                break
            plan = plans.get(str(turn.round), {}).get(turn.ids[turn.i], {})
            history.append(turn.run(plan))
            if state["winner"] is not None:
                break
        return dict(events=history, final=state)
    with clock.session():
        for _ in range(rounds * len(actors)):
            number, actor = upcoming(state)
            if number > rounds:
                break
            plan = plans.get(str(number), {}).get(actor, {})
            state, log = clock.turn(state, plan, shared_sheets=True)
            history.append(log)
            if state["winner"] is not None:
                break
    return dict(events=history, final=state)


def upcoming(state):
    """``(round, actor id)`` of the turn ``Turn(state)`` would run."""
    timeline = state.get("timeline")
    if timeline:
        return timeline["round"], timeline["pending"][0]
    i = state["order"][state["index"] % len(state["order"])]
    return 1 + state["index"] // len(state["units"]), state["actors"][i]["id"]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--rounds", type=int, default=60)
    p.add_argument("--scoped", action="store_true")
    p.add_argument("--python", action="store_true",
                   help="rollback: run the Python roster resolver instead of the kernel turn")
    p.add_argument("-o", type=Path, required=True)
    args = p.parse_args(argv)
    result = run(args.manifest, args.rounds, args.seed, args.scoped, python=args.python)
    with args.o.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
