//! `abilities.validate_effect(e, pools, depth)` (scripts/abilities.py) and the
//! validators it calls, statement by statement and in its order, for the
//! sustained effects `roster.start` checks. A ValueError comes back as
//! `Stop::Error` with the reference's message; where the reference stops
//! with another Python error (KeyError, TypeError, AttributeError) the port
//! refuses with `start input {what}`; a message that needs the order of a
//! Python set of several names is refused with `start value {what}`.

use super::*;

const OPS: [&str; 41] = [
    "reflect", "inspect_resistance", "substitute", "save_bonus", "purge", "hold", "release", "trip", "disarm",
    "dream_call", "guard", "adapt", "energy", "native_check", "quick_contest", "opposed", "heal", "mod",
    "restore", "recover", "profile", "pass", "reroll", "replace_ac", "dodge_ac", "concede", "check", "cancel",
    "remove", "relocate", "summon", "dismiss", "area", "dot", "entangle", "test", "power_roll", "weapon_boon", "frighten",
    "ability_damage", "ability_heal",
];
const COMMON: [&str; 14] = [
    "reflect_tag", "condition", "contexts", "op", "target", "save", "dc", "half", "sr", "cl", "only", "except",
    "by_type", "spell",
];
const TYPE_FILTERS: [&str; 3] = ["only", "except", "by_type"];
const SAVES: [&str; 3] = ["fort", "ref", "will"];
const ABILITIES: [&str; 6] = ["str", "dex", "con", "int", "wis", "cha"];
const ABILITY_SET: [&str; 6] = ["str_set", "dex_set", "con_set", "int_set", "wis_set", "cha_set"];
const CHARACTERISTICS: [&str; 9] = ["ws", "bs", "s", "t", "ag", "int", "per", "wp", "fel"];
const POWER_FACTORS: [&str; 5] = ["light", "unarmed", "natural", "one_hand", "two_hand"];
const DAMAGE_KINDS: [&str; 8] = ["acid", "cold", "electricity", "fire", "force", "sonic", "positive", "negative"];
const ALIGNMENT_COMPONENTS: [&str; 4] = ["lawful", "chaotic", "good", "evil"];
const DR_PROPERTIES: [&str; 12] = [
    "magic", "adamantine", "cold_iron", "silver", "good", "evil", "lawful", "chaotic", "epic", "bludgeoning",
    "piercing", "slashing",
];

/// abilities.EXTRA: the fields an op takes besides COMMON.
fn extra(op: &str) -> &'static [&'static str] {
    match op {
        "frighten" => &["radius"],
        "ability_damage" => &["ability", "value", "drain", "empower", "maximize"],
        "ability_heal" => &["ability", "value", "drain"],
        "summon" => &["duration", "count", "concentration"],
        "weapon_boon" => &["kind", "value", "rounds", "level", "concentration", "hit_effect", "mind_affecting"],
        "area" => &["radius", "rounds", "center", "effects", "tags", "max_range", "pulse", "enter", "drift", "seek"],
        "dot" => &["value", "kind", "rounds", "now", "saved_rounds", "ends", "group"],
        "entangle" => &["rounds", "escape", "anchored", "grapple", "pulse", "partial", "group"],
        "dismiss" => &["rule", "range"],
        "hold" => &["bonus", "escape", "pulse", "recharge"],
        "trip" => &["bonus", "follow"],
        "substitute" | "save_bonus" | "replace_ac" | "dodge_ac" => &["value"],
        "purge" => &["groups"],
        "guard" => &["value", "reply"],
        "adapt" | "remove" => &["group"],
        "energy" => &[
            "value", "empower", "maximize", "kind", "bypass", "radius", "secondary", "limit", "center",
            "ignore_immunity", "packets", "cone", "line", "line_width", "max_range",
        ],
        "native_check" => &["skill", "modifier", "effects", "context", "max_range"],
        "quick_contest" => &["skill", "modifier", "resist", "resist_modifier", "effects", "max_range", "resisted_ability"],
        "opposed" => &["modifier", "opponent", "effects"],
        "heal" => &["value", "from_pool", "empower", "maximize"],
        "mod" => &["stat", "value", "until", "turns", "stack", "group", "bonus", "empower", "maximize", "dr_bypass"],
        "restore" => &["pool", "value"],
        "profile" => &[
            "ability_terms", "sb_damage", "contact", "flurry_slots", "power_category", "best_pair", "precision",
            "precision_when", "bypass_electric", "accuracy", "dice", "bonus", "critical", "multiplier", "offsets",
            "declare", "primary", "fatigue_exempt", "max_range", "close_range", "riders", "crit_riders", "ray_cl",
            "damage_kind", "cutting_wound", "nonlethal_packets", "point_blank", "shoot_into_melee", "precise_shot", "deflectable",
            "ranged", "paid_slot", "extra_slots", "deceptive", "check_bonus", "nightmare", "scale", "fury",
            "on_hit", "touch", "confirm", "once", "requires_limb", "pen", "primitive", "primitive_pen_only", "drop_lowest", "proven", "stun_test", "snare", "overcomes",
            "enhancement", "armor_divisor", "aligned_dice", "extra_dice", "drain_temp_hp",
        ],
        "check" => &["modifier", "effects"],
        "test" => &["stat", "modifier", "kind", "dos", "effects", "fail", "degrees", "fail_degrees", "opposed", "fail_on"],
        "power_roll" => &["dice", "bonus", "threshold", "step", "effects", "fail", "degrees"],
        "relocate" => &["destination", "destination_plane", "boundary", "voluntary", "bypass_protection"],
        _ => &[],
    }
}

fn keys(e: &J) -> Vec<&str> {
    match e {
        J::Obj(m) => m.iter().map(|(k, _)| k.as_str()).collect(),
        _ => Vec::new(),
    }
}

/// `set(e) & {names}` is not empty.
fn any_key(e: &J, names: &[&str]) -> bool {
    names.iter().any(|k| e.has(k))
}

/// `e.get(k) == text`.
fn is(e: &J, k: &str, text: &str) -> bool {
    e.get(k).is_some_and(|v| v.is_str(text))
}

/// `e.get(k, default) == default` for a text default.
fn is_or_absent(e: &J, k: &str, text: &str) -> bool {
    e.get(k).map_or(true, |v| v.is_str(text))
}

/// `e.get(k, default) in (names)` for a default that is one of the names.
fn among_or_absent(e: &J, k: &str, names: &[&str]) -> bool {
    e.get(k).map_or(true, |v| v.as_str().is_some_and(|s| names.contains(&s)))
}

fn truthy(e: &J, k: &str) -> bool {
    e.get(k).is_some_and(J::truthy)
}

/// `type(e.get(k, False)) is bool`.
fn bool_or_absent(e: &J, k: &str) -> bool {
    matches!(e.get(k), None | Some(J::Bool(_)))
}

fn is_true(v: &J) -> bool {
    matches!(v, J::Bool(true))
}

/// `value in container` where the container hashes (a set or a dict).
fn hashed(value: &J, names: &[&str], what: &str) -> R<bool> {
    if !value.hashable() {
        return shape(&format!("{what}: unhashable value"));
    }
    Ok(value.as_str().is_some_and(|s| names.contains(&s)))
}

fn in_pools(value: &J, pools: &J) -> R<bool> {
    match pools {
        J::Obj(_) => {
            if !value.hashable() {
                return shape("pool name: unhashable value");
            }
            Ok(value.as_str().is_some_and(|s| pools.has(s)))
        }
        _ => shape("pools are not a mapping"),
    }
}

/// `str(x)`.
fn py_str(x: &J) -> R<String> {
    match x {
        J::Str(s) => Ok(s.clone()),
        other => repr(other),
    }
}

/// abilities.DICE.fullmatch: (dice, the modifier's text if any).
fn dice(text: &str) -> Option<(i64, Option<i64>)> {
    let b = text.as_bytes();
    let digit = |k: usize| b.get(k).is_some_and(u8::is_ascii_digit);
    if !matches!(b.first(), Some(b'1'..=b'9')) {
        return None;
    }
    let mut k = 1;
    if digit(k) {
        k += 1;
    }
    let count: i64 = text[..k].parse().ok()?;
    if b.get(k) != Some(&b'd') {
        return None;
    }
    k += 1;
    if !matches!(b.get(k), Some(b'1'..=b'9')) {
        return None;
    }
    k += 1;
    let mut more = 0;
    while more < 3 && digit(k) {
        k += 1;
        more += 1;
    }
    if k == b.len() {
        return Some((count, None));
    }
    let sign = match b[k] {
        b'+' => 1,
        b'-' => -1,
        _ => return None,
    };
    let start = k + 1;
    let mut end = start;
    while end - start < 5 && digit(end) {
        end += 1;
    }
    if end == start || end != b.len() {
        return None;
    }
    Some((count, Some(sign * text[start..end].parse::<i64>().ok()?)))
}

/// SUBTYPE and TEST_NAME: `[a-z][a-z_]*`.
fn snake(text: &str) -> bool {
    let mut chars = text.chars();
    chars.next().is_some_and(|c| c.is_ascii_lowercase()) && chars.all(|c| c.is_ascii_lowercase() || c == '_')
}

/// abilities.BONUS.fullmatch: `[a-z][a-zA-Z_]*(?:/[A-Za-z][A-Za-z.]*)?`.
fn bonus_type(text: &str) -> bool {
    let (head, tail) = match text.split_once('/') {
        Some((head, tail)) => (head, Some(tail)),
        None => (text, None),
    };
    let mut chars = head.chars();
    let head_ok =
        chars.next().is_some_and(|c| c.is_ascii_lowercase()) && chars.all(|c| c.is_ascii_alphabetic() || c == '_');
    head_ok
        && tail.map_or(true, |t| {
            let mut chars = t.chars();
            chars.next().is_some_and(|c| c.is_ascii_alphabetic()) && chars.all(|c| c.is_ascii_alphabetic() || c == '.')
        })
}

/// abilities.amount.
fn amount(x: &J, negative: bool) -> R<()> {
    if matches!(x, J::Bool(_)) || x.py_int().is_some() {
        return integer(x, -BIG, BIG);
    }
    let text = match x {
        J::Str(s) if negative && s.starts_with('-') => Some(&s[1..]),
        J::Str(s) => Some(s.as_str()),
        _ => None,
    };
    if text.is_some_and(|t| dice(t).is_some()) {
        Ok(())
    } else {
        Err(Stop::Error(format!("invalid dice {}", py_str(x)?)))
    }
}

/// What a `for` loop over `x` yields (a mapping's keys, a string's characters).
fn each(x: &J, what: &str) -> R<Vec<J>> {
    match x {
        J::Arr(v) => Ok(v.clone()),
        J::Obj(m) => Ok(m.iter().map(|(k, _)| J::s(k)).collect()),
        J::Str(s) => Ok(s.chars().map(|c| J::Str(c.to_string())).collect()),
        _ => shape(&format!("{what} is not iterable")),
    }
}

/// `set(x) == {names}`.
fn set_is(x: &J, names: &[&str], what: &str) -> R<bool> {
    let set = py_set(x, what)?;
    Ok(set.iter().all(|v| v.as_str().is_some_and(|s| names.contains(&s)))
        && names.iter().all(|n| set.iter().any(|v| v.is_str(n))))
}

/// abilities.validate_type_match.
fn type_match(m: &J) -> R<()> {
    const FAULT: &str = "invalid creature type match";
    let lists = ["types", "subtypes", "alignments"];
    let ok = matches!(m, J::Obj(_))
        && keys(m).iter().all(|k| lists.contains(k))
        && lists.iter().all(|k| matches!(m.get(k), None | Some(J::Arr(_))))
        && lists.iter().any(|k| truthy(m, k));
    require(ok, FAULT)?;
    let list = |k: &str| match m.get(k) {
        Some(J::Arr(v)) => v.as_slice(),
        _ => &[],
    };
    for x in list("types") {
        require(hashed(x, crate::turn::CREATURE_TYPES, "creature type")?, FAULT)?;
    }
    require(list("subtypes").iter().all(|x| x.as_str().is_some_and(snake)), FAULT)?;
    require(
        list("alignments").iter().all(|x| x.as_str().is_some_and(|s| ALIGNMENT_COMPONENTS.contains(&s))),
        FAULT,
    )
}

/// abilities.validate_type_filters.
fn type_filters(e: &J, op: &str, pools: &J, depth: usize) -> R<()> {
    require(
        !["guard", "summon", "dismiss", "disarm"].contains(&op),
        "creature type filters need a targeted effect",
    )?;
    for key in ["only", "except"] {
        if let Some(m) = e.get(key) {
            type_match(m)?;
        }
    }
    let Some(branches) = e.get("by_type") else {
        return Ok(());
    };
    require(!e.has("cone") && !e.has("line"), "by_type cannot ride a cone or line: one roll covers every target")?;
    let J::Arr(branches) = branches else {
        return Err(Stop::Error("by_type needs a list of branches".into()));
    };
    require(!branches.is_empty(), "by_type needs a list of branches")?;
    for branch in branches {
        let alt = match branch {
            J::Obj(_) => branch.get("effect").filter(|x| matches!(x, J::Obj(_))),
            _ => None,
        };
        let Some(alt) = alt else {
            return Err(Stop::Error("by_type branch needs an effect".into()));
        };
        let J::Obj(pairs) = branch else { unreachable!() };
        type_match(&J::Obj(pairs.iter().filter(|(k, _)| k != "effect").cloned().collect()))?;
        let same_target = match (alt.get("target"), e.get("target")) {
            (None, None) => true,
            (Some(a), None) | (None, Some(a)) => a.is_str("self"),
            (Some(a), Some(b)) => py_eq(a, b),
        };
        let ok = alt.get("op").and_then(J::as_str).is_some_and(|alt_op| {
            (alt_op == "profile") == (op == "profile")
                && !["guard", "summon", "dismiss", "disarm", "dream_call"].contains(&alt_op)
        }) && !any_key(alt, &["radius", "cone", "line", "reflect_tag", "only", "except", "by_type"])
            && same_target;
        require(ok, "by_type replaces the effect on the same target")?;
        validate_effect(alt, pools, depth + 1)?;
    }
    Ok(())
}

/// abilities.validate_area.
fn area(e: &J, pools: &J, depth: usize) -> R<()> {
    integer(idx(e, "radius")?, 1, BIG)?;
    integer(idx(e, "rounds")?, 1, BIG)?;
    require(is(e, "target", "other") && among_or_absent(e, "center", &["self", "other"]), "area origin")?;
    require(
        !COMMON.iter().any(|k| !["op", "target"].contains(k) && e.has(k)),
        "put saves, spell resistance and filters on the area's effects",
    )?;
    if let Some(v) = e.get("max_range") {
        integer(v, 1, BIG)?;
    }
    require(among_or_absent(e, "pulse", &["owner", "occupant"]), "invalid area pulse")?;
    require(among_or_absent(e, "enter", &["each", "turn"]), "invalid area entry")?;
    for key in ["drift", "seek"] {
        if let Some(v) = e.get(key) {
            integer(v, 1, BIG)?;
        }
    }
    require(!(e.has("drift") && e.has("seek")), "an area drifts or seeks, not both")?;
    require(!e.has("drift") || is(e, "center", "other"), "a drifting area moves away from its caster")?;
    let tags: &[J] = match e.get("tags") {
        None => &[],
        Some(J::Arr(v)) if v.iter().all(|t| t.as_str().is_some_and(|s| !s.is_empty())) => v,
        Some(_) => return Err(Stop::Error("invalid area tags".into())),
    };
    let inner = match idx(e, "effects")? {
        J::Arr(v) if !v.is_empty() || (!tags.is_empty() && !any_key(e, &["pulse", "enter", "drift", "seek"])) => v,
        _ => return Err(Stop::Error("an area needs effects".into())),
    };
    for sub in inner {
        let ok = matches!(sub, J::Obj(_))
            && sub.get("op").is_some_and(|op| op.as_str().is_some_and(|s| ["energy", "mod", "entangle"].contains(&s)))
            && is(sub, "target", "other")
            && !any_key(sub, &["radius", "cone", "line", "packets", "max_range", "reflect_tag"]);
        require(ok, "an area applies damage or modifiers to each creature in it")?;
        validate_effect(sub, pools, depth + 1)?;
    }
    Ok(())
}

/// abilities.validate_dot.
fn dot(e: &J) -> R<()> {
    amount(idx(e, "value")?, false)?;
    require(e.get("kind").and_then(J::as_str).is_some_and(|k| !k.is_empty()), "damage over time requires a type")?;
    require(is(e, "target", "other"), "damage over time requires an opponent")?;
    require(!truthy(e, "half"), "damage over time cannot be halved")?;
    require(e.has("rounds") || e.has("ends"), "damage over time requires rounds or an ending save")?;
    if let Some(v) = e.get("rounds") {
        integer(v, 0, BIG)?;
    }
    require(bool_or_absent(e, "now"), "now must be boolean")?;
    if let Some(v) = e.get("saved_rounds") {
        require(e.has("save") && e.has("rounds"), "saved_rounds requires a save and rounds")?;
        let most = e.get("rounds").and_then(J::py_int).unwrap_or(0);
        integer(v, 0, most)?;
    }
    if let Some(ends) = e.get("ends") {
        let ok = matches!(ends, J::Obj(_))
            && set_is(ends, &["save", "dc"], "ends")?
            && ends.get("save").is_some_and(|s| s.as_str().is_some_and(|s| SAVES.contains(&s)));
        require(ok, "invalid ending save")?;
        integer(idx(ends, "dc")?, -BIG, BIG)?;
    }
    require(e.get("group").map_or(true, |g| g.as_str().is_some_and(|s| !s.is_empty())), "invalid group")
}

/// abilities.validate_escape.
fn escape(x: &J) -> R<()> {
    let J::Obj(m) = x else {
        return Err(Stop::Error("invalid escape checks".into()));
    };
    require(
        !m.is_empty() && m.iter().all(|(k, _)| ["str", "escape_artist", "grapple"].contains(&k.as_str())),
        "invalid escape checks",
    )?;
    for (_, dc) in m {
        integer(dc, 1, BIG)?;
    }
    Ok(())
}

/// abilities.validate_entangle.
fn entangle(e: &J, pools: &J, depth: usize) -> R<()> {
    require(is(e, "target", "other"), "entanglement requires an opponent")?;
    require(!truthy(e, "half"), "entanglement cannot be halved")?;
    if let Some(v) = e.get("rounds") {
        integer(v, 1, BIG)?;
    }
    require(e.get("group").map_or(true, |g| g.as_str().is_some_and(|s| !s.is_empty())), "invalid group")?;
    if let Some(v) = e.get("grapple") {
        integer(v, -BIG, BIG)?;
        require(
            !any_key(e, &["escape", "anchored", "partial"]),
            "a grapple by an effect is escaped by an opposed grapple check",
        )?;
        if let Some(pulse) = e.get("pulse") {
            require(matches!(pulse, J::Obj(_)), "invalid grapple pulse")?;
            validate_effect(pulse, pools, depth + 1)?;
        }
        return Ok(());
    }
    require(!e.has("pulse"), "a pulse needs a grapple")?;
    require(bool_or_absent(e, "anchored"), "anchored must be boolean")?;
    if let Some(x) = e.get("escape") {
        escape(x)?;
    }
    if let Some(partial) = e.get("partial") {
        let ok = e.has("save")
            && matches!(partial, J::Obj(m) if !m.is_empty())
            && keys(partial).iter().all(|k| ["anchored", "escape"].contains(k));
        require(ok, "invalid partial entanglement")?;
        require(bool_or_absent(partial, "anchored"), "anchored must be boolean")?;
        if let Some(x) = partial.get("escape") {
            escape(x)?;
        }
    }
    Ok(())
}

/// abilities.validate_tiers.
fn tiers(list: &J, pools: &J, depth: usize) -> R<()> {
    let J::Arr(list) = list else {
        return Err(Stop::Error("degree tiers are a non-empty list".into()));
    };
    require(!list.is_empty(), "degree tiers are a non-empty list")?;
    let mut last: i128 = -1;
    for tier in list {
        require(matches!(tier, J::Obj(_)) && set_is(tier, &["min", "effects"], "tier")?, "a tier is min and effects")?;
        let min = idx(tier, "min")?;
        integer(min, last + 1, 100)?;
        last = min.py_int().unwrap_or(0);
        let J::Arr(effects) = idx(tier, "effects")? else {
            return Err(Stop::Error("a tier has effects".into()));
        };
        require(!effects.is_empty(), "a tier has effects")?;
        for sub in effects {
            validate_effect(sub, pools, depth + 1)?;
        }
    }
    Ok(())
}

/// A test "kind": a snake name that is no characteristic and not "all".
fn test_kind(x: &J) -> bool {
    x.as_str().is_some_and(|s| snake(s) && !CHARACTERISTICS.contains(&s) && s != "all")
}

/// The "effects" and "fail" lists of a test or a Power Roll.
fn outcome_lists(e: &J, pools: &J, depth: usize) -> R<()> {
    for key in ["effects", "fail"] {
        match e.get(key) {
            None => {}
            Some(J::Arr(v)) => {
                for sub in v {
                    validate_effect(sub, pools, depth + 1)?;
                }
            }
            Some(_) => return Err(Stop::Error(format!("{key} is a list"))),
        }
    }
    Ok(())
}

/// abilities.validate_test.
fn test(e: &J, pools: &J, depth: usize) -> R<()> {
    const TEST_KEYS: [&str; 12] = [
        "op", "target", "stat", "modifier", "kind", "dos", "effects", "fail", "degrees", "fail_degrees", "opposed",
        "fail_on",
    ];
    require(keys(e).iter().all(|k| TEST_KEYS.contains(k)), "a test names its tester, characteristic, modifier and effects")?;
    require(
        idx(e, "stat")?.as_str().is_some_and(|s| CHARACTERISTICS.contains(&s)),
        "a test rolls against a characteristic",
    )?;
    integer(e.get("modifier").unwrap_or(&J::int(0)), -200, 200)?;
    if let Some(kind) = e.get("kind") {
        require(test_kind(kind), "invalid test kind")?;
    }
    require(among_or_absent(e, "dos", &["tens", "plus_one"]), "invalid Degrees of Success style")?;
    integer(e.get("fail_on").unwrap_or(&J::int(100)), 2, 100)?;
    require(any_key(e, &["effects", "fail", "degrees", "fail_degrees"]), "a test has an outcome")?;
    outcome_lists(e, pools, depth)?;
    for key in ["degrees", "fail_degrees"] {
        if let Some(list) = e.get(key) {
            tiers(list, pools, depth)?;
        }
    }
    if let Some(o) = e.get("opposed") {
        let ok = matches!(o, J::Obj(_))
            && keys(o).iter().all(|k| ["stat", "modifier", "kind"].contains(k))
            && o.get("stat").is_some_and(|s| s.as_str().is_some_and(|s| CHARACTERISTICS.contains(&s)))
            && is_or_absent(e, "target", "self");
        require(ok, "an opposed test is the actor's, against the other party's characteristic")?;
        integer(o.get("modifier").unwrap_or(&J::int(0)), -200, 200)?;
        if let Some(kind) = o.get("kind") {
            require(test_kind(kind), "invalid test kind")?;
        }
    }
    Ok(())
}

/// `DICE.fullmatch(str(x))` is dice with no modifier.
fn plain_dice(x: &J) -> bool {
    x.as_str().is_some_and(|s| matches!(dice(s), Some((_, None))))
}

/// abilities.validate_power_roll.
fn power_roll(e: &J, pools: &J, depth: usize) -> R<()> {
    const KEYS: [&str; 9] = ["op", "target", "dice", "bonus", "threshold", "step", "effects", "fail", "degrees"];
    require(keys(e).iter().all(|k| KEYS.contains(k)) && is_or_absent(e, "target", "self"), "a Power Roll is the psyker's own")?;
    require(plain_dice(idx(e, "dice")?), "a Power Roll is plain dice")?;
    integer(e.get("bonus").unwrap_or(&J::int(0)), 0, 100)?;
    integer(idx(e, "threshold")?, 1, 1000)?;
    require(any_key(e, &["effects", "degrees"]), "a Power Roll has an outcome")?;
    outcome_lists(e, pools, depth)?;
    require(e.has("degrees") == e.has("step"), "Overbleed tiers need their step")?;
    if let Some(list) = e.get("degrees") {
        integer(idx(e, "step")?, 1, 100)?;
        tiers(list, pools, depth)?;
    }
    Ok(())
}

/// abilities.validate_crit_riders.
fn crit_riders(e: &J) -> R<()> {
    let riders = match e.get("crit_riders") {
        None => return Ok(()),
        Some(J::Arr(v)) => v,
        Some(_) => return Err(Stop::Error("crit_riders is a list".into())),
    };
    for rider in riders {
        let ok = matches!(rider, J::Obj(_))
            && (set_is(rider, &["kind", "value"], "rider")? || set_is(rider, &["kind", "value", "per_multiplier"], "rider")?)
            && rider.get("kind").and_then(J::as_str).is_some_and(|k| !k.is_empty());
        require(ok, "invalid critical rider")?;
        let value = idx(rider, "value")?;
        amount(value, false)?;
        if let Some(flag) = rider.get("per_multiplier") {
            let ok = is_true(flag)
                && plain_dice(value)
                && e.get("multiplier").map_or(true, |m| m.py_int().is_some_and(|m| m >= 2));
            require(ok, "a per-multiplier critical rider is plain dice on a multiplier of 2 or more")?;
        }
    }
    Ok(())
}

/// `re.split(r"\s+WORD\s+", text)`.
fn split_on<'a>(text: &'a str, word: &str) -> Vec<&'a str> {
    let chars: Vec<(usize, char)> = text.char_indices().collect();
    let at = |k: usize| chars.get(k).map_or(text.len(), |c| c.0);
    let (mut pieces, mut from, mut k) = (Vec::new(), 0, 0);
    while k < chars.len() {
        if !py_isspace(chars[k].1) {
            k += 1;
            continue;
        }
        let mut q = k;
        while q < chars.len() && py_isspace(chars[q].1) {
            q += 1;
        }
        let mut after = q + word.chars().count();
        if text[at(q)..].starts_with(word) && chars.get(after).is_some_and(|c| py_isspace(c.1)) {
            while after < chars.len() && py_isspace(chars[after].1) {
                after += 1;
            }
            pieces.push(&text[from..at(k)]);
            from = at(after);
            k = after;
        } else {
            k = q;
        }
    }
    pieces.push(&text[from..]);
    pieces
}

/// abilities.dr_label: a DR label's alternatives name DR_PROPERTIES.
fn dr_label(label: &str) -> R<()> {
    let text = label.trim_matches(py_isspace);
    require(!text.is_empty(), "invalid DR bypass label")?;
    if ["-", "\u{2014}", "\u{2013}"].contains(&text) {
        return Ok(());
    }
    if !text.is_ascii() {
        // str.casefold outside ASCII is not ported.
        return unported("a DR bypass label outside ASCII");
    }
    let text = text.to_ascii_lowercase();
    for alt in split_on(&text, "or") {
        for token in split_on(alt, "and") {
            // abilities.dr_token.
            let word = token.replace(['-', '_'], " ").split(py_isspace).filter(|w| !w.is_empty()).collect::<Vec<_>>().join("_");
            if !DR_PROPERTIES.contains(&word.as_str()) {
                return Err(Stop::Error(format!("unknown DR bypass {}", str_repr(token)?)));
            }
        }
    }
    Ok(())
}

/// abilities.validate_aligned_dice.
fn aligned_dice(e: &J, list: &J) -> R<()> {
    let entries = match list {
        J::Arr(v) if !v.is_empty() => v,
        _ => return Err(Stop::Error("aligned_dice is a non-empty list".into())),
    };
    for x in entries {
        let ok = matches!(x, J::Obj(_)) && keys(x).len() == 2 && x.has("alignments") && x.has("value")
            && matches!(x.get("alignments"), Some(J::Arr(v)) if !v.is_empty()
                && v.iter().all(|a| a.as_str().is_some_and(|a| ALIGNMENT_COMPONENTS.contains(&a)))
                && (0..v.len()).all(|a| (0..a).all(|b| !py_eq(&v[a], &v[b]))))
            && x.get("value").and_then(J::as_str).is_some_and(|t| dice(t).is_some());
        require(ok, "invalid aligned dice")?;
    }
    require(
        !e.has("ray_cl") && !e.has("damage_kind") && !e.has("check_bonus"),
        "aligned dice join weapon damage; this profile has none",
    )
}

/// abilities.validate_extra_dice.
fn extra_dice(e: &J, list: &J) -> R<()> {
    const EXTRA_FLAGS: [&str; 3] = ["living", "per_multiplier", "drain"];
    let entries = match list {
        J::Arr(v) if !v.is_empty() => v,
        _ => return Err(Stop::Error("extra_dice is a non-empty list".into())),
    };
    for x in entries {
        let ok = matches!(x, J::Obj(_))
            && x.has("value")
            && keys(x).iter().all(|k| *k == "value" || EXTRA_FLAGS.contains(k))
            && EXTRA_FLAGS.iter().all(|k| x.get(k).map_or(true, is_true))
            && x.get("value").and_then(J::as_str).and_then(dice).is_some_and(|(_, modifier)| {
                // per_multiplier dice carry no modifier.
                !(x.has("per_multiplier") && modifier.is_some())
            });
        require(ok, "invalid extra dice")?;
    }
    require(
        !e.has("ray_cl") && !e.has("damage_kind") && !e.has("check_bonus"),
        "extra dice join weapon damage; this profile has none",
    )
}

/// abilities.modifier_stat for a text stat.
fn modifier_stat(stat: &str) -> bool {
    crate::turn::modifier_stat(stat)
}

/// The profile branch of abilities.validate_effect.
fn profile(e: &J, pools: &J, depth: usize) -> R<()> {
    if let Some(category) = e.get("power_category") {
        let ok = !truthy(e, "ranged") && hashed(category, &POWER_FACTORS, "power_category")?;
        require(ok, "invalid Power Attack category")?;
    }
    if let Some(v) = e.get("precision") {
        amount(v, false)?;
    }
    require(is_or_absent(e, "precision_when", "denied_or_flanked"), "precision_when must be denied_or_flanked")?;
    integer(idx(e, "accuracy")?, -BIG, BIG)?;
    if let Some(terms) = e.get("ability_terms") {
        let named = |k: &str| match terms.get(k) {
            None | Some(J::Null) => true,
            Some(v) => v.as_str().is_some_and(|s| ABILITIES.contains(&s)),
        };
        let ok = matches!(terms, J::Obj(_))
            && keys(terms).iter().all(|k| ["attack", "damage", "halves"].contains(k))
            && named("attack")
            && named("damage")
            && (matches!(terms.get("damage"), None | Some(J::Null))
                || terms.get("halves").and_then(J::py_int).is_some_and(|h| (-20..=20).contains(&h)));
        require(ok, "ability_terms names an attack and damage ability with whole damage halves")?;
    }
    require(bool_or_absent(e, "sb_damage"), "sb_damage says whether damage adds the Strength Bonus")?;
    let dice_value = idx(e, "dice")?;
    amount(dice_value, false)?;
    require(matches!(dice_value, J::Str(_)), "profile needs dice")?;
    integer(e.get("critical").unwrap_or(&J::int(20)), 1, 20)?;
    integer(e.get("multiplier").unwrap_or(&J::int(2)), 1, 10)?;
    for k in ["bonus", "confirm", "check_bonus"] {
        integer(e.get(k).unwrap_or(&J::int(0)), -BIG, BIG)?;
    }
    integer(e.get("scale").unwrap_or(&J::int(1)), 1, 10)?;
    // e.get("deceptive", 0) <= 0 and e.get("deceptive", 0) % 4 == 0.
    let exchange = match e.get("deceptive") {
        None => true,
        Some(J::Bool(b)) => !*b,
        Some(x @ J::Num(n)) => match x.py_int() {
            Some(i) => i <= 0 && i.rem_euclid(4) == 0,
            None => {
                let f = n.as_f64().unwrap_or(f64::NAN);
                f <= 0.0 && f % 4.0 == 0.0
            }
        },
        Some(_) => return shape("deceptive is not a number"),
    };
    require(exchange, "invalid exchange")?;
    let one = J::Arr(vec![J::int(0)]);
    let offsets = e.get("offsets").unwrap_or(&one);
    let iterative = offsets.is_str("iterative");
    if let Some(gate) = e.get("nightmare") {
        let ok = !truthy(e, "ranged")
            && !truthy(e, "touch")
            && py_eq(offsets, &one)
            && matches!(gate, J::Obj(_))
            && set_is(gate, &["concentration", "multiplier"], "nightmare")?
            && gate.get("multiplier").and_then(J::py_int).is_some_and(|m| [1, 2, 4].contains(&m));
        require(ok, "invalid Nightmare Blade profile")?;
        integer(idx(gate, "concentration")?, -BIG, BIG)?;
    }
    if let Some(riders) = e.get("riders") {
        for rider in each(riders, "riders")? {
            let ok = set_is(&rider, &["kind", "value"], "rider")?
                && match &rider {
                    J::Obj(_) => matches!(rider.get("kind"), Some(J::Str(_))),
                    _ => return shape("rider is not a mapping"),
                };
            require(ok, "invalid rider")?;
            amount(idx(&rider, "value")?, false)?;
        }
    }
    crit_riders(e)?;
    if let Some(v) = e.get("max_range") {
        integer(v, 1, BIG)?;
    }
    if let Some(v) = e.get("close_range") {
        let most = idx(e, "max_range")?.py_int().unwrap_or(0);
        integer(v, 1, most)?;
        let riders = match e.get("riders") {
            None => 0,
            Some(J::Arr(v)) => v.len(),
            Some(J::Obj(m)) => m.len(),
            Some(J::Str(s)) => s.chars().count(),
            Some(_) => return shape("riders have no length"),
        };
        require(truthy(e, "ranged") && riders == 1, "close-range totals need a single ranged packet")?;
    }
    if let Some(v) = e.get("nonlethal_packets") {
        let base = J::Arr(vec![J::s("base")]);
        let fury = J::Arr(vec![J::s("base"), J::s("fury")]);
        require(py_eq(v, &base) || py_eq(v, &fury), "specify nonlethal base and optional Fury")?;
    }
    if let Some(v) = e.get("drop_lowest") {
        integer(v, 1, 10)?;
        require(!e.has("check_bonus") && !truthy(e, "best_pair"), "dropped dice need an ordinary damage roll")?;
    }
    if let Some(v) = e.get("proven") {
        integer(v, 1, 10)?;
        require(!e.has("check_bonus") && !truthy(e, "best_pair"), "proven dice need an ordinary damage roll")?;
    }
    if let Some(stun) = e.get("stun_test") {
        let named = py_set(stun, "stun_test")?;
        require(
            named.iter().any(|k| k.is_str("kind"))
                && named.iter().any(|k| k.is_str("modifier"))
                && named.iter().all(|k| k.is_str("kind") || k.is_str("modifier") || k.is_str("on_damage")),
            "invalid stun_test",
        )?;
        require(
            matches!(stun.get("kind").and_then(J::as_str), Some("shocking" | "concussive" | "psychic_scream_stun"))
                && bool_or_absent(stun, "on_damage"),
            "invalid stun_test",
        )?;
        integer(idx(stun, "modifier")?, -200, 0)?;
    }
    if let Some(v) = e.get("snare") {
        integer(v, 0, 10000)?;
    }
    if let Some(list) = e.get("overcomes") {
        // DR_BYPASS: the strike's declared DR properties.
        let ok = matches!(list, J::Arr(v) if !v.is_empty()
            && v.iter().all(|x| x.as_str().is_some_and(|s| DR_PROPERTIES.contains(&s)))
            && (0..v.len()).all(|a| (0..a).all(|b| !py_eq(&v[a], &v[b]))));
        require(ok, "invalid DR properties")?;
    }
    if let Some(v) = e.get("enhancement") {
        integer(v, 0, 10)?;
    }
    if let Some(dice) = e.get("aligned_dice") {
        aligned_dice(e, dice)?;
    }
    if let Some(dice) = e.get("extra_dice") {
        extra_dice(e, dice)?;
    }
    if let Some(d) = e.get("armor_divisor") {
        // abilities.ARMOR_DIVISORS: a whole divisor above 1, or 0.5, 0.2, 0.1.
        let ok = match d {
            J::Num(n) => match d.py_int() {
                Some(i) => [2, 3, 5, 10, 100].contains(&i),
                None => n.as_f64().is_some_and(|f| [0.5, 0.2, 0.1].contains(&f)),
            },
            _ => false,
        };
        require(ok, "invalid armor divisor")?;
        require(!e.has("ray_cl") && !e.has("damage_kind"), "an armor divisor acts on DR; this profile skips it")?;
    }
    if e.has("pen") || e.has("primitive") || e.has("primitive_pen_only") {
        integer(e.get("pen").unwrap_or(&J::int(0)), 0, BIG)?;
        require(bool_or_absent(e, "primitive"), "primitive must be boolean")?;
        if e.has("primitive_pen_only") {
            require(matches!(e.get("primitive_pen_only"), Some(J::Bool(true)))
                && truthy(e, "primitive") && e.get("pen").and_then(J::py_int).unwrap_or(0) > 0,
                "Primitive-only Pen needs a Primitive weapon with positive Pen")?;
        }
        require(
            !e.has("ray_cl") && !e.has("damage_kind"),
            "penetration and Primitive act on armour; this profile skips it",
        )?;
    }
    if let Some(kind) = e.get("damage_kind") {
        require(hashed(kind, &DAMAGE_KINDS, "damage_kind")?, "unsupported attack damage type")?;
    }
    if let Some(cutting) = e.get("cutting_wound") {
        require(matches!(cutting, J::Bool(true)) && !e.has("damage_kind") && !e.has("ray_cl"),
            "cutting wounds require a physical weapon packet")?;
    }
    if let Some(drain) = e.get("drain_temp_hp") {
        // abilities DRAIN_TEMP_HP.
        let J::Obj(pairs) = drain else {
            return Err(Stop::Error("invalid temporary hit point drain".into()));
        };
        require(
            pairs.iter().all(|(k, _)| matches!(k.as_str(), "turns" | "group" | "over"))
                && drain.get("group").and_then(J::as_str).is_some_and(|g| !g.trim().is_empty()),
            "invalid temporary hit point drain",
        )?;
        integer(idx(drain, "turns")?, 1, BIG)?;
        if let Some(over) = drain.get("over") {
            integer(over, 0, BIG)?;
        }
    }
    if let Some(v) = e.get("ray_cl") {
        integer(v, 1, BIG)?;
        require(truthy(e, "touch") && !truthy(e, "deflectable"), "a spell's SR check needs a touch attack")?;
    }
    if let Some(v) = e.get("point_blank") {
        require(truthy(e, "ranged") && matches!(v, J::Bool(_)), "ranged bonus only")?;
    }
    if let Some(v) = e.get("shoot_into_melee") {
        require(truthy(e, "ranged") && matches!(v, J::Bool(_)), "firing-into-melee needs a ranged profile")?;
    }
    if let Some(v) = e.get("precise_shot") {
        require(
            e.has("shoot_into_melee") && matches!(v, J::Bool(false)),
            "precise_shot only withholds Precise Shot from a firing-into-melee profile",
        )?;
    }
    if let Some(v) = e.get("deflectable") {
        require(matches!(v, J::Bool(_)) && truthy(e, "ranged"), "deflectable requires ranged profile")?;
    }
    if let Some(d) = e.get("declare") {
        // set(d) - {"immunity"} == {"name", "cost", "save", "dc", "effects"}
        let named: Vec<J> = py_set(d, "declare")?.into_iter().filter(|k| !k.is_str("immunity")).collect();
        let wanted = ["name", "cost", "save", "dc", "effects"];
        let exact = named.iter().all(|k| k.as_str().is_some_and(|s| wanted.contains(&s)))
            && wanted.iter().all(|n| named.iter().any(|k| k.is_str(n)));
        if exact && !matches!(d, J::Obj(_)) {
            return shape("declare is not a mapping");
        }
        let ok = exact
            && matches!(d.get("immunity"), None | Some(J::Null)) | is(d, "immunity", "stun")
            && d.get("name").and_then(J::as_str).is_some_and(|n| !n.is_empty());
        require(ok, "invalid declaration")?;
        let ok = idx(d, "save")?.as_str().is_some_and(|s| SAVES.contains(&s))
            && idx(d, "cost")?.truthy()
            && idx(d, "effects")?.truthy();
        require(ok, "invalid declaration save or costs")?;
        integer(idx(d, "dc")?, -BIG, BIG)?;
        for (key, n) in entries(idx(d, "cost")?, "declaration cost")? {
            require(in_pools(&J::s(key), pools)?, &format!("missing declaration pool {key}"))?;
            let Some(most) = idx(idx(pools, key)?, "max")?.py_int() else {
                return shape("pool max is not an integer");
            };
            integer(n, 1, most)?;
        }
        for sub in each(idx(d, "effects")?, "declaration effects")? {
            if !matches!(sub, J::Obj(_)) {
                return shape("declaration effect is not a mapping");
            }
            let ok = is(&sub, "op", "mod") && is(&sub, "target", "other") && !sub.has("save") && !truthy(&sub, "sr");
            require(ok, "declaration effects share one save")?;
            validate_effect(&sub, pools, depth + 1)?;
        }
    }
    if let Some(slot) = e.get("paid_slot") {
        require(iterative && in_pools(slot, pools)?, "paid slot requires iterative and pool")?;
    }
    integer(e.get("extra_slots").unwrap_or(&J::int(0)), 0, 16)?;
    require(!truthy(e, "extra_slots") || iterative, "extra slots require iterative routine")?;
    if !iterative {
        let J::Arr(list) = offsets else {
            return Err(Stop::Error("invalid slots".into()));
        };
        require(!list.is_empty() && list.len() <= 64, "invalid slots")?;
        for n in list {
            integer(n, -BIG, BIG)?;
        }
    }
    // e.get("on_hit", []) + e.get("contact", []).
    let empty = J::Arr(Vec::new());
    let (on_hit, contact) = (e.get("on_hit").unwrap_or(&empty), e.get("contact").unwrap_or(&empty));
    match (on_hit, contact) {
        (J::Arr(a), J::Arr(b)) => {
            for sub in a.iter().chain(b) {
                validate_effect(sub, pools, depth + 1)?;
            }
        }
        (J::Str(a), J::Str(b)) => {
            for c in a.chars().chain(b.chars()) {
                validate_effect(&J::Str(c.to_string()), pools, depth + 1)?;
            }
        }
        _ => return shape("on_hit and contact do not add"),
    }
    Ok(())
}

/// abilities.validate_ability_loss.
fn validate_ability_loss(e: &J) -> R<()> {
    let known = e.get("ability").and_then(J::as_str).is_some_and(|k| ABILITIES.contains(&k));
    if is(e, "op", "ability_heal") {
        let all = is(e, "ability", "all");
        require(known || all, "unknown ability")?;
        require(!all || !e.has("value"), "healing every score heals every point")?;
        if let Some(value) = e.get("value") {
            amount(value, false)?;
        }
    } else {
        require(known, "unknown ability")?;
        amount(idx(e, "value")?, false)?;
    }
    require(e.get("drain").map_or(true, |d| matches!(d, J::Bool(_))), "drain is true or false")?;
    if let Some(value) = e.get("value") {
        if value.py_int().is_some() {
            integer(value, 0, BIG)?;
        }
    }
    Ok(())
}

/// abilities.validate_effect.
pub(super) fn validate_effect(e: &J, pools: &J, depth: usize) -> R<()> {
    require(depth < 5, "effects nested too deeply")?;
    if !matches!(e, J::Obj(_)) {
        return shape("effect is not a mapping");
    }
    let Some(op) = idx(e, "op")?.as_str() else {
        return shape("effect op is not text");
    };
    require(OPS.contains(&op), &format!("unknown effect {op}"))?;
    let unknown: Vec<&str> = keys(e).into_iter().filter(|k| !COMMON.contains(k) && !extra(op).contains(k)).collect();
    match unknown.as_slice() {
        [] => {}
        [one] => return Err(Stop::Error(format!("unknown effect fields {{{}}}", str_repr(one)?))),
        _ => return unported("the order of a set of unknown effect fields"),
    }
    require(among_or_absent(e, "target", &["self", "other"]), "invalid target")?;
    if op == "disarm" {
        require(keys(e).len() == 2 && is(e, "target", "other"), "disarm requires a selected opponent")?;
    }
    require(op != "weapon_boon", "a weapon boon must be cast directly")?;
    if let Some(tag) = e.get("reflect_tag") {
        let ok = tag.as_str().is_some_and(|t| ["charm", "fear", "command"].contains(&t))
            && op == "mod"
            && is(e, "target", "other");
        require(ok, "reflection requires a single targeted modifier")?;
    }
    if let Some(contexts) = e.get("contexts") {
        let ok = e.has("save") && matches!(contexts, J::Arr(v) if v.iter().all(|x| matches!(x, J::Str(_))));
        require(ok, "contexts require a save and tag list")?;
    }
    if let Some(save) = e.get("save") {
        require(save.as_str().is_some_and(|s| SAVES.contains(&s)), "invalid save")?;
        integer(idx(e, "dc")?, -BIG, BIG)?;
    }
    if op == "summon" {
        integer(idx(e, "duration")?, 1, BIG)?;
        if let Some(count) = e.get("count") {
            require(count.py_int().map_or(true, |n| n >= 1), "invalid summon count")?;
            amount(count, false)?;
            if let Some((dice_count, modifier)) = count.as_str().and_then(dice) {
                require(dice_count + modifier.unwrap_or(0) >= 1, "invalid summon count")?;
            }
        }
        if let Some(v) = e.get("concentration") {
            integer(v, 0, BIG)?;
        }
    }
    if any_key(e, &TYPE_FILTERS) {
        type_filters(e, op, pools, depth)?;
    }
    if op == "dismiss" {
        require(
            e.get("rule").and_then(J::as_str).is_some_and(|r| !r.is_empty()),
            "dismissal names its summoning rule",
        )?;
        integer(idx(e, "range")?, 0, BIG)?;
    }
    if truthy(e, "sr") {
        integer(idx(e, "cl")?, -BIG, BIG)?;
    }
    if let Some(tags) = e.get("spell") {
        const FAULT: &str = "invalid spell tags";
        let J::Arr(list) = tags else {
            return Err(Stop::Error(FAULT.into()));
        };
        let set = py_set(tags, "spell tags")?;
        let distinct = (0..set.len()).all(|a| (0..a).all(|b| !py_eq(&set[a], &set[b])));
        require(distinct && list.iter().all(|t| t.as_str().is_some_and(|s| crate::turn::SPELL_TAGS.contains(&s))), FAULT)?;
    }
    if let Some(v) = e.get("empower") {
        require(is_true(v) && matches!(e.get("value"), Some(J::Str(_))), "empower requires a dice value")?;
    }
    if let Some(v) = e.get("maximize") {
        require(
            is_true(v) && e.get("empower").is_some_and(is_true),
            "a maximized value without empower is an integer",
        )?;
    }
    if truthy(e, "half") {
        require(
            e.has("save") && ["heal", "mod", "restore", "energy", "ability_damage"].contains(&op),
            "half requires a numeric saved effect",
        )?;
    }
    if op == "frighten" {
        require(keys(e).len() == 5 && is(e, "target", "other") && is(e, "save", "will") && e.has("dc"),
                "invalid frightened burst")?;
        integer(idx(e, "radius")?, 1, BIG)?;
    }
    if op == "guard" {
        let ok = depth == 0
            && is_or_absent(e, "target", "self")
            && keys(e).iter().all(|k| ["op", "value", "reply"].contains(k));
        require(ok, "guard requires a direct reaction")?;
        integer(idx(e, "value")?, 0, BIG)?;
        let reply = idx(e, "reply")?;
        if !matches!(reply, J::Obj(_)) {
            return shape("guard reply is not a mapping");
        }
        require(is(reply, "op", "profile"), "guard reply requires profile")?;
        validate_effect(reply, pools, depth + 1)?;
    }
    if depth > 0 && ["pass", "reroll", "replace_ac", "dodge_ac", "cancel"].contains(&op) {
        return Err(Stop::Error("window-only effect cannot be nested".into()));
    }
    if op == "profile" {
        require(!any_key(e, &["save", "sr", "target"]), "put target saves and SR on a rider")?;
    }
    if ["check", "native_check", "opposed", "pass", "reroll", "replace_ac", "dodge_ac", "cancel", "recover"]
        .contains(&op)
    {
        require(is_or_absent(e, "target", "self"), "self-only operation")?;
    }
    if op == "hold" || op == "trip" {
        integer(idx(e, "bonus")?, -BIG, BIG)?;
        require(is(e, "target", "other"), "opponent required")?;
        if op == "hold" {
            integer(idx(e, "escape")?, 1, BIG)?;
            amount(idx(e, "recharge")?, false)?;
            validate_effect(idx(e, "pulse")?, pools, depth + 1)?;
        } else {
            validate_effect(idx(e, "follow")?, pools, depth + 1)?;
        }
    }
    if op == "substitute" || op == "save_bonus" {
        integer(idx(e, "value")?, -BIG, BIG)?;
    }
    if op == "purge" {
        require(matches!(idx(e, "groups")?, J::Arr(v) if !v.is_empty()), "need removable groups")?;
    }
    if op == "restore" {
        require(is_or_absent(e, "target", "self"), "restore only supports own pools")?;
    }
    if ["heal", "mod", "restore", "replace_ac", "dodge_ac", "energy"].contains(&op) {
        let value = idx(e, "value")?;
        amount(value, op == "mod")?;
        require(
            !(truthy(e, "half") && value.as_str().is_some_and(|s| s.starts_with('-'))),
            "half of a negative dice value (ability damage) is not supported",
        )?;
    }
    if op == "dodge_ac" {
        integer(idx(e, "value")?, 1, BIG)?;
    }
    if op == "ability_damage" || op == "ability_heal" {
        validate_ability_loss(e)?;
    }
    if op == "heal" {
        if let Some(pool) = e.get("from_pool") {
            require(in_pools(pool, pools)?, "missing healing pool")?;
        }
    }
    if op == "energy" {
        require(matches!(e.get("kind"), Some(J::Str(_))), "energy requires a type")?;
        if let Some(v) = e.get("max_range") {
            integer(v, 1, BIG)?;
        }
        if let Some(v) = e.get("cone") {
            integer(v, 1, BIG)?;
            require(
                is(e, "target", "other") && !e.has("radius") && !e.has("max_range"),
                "cone requires an aim target and an independent length",
            )?;
        }
        if let Some(v) = e.get("line") {
            integer(v, 1, BIG)?;
            require(
                is(e, "target", "other") && !any_key(e, &["radius", "max_range", "cone"]),
                "line requires an aim target and an independent length",
            )?;
        }
        if let Some(v) = e.get("line_width") {
            require(e.has("line"), "a line width needs a line")?;
            integer(v, 1, BIG)?;
        }
        if let Some(v) = e.get("packets") {
            integer(v, 1, 100)?;
            require(
                !any_key(e, &["radius", "cone", "line", "save"]),
                "packet volley requires a single target without a save",
            )?;
        }
        if let Some(v) = e.get("radius") {
            integer(v, 0, BIG)?;
            require(among_or_absent(e, "center", &["self", "other"]) && is(e, "target", "other"), "area origin")?;
            integer(e.get("limit").unwrap_or(&J::int(999)), 1, BIG)?;
            if let Some(v) = e.get("secondary") {
                amount(v, false)?;
            }
        }
    }
    if op == "area" {
        area(e, pools, depth)?;
    }
    if op == "relocate" {
        let ok = matches!(e.get("destination"), Some(J::Arr(v)) if v.len() == 3 && v.iter().all(|x| matches!(x, J::Num(_))));
        require(ok, "relocation requires a finite destination")?;
        require(is(e, "boundary", "planar"), "unsupported relocation boundary")?;
        require(
            e.get("destination_plane").and_then(J::as_str).is_some_and(|p| !blank(p)),
            "relocation requires a destination plane",
        )?;
        require(bool_or_absent(e, "voluntary"), "voluntary must be boolean")?;
        require(!truthy(e, "voluntary") || is_or_absent(e, "target", "self"), "only self relocation can be voluntary")?;
        if let Some(v) = e.get("bypass_protection") {
            require(v.as_str().is_some_and(|s| !blank(s)), "invalid displacement bypass")?;
        }
    }
    if op == "restore" {
        let pool = idx(e, "pool")?;
        let Some(name) = pool.as_str() else {
            return shape("restore pool is not text");
        };
        require(in_pools(pool, pools)?, &format!("missing pool {name}"))?;
    }
    if op == "inspect_resistance" {
        require(is(e, "target", "other"), "inspection requires opponent")?;
    }
    if op == "dream_call" {
        require(is(e, "target", "other"), "dream needs an opponent")?;
    }
    if op == "adapt" {
        require(is(e, "target", "other") && e.has("save") && truthy(e, "group"), "adapt needs opposed save and group")?;
    }
    if op == "remove" {
        require(idx(e, "group")?.truthy(), "missing group")?;
    }
    if op == "dot" {
        dot(e)?;
    }
    if op == "entangle" {
        entangle(e, pools, depth)?;
    }
    if op == "mod" {
        let stat = idx(e, "stat")?.as_str();
        require(stat.is_some_and(modifier_stat), "unknown modifier")?;
        let stat = stat.unwrap_or("");
        if ABILITY_SET.contains(&stat) {
            integer(idx(e, "value")?, 0, BIG)?;
            require(!truthy(e, "half"), "a score replacement cannot be halved")?;
        }
        if stat == "dr" {
            integer(idx(e, "value")?, 0, BIG)?;
        }
        if stat == "sr" {
            let v = idx(e, "value")?;
            integer(v, -BIG, BIG)?;
            require(v.py_int() != Some(0), "a spell resistance modifier grants or lowers SR")?;
        }
        if stat == "temp_hp" {
            let v = idx(e, "value")?;
            let ok = match v.as_str() {
                // The lowest roll of "NdS+K" is N+K: a pool is at least 1.
                Some(t) => dice(t).is_some_and(|(count, flat)| count + flat.unwrap_or(0) >= 1),
                None => v.py_int().is_some_and(|n| n > 0),
            };
            require(ok && !truthy(e, "stack"), "temporary hit points are a positive pool")?;
        }
        if stat == "concealment" {
            integer(idx(e, "value")?, 1, 100)?;
        }
        if matches!(
            stat,
            "field_ranged_only" | "cannot_be_flanked" | "initiative_roll_twice"
                | "max_hp" | "stun_resist" | "frenzied_no_parry" | "battle_rage"
                | "reroll_miss_per_round"
        ) {
            integer(idx(e, "value")?, 1, BIG)?;
        }
        if let Some(label) = e.get("dr_bypass") {
            require(stat == "dr" && label.as_str().is_some_and(|s| !blank(s)), "invalid DR bypass label")?;
            dr_label(label.as_str().unwrap_or(""))?;
        }
        if stat == "enhancement" || stat.starts_with("overcome.") || stat.starts_with("aligned_d6.") {
            integer(idx(e, "value")?, 0, BIG)?;
        }
        require(among_or_absent(e, "until", &["start", "end", "encounter"]), "invalid expiry")?;
        integer(e.get("turns").unwrap_or(&J::int(1)), 1, BIG)?;
        require(e.get("bonus").map_or(true, |b| b.as_str().is_some_and(bonus_type)), "invalid bonus type")?;
    }
    if op == "quick_contest" {
        const KEYS: [&str; 9] = ["op", "target", "skill", "modifier", "resist", "resist_modifier", "effects", "max_range",
                                  "resisted_ability"];
        require(
            keys(e).iter().all(|k| KEYS.contains(k)) && is(e, "target", "other"),
            "a quick contest names only its subject, skill, resistance and effects",
        )?;
        integer(idx(e, "skill")?, -BIG, BIG)?;
        integer(e.get("resist_modifier").unwrap_or(&J::int(0)), -BIG, BIG)?;
        require(
            idx(e, "resist")?.as_str().is_some_and(|s| ["st", "dx", "iq", "ht", "will"].contains(&s)),
            "invalid resisting attribute",
        )?;
        require(e.get("resisted_ability").map_or(true, |v| matches!(v, J::Bool(_))), "resisted_ability is a boolean")?;
    }
    if op == "test" {
        test(e, pools, depth)?;
    }
    if op == "power_roll" {
        power_roll(e, pools, depth)?;
    }
    if ["check", "opposed", "native_check", "quick_contest"].contains(&op) {
        integer(e.get("modifier").unwrap_or(&J::int(0)), -BIG, BIG)?;
        require(!e.has("max_range"), "a ranged native check must be cast directly")?;
        if let Some(context) = e.get("context") {
            require(context.as_str().is_some_and(|v| {
                v == "night_visual_perception" || (op == "native_check" &&
                    ["nonpenetrating_toxin_or_disease", "olfactory_fear", "fettered_focus"].contains(&v))
            }), "unknown check context")?;
        }
        if op == "check" {
            integer(idx(e, "dc")?, -BIG, BIG)?;
        }
        if op == "opposed" {
            integer(idx(e, "opponent")?, -BIG, BIG)?;
        }
        if op == "native_check" {
            integer(idx(e, "skill")?, -BIG, BIG)?;
        }
        for sub in each(idx(e, "effects")?, "effects")? {
            // abilities.blocking_cancel: a bare cancel in a spell roll.
            if op == "native_check" && matches!(&sub, J::Obj(m) if m.len() == 1) && is(&sub, "op", "cancel") {
                continue;
            }
            validate_effect(&sub, pools, depth + 1)?;
        }
    }
    if op == "profile" {
        profile(e, pools, depth)?;
    }
    Ok(())
}
