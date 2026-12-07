use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    version: u8,
    scope: String,
    transition: Transition,
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
enum Transition {
    Damage {
        hp: i64,
        amount: u64,
    },
    Cripple {
        limbs: Vec<String>,
        location: String,
    },
    Select {
        dodge: i32,
        primary: Option<i32>,
        spare: Option<i32>,
        prior: u32,
        repeat: i32,
        spare_repeat: i32,
    },
    Gate {
        confirmed: bool,
        suppressed: bool,
        all_out: bool,
    },
    Apply {
        completed: u64,
        active: bool,
    },
    Finish {
        completed: u64,
        active: bool,
        expiry: Option<u64>,
        suppressed: bool,
    },
    Location {
        face: u8,
        no_head: bool,
        no_neck: bool,
    },
    Target {
        rating: i64,
        penalty: i64,
        threats: i64,
    },
    Contest {
        target: i64,
        total: u8,
        halve: bool,
        limits: bool,
    },
}

pub fn resolve(line: &str) -> Result<Value, String> {
    let req: Request = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if req.version != 1 || !matches!(req.scope.as_str(), "simulation" | "replay") {
        return Err("unsupported protocol or scope".into());
    }
    let value = match req.transition {
        Transition::Damage { hp, amount } => {
            json!(hp.checked_sub_unsigned(amount).ok_or("hp overflow")?)
        }
        Transition::Cripple {
            mut limbs,
            location,
        } => {
            if !matches!(location.as_str(), "Leg" | "Arm/Weapon Hand") {
                return Err("unknown limb".into());
            }
            if !limbs.contains(&location) {
                limbs.push(location);
            }
            json!(limbs)
        }
        Transition::Gate {
            confirmed,
            suppressed,
            all_out,
        } => json!(if confirmed {
            "critical"
        } else if suppressed {
            "suppressed"
        } else if all_out {
            "all_out"
        } else {
            "roll"
        }),
        Transition::Select {
            dodge,
            primary,
            spare,
            prior,
            repeat,
            spare_repeat,
        } => {
            let adjusted =
                |base: i32, penalty: i32| i64::from(base) - i64::from(prior) * i64::from(penalty);
            let best = primary
                .map(|v| adjusted(v, repeat))
                .max(spare.map(|v| adjusted(v, spare_repeat)));
            let parry = best.is_some_and(|v| v > i64::from(dodge));
            json!([
                if parry { "Parry" } else { "Dodge" },
                best,
                i64::from(dodge).max(best.unwrap_or(i64::from(dodge))),
                u64::from(prior) + u64::from(parry)
            ])
        }
        Transition::Apply { completed, active } => json!(completed
            .checked_add(if active { 2 } else { 1 })
            .ok_or("turn overflow")?),
        Transition::Finish {
            completed,
            active,
            expiry,
            suppressed,
        } => {
            if !active {
                return Err("no own turn active".into());
            }
            let completed = completed.checked_add(1).ok_or("turn overflow")?;
            let expired = expiry.is_some_and(|n| completed >= n);
            json!([
                completed,
                suppressed && !expired,
                expiry.filter(|_| !expired)
            ])
        }
        Transition::Location {
            face,
            no_head,
            no_neck,
        } => match face {
            1..=2 if no_head => Value::Null,
            3..=4 if no_neck => Value::Null,
            1..=2 => json!("Head"),
            3..=4 => json!("Neck"),
            5..=6 => json!("Torso"),
            7..=8 => json!("Arm/Weapon Hand"),
            9..=10 => json!("Leg"),
            _ => return Err("invalid location face".into()),
        },
        Transition::Target {
            rating,
            penalty,
            threats,
        } => {
            let n = rating
                .checked_sub(penalty)
                .and_then(|n| n.checked_sub(threats.min(3)))
                .ok_or("rating overflow")?;
            json!(n.max(0))
        }
        Transition::Contest {
            target,
            total,
            halve,
            limits,
        } => {
            if !(3..=18).contains(&total) || target < 0 {
                return Err("invalid defense contest".into());
            }
            let target = if halve {
                target / 2 + target % 2
            } else {
                target
            };
            let success = i64::from(total) <= target;
            json!([
                target,
                if limits {
                    total <= 4 || (total < 17 && success)
                } else {
                    success
                }
            ])
        }
    };
    Ok(json!({"result":value}))
}
