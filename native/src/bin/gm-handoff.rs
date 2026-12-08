//! Validate private handoff JSON. Never fetch evidence or write campaign records.
use serde::de::{self, Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{json, Map, Number, Value};
use std::{
    collections::{HashMap, HashSet},
    env, fmt, fs,
    io::{self, Read},
    process,
};
const SCHEMA: &str = include_str!("../../../schemas/gm-handoff/v1.schema.json");
const EXAMPLE: &str = include_str!("../../../examples/gm_tools/gm-handoff-v1.json");

struct Distinct(Value);
impl<'de> Deserialize<'de> for Distinct {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        struct V;
        impl<'de> Visitor<'de> for V {
            type Value = Distinct;
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("JSON with unique object keys")
            }
            fn visit_map<A: MapAccess<'de>>(self, mut a: A) -> Result<Distinct, A::Error> {
                let mut m = Map::new();
                while let Some((k, v)) = a.next_entry::<String, Distinct>()? {
                    if m.insert(k.clone(), v.0).is_some() {
                        return Err(de::Error::custom(format!("duplicate JSON property {k}")));
                    }
                }
                Ok(Distinct(Value::Object(m)))
            }
            fn visit_seq<A: SeqAccess<'de>>(self, mut a: A) -> Result<Distinct, A::Error> {
                let mut vs = vec![];
                while let Some(v) = a.next_element::<Distinct>()? {
                    vs.push(v.0)
                }
                Ok(Distinct(Value::Array(vs)))
            }
            fn visit_str<E: de::Error>(self, v: &str) -> Result<Distinct, E> {
                Ok(Distinct(v.into()))
            }
            fn visit_bool<E: de::Error>(self, v: bool) -> Result<Distinct, E> {
                Ok(Distinct(v.into()))
            }
            fn visit_i64<E: de::Error>(self, v: i64) -> Result<Distinct, E> {
                Ok(Distinct(v.into()))
            }
            fn visit_u64<E: de::Error>(self, v: u64) -> Result<Distinct, E> {
                Ok(Distinct(v.into()))
            }
            fn visit_f64<E: de::Error>(self, v: f64) -> Result<Distinct, E> {
                Number::from_f64(v)
                    .map(|n| Distinct(n.into()))
                    .ok_or_else(|| de::Error::custom("nonfinite number"))
            }
            fn visit_unit<E: de::Error>(self) -> Result<Distinct, E> {
                Ok(Distinct(Value::Null))
            }
            fn visit_none<E: de::Error>(self) -> Result<Distinct, E> {
                Ok(Distinct(Value::Null))
            }
        }
        d.deserialize_any(V)
    }
}
type Check = Result<(), String>;
fn shape(schema: &Value, node: &Value, v: &Value, p: &str) -> Check {
    if let Some(reference) = node["$ref"].as_str() {
        return shape(
            schema,
            schema
                .pointer(reference.trim_start_matches('#'))
                .ok_or("invalid bundled schema reference")?,
            v,
            p,
        );
    }
    if let Some(choices) = node["oneOf"].as_array() {
        let mut successes = 0;
        let mut failures = vec![];
        for (i, choice) in choices.iter().enumerate() {
            match shape(schema, choice, v, p) {
                Ok(()) => successes += 1,
                Err(e) => failures.push((i, e)),
            }
        }
        if successes == 1 {
            return Ok(());
        }
        for (i, e) in &failures {
            if v.get("status").is_some()
                && choices[*i].pointer("/properties/status/const") == v.get("status")
            {
                return Err(e.clone());
            }
        }
        return Err(format!(
            "{p}: expected one allowed variant; {}",
            failures
                .iter()
                .map(|(_, x)| x.as_str())
                .collect::<Vec<_>>()
                .join(" | ")
        ));
    }
    if let Some(c) = node.get("const") {
        if v != c {
            return Err(format!("{p}: expected {c}"));
        }
    }
    if let Some(vals) = node["enum"].as_array() {
        if !vals.contains(v) {
            return Err(format!("{p}: expected one of {}", node["enum"]));
        }
    }
    if let Some(typ) = node["type"].as_str() {
        let ok = match typ {
            "null" => v.is_null(),
            "boolean" => v.is_boolean(),
            "object" => v.is_object(),
            "array" => v.is_array(),
            "string" => v.is_string(),
            "integer" => v.is_i64() || v.is_u64(),
            "number" => v.is_number(),
            _ => return Err("unsupported bundled schema type".into()),
        };
        if !ok {
            return Err(format!("{p}: expected {typ}"));
        }
    }
    if let Some(n) = node["minimum"].as_f64() {
        if v.as_f64().is_some_and(|x| x < n) {
            return Err(format!("{p}: below minimum {n}"));
        }
    }
    if let Some(s) = v.as_str() {
        if node["minLength"]
            .as_u64()
            .is_some_and(|n| s.chars().count() < (n as usize))
        {
            return Err(format!("{p}: empty string"));
        }
        if let Some(pat) = node["pattern"].as_str() {
            match pat {
                "^https://" => {
                    if !s.starts_with("https://") {
                        return Err(format!("{p}: requires an HTTPS URL"));
                    }
                }
                _ => return Err("unsupported bundled schema pattern".into()),
            }
        }
    }
    if let Some(arr) = v.as_array() {
        if node["minItems"]
            .as_u64()
            .is_some_and(|n| arr.len() < (n as usize))
        {
            return Err(format!("{p}: array too short"));
        }
        if let Some(items) = node.get("items") {
            for (i, x) in arr.iter().enumerate() {
                shape(schema, items, x, &format!("{p}/{i}"))?
            }
        }
    }
    if let Some(obj) = v.as_object() {
        if let Some(keys) = node["required"].as_array() {
            for key in keys {
                let k = key.as_str().unwrap();
                if !obj.contains_key(k) {
                    return Err(format!("{p}/{k}: missing"));
                }
            }
        }
        if let Some(props) = node["properties"].as_object() {
            for (k, x) in obj {
                if let Some(sub) = props.get(k) {
                    shape(schema, sub, x, &format!("{p}/{k}"))?
                } else if node["additionalProperties"] == false {
                    return Err(format!("{p}/{k}: unknown or forbidden property"));
                }
            }
        }
    }
    Ok(())
}
fn s<'a>(v: &'a Value, k: &str) -> &'a str {
    v[k].as_str().expect("schema-checked string")
}
fn list<'a>(v: &'a Value, k: &str) -> &'a Vec<Value> {
    v[k].as_array().expect("schema-checked array")
}
fn validate(raw: &str) -> Result<Value, String> {
    let v = serde_json::from_str::<Distinct>(raw)
        .map_err(|e| e.to_string())?
        .0;
    let schema: Value = serde_json::from_str(SCHEMA).expect("bundled schema");
    shape(&schema, &schema, &v, "$")?;
    let mut src = HashMap::new();
    for (i, x) in list(&v, "sources").iter().enumerate() {
        if src.insert(s(x, "id"), s(x, "ref")).is_some() {
            return Err(format!("$/sources/{i}/id: duplicate"));
        }
    }
    let check_ref = |item: &Value, p: &str| -> Check {
        let k = s(item, "source");
        if !src.contains_key(k) {
            return Err(format!("{p}/source: unknown source ID {k}"));
        }
        Ok(())
    };
    if !v["clock"].is_null() {
        check_ref(&v["clock"], "$/clock")?
    }
    let mut rolls = HashSet::new();
    let mut effects = HashSet::new();
    for group in [
        "confirmed",
        "plans",
        "custody",
        "knowledge",
        "rolls",
        "effects",
    ] {
        for (i, x) in list(&v, group).iter().enumerate() {
            let p = format!("$/{group}/{i}");
            check_ref(x, &p)?;
            if group == "rolls" && !rolls.insert(s(x, "roll_id")) {
                return Err(format!("{p}/roll_id: duplicate"));
            }
            if group == "effects" {
                let id = s(x, "effect_id");
                if !effects.insert(id) {
                    return Err(format!(
                        "{p}/effect_id: duplicate, reconcile the original effect"
                    ));
                }
                if let Some(r) = x["roll_id"].as_str() {
                    if !rolls.contains(r) {
                        return Err(format!("{p}/roll_id: unknown roll"));
                    }
                }
                if let Some(b) = x.get("balance") {
                    check_ref(b, &format!("{p}/balance"))?
                }
                if x["status"] == "applied" {
                    let r = &x["receipt"];
                    if r["event_id"] != x["event_id"] {
                        return Err(format!("{p}/receipt/event_id: different event"));
                    }
                    if src[s(x, "source")] != s(r, "url") {
                        return Err(format!("{p}/source: must cite the canonical receipt URL"));
                    }
                    let matching: Vec<_> = list(r, "writes")
                        .iter()
                        .filter(|w| w["effect_id"] == id)
                        .collect();
                    if matching.len() != 1 || matching[0]["state"] != "applied" {
                        return Err(format!(
                            "{p}/receipt/writes: need exactly one matching applied effect"
                        ));
                    }
                }
            }
        }
    }
    let close = &v["close"];
    if close["status"] != "open" {
        check_ref(close, "$/close")?
    }
    if close["status"] == "verified" {
        if !s(close, "session").eq_ignore_ascii_case(s(&v, "session_id")) {
            return Err("$/close/session: different session".into());
        }
        let n = close["ordinal"]
            .as_u64()
            .ok_or("$/close/ordinal: requires a positive integer")?;
        let want = if n % 5 == 0 {
            json!(format!("U2-window-{}", n / 5))
        } else {
            Value::Null
        };
        if close["milestone_id"] != want {
            return Err(format!("$/close/milestone_id: expected {want}"));
        }
        if !s(&v["campaign"], "universe").eq_ignore_ascii_case("Universe 2") {
            return Err("$/close: this verified writer supports Universe 2 only".into());
        }
    }
    Ok(
        json!({"status":"valid","contract":v["contract"],"version":v["version"],"handoff_id":v["handoff_id"],"writes":0,"evidence_verified":false}),
    )
}
fn run() -> Result<Value, String> {
    let mut args = env::args().skip(1);
    let arg = args.next().unwrap_or_else(|| "-".to_string());
    if args.next().is_some() {
        return Err("usage: gm-handoff [FILE|-|--schema|--example]".into());
    }
    match arg.as_str() {
        "--schema" => return Ok(serde_json::from_str(SCHEMA).unwrap()),
        "--example" => return Ok(serde_json::from_str(EXAMPLE).unwrap()),
        _ => {}
    }
    let mut raw = String::new();
    if arg == "-" {
        io::stdin()
            .read_to_string(&mut raw)
            .map_err(|e| e.to_string())?;
    } else {
        raw = fs::read_to_string(arg).map_err(|e| e.to_string())?
    }
    validate(&raw)
}
fn main() {
    match run() {
        Ok(v) => println!("{v}"),
        Err(error) => {
            println!("{}", json!({"status":"invalid","error":error,"writes":0}));
            process::exit(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn packet() -> Value {
        serde_json::from_str(EXAMPLE).unwrap()
    }
    fn check(v: &Value) -> Result<Value, String> {
        validate(&v.to_string())
    }
    fn applied() -> Value {
        let mut v = packet();
        v["sources"].as_array_mut().unwrap().push(json!({"id":"debit","ref":"https://example.invalid/canonical-receipt","locator":"private recorder inspection event"}));
        v["effects"][0] = json!({"event_id":"PF-INSPECT","effect_id":"PF-INSPECT:seal","status":"applied","source":"debit","description":"One seal spent.","balance":{"source":"stock","amount":2,"unit":"brass seals"},"receipt":{"status":"recorded","event_id":"PF-INSPECT","url":"https://example.invalid/canonical-receipt","writes":[{"effect_id":"PF-INSPECT:seal","state":"applied"}]}});
        v
    }
    #[test]
    fn example_is_read_only() {
        let r = validate(EXAMPLE).unwrap();
        assert_eq!(r["writes"], 0);
        assert_eq!(r["evidence_verified"], false)
    }
    #[test]
    fn applicable_sections_can_be_empty() {
        let mut v = packet();
        for k in [
            "confirmed",
            "plans",
            "knowledge",
            "custody",
            "rolls",
            "effects",
        ] {
            v[k] = json!([])
        }
        v["clock"] = Value::Null;
        v["next_decision"] = Value::Null;
        assert!(check(&v).is_ok())
    }
    #[test]
    fn known_custody_can_be_partial() {
        let mut v = packet();
        v["custody"][0]["owner"] = Value::Null;
        assert!(check(&v).is_ok())
    }
    #[test]
    fn empty_or_duplicate_source_is_invalid() {
        let mut v = packet();
        v["sources"] = json!([]);
        assert!(check(&v).is_err());
        let mut v = packet();
        v["sources"][1]["id"] = json!("master");
        assert!(check(&v).is_err())
    }
    #[test]
    fn version_and_unknown_fields_fail() {
        let mut v = packet();
        v["version"] = json!("2.0.0");
        assert!(check(&v).is_err());
        let mut v = packet();
        v["comment"] = json!("I said it was paid.");
        assert!(check(&v).is_err())
    }
    #[test]
    fn duplicate_json_properties_fail() {
        assert!(validate(&EXAMPLE.replacen(
            "\"version\":",
            "\"version\":\"1.0.0\",\"version\":",
            1
        ))
        .unwrap_err()
        .contains("duplicate JSON"))
    }
    #[test]
    fn quote_and_pending_cannot_claim_applied() {
        let mut v = packet();
        v["effects"][0]["receipt"] = applied()["effects"][0]["receipt"].clone();
        assert!(check(&v).is_err());
        v["effects"][0]["status"] = json!("proposed");
        assert!(check(&v).is_err())
    }
    #[test]
    fn original_quote_valid_without_acceptance() {
        let mut v = packet();
        let e = v["effects"][0].as_object_mut().unwrap();
        e.remove("confirmation");
        e.remove("request_ref");
        e.insert("status".into(), json!("proposed"));
        assert!(check(&v).is_ok())
    }
    #[test]
    fn indirect_or_unacknowledged_debits_fail() {
        let mut v = applied();
        assert!(check(&v).is_ok());
        v["effects"][0]["receipt"]["status"] = json!("preview");
        assert!(check(&v).is_err());
        let mut v = applied();
        v["effects"][0]["receipt"]["writes"][0]["state"] = json!("pending");
        assert!(check(&v).is_err());
        let mut v = applied();
        v["effects"][0]["source"] = json!("stock");
        assert!(check(&v).is_err());
    }
    #[test]
    fn partial_retry_receipt_needs_backing_proof() {
        let mut v = applied();
        v["effects"][0]["receipt"] = json!({"status":"already_recorded","event_id":"PF-INSPECT","url":"https://example.invalid/canonical-receipt"});
        assert!(check(&v).is_err());
    }
    #[test]
    fn receipt_must_bind_same_event_and_unique_effect() {
        for (field, key) in [
            ("event_id", "other"),
            ("url", "https://example.invalid/observation"),
        ] {
            let mut v = applied();
            v["effects"][0]["receipt"][field] = json!(key);
            assert!(check(&v).is_err())
        }
        let mut v = applied();
        v["effects"][0]["receipt"]["writes"][0]["effect_id"] = json!("other");
        assert!(check(&v).is_err());
        let mut v = applied();
        let w = v["effects"][0]["receipt"]["writes"][0].clone();
        v["effects"][0]["receipt"]["writes"]
            .as_array_mut()
            .unwrap()
            .push(w);
        assert!(check(&v).is_err())
    }
    #[test]
    fn duplicate_effect_fails() {
        let mut v = applied();
        let e = v["effects"][0].clone();
        v["effects"].as_array_mut().unwrap().push(e);
        assert!(check(&v).is_err())
    }
    #[test]
    fn missing_clock_source_and_roll_fail() {
        let mut v = packet();
        v["clock"]["source"] = json!("missing");
        assert!(check(&v).is_err());
        let mut v = applied();
        v["effects"][0]["roll_id"] = json!("another");
        assert!(check(&v).is_err())
    }
    #[test]
    fn cited_roll_is_not_a_write() {
        let mut v = packet();
        v["rolls"] = json!([{"roll_id":"R-1","source":"job"}]);
        v["effects"][0]["roll_id"] = json!("R-1");
        assert!(check(&v).is_ok())
    }
    #[test]
    fn exact_fifth_and_other_ordinals() {
        let mut v = packet();
        v["close"] = json!({"status":"verified","session":"pf-005","ordinal":5,"milestone_id":"U2-window-1","source":"master","replay_writes":0});
        assert!(check(&v).is_ok());
        v["close"]["milestone_id"] = json!("1");
        assert!(check(&v).is_err());
        v["close"]["ordinal"] = json!(4);
        v["close"]["milestone_id"] = Value::Null;
        assert!(check(&v).is_ok());
        v["close"]["session"] = json!("another");
        assert!(check(&v).is_err())
    }
}
