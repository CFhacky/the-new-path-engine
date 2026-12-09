mod critical;
mod pyrandom;
pub mod start;
mod transitions;
pub mod turn;
mod warblade;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, HashSet},
    io::{self, BufRead},
};
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct State {
    order: Vec<String>,
    pending: Vec<String>,
    round: u64,
    ready: BTreeMap<String, String>,
    opened: bool,
}
#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Begin,
    Finish { ready: Option<String> },
    Interrupt { actor: String, event: String },
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    version: u8,
    scope: String,
    state: State,
    action: Op,
}
fn run(line: &str) -> Result<Value, String> {
    let Request {
        version,
        scope,
        mut state,
        action,
    } = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if version != 1 || !matches!(scope.as_str(), "simulation" | "replay") {
        return Err("unsupported protocol or scope".into());
    }
    let result = schedule(&mut state, action)?;
    Ok(json!({"state":state,"result":result}))
}
/// One scheduler transition, for the kernel turn: the timeline state and the
/// operation as JSON, the next state and the result back.
pub fn clock(state: &Value, action: Value) -> Result<(Value, Value), String> {
    let mut s: State = serde_json::from_value(state.clone()).map_err(|e| e.to_string())?;
    let action: Op = serde_json::from_value(action).map_err(|e| e.to_string())?;
    let result = schedule(&mut s, action)?;
    Ok((serde_json::to_value(&s).map_err(|e| e.to_string())?, result))
}
fn schedule(s: &mut State, action: Op) -> Result<Value, String> {
    let unique = |v: &Vec<String>| v.iter().collect::<HashSet<_>>().len() == v.len();
    if !unique(&s.order)
        || !unique(&s.pending)
        || s.pending.iter().any(|x| !s.order.contains(x))
        || s.ready
            .iter()
            .any(|(x, t)| !s.order.contains(x) || t.is_empty())
    {
        return Err("invalid checkpoint".into());
    }
    let current = s.pending.first().ok_or("empty queue")?.clone();
    let result = match action {
        Op::Begin if !s.opened => {
            s.ready.remove(&current);
            s.opened = true;
            json!(current)
        }
        Op::Finish { ready } if s.opened => {
            if let Some(t) = ready {
                if t.is_empty() {
                    return Err("empty trigger".into());
                }
                s.ready.insert(current, t);
            }
            s.pending.remove(0);
            s.opened = false;
            if s.pending.is_empty() {
                s.round = s.round.checked_add(1).ok_or("round overflow")?;
                s.pending = s.order.clone()
            }
            Value::Null
        }
        Op::Interrupt { actor, event }
            if s.opened && actor != current && s.ready.get(&actor) == Some(&event) =>
        {
            s.ready.remove(&actor);
            s.order.retain(|x| x != &actor);
            let i = s
                .order
                .iter()
                .position(|x| x == &current)
                .ok_or("missing actor")?;
            s.order.insert(i, actor.clone());
            s.pending.retain(|x| x != &actor);
            json!({"actor":actor,"before":current,"event":event,"ordinary":false})
        }
        _ => return Err("illegal turn transition".into()),
    };
    Ok(result)
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Tape {
    version: u8,
    scope: String,
    cursor: u64,
    length: u64,
    face: Option<(u64, u64)>,
    requested: Option<u64>,
}
fn dispatch(line: &str, v: Value) -> Result<Value, String> {
    if v.get("transition").is_some() {
        return transitions::resolve(line);
    }
    if v.get("turn").is_some() {
        return turn::resolve(v);
    }
    if v.get("run").is_some() {
        return turn::run_to_winner(v);
    }
    if v.get("location").is_some() {
        return critical::resolve(line);
    }
    if v.get("cursor").is_none() {
        return run(line);
    }
    let t: Tape = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if t.version != 1 || !matches!(t.scope.as_str(), "simulation" | "replay") {
        return Err("unsupported protocol or scope".into());
    }
    match (t.requested, t.face) {
        (None, None) if t.cursor == t.length => Ok(json!({"cursor":t.cursor,"value":null})),
        (Some(n), Some((s, f))) if t.cursor < t.length && n == s && f > 0 && f <= s => {
            Ok(json!({"cursor":t.cursor+1,"value":f}))
        }
        // Same messages as the Python reference tape (kernel_bridge._tape).
        (None, _) => Err(format!("unused dice at {}", t.cursor)),
        (Some(_), _) if t.cursor >= t.length => {
            Err(format!("retained dice exhausted at {}", t.cursor))
        }
        (Some(n), face) => Err(format!(
            "retained die mismatch at {} requested d{}, found {}",
            t.cursor,
            n,
            match face {
                Some((s, f)) => format!("[{}, {}]", s, f),
                None => "None".to_string(),
            }
        )),
    }
}
fn reply(line: &str) -> String {
    let v: Value = match serde_json::from_str(line) {
        Ok(v) => v,
        Err(e) => return json!({"error": e.to_string()}).to_string(),
    };
    // Encounter creation writes its own reply: the state keeps the
    // reference's mapping order, which a serde_json map would sort.
    if v.get("start").is_some() {
        if let Some(text) = start::request(line) {
            return text;
        }
    }
    let text = dispatch(line, v)
        .unwrap_or_else(|error| json!({"error":error}))
        .to_string();
    // turn::INFINITE is an event's infinite distance: Python's json writes
    // and reads float("inf") as the bare word.
    if text.contains(turn::INFINITE) {
        return text.replace(&format!("\"{}\"", turn::INFINITE), "Infinity");
    }
    text
}
/// The kernel's request loop (the `new-path-kernel` executable).
pub fn serve() -> io::Result<()> {
    for line in io::stdin().lock().lines() {
        println!("{}", reply(&line?))
    }
    Ok(())
}
