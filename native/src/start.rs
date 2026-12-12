//! Encounter creation: the port of `roster.start(reports, actors, seed,
//! scoped)` (scripts/roster.py).
//!
//! Request: `{"version":1,"scope":S,"start":{"reports","actors","seed",
//! "scoped","zones"?,"opening"?}}`. Reply: `{"state": X}` where X is `roster.start` as data, with
//! every mapping in the reference's insertion order (the request is read
//! into an order-keeping tree, and the reply is written from it); `{"error":
//! message}` where `roster.start` raises ValueError, with the same message;
//! `{"unsupported": reason}` for input the port does not cover. Nothing here
//! falls back to the reference or differs silently:
//!
//! - `start input {what}`: the reference stops with a Python error other
//!   than ValueError (KeyError, TypeError, AttributeError) on this input;
//! - `start value {what}`: a value the reference accepts but never produces
//!   (a non-string team, a non-integer seed or initiative, a message that
//!   would need Python's repr of text the port does not classify).
//!
//! Validation follows `roster.start` statement by statement, in its order
//! (Python's short-circuit evaluation included), so the first failure is the
//! reference's first failure.

mod effects;

use crate::pyrandom::Random;
use serde::de::{Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::Number;
use std::fmt;

/// A JSON value whose mappings keep their order (Python's dict order).
#[derive(Clone, Debug)]
pub enum J {
    Null,
    Bool(bool),
    Num(Number),
    Str(String),
    Arr(Vec<J>),
    Obj(Vec<(String, J)>),
}

struct JVisitor;

impl<'de> Visitor<'de> for JVisitor {
    type Value = J;
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("JSON")
    }
    fn visit_unit<E>(self) -> Result<J, E> {
        Ok(J::Null)
    }
    fn visit_none<E>(self) -> Result<J, E> {
        Ok(J::Null)
    }
    fn visit_bool<E>(self, b: bool) -> Result<J, E> {
        Ok(J::Bool(b))
    }
    fn visit_i64<E>(self, n: i64) -> Result<J, E> {
        Ok(J::Num(n.into()))
    }
    fn visit_u64<E>(self, n: u64) -> Result<J, E> {
        Ok(J::Num(n.into()))
    }
    fn visit_f64<E: serde::de::Error>(self, n: f64) -> Result<J, E> {
        Number::from_f64(n)
            .map(J::Num)
            .ok_or_else(|| E::custom("non-finite number"))
    }
    fn visit_str<E>(self, s: &str) -> Result<J, E> {
        Ok(J::Str(s.to_string()))
    }
    fn visit_string<E>(self, s: String) -> Result<J, E> {
        Ok(J::Str(s))
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<J, A::Error> {
        let mut out = Vec::new();
        while let Some(x) = seq.next_element()? {
            out.push(x);
        }
        Ok(J::Arr(out))
    }
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<J, A::Error> {
        let mut out = J::Obj(Vec::new());
        while let Some((k, v)) = map.next_entry::<String, J>()? {
            // json.loads keeps the last value of a repeated key, at the
            // position of the first.
            out.set(&k, v);
        }
        Ok(out)
    }
}

impl<'de> Deserialize<'de> for J {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<J, D::Error> {
        d.deserialize_any(JVisitor)
    }
}

impl J {
    pub fn s(text: &str) -> J {
        J::Str(text.to_string())
    }
    pub fn int(n: i64) -> J {
        J::Num(n.into())
    }
    pub fn get(&self, k: &str) -> Option<&J> {
        match self {
            J::Obj(m) => m.iter().find(|(key, _)| key == k).map(|(_, v)| v),
            _ => None,
        }
    }
    pub fn has(&self, k: &str) -> bool {
        self.get(k).is_some()
    }
    /// `d[k] = v`: replaced in place, or appended.
    pub fn set(&mut self, k: &str, v: J) {
        if let J::Obj(m) = self {
            match m.iter_mut().find(|(key, _)| key == k) {
                Some(slot) => slot.1 = v,
                None => m.push((k.to_string(), v)),
            }
        }
    }
    pub fn get_mut(&mut self, k: &str) -> Option<&mut J> {
        match self {
            J::Obj(m) => m.iter_mut().find(|(key, _)| key == k).map(|(_, v)| v),
            _ => None,
        }
    }
    pub fn as_str(&self) -> Option<&str> {
        match self {
            J::Str(s) => Some(s),
            _ => None,
        }
    }
    fn is_str(&self, text: &str) -> bool {
        self.as_str() == Some(text)
    }
    /// Python truthiness.
    pub fn truthy(&self) -> bool {
        match self {
            J::Null => false,
            J::Bool(b) => *b,
            J::Num(n) => n.as_f64().map_or(true, |f| f != 0.0),
            J::Str(s) => !s.is_empty(),
            J::Arr(v) => !v.is_empty(),
            J::Obj(m) => !m.is_empty(),
        }
    }
    /// A Python int (not bool, not float).
    pub fn py_int(&self) -> Option<i128> {
        match self {
            J::Num(n) if !n.is_f64() => n
                .as_i64()
                .map(i128::from)
                .or_else(|| n.as_u64().map(i128::from)),
            _ => None,
        }
    }
    fn hashable(&self) -> bool {
        !matches!(self, J::Arr(_) | J::Obj(_))
    }
    pub fn write(&self, out: &mut String) {
        match self {
            J::Null => out.push_str("null"),
            J::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            J::Num(n) => out.push_str(&n.to_string()),
            J::Str(s) => out.push_str(&serde_json::to_string(s).unwrap_or_default()),
            J::Arr(v) => {
                out.push('[');
                for (k, x) in v.iter().enumerate() {
                    if k > 0 {
                        out.push(',');
                    }
                    x.write(out);
                }
                out.push(']');
            }
            J::Obj(m) => {
                out.push('{');
                for (k, (key, x)) in m.iter().enumerate() {
                    if k > 0 {
                        out.push(',');
                    }
                    out.push_str(&serde_json::to_string(key).unwrap_or_default());
                    out.push(':');
                    x.write(out);
                }
                out.push('}');
            }
        }
    }
}

/// The value as the kernel turn reads it (its mappings sorted).
fn plain(x: &J) -> serde_json::Value {
    match x {
        J::Null => serde_json::Value::Null,
        J::Bool(b) => serde_json::Value::Bool(*b),
        J::Num(n) => serde_json::Value::Number(n.clone()),
        J::Str(s) => serde_json::Value::String(s.clone()),
        J::Arr(v) => serde_json::Value::Array(v.iter().map(plain).collect()),
        J::Obj(m) => serde_json::Value::Object(m.iter().map(|(k, v)| (k.clone(), plain(v))).collect()),
    }
}

enum Num {
    I(i128),
    F(f64),
}

fn numeric(x: &J) -> Option<Num> {
    match x {
        J::Bool(b) => Some(Num::I(*b as i128)),
        J::Num(n) => Some(match x.py_int() {
            Some(i) => Num::I(i),
            None => Num::F(n.as_f64().unwrap_or(f64::NAN)),
        }),
        _ => None,
    }
}

fn int_eq_float(i: i128, f: f64) -> bool {
    f.is_finite() && f.fract() == 0.0 && f.abs() < 1e38 && f as i128 == i
}

/// Python `==` between JSON values (1 == 1.0 == True).
fn py_eq(a: &J, b: &J) -> bool {
    match (numeric(a), numeric(b)) {
        (Some(x), Some(y)) => {
            return match (x, y) {
                (Num::I(x), Num::I(y)) => x == y,
                (Num::F(x), Num::F(y)) => x == y,
                (Num::I(i), Num::F(f)) | (Num::F(f), Num::I(i)) => int_eq_float(i, f),
            }
        }
        (Some(_), None) | (None, Some(_)) => return false,
        _ => {}
    }
    match (a, b) {
        (J::Null, J::Null) => true,
        (J::Str(x), J::Str(y)) => x == y,
        (J::Arr(x), J::Arr(y)) => x.len() == y.len() && x.iter().zip(y).all(|(p, q)| py_eq(p, q)),
        (J::Obj(x), J::Obj(y)) => {
            x.len() == y.len() && x.iter().all(|(k, v)| b.get(k).is_some_and(|w| py_eq(v, w)))
        }
        _ => false,
    }
}

type R<T> = Result<T, Stop>;

pub enum Stop {
    Error(String),
    Unsupported(String),
}

fn unsupported<T>(why: impl Into<String>) -> R<T> {
    Err(Stop::Unsupported(why.into()))
}

/// The reference stops with KeyError, TypeError or AttributeError here.
fn shape<T>(what: &str) -> R<T> {
    unsupported(format!("start input {what}"))
}

/// A value the reference accepts but never produces.
fn unported<T>(what: &str) -> R<T> {
    unsupported(format!("start value {what}"))
}

fn require(ok: bool, message: &str) -> R<()> {
    if ok {
        Ok(())
    } else {
        Err(Stop::Error(message.to_string()))
    }
}

/// `d[k]`.
fn idx<'a>(d: &'a J, k: &str) -> R<&'a J> {
    match d {
        J::Obj(_) => match d.get(k) {
            Some(v) => Ok(v),
            None => shape(&format!("missing key {k}")),
        },
        _ => shape(&format!("not a mapping at {k}")),
    }
}

/// `d.get(k)` (None for a missing key).
fn opt<'a>(d: &'a J, k: &str) -> R<Option<&'a J>> {
    match d {
        J::Obj(_) => Ok(d.get(k)),
        _ => shape(&format!("not a mapping at {k}")),
    }
}

/// `d.get(k, {}).items()`.
fn items<'a>(d: &'a J, k: &str) -> R<&'a [(String, J)]> {
    match opt(d, k)? {
        None => Ok(&[]),
        Some(J::Obj(m)) => Ok(m),
        Some(_) => shape(&format!("{k} is not a mapping")),
    }
}

fn entries<'a>(d: &'a J, what: &str) -> R<&'a [(String, J)]> {
    match d {
        J::Obj(m) => Ok(m),
        _ => shape(&format!("{what} is not a mapping")),
    }
}

/// The elements a `for` loop over `x` yields, where each must then be a
/// mapping or a list: only a list (or an empty mapping or string) works.
fn rows<'a>(x: &'a J, what: &str) -> R<Vec<&'a J>> {
    match x {
        J::Arr(v) => Ok(v.iter().collect()),
        J::Obj(m) if m.is_empty() => Ok(Vec::new()),
        J::Str(s) if s.is_empty() => Ok(Vec::new()),
        _ => shape(&format!("{what} is not a list")),
    }
}

/// `set(x)`.
fn py_set(x: &J, what: &str) -> R<Vec<J>> {
    match x {
        J::Obj(m) => Ok(m.iter().map(|(k, _)| J::s(k)).collect()),
        J::Arr(v) => {
            if v.iter().any(|e| !e.hashable()) {
                return shape(&format!("{what} holds an unhashable value"));
            }
            Ok(v.clone())
        }
        J::Str(s) => Ok(s.chars().map(|c| J::Str(c.to_string())).collect()),
        _ => shape(&format!("{what} is not iterable")),
    }
}

fn within(x: &J, set: &[J]) -> bool {
    set.iter().any(|y| py_eq(x, y))
}

/// Python `item in container`.
fn contains(container: &J, item: &J, what: &str) -> R<bool> {
    match container {
        J::Obj(_) => {
            if !item.hashable() {
                return shape(&format!("{what}: unhashable key"));
            }
            Ok(item.as_str().is_some_and(|k| container.has(k)))
        }
        J::Arr(v) => Ok(within(item, v)),
        J::Str(s) => match item {
            J::Str(t) => Ok(s.contains(t.as_str())),
            _ => shape(&format!("{what}: membership in a string")),
        },
        _ => shape(&format!("{what}: not a container")),
    }
}

fn py_isspace(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// `s.strip()` is not empty.
fn blank(s: &str) -> bool {
    s.chars().all(py_isspace)
}

/// `s.casefold() == target` for an ASCII lowercase target.
fn casefold_is(s: &str, target: &str) -> bool {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            'A'..='Z' => out.push(c.to_ascii_lowercase()),
            c if c.is_ascii() => out.push(c),
            '\u{17f}' => out.push('s'),
            '\u{212a}' => out.push('k'),
            '\u{df}' | '\u{1e9e}' => out.push_str("ss"),
            '\u{fb00}' => out.push_str("ff"),
            '\u{fb01}' => out.push_str("fi"),
            '\u{fb02}' => out.push_str("fl"),
            '\u{fb03}' => out.push_str("ffi"),
            '\u{fb04}' => out.push_str("ffl"),
            '\u{fb05}' | '\u{fb06}' => out.push_str("st"),
            _ => return false,
        }
    }
    out == target
}

/// Python's `repr(float)`.
fn float_repr(f: f64) -> String {
    let sci = format!("{:e}", f);
    let (negative, body) = match sci.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, sci.as_str()),
    };
    let (mantissa, exp) = body.split_once('e').unwrap_or((body, "0"));
    let exp: i32 = exp.parse().unwrap_or(0);
    let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    let sign = if negative { "-" } else { "" };
    if f == 0.0 {
        return format!("{sign}0.0");
    }
    let decpt = exp + 1;
    let n = digits.len() as i32;
    if !(-4 < decpt && decpt <= 16) {
        let rest = &digits[1..];
        let dot = if rest.is_empty() { String::new() } else { format!(".{rest}") };
        let esign = if exp < 0 { '-' } else { '+' };
        return format!("{sign}{}{dot}e{esign}{:02}", &digits[..1], exp.abs());
    }
    if decpt <= 0 {
        format!("{sign}0.{}{digits}", "0".repeat((-decpt) as usize))
    } else if decpt >= n {
        format!("{sign}{digits}{}.0", "0".repeat((decpt - n) as usize))
    } else {
        format!("{sign}{}.{}", &digits[..decpt as usize], &digits[decpt as usize..])
    }
}

/// Characters outside ASCII whose printability (and so their repr) the port
/// knows: Latin-1, Latin Extended-A and General Punctuation.
fn printable(c: char) -> Option<bool> {
    match c as u32 {
        0x80..=0xa0 | 0xad => Some(false),
        0xa1..=0x17f | 0x2010..=0x2027 | 0x2030..=0x205e => Some(true),
        _ => None,
    }
}

fn str_repr(s: &str) -> R<String> {
    let quote = if s.contains('\'') && !s.contains('"') { '"' } else { '\'' };
    let mut out = String::from(quote);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\t' => out.push_str("\\t"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            c if c == quote => {
                out.push('\\');
                out.push(c)
            }
            c if (c as u32) < 0x20 || c as u32 == 0x7f => out.push_str(&format!("\\x{:02x}", c as u32)),
            c if c.is_ascii() => out.push(c),
            c => match printable(c) {
                Some(true) => out.push(c),
                Some(false) => out.push_str(&format!("\\x{:02x}", c as u32)),
                None => return unported("text whose repr is not ported"),
            },
        }
    }
    out.push(quote);
    Ok(out)
}

/// Python's `repr` of a JSON value.
fn repr(x: &J) -> R<String> {
    Ok(match x {
        J::Null => "None".into(),
        J::Bool(b) => (if *b { "True" } else { "False" }).into(),
        J::Num(n) => match x.py_int() {
            Some(i) => i.to_string(),
            None => float_repr(n.as_f64().unwrap_or(f64::NAN)),
        },
        J::Str(s) => str_repr(s)?,
        J::Arr(v) => {
            let parts = v.iter().map(repr).collect::<R<Vec<_>>>()?;
            format!("[{}]", parts.join(", "))
        }
        J::Obj(m) => {
            let mut parts = Vec::new();
            for (k, v) in m {
                parts.push(format!("{}: {}", str_repr(k)?, repr(v)?));
            }
            format!("{{{}}}", parts.join(", "))
        }
    })
}

/// Python's `str` of a JSON value.
fn py_str(x: &J) -> R<String> {
    match x {
        J::Str(s) => Ok(s.clone()),
        _ => repr(x),
    }
}

/// `sheets.integer(x, low, high)`.
fn integer(x: &J, low: i128, high: i128) -> R<()> {
    match x.py_int() {
        Some(v) if low <= v && v <= high => Ok(()),
        _ => Err(Stop::Error(format!("expected integer {low}..{high}, got {}", repr(x)?))),
    }
}

const BIG: i128 = 100000;

/// `roster.point`.
fn point(p: &J) -> R<&[J]> {
    match p {
        J::Arr(v) if v.len() == 3 && v.iter().all(|x| matches!(x, J::Num(_))) => Ok(v),
        _ => Err(Stop::Error("expected finite [x,y,z]".into())),
    }
}

fn number(x: &J) -> f64 {
    match x {
        J::Num(n) => n.as_f64().unwrap_or(f64::NAN),
        _ => f64::NAN,
    }
}

/// `names.index(x)`.
fn index_of(names: &[String], x: &J) -> R<usize> {
    match x.as_str().and_then(|s| names.iter().position(|n| n == s)) {
        Some(j) => Ok(j),
        None => Err(Stop::Error(format!("{} is not in list", repr(x)?))),
    }
}

/// `roster.ordinary_melee`.
fn ordinary_melee(rule: &J) -> R<bool> {
    if !idx(rule, "time")?.is_str("main") {
        return Ok(false);
    }
    if opt(rule, "cost")?.is_some_and(J::truthy) {
        return Ok(false);
    }
    let effects = match idx(rule, "effects")? {
        J::Arr(v) => v,
        _ => return shape("rule effects are not a list"),
    };
    if effects.len() != 1 {
        return Ok(false);
    }
    let e = &effects[0];
    if !opt(e, "op")?.is_some_and(|op| op.is_str("profile")) {
        return Ok(false);
    }
    Ok(!opt(e, "ranged")?.is_some_and(J::truthy))
}

const DEFENDER: [(&str, fn() -> J); 25] = [
    ("name", || J::Null),
    ("ac", || J::int(10)),
    ("dr", || J::int(0)),
    ("defense_skill", || J::s("Dodge")),
    ("defense_value", || J::int(10)),
    ("hp", || J::int(10)),
    ("all_out", || J::Bool(false)),
    ("multi_threat_count", || J::int(0)),
    ("is_mob", || J::Bool(false)),
    ("mob_count", || J::int(0)),
    ("mob_starting_count", || J::int(0)),
    ("leader_down", || J::Bool(false)),
    ("max_hp", || J::Null),
    ("no_brain", || J::Bool(false)),
    ("incapacitated", || J::Bool(false)),
    ("crippled", || J::Arr(Vec::new())),
    ("no_head", || J::Bool(false)),
    ("no_neck", || J::Bool(false)),
    ("own_turns_completed", || J::int(0)),
    ("own_turn_active", || J::Bool(false)),
    ("critical_expires_after_own_turn", || J::Null),
    ("stance", || J::Null),
    ("stance_defense_delta", || J::int(0)),
    ("critical_immune", || J::Bool(false)),
    ("nonlethal", || J::int(0)),
];

/// `abilities.unit(report)`.
fn unit(report: &J) -> R<J> {
    // require(report["ready"], "unresolved sheet " + str(report["errors"])):
    // the message is built before the check, so a ready sheet without
    // "errors" still stops the reference (KeyError).
    let ready = idx(report, "ready")?.truthy();
    let errors = idx(report, "errors")?;
    if !ready {
        return Err(Stop::Error(format!("unresolved sheet {}", py_str(errors)?)));
    }
    let c = idx(report, "card")?;
    let mut native = J::Obj(DEFENDER.iter().map(|(k, d)| (k.to_string(), d())).collect());
    for (field, key) in [
        ("name", "name"),
        ("ac", "ac"),
        ("hp", "hp"),
        ("max_hp", "max_hp"),
        ("dr", "dr"),
        ("defense_value", "defense"),
    ] {
        native.set(field, idx(c, key)?.clone());
    }
    match opt(c, "traits")? {
        None => {}
        Some(J::Obj(traits)) => {
            for (k, v) in traits {
                let given = ["name", "ac", "hp", "max_hp", "dr", "defense_value"].contains(&k.as_str());
                if given || !DEFENDER.iter().any(|(f, _)| f == k) {
                    return shape("traits name no free Defender field");
                }
                native.set(k, v.clone());
            }
        }
        Some(_) => return shape("traits are not a mapping"),
    }
    // Defender.__post_init__.
    if matches!(native.get("max_hp"), Some(J::Null)) {
        let hp = native.get("hp").cloned().unwrap_or(J::Null);
        native.set("max_hp", hp);
    }
    if native.get("incapacitated").is_some_and(J::truthy)
        && matches!(native.get("critical_expires_after_own_turn"), Some(J::Null))
    {
        match native.get("own_turns_completed").and_then(J::py_int) {
            Some(n) if n < i64::MAX as i128 => native.set("critical_expires_after_own_turn", J::int(n as i64 + 1)),
            _ => return unported("own_turns_completed"),
        }
    }
    let mut reflexes = J::Null;
    for row in rows(opt(report, "feat_checks")?.unwrap_or(&J::Arr(Vec::new())), "feat_checks")? {
        let name = idx(row, "name")?.as_str().map_or_else(|| shape("feat name is not text"), Ok)?;
        if casefold_is(name, "combat reflexes") && idx(row, "status")?.is_str("pass") {
            reflexes = idx(row, "sha256")?.clone();
            break;
        }
    }
    let attributes = opt(c, "attributes")?;
    let dex = match attributes {
        None => J::int(10),
        Some(a @ J::Obj(_)) => a.get("dex").cloned().unwrap_or(J::int(10)),
        Some(_) => return shape("attributes are not a mapping"),
    };
    let opportunity_max = if reflexes.truthy() {
        match dex.py_int() {
            Some(d) if d.abs() < 1 << 60 => 1 + (d - 10).div_euclid(2).max(0),
            _ => return unported("dexterity"),
        }
    } else {
        1
    };
    let mut left = Vec::new();
    for (k, v) in items(c, "pools")? {
        let max = idx(v, "max")?;
        left.push((k.clone(), v.get("current").unwrap_or(max).clone()));
    }
    let mut mods = Vec::new();
    for (_, rule) in entries(idx(report, "rules")?, "rules")? {
        if !idx(rule, "time")?.is_str("initial") {
            continue;
        }
        for e in rows(idx(rule, "effects")?, "rule effects")? {
            let stat = idx(e, "stat")?.clone();
            let value = idx(e, "value")?.clone();
            let group = opt(e, "group")?.cloned().unwrap_or_else(|| stat.clone());
            let until = idx(e, "until")?.clone();
            let expiry = opt(e, "turns")?.cloned().unwrap_or(J::int(1));
            let mut record = vec![
                ("stat".into(), stat),
                ("value".into(), value),
                ("group".into(), group),
                ("until".into(), until),
                ("expiry".into(), expiry),
            ];
            // abilities.unit: a DR modifier keeps its bypass label (DR_BYPASS).
            if let Some(label) = opt(e, "dr_bypass")? {
                record.push(("dr_bypass".into(), label.clone()));
            }
            mods.push(J::Obj(record));
        }
    }
    let disabled_fields: Vec<String> = mods.iter()
        .filter(|m| m.get("stat").is_some_and(|stat| stat.is_str("force_field")))
        .filter_map(|m| m.get("group").and_then(J::as_str))
        .filter(|group| left.iter().any(|(k, value)| k == *group && value.py_int() == Some(0)))
        .map(str::to_owned).collect();
    mods.retain(|m| !m.get("group").and_then(J::as_str)
        .is_some_and(|group| disabled_fields.iter().any(|g| g == group)));
    let max_hp_bonus: i128 = mods.iter()
        .filter(|m| m.get("stat").is_some_and(|stat| stat.is_str("max_hp")))
        .filter_map(|m| m.get("value").and_then(J::py_int))
        .sum();
    if max_hp_bonus != 0 {
        let base_max = native.get("max_hp").and_then(J::py_int).unwrap_or(0);
        let base_hp = native.get("hp").and_then(J::py_int).unwrap_or(0);
        let new_max = i64::try_from(base_max + max_hp_bonus).map_err(|_| Stop::Error("max_hp overflow".into()))?;
        let new_hp = i64::try_from((base_hp + max_hp_bonus).min(base_max + max_hp_bonus))
            .map_err(|_| Stop::Error("hp overflow".into()))?;
        native.set("max_hp", J::int(new_max));
        native.set("hp", J::int(new_hp));
    }
    let om = J::Num((opportunity_max as i64).into());
    let mut unit_fields = vec![
        ("form".into(), opt(c, "initial_form")?.cloned().unwrap_or(J::Null)),
        ("fatigue".into(), J::int(0)),
        ("committed".into(), J::Bool(false)),
        ("native".into(), native),
        ("left".into(), J::Obj(left)),
        ("spent".into(), J::Arr(Vec::new())),
        ("cool".into(), J::Obj(Vec::new())),
        ("mods".into(), J::Arr(mods)),
        ("swift_debt".into(), J::Bool(false)),
        ("reactions".into(), opt(c, "reactions")?.cloned().unwrap_or(J::int(1))),
        ("opportunity_max".into(), om.clone()),
        ("opportunity_left".into(), om),
        ("opportunity_source".into(), reflexes),
        ("parries".into(), J::int(0)),
        ("statuses".into(), J::Arr(Vec::new())),
        ("observed".into(), J::Arr(Vec::new())),
        ("conceded".into(), J::Bool(false)),
        ("turns".into(), J::int(0)),
    ];
    if max_hp_bonus != 0 {
        let con_hp = i64::try_from(max_hp_bonus).map_err(|_| Stop::Error("con_hp overflow".into()))?;
        unit_fields.push(("con_hp".into(), J::int(con_hp)));
    }
    Ok(J::Obj(unit_fields))
}

/// `sensing.validate_senses`.
fn validate_senses(senses: &J) -> R<()> {
    let m = match senses {
        J::Obj(m) => m,
        _ => return Err(Stop::Error("senses must be a mapping".into())),
    };
    for (name, spec) in m {
        let range_ok = matches!(spec, J::Obj(_))
            && matches!(spec.get("range"), Some(J::Num(_)))
            && spec.get("range").map(number).is_some_and(|r| r >= 0.0);
        if !range_ok {
            return Err(Stop::Error(format!("sense {name} needs a range")));
        }
        let keys = |allowed: &[&str]| match spec {
            J::Obj(s) => s.iter().all(|(k, _)| allowed.contains(&k.as_str())),
            _ => false,
        };
        if ["blindsight", "blindsense", "tremorsense", "scent"].contains(&name.as_str()) {
            if !keys(&["range", "source", "hearing"]) {
                return Err(Stop::Error(format!("unknown field for {name}")));
            }
            continue;
        }
        let unsourced = match spec.get("source") {
            None => true,
            Some(J::Str(s)) => blank(s),
            Some(_) => false,
        };
        if unsourced {
            return Err(Stop::Error(format!("unsourced sense {name}")));
        }
        let determines = ["presence", "direction", "location", "sight"];
        if !spec.get("determines").and_then(J::as_str).is_some_and(|d| determines.contains(&d)) {
            return Err(Stop::Error(format!(
                "sense {name} must state what it determines: presence, direction, location, sight"
            )));
        }
        if !keys(&["range", "source", "determines", "line_of_effect"]) {
            return Err(Stop::Error(format!("unknown field for {name}")));
        }
    }
    Ok(())
}

/// `characters.check_pair([a, b], scoped)` (both sheets already ready).
fn check_pair(pair: [&J; 2], scoped: bool) -> R<()> {
    fn missing(saves: &J, save: &J, what: &str) -> R<Option<String>> {
        if contains(saves, save, what)? {
            return Ok(None);
        }
        match save.as_str() {
            Some(s) => Ok(Some(s.to_string())),
            None => shape("a save name is not text"),
        }
    }
    fn inspect(e: &J, me: usize, pair: [&J; 2]) -> R<()> {
        let other = opt(e, "target")?.is_some_and(|t| t.is_str("other")) || idx(e, "op")?.is_str("profile");
        let target = idx(pair[if other { 1 - me } else { me }], "card")?;
        let saves = opt(target, "saves")?.cloned().unwrap_or(J::Obj(Vec::new()));
        if let Some(declare) = opt(e, "declare")? {
            if let Some(s) = missing(&saves, idx(declare, "save")?, "declaration save")? {
                return Err(Stop::Error(format!("missing declaration save {s}")));
            }
        }
        if let Some(save) = opt(e, "save")? {
            if let Some(s) = missing(&saves, save, "save")? {
                return Err(Stop::Error(format!("missing save {s}")));
            }
        }
        if opt(e, "touch")?.is_some_and(J::truthy) && !target.has("touch") {
            return Err(Stop::Error("missing touch AC".into()));
        }
        if opt(e, "sr")?.is_some_and(J::truthy) && !target.has("sr") {
            return Err(Stop::Error("declare SR, including zero".into()));
        }
        let empty = J::Arr(Vec::new());
        let subs = match (opt(e, "on_hit")?.unwrap_or(&empty), opt(e, "effects")?.unwrap_or(&empty)) {
            (J::Arr(a), J::Arr(b)) => a.iter().chain(b).collect::<Vec<_>>(),
            (J::Str(a), J::Str(b)) if a.is_empty() && b.is_empty() => Vec::new(),
            _ => return shape("nested effects are not lists"),
        };
        for sub in subs {
            inspect(sub, me, pair)?;
        }
        Ok(())
    }
    for (me, r) in pair.iter().enumerate() {
        if idx(r, "coverage")?.is_str("scoped") && !scoped {
            return Err(Stop::Error("partial sheet, specify --scoped to run only declared coverage".into()));
        }
        for (_, rule) in entries(idx(r, "rules")?, "rules")? {
            for e in rows(idx(rule, "effects")?, "rule effects")? {
                inspect(e, me, pair)?;
            }
        }
    }
    Ok(())
}

/// A number as Python compares it (a bool is 0 or 1).
fn num(x: &J, what: &str) -> R<f64> {
    match x {
        J::Bool(b) => Ok(*b as i64 as f64),
        J::Num(_) => Ok(number(x)),
        _ => shape(&format!("{what} is not a number")),
    }
}

/// `terrain.validate(zones)`.
fn validate_zones(zones: &[J]) -> R<()> {
    const KEYS: [&str; 6] = ["min", "max", "tags", "start", "end", "radius"];
    for z in zones {
        let keys_ok = match z {
            J::Obj(m) => m.iter().all(|(k, _)| KEYS.contains(&k.as_str())),
            _ => {
                let members = py_set(z, "zone")?;
                if members.iter().all(|k| k.as_str().is_some_and(|k| KEYS.contains(&k))) {
                    return shape("zone is not a mapping");
                }
                false
            }
        };
        let ok = keys_ok && {
            let low = point(idx(z, "min")?)?;
            let high = point(idx(z, "max")?)?;
            low.iter().zip(high).all(|(l, h)| number(l) <= number(h))
        };
        require(ok, "invalid zone")?;
        let tags = idx(z, "tags")?;
        require(matches!(tags, J::Arr(v) if v.iter().all(|t| t.as_str().is_some())), "invalid tags")?;
        if let Some(radius) = z.get("radius") {
            let ok = matches!(radius, J::Num(_)) && number(radius) > 0.0 && {
                let r = number(radius);
                let (low, high) = (idx(z, "min")?, idx(z, "max")?);
                point(low)?.iter().zip(point(high)?).all(|(l, h)| number(h) - number(l) == 2.0 * r)
            };
            require(ok, "invalid sphere")?;
        }
        // 1 <= start <= end: end is read only when 1 <= start.
        let start = num(z.get("start").unwrap_or(&J::int(1)), "zone start")?;
        let ok = 1.0 <= start
            && match z.get("end") {
                Some(e) => start <= num(e, "zone end")?,
                None => true,
            };
        require(ok, "invalid zone lifetime")?;
    }
    Ok(())
}

/// `"solid" in terrain.tags(terrain.active(zones, 1), p)`: the zones are
/// already validated.
fn solid(zones: &[J], p: &[J]) -> R<bool> {
    for z in zones {
        let start = num(z.get("start").unwrap_or(&J::int(1)), "zone start")?;
        let end = match z.get("end") {
            Some(e) => num(e, "zone end")?,
            None => f64::INFINITY,
        };
        if !(start <= 1.0 && 1.0 <= end) {
            continue;
        }
        // terrain.interval(p, p, z): a point, so only containment matters.
        let (low, high) = (point(idx(z, "min")?)?, point(idx(z, "max")?)?);
        let inside = p
            .iter()
            .zip(low.iter().zip(high))
            .all(|(x, (l, h))| number(l) <= number(x) && number(x) <= number(h));
        if !inside {
            continue;
        }
        if let Some(radius) = z.get("radius") {
            let mut cc = 0.0;
            for (x, (l, h)) in p.iter().zip(low.iter().zip(high)) {
                let offset = number(x) - (number(l) + number(h)) / 2.0;
                cc += offset * offset;
            }
            let r = number(radius);
            if cc - r * r > 0.0 {
                continue;
            }
        }
        if matches!(idx(z, "tags")?, J::Arr(v) if v.iter().any(|t| t.is_str("solid"))) {
            return Ok(true);
        }
    }
    Ok(false)
}

const ACTOR_OPTIONS: &str = "flat_footed dodge_target living languages id team sheet position plane speed fly reach occupied_half disarm_profiles disarm_size counter_disarm arrival exit shared_hp shared_pools ranges standard opportunity perceived sight true_sight darkvision invisible mobility shadow_step tumble requires_ground spells regeneration regen_start fields sustain known lethal_bindings omitted_lethal_triggers summoned_by dodge_override audible senses";

fn team(x: &J) -> &str {
    x.get("team").and_then(J::as_str).unwrap_or("")
}

/// Every check `roster.start` makes of actor `i`, in its order; `x` is the
/// actor (the reference's deep copy), changed as the reference changes it.
#[allow(clippy::too_many_arguments)]
fn actor(
    i: usize,
    x: &mut J,
    actors: &[J],
    reports: &[J],
    units: &mut [J],
    names: &[String],
    scoped: bool,
    zones: &[J],
) -> R<()> {
    let report = &reports[i];
    let card = idx(report, "card")?;
    let rules = entries(idx(report, "rules")?, "rules")?;
    let rule_names: Vec<J> = rules.iter().map(|(k, _)| J::s(k)).collect();
    let rule = |name: &str| rules.iter().find(|(k, _)| k == name).map(|(_, v)| v);
    let empty_map = J::Obj(Vec::new());
    let empty_list = J::Arr(Vec::new());

    if opt(x, "flat_footed")?.is_some_and(J::truthy) {
        require(matches!(x.get("flat_footed"), Some(J::Bool(true))), "flat_footed must be boolean")?;
        units[i].set("flat_footed", J::Bool(true));
    }
    if let Some(o) = x.get("dodge_override") {
        let ok = match o {
            J::Obj(m) => {
                m.len() == 2
                    && o.has("value")
                    && o.has("label")
                    && o.get("value").and_then(J::py_int).is_some_and(|v| v >= 0)
                    && o.get("label").and_then(J::as_str).is_some_and(|l| !blank(l))
            }
            _ => false,
        };
        require(ok, "dodge_override needs an integer value and a label")?;
        units[i].set("dodge_override", o.clone());
    }
    if let Some(target) = x.get("dodge_target") {
        let mut qualified = false;
        for row in rows(opt(report, "feat_checks")?.unwrap_or(&empty_list), "feat_checks")? {
            let name = idx(row, "name")?.as_str().map_or_else(|| shape("feat name is not text"), Ok)?;
            if casefold_is(name, "dodge") && idx(row, "status")?.is_str("pass") {
                qualified = true;
                break;
            }
        }
        require(qualified, "requires qualified Dodge")?;
        let j = target.as_str().and_then(|t| names.iter().position(|n| n == t));
        require(j.is_some_and(|j| team(&actors[j]) != team(x)), "invalid Dodge opponent")?;
        units[i].set("dodge_target", J::int(j.unwrap_or(0) as i64));
    }
    for (source, into, message) in [("fields", "fields", "conflicting field "), ("castings", "spells", "conflicting casting data ")] {
        for (label, field) in items(report, source)? {
            if !x.has(into) {
                x.set(into, J::Obj(Vec::new()));
            }
            let held = x.get_mut(into).filter(|h| matches!(h, J::Obj(_)));
            let held = match held {
                Some(h) => h,
                None => return shape(&format!("actor {into} is not a mapping")),
            };
            if !held.has(label) {
                held.set(label, field.clone());
            }
            let existing = held.get(label).unwrap_or(&J::Null);
            require(py_eq(existing, field), &format!("{message}{label}"))?;
        }
    }
    if !scoped {
        require(!idx(report, "coverage")?.is_str("scoped"), "use --scoped for restricted sheets")?;
    }
    let options: Vec<&str> = ACTOR_OPTIONS.split(' ').collect();
    require(entries(x, "actor")?.iter().all(|(k, _)| options.contains(&k.as_str())), "unknown actor option")?;
    let mut standard = Vec::new();
    for (k, v) in rules {
        if idx(v, "time")?.is_str("main") {
            standard.push(J::s(k));
        }
    }
    let name_list: Vec<J> = names.iter().map(|n| J::s(n)).collect();
    for (field, allowed) in [("perceived", &name_list), ("standard", &standard)] {
        let values = x.get(field).unwrap_or(&empty_list);
        let ok = matches!(values, J::Arr(v) if v.iter().all(|e| within(e, allowed)));
        require(ok, &format!("invalid {field}"))?;
    }
    let mut opportunity = x.get("opportunity").cloned().unwrap_or(J::Null);
    if opportunity.is_str("auto") {
        let mut melee = Vec::new();
        for (k, v) in rules {
            if ordinary_melee(v)? {
                melee.push(k.clone());
            }
        }
        require(
            melee.len() == 1 && !opt(card, "forms")?.is_some_and(J::truthy),
            "automatic opportunity needs exactly one ordinary melee profile",
        )?;
        opportunity = J::s(&melee[0]);
        x.set("opportunity", opportunity.clone());
    }
    if !matches!(opportunity, J::Null) {
        let chosen: Vec<&J> = match &opportunity {
            J::Obj(m) => m.iter().map(|(_, v)| v).collect(),
            other => vec![other],
        };
        let ok = matches!(opportunity, J::Str(_) | J::Obj(_))
            && chosen.iter().all(|v| v.as_str().is_some_and(|n| rule(n).is_some()));
        require(ok, "invalid opportunity profile")?;
        if let J::Obj(m) = &opportunity {
            let ok = !m.is_empty() && {
                let forms = py_set(opt(card, "forms")?.unwrap_or(&empty_map), "forms")?;
                m.iter().all(|(k, _)| k == "*" || within(&J::s(k), &forms))
            };
            require(ok, "invalid opportunity form")?;
        }
        for name in chosen {
            let r = rule(name.as_str().unwrap_or("")).unwrap_or(&J::Null);
            require(ordinary_melee(r)?, "opportunity requires one ordinary melee profile")?;
        }
    }
    let languages = x.get("languages").unwrap_or(&empty_list);
    require(
        matches!(languages, J::Arr(v) if v.iter().all(|l| l.as_str().is_some_and(|s| !s.is_empty()))),
        "invalid languages",
    )?;
    let position = point(idx(x, "position")?)?;
    let material = J::s("material");
    let plane = x.get("plane").unwrap_or(&material);
    require(plane.as_str().is_some_and(|p| !blank(p)), "invalid actor plane")?;
    require(!solid(zones, position)?, "inside solid")?;
    for k in ["sight", "true_sight", "darkvision", "shadow_step", "regeneration"] {
        if let Some(v) = x.get(k) {
            integer(v, 0, BIG)?;
        }
    }
    if let Some(v) = x.get("audible") {
        require(matches!(v, J::Bool(_)), "audible must be boolean")?;
    }
    if let Some(v) = x.get("senses") {
        validate_senses(v)?;
    }
    if let Some(v) = x.get("occupied_half") {
        let half = point(v)?;
        require(half.iter().all(|h| number(h) > 0.0), "invalid occupied half extents")?;
    }
    if let Some(v) = x.get("tumble") {
        integer(v, -BIG, BIG)?;
    }
    let profiles = x.get("disarm_profiles").unwrap_or(&empty_map);
    let profile_map = match profiles {
        J::Obj(m) => m,
        _ => return Err(Stop::Error("invalid disarm profiles".into())),
    };
    for (name, profile) in profile_map {
        let forms = opt(card, "forms")?.unwrap_or(&empty_map);
        let form = match forms {
            J::Obj(_) => forms.get(name).unwrap_or(&empty_map),
            _ => return shape("forms are not a mapping"),
        };
        let ok = matches!(profile, J::Obj(m) if m.iter().all(|(k, _)| ["attack", "grip", "locked"].contains(&k.as_str())))
            && profile.get("grip").and_then(J::as_str).is_some_and(|g| ["light", "one_hand", "two_hand"].contains(&g))
            && matches!(profile.get("locked").unwrap_or(&J::Bool(false)), J::Bool(_))
            && opt(form, "item")?.is_some_and(J::truthy)
            && contains(opt(form, "lost")?.unwrap_or(&empty_map), &J::s("disarmed"), "lost")?;
        require(ok, "disarm profile needs a held weapon and a tracked loss form")?;
        integer(profile.get("attack").unwrap_or(&J::Null), -BIG, BIG)?;
    }
    if profiles.truthy() || x.has("disarm_size") {
        integer(x.get("disarm_size").unwrap_or(&J::Null), -4, 4)?;
    }
    require(
        matches!(x.get("counter_disarm").unwrap_or(&J::Bool(false)), J::Bool(_)),
        "invalid disarm counter policy",
    )?;
    for k in ["requires_ground", "spells", "fields", "sustain"] {
        let named = py_set(x.get(k).unwrap_or(&empty_map), k)?;
        require(named.iter().all(|n| within(n, &rule_names)), "unknown scene ability")?;
    }
    let mut concentration = Vec::new();
    for (name, r) in rules {
        let provokes = opt(r, "provokes")?;
        if provokes.is_some_and(|p| {
            p.is_str("cast a spell (1 action casting time)") || p.is_str("use spell-like ability")
        }) {
            concentration.push(J::s(name));
        }
    }
    let spells = py_set(x.get("spells").unwrap_or(&empty_map), "spells")?;
    require(
        concentration.iter().all(|c| within(c, &spells)),
        "provoking magic requires concentration data",
    )?;
    let mut cones = Vec::new();
    for (_, r) in rules {
        for effect in rows(idx(r, "effects")?, "rule effects")? {
            if opt(effect, "cone")?.is_some_and(J::truthy) {
                cones.push(effect);
            }
        }
    }
    for effect in cones {
        for (other, report) in reports.iter().enumerate() {
            if other == i {
                continue;
            }
            let target = idx(report, "card")?;
            let save = effect.get("save").unwrap_or(&J::Null);
            let ok = matches!(save, J::Null)
                || contains(opt(target, "saves")?.unwrap_or(&empty_map), save, "save")?;
            require(ok, "cone requires a save total on all possible targets")?;
            let ok = !effect.get("sr").is_some_and(J::truthy) || opt(target, "sr")?.is_some();
            require(ok, "cone requires explicit SR")?;
        }
    }
    for (_, spec) in items(x, "spells")? {
        integer(idx(spec, "level")?, 0, BIG)?;
        integer(idx(spec, "concentration")?, -BIG, BIG)?;
    }
    for (_, spec) in items(x, "fields")? {
        let half = point(idx(spec, "half")?)?;
        require(half.iter().all(|h| number(h) >= 0.0), "negative extent")?;
        integer(idx(spec, "rounds")?, 1, BIG)?;
    }
    for (name, spec) in items(x, "sustain")? {
        let time = idx(rule(name).unwrap_or(&J::Null), "time")?;
        require(time.is_str("main") || time.is_str("swift"), "sustain needs an action")?;
        integer(idx(spec, "rounds")?, 1, BIG)?;
        integer(idx(spec, "range")?, 0, BIG)?;
        if let Some(cl) = opt(spec, "cl")? {
            integer(cl, 0, BIG)?;
        }
        // abilities.validate_effect over each effect, with the card's pools.
        let no_pools = J::Obj(Vec::new());
        for effect in rows(idx(spec, "effects")?, "sustain effects")? {
            effects::validate_effect(effect, opt(card, "pools")?.unwrap_or(&no_pools), 0)?;
        }
    }
    if let Some(v) = x.get("exit") {
        point(v)?;
    }
    if let Some(v) = x.get("known") {
        let known = py_set(v, "known")?;
        require(known.iter().all(|k| within(k, &name_list)), "unknown identity")?;
    }
    if let Some(v) = x.get("regen_start") {
        integer(v, 1, BIG)?;
    }
    integer(x.get("arrival").unwrap_or(&J::int(1)), 1, BIG)?;
    if let Some(caster) = x.get("summoned_by") {
        let c = caster.as_str().and_then(|s| names.iter().position(|n| n == s));
        let ok = c.is_some_and(|c| {
            names[c] != names[i]
                && team(&actors[c]) == team(x)
                && !x.has("arrival")
                && !actors[c].has("summoned_by")
        });
        require(ok, "invalid summoner")?;
        let mut found = false;
        'rules: for (_, r) in entries(idx(&reports[c.unwrap_or(0)], "rules")?, "rules")? {
            for e in rows(idx(r, "effects")?, "rule effects")? {
                if idx(e, "op")?.is_str("summon") {
                    found = true;
                    break 'rules;
                }
            }
        }
        require(found, "summoner has no summoning rule")?;
    }
    for (_, r) in rules {
        for e in rows(idx(r, "effects")?, "rule effects")? {
            if idx(e, "op")?.is_str("dismiss") {
                let named = idx(e, "rule")?;
                if !named.hashable() {
                    return shape("dismissal rule is unhashable");
                }
                let ended = named.as_str().and_then(rule).unwrap_or(&empty_map);
                let mut summons = false;
                for y in rows(opt(ended, "effects")?.unwrap_or(&empty_list), "rule effects")? {
                    if idx(y, "op")?.is_str("summon") {
                        summons = true;
                        break;
                    }
                }
                require(summons, "dismissal names no summoning rule")?;
            }
        }
    }
    for k in ["speed", "fly", "reach"] {
        integer(x.get(k).unwrap_or(&J::int(0)), 0, BIG)?;
    }
    for (name, radius) in items(x, "ranges")? {
        require(rule(name).is_some(), "unknown ranged action")?;
        integer(radius, 0, BIG)?;
    }
    let triggers = opt(card, "lethal_triggers")?.unwrap_or(&empty_map);
    let bindings = x.get("lethal_bindings").unwrap_or(&empty_map);
    let omissions = x.get("omitted_lethal_triggers").unwrap_or(&empty_map);
    let scope_ok = match (bindings, omissions) {
        (J::Obj(b), J::Obj(o)) => {
            let known = py_set(triggers, "lethal_triggers")?;
            b.iter().all(|(k, _)| within(&J::s(k), &known))
                && {
                    let known = py_set(triggers, "lethal_triggers")?;
                    o.iter().all(|(k, _)| within(&J::s(k), &known))
                }
                && !b.iter().any(|(k, _)| omissions.has(k))
        }
        _ => false,
    };
    require(scope_ok, "invalid lethal trigger scene scope")?;
    for (trigger, binding) in entries(bindings, "lethal_bindings")? {
        let fields = ["save", "dc", "targets", "success", "odd_to"];
        let ok = matches!(binding, J::Obj(m) if m.len() == 5 && fields.iter().all(|f| binding.has(f)))
            && {
                let success = idx(binding, "success")?;
                success.is_str("half") || success.is_str("negate")
            }
            && {
                let kinds = idx(idx(triggers, trigger)?, "kinds")?;
                contains(kinds, idx(binding, "odd_to")?, "kinds")?
            }
            && {
                let save = idx(binding, "save")?;
                if !save.hashable() {
                    return shape("lethal save is unhashable");
                }
                save.is_str("fort") || save.is_str("ref") || save.is_str("will")
            };
        require(ok, "lethal trigger needs GM-supplied save, DC, targets, success and odd_to")?;
        integer(idx(binding, "dc")?, 0, BIG)?;
        let targets = idx(binding, "targets")?;
        let listed = match targets {
            J::Str(t) if t == "burst" => None,
            J::Arr(v) => {
                if v.iter().any(|t| !t.hashable()) {
                    return shape("lethal targets hold an unhashable value");
                }
                let unique = v.iter().enumerate().all(|(k, t)| !v[..k].iter().any(|u| py_eq(t, u)));
                require(unique && v.iter().all(|t| within(t, &name_list)), "invalid lethal trigger targets")?;
                Some(v)
            }
            _ => return Err(Stop::Error("invalid lethal trigger targets".into())),
        };
        let chosen: Vec<usize> = match listed {
            None => (0..names.len()).filter(|&k| names[k] != names[i]).collect(),
            Some(v) => v.iter().map(|t| index_of(names, t)).collect::<R<_>>()?,
        };
        let save = idx(binding, "save")?;
        for t in chosen {
            let saves = opt(idx(&reports[t], "card")?, "saves")?.unwrap_or(&empty_map);
            require(contains(saves, save, "saves")?, "missing lethal target save")?;
        }
    }
    require(
        entries(omissions, "omitted_lethal_triggers")?
            .iter()
            .all(|(_, reason)| reason.as_str().is_some_and(|r| !blank(r))),
        "lethal trigger omission needs a reason",
    )?;
    if let Some(owner) = x.get("shared_hp") {
        let j = index_of(names, owner)?;
        require(
            j != i && team(&actors[j]) == team(x) && !actors[j].has("shared_hp"),
            "invalid HP owner",
        )?;
        for k in ["hp", "max_hp"] {
            let mine = units[i].get("native").and_then(|n| n.get(k)).unwrap_or(&J::Null);
            let theirs = units[j].get("native").and_then(|n| n.get(k)).unwrap_or(&J::Null);
            require(py_eq(mine, theirs), "shared HP totals differ")?;
        }
    }
    for (k, owner) in items(x, "shared_pools")? {
        let j = index_of(names, owner)?;
        let ok = j != i
            && team(&actors[j]) == team(x)
            && !contains(opt(&actors[j], "shared_pools")?.unwrap_or(&empty_map), &J::s(k), "shared_pools")?;
        require(ok, "invalid pool owner")?;
        let left = |u: &J| u.get("left").is_some_and(|l| l.has(k));
        let ok = left(&units[i])
            && left(&units[j])
            && py_eq(
                idx(idx(card, "pools")?, k)?,
                idx(idx(idx(&reports[j], "card")?, "pools")?, k)?,
            );
        require(ok, "pool definitions differ")?;
    }
    for (j, y) in actors.iter().enumerate() {
        if team(y) != team(x) {
            check_pair([&reports[i], &reports[j]], scoped)?;
        }
    }
    Ok(())
}

/// `roster.start(reports, actors, seed, scoped)`.
fn start(request: &J) -> R<J> {
    let keys = ["reports", "actors", "seed", "scoped", "zones", "opening"];
    if !entries(request, "start request")?.iter().all(|(k, _)| keys.contains(&k.as_str())) {
        return shape("unknown start request field");
    }
    // roster.start's opening="declared" | "initiative" (PH p.137).
    let initiative = match request.get("opening") {
        None => false,
        Some(o) if o.is_str("declared") => false,
        Some(o) if o.is_str("initiative") => true,
        Some(_) => return require(false, "opening is declared or initiative").map(|_| J::Null),
    };
    let zones = match request.get("zones") {
        Some(z) if z.truthy() => match z {
            J::Arr(v) => v.clone(),
            _ => return shape("zones are not a list"),
        },
        _ => Vec::new(),
    };
    validate_zones(&zones)?;
    let seed = request.get("seed").cloned().unwrap_or(J::int(0));
    let seed_text = match (&seed, seed.py_int()) {
        (_, Some(n)) => n.to_string(),
        (J::Str(s), _) => s.clone(),
        _ => return unported("seed"),
    };
    let scoped = match request.get("scoped") {
        None => false,
        Some(J::Bool(b)) => *b,
        Some(_) => return unported("scoped"),
    };
    let length = |x: &J, what: &str| match x {
        J::Arr(v) => Ok(v.len()),
        J::Obj(m) => Ok(m.len()),
        J::Str(s) => Ok(s.chars().count()),
        _ => shape(&format!("{what} has no length")),
    };
    let reports_j = idx(request, "reports")?;
    let actors_j = idx(request, "actors")?;
    let n = length(actors_j, "actors")?;
    require(n >= 2 && length(reports_j, "reports")? == n, "one sheet per actor")?;
    let (reports, mut actors) = match (reports_j, actors_j) {
        (J::Arr(r), J::Arr(a)) => (r.clone(), a.clone()),
        _ => return shape("reports and actors are not lists"),
    };
    let ids: Vec<&J> = actors.iter().map(|x| idx(x, "id")).collect::<R<_>>()?;
    if ids.iter().any(|k| !k.hashable()) {
        return shape("an actor id is unhashable");
    }
    require(ids.iter().all(|k| k.as_str().is_some_and(|s| !s.is_empty())), "unique actor IDs required")?;
    let names: Vec<String> = ids.iter().map(|k| k.as_str().unwrap_or("").to_string()).collect();
    require(
        names.iter().enumerate().all(|(k, a)| !names[..k].contains(a)),
        "unique actor IDs required",
    )?;
    let mut teams: Vec<&J> = Vec::new();
    for x in &actors {
        let t = idx(x, "team")?;
        if !t.hashable() {
            return shape("a team is unhashable");
        }
        teams.push(t);
    }
    if teams.iter().any(|t| t.as_str().is_none()) {
        return unported("team");
    }
    require(teams.iter().any(|t| t.as_str() != teams[0].as_str()), "need opposing teams")?;
    let mut units = reports.iter().map(unit).collect::<R<Vec<J>>>()?;
    for i in 0..n {
        let mut x = actors[i].clone();
        if initiative {
            require(x.get("flat_footed").is_none(), "flat_footed is derived from initiative")?;
            units[i].set("flat_footed", J::Bool(true));
        }
        actor(i, &mut x, &actors, &reports, &mut units, &names, scoped, &zones)?;
        actors[i] = x;
    }
    let mut rng = Random::from_str(&format!("{seed_text}/initiative"));
    let rolls: Vec<i128> = (0..n).map(|i| {
        let roll_twice = matches!(units[i].get("mods"), Some(J::Arr(mods)) if mods.iter().any(|m| {
            m.get("stat").and_then(J::as_str) == Some("initiative_roll_twice")
                && m.get("value").and_then(J::py_int).is_some_and(|v| v > 0)
        }));
        let first = rng.die(20) as i128;
        if roll_twice { first.max(rng.die(20) as i128) } else { first }
    }).collect();
    let mut keys = Vec::new();
    for (i, r) in reports.iter().enumerate() {
        let init = match idx(idx(r, "card")?, "initiative")?.py_int() {
            Some(v) if v.abs() < 1 << 60 => v,
            _ => return unported("initiative"),
        };
        // abilities.initiative: plus an initial Dexterity change and the
        // unit's initial "initiative" modifiers (a feat's bonus).
        let init = match units[i].get("mods") {
            Some(mods) if mods.truthy() => {
                let card = idx(r, "card")?;
                match crate::turn::initiative_change(&plain(card), &plain(mods)) {
                    Ok(change) => init + change as i128,
                    Err(message) => return Err(Stop::Error(message)),
                }
            }
            _ => init,
        };
        keys.push((rolls[i] + init, init, rng.random()));
    }
    let mut order: Vec<usize> = (0..n).collect();
    // sorted(..., reverse=True) is stable: equal keys keep index order.
    order.sort_by(|&a, &b| {
        let (p, q) = (keys[a], keys[b]);
        (q.0, q.1).cmp(&(p.0, p.1)).then(q.2.partial_cmp(&p.2).unwrap_or(std::cmp::Ordering::Equal))
    });
    let mut summons = Vec::new();
    for (i, x) in actors.iter().enumerate() {
        if let Some(by) = x.get("summoned_by") {
            order.retain(|&k| k != i);
            let caster = index_of(&names, by)?;
            let at = order.iter().position(|&k| k == caster).unwrap_or(0);
            order.insert(at + 1, i);
            summons.push((
                names[i].clone(),
                J::Obj(vec![("by".into(), by.clone()), ("state".into(), J::s("pending"))]),
            ));
        }
    }
    let ints = |v: Vec<i128>| J::Arr(v.into_iter().map(|k| J::int(k as i64)).collect());
    let mut state = vec![("actors".to_string(), J::Arr(actors))];
    if !zones.is_empty() {
        state.push(("zones".into(), J::Arr(zones)));
    }
    if !summons.is_empty() {
        state.push(("summons".into(), J::Obj(summons)));
    }
    state.extend([
        ("sheets".into(), J::Arr(reports)),
        ("units".into(), J::Arr(units)),
        ("seed".into(), seed),
        ("index".into(), J::int(0)),
        ("score".into(), ints(vec![0; n])),
        ("initiative".into(), ints(rolls)),
        ("order".into(), ints(order.into_iter().map(|k| k as i128).collect())),
        ("winner".into(), J::Null),
        ("escaped".into(), J::Arr(Vec::new())),
    ]);
    Ok(J::Obj(state))
}

/// `roster.start` for a caller holding the request as a tree (the fight
/// command): the state, or the reference's ValueError, or a refusal.
pub fn create(request: &J) -> Result<J, Stop> {
    start(request)
}

/// The reply line to a start request, or None when `line` is not one.
pub fn request(line: &str) -> Option<String> {
    let mut de = serde_json::Deserializer::from_str(line);
    let v = J::deserialize(&mut de).ok()?;
    de.end().ok()?;
    let body = v.get("start")?;
    let version_ok = v.get("version").and_then(J::py_int) == Some(1)
        && matches!(v.get("scope").and_then(J::as_str), Some("simulation" | "replay"));
    let reply = if !version_ok {
        J::Obj(vec![("error".into(), J::s("unsupported protocol or scope"))])
    } else {
        match start(body) {
            Ok(state) => J::Obj(vec![("state".into(), state)]),
            Err(Stop::Error(message)) => J::Obj(vec![("error".into(), J::Str(message))]),
            Err(Stop::Unsupported(why)) => J::Obj(vec![("unsupported".into(), J::Str(why))]),
        }
    };
    let mut out = String::new();
    reply.write(&mut out);
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn float_reprs() {
        for (f, r) in [
            (1e16, "1e+16"),
            (1e-5, "1e-05"),
            (0.0001, "0.0001"),
            (-0.0, "-0.0"),
            (1.5, "1.5"),
            (123456789012345.6, "123456789012345.6"),
            (1e15, "1000000000000000.0"),
            (2.5e-7, "2.5e-07"),
        ] {
            assert_eq!(float_repr(f), r);
        }
    }

    #[test]
    fn string_reprs() {
        assert_eq!(str_repr("a'b").ok(), Some("\"a'b\"".to_string()));
        assert_eq!(str_repr("a\n").ok(), Some("'a\\n'".to_string()));
    }
}
