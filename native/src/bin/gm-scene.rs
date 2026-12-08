//! Structured GM decisions, one request per input line. Pure evaluation.
use serde_json::{json, Value as V};
use std::io::{self, BufRead};
#[path = "../gm_deliberation.rs"]
mod deliberation;
#[path = "../gm_procedures.rs"]
mod procedures;
#[path = "../gm_settlement.rs"]
mod settlement;
#[path = "../gm_witness.rs"]
mod witness;
type R = Result<V, String>;
fn s<'a>(v: &'a V, k: &str) -> Result<&'a str, String> {
    v[k].as_str()
        .filter(|x| !x.trim().is_empty())
        .ok_or_else(|| format!("Supply text for {k}"))
}
fn n(v: &V, k: &str) -> Result<i64, String> {
    v[k].as_i64()
        .filter(|v| (0..=1_000_000_000).contains(v))
        .ok_or_else(|| format!("Supply a nonnegative integer for {k} (maximum one billion)"))
}
fn b(v: &V, k: &str) -> Result<bool, String> {
    v[k].as_bool()
        .ok_or_else(|| format!("Establish whether {k} is true or false"))
}
fn arr<'a>(v: &'a V, k: &str) -> Result<&'a Vec<V>, String> {
    v[k].as_array()
        .ok_or_else(|| format!("Supply an array for {k}"))
}
fn one<'a>(v: &'a V, k: &str, choices: &[&str]) -> Result<&'a str, String> {
    let x = s(v, k)?;
    if choices.contains(&x) {
        Ok(x)
    } else {
        Err(format!("Invalid {k}: {x}"))
    }
}
fn has(v: &V, x: &str) -> bool {
    v.as_array()
        .is_some_and(|a| a.iter().any(|z| z.as_str() == Some(x)))
}
fn pick<'a>(pool: &'a V, key: &str, seed: &str) -> Result<&'a V, String> {
    let a = arr(pool, key)?;
    if a.is_empty() {
        return Err(format!("Empty area pool {key}"));
    }
    let h = seed.bytes().chain(key.bytes()).fold(2166136261u32, |h, c| {
        (h ^ (c as u32)).wrapping_mul(16777619)
    });
    Ok(&a[h as usize % a.len()])
}
fn engage(x: &V) -> R {
    if !x["existing"].is_null() {
        return Ok(json!({"profile":x["existing"],"origin":"remembered"}));
    }
    let area = &x["area"];
    let seed = s(x, "identity")?;
    let role = s(x, "role")?;
    let t = &area["roles"][role];
    s(area, "source")?;
    s(area, "name")?;
    let mut p = json!({"name":pick(t,"names",seed)?,"work":role,"home":area["name"],"source":area["source"],"activity":pick(t,"activities",seed)?,
 "values":pick(t,"value_sets",seed)?,"obligations":pick(t,"obligation_sets",seed)?,"limits":t["limits"],"contacts":t["contacts"],"beliefs":t["beliefs"],"options":t["options"]});
    s(&p, "name")?;
    s(&p, "activity")?;
    for k in ["values", "obligations", "contacts", "beliefs", "options"] {
        arr(&p, k)?;
    }
    if !p["limits"].is_object() {
        return Err("Supply the role's limits object".into());
    }
    p["identity"] = json!(seed);
    Ok(json!({"profile":p,"origin":"generated_from_area"}))
}
fn decide(x: &V) -> R {
    let p = &x["profile"];
    let q = &x["ask"];
    let episodes = arr(x, "episodes")?;
    let kind = one(q, "kind", &["trade", "favor", "request"])?;
    if kind == "trade" {
        let l = &p["limits"];
        let a = n(q, "quantity")?;
        if a == 0 {
            return Err("Quantity must be positive".into());
        }
        let good = s(q, "good")?;
        let stock = n(&q["inventory"], "stock")?;
        let reserved = n(&q["inventory"], "reserved")?;
        if reserved > stock {
            return Err("Reservations exceed stock".into());
        }
        s(&q["inventory"], "source")?;
        let actor = s(q, "buyer")?;
        let payment = one(q, "payment", &["cash", "credit"])?;
        let now = n(x, "at")?;
        let mut open = 0i64;
        let mut arrears = 0i64;
        for e in episodes
            .iter()
            .filter(|e| e["kind"] == "invoice" && e["actor"] == actor && e["good"] == good)
        {
            if !episodes.iter().any(|t| {
                t["kind"] == "payment"
                    && t["invoice"] == e["event_id"]
                    && t["actor"] == actor
                    && t["good"] == good
            }) {
                let amt = n(e, "amount")?;
                open = open.checked_add(amt).ok_or("Balance overflow")?;
                if n(e, "due")? < now {
                    arrears += amt;
                }
            }
        }
        let backed = q["guarantee"]["witnessed"] == true
            && q["guarantee"]["signed"] == true
            && q["guarantee"]["by"]
                .as_str()
                .is_some_and(|id| has(&l["guarantors"], id));
        let ready = a.min(stock - reserved);
        let limit = n(l, "personal_credit")?;
        let credit = if payment == "cash" || arrears > 0 {
            0
        } else if backed {
            ready
        } else {
            ready.min((limit - open).max(0))
        };
        let supplier = p["contacts"].as_array().and_then(|c| {
            c.iter()
                .find(|c| c["supplies"] == good && c["reachable"] == true)
        });
        let seek = if (arrears == 0 || payment == "cash") && supplier.is_some() {
            a - ready
        } else {
            0
        };
        let terms = if seek == 0 {
            "none"
        } else if payment == "cash" {
            "cash if found"
        } else if backed {
            "accepted guarantee if found"
        } else {
            "collateral if found"
        };
        return Ok(
            json!({"available":ready,"on_credit":credit,"cash_only_quantity":ready-credit,"arrears":arrears,"ask_supplier_for":seek,
 "supplier":if seek>0{supplier.map(|v|&v["name"])}else{None},"extra_terms":terms,"committed":false}),
        );
    }
    if kind == "favor" {
        if !b(q, "need_open")? {
            return Ok(json!({"action":"none","reason":"no open need"}));
        }
        if b(q, "own_resources_suffice")? {
            return Ok(json!({"action":"use own resources"}));
        }
        let job = s(q, "job")?;
        let deadline = n(q, "within")?;
        let mut options = vec![];
        for c in arr(p, "contacts")? {
            if !has(&c["jobs"], job) {
                continue;
            }
            let name = s(c, "name")?;
            let live = &q["routes"][name];
            if live.is_null() || !b(live, "reachable")? {
                continue;
            }
            let eta = n(live, "minutes")?;
            if eta > deadline {
                continue;
            }
            let route = s(live, "via")?;
            let mut best = None;
            for e in episodes.iter().rev() {
                if e["kind"] == "observation"
                    && e["actor"] == name
                    && e["domain"] == job
                    && e["basis"] == "firsthand"
                    && e["voluntary"] == true
                    && e["costly"] == true
                    && e["helped"] == true
                    && has(&p["values"], "reciprocity")
                {
                    best = Some(s(e, "event_id")?);
                    break;
                }
            }
            if best.is_some() || c["usual"] == true {
                options.push((if best.is_some() { 0 } else { 1 }, eta, name, route, best));
            }
        }
        options.sort();
        return Ok(match options.first() {
            Some((_, min, name, route, why)) => {
                json!({"action":"offer paid work","who":name,"via":route,"minutes":min,"memory":why,"committed":false})
            }
            None => json!({"action":"seek another arrangement","committed":false}),
        });
    }
    // A civilian's decision is evaluated against their own witnessed facts and values.
    let ask = s(q, "topic")?;
    if !arr(p, "options")?.iter().any(|o| o["topic"] == ask) {
        return deliberation::evaluate(p, episodes, q);
    }
    let mut feasible = vec![];
    let mut waiting = vec![];
    for o in arr(p, "options")? {
        if o["topic"] != ask {
            continue;
        }
        let name = s(o, "action")?;
        let req = o["requires"]
            .as_object()
            .ok_or("Option requires a fact map")?;
        let mut missing = vec![];
        let mut ruled_out = false;
        for (k, v) in req {
            if !v.is_boolean() {
                return Err("Requires uses boolean conditions".into());
            }
            let fact = episodes
                .iter()
                .rev()
                .find(|e| e["kind"] == "belief" && e["fact"] == k.as_str())
                .map(|e| &e["value"])
                .or_else(|| {
                    p["beliefs"].as_array().and_then(|a| {
                        a.iter()
                            .find(|e| e["fact"] == k.as_str())
                            .map(|e| &e["value"])
                    })
                });
            match fact.and_then(|f| f.as_bool()) {
                None => missing.push(k),
                Some(b) if Some(b) != v.as_bool() => ruled_out = true,
                _ => (),
            }
        }
        if ruled_out {
            continue;
        }
        if !missing.is_empty() {
            waiting.push(json!({"option":name,"missing":missing}));
            continue;
        }
        let score = arr(o, "serves")?
            .iter()
            .filter(|v| {
                v.as_str()
                    .is_some_and(|v| has(&p["values"], v) || has(&p["obligations"], v))
            })
            .count();
        feasible.push((std::cmp::Reverse(score), name));
    }
    feasible.sort();
    let winners: Vec<_> = feasible
        .first()
        .map(|w| {
            feasible
                .iter()
                .take_while(|v| v.0 == w.0)
                .map(|v| v.1)
                .collect()
        })
        .unwrap_or_default();
    Ok(
        json!({"action":if winners.len()==1{Some(winners[0])}else{None},"feasible":winners,"waiting":waiting,"ruling_required":winners.len()!=1,"committed":false}),
    )
}
fn eval(line: &str) -> R {
    let x: V = serde_json::from_str(line).map_err(|e| e.to_string())?;
    match s(&x, "op")? {
        "engage" => engage(&x),
        "decide" => decide(&x),
        "witness_validate" => witness::validate(&x),
        "witness_document_validate" => witness::validate_document(&x),
        "witness_statement" => witness::prepare(&x),
        _ => procedures::run(&x),
    }
}
fn main() {
    for line in io::stdin().lock().lines().map_while(Result::ok) {
        let result = eval(&line).unwrap_or_else(|e| json!({"error":e,"status":"needs_evidence"}));
        println!("{result}");
    }
}
