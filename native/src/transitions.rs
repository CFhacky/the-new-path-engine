use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    version: u8,
    scope: String,
    transition: Value,
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
enum Transition {
    WarbladePreparation {
        fighter: u32,
        warblade: u8,
        history: Vec<crate::warblade::Acquisition>,
        readied: Vec<String>,
        limit: usize,
    },
    CommitAbility {
        turns: u64,
        cooldown: u64,
        prepared: bool,
        pools: Vec<[u64; 2]>,
    },
    AbilityAvailability {
        spent: bool,
        cooldown_until: i64,
        turns: i64,
        pools: Vec<[i64; 2]>,
        reactions: i64,
        required_reactions: Option<i64>,
    },
    PowerAttack {
        amount: u32,
        category: Option<String>,
    },
    Damage {
        hp: i64,
        amount: u64,
    },
    NonlethalCondition {
        hp: i64,
        nonlethal: u64,
    },
    InjuryPacket {
        hp: i64,
        nonlethal: u64,
        lethal_damage: u64,
        nonlethal_damage: u64,
    },
    DisarmContest {
        attacks: [i32; 2],
        grips: [String; 2],
        size_difference: i32,
        accuracy: [i32; 2],
        improved: bool,
        locked: bool,
        faces: [u8; 2],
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
    AttackRoll {
        raw: i64,
        modifier: i64,
        ac: i64,
        threat_range: i64,
        critical_immune: bool,
        natural: bool,
    },
    D20Check {
        raw: i64,
        total: i64,
        target: i64,
        natural: bool,
    },
    TypedDamage {
        raw: i64,
        resistance: i64,
        immune: bool,
    },
    ArmorDamage {
        raw: i64,
        dr: i64,
        ignores_armor: bool,
        multiplier: i64,
    },
    LocationArmour {
        points: Value,
        table: Option<String>,
        roll: Option<i64>,
        pen: i64,
        primitive_weapon: bool,
        primitive_armour: bool,
    },
    ActionWindow {
        window: String,
        free: bool,
        own_turn: bool,
        swift: bool,
        swift_debt: bool,
        reactions: i64,
    },
    SpendWindow {
        window: String,
        free: bool,
        own_turn: bool,
        swift: bool,
        swift_debt: bool,
        reactions: i64,
    },
    PayAction {
        action: String,
        staggered: bool,
        moved: bool,
        spent_main: bool,
    },
    Expire {
        at: String,
        turns: i64,
        mods: Vec<(String, i64)>,
    },
    ModExpiry {
        turns: i64,
        duration: i64,
        until: String,
        own_turn: bool,
    },
    TurnUpkeep {
        turns: i64,
        swift_debt: bool,
        pools: Vec<(i64, i64, String, i64)>,
    },
    RoundUpkeep {
        reactions: i64,
        opportunity_max: i64,
        hp: i64,
        max_hp: i64,
        recovery: i64,
        pools: Vec<(i64, i64, String)>,
    },
    SaveOutcome {
        saved: bool,
        half: bool,
        evasion_window: bool,
        evasion: bool,
        improved: bool,
    },
    Halve {
        value: i64,
        halve: bool,
    },
    Heal {
        hp: i64,
        max_hp: i64,
        value: i64,
        pool: Option<i64>,
    },
    Restore {
        left: i64,
        max: i64,
        value: i64,
    },
    WindowChoices {
        window: String,
        entries: Vec<(String, Option<String>)>,
        chosen: Option<String>,
    },
    HurtSplit {
        choices: Vec<(String, bool)>,
    },
}

/// Windows answered with the creature's reaction (one per round, as Temple+'s
/// attack-of-opportunity count); the last one borrows the next swift action.
fn is_reaction(window: &str) -> bool {
    matches!(window, "before" | "miss" | "hurt" | "save" | "pre_save" | "targeted")
}

/// A d20 test against a target. With natural limits a natural 20 always
/// succeeds and a natural 1 always fails (as Temple+'s attack `isMiss`).
fn d20_success(raw: i64, total: i64, target: i64, natural: bool) -> bool {
    if natural {
        raw == 20 || (raw != 1 && total >= target)
    } else {
        total >= target
    }
}

pub fn resolve(line: &str) -> Result<Value, String> {
    let req: Request = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if req.version != 1 || !matches!(req.scope.as_str(), "simulation" | "replay") {
        return Err("unsupported protocol or scope".into());
    }
    Ok(json!({"result": apply(req.transition)?}))
}

/// One transition, tagged by `op`. The JSON protocol above and the kernel's
/// own turn (`turn.rs`) both answer through here.
pub fn apply(transition: Value) -> Result<Value, String> {
    let transition: Transition = serde_json::from_value(transition).map_err(|e| e.to_string())?;
    let value = match transition {
        Transition::WarbladePreparation {
            fighter,
            warblade,
            history,
            readied,
            limit,
        } => crate::warblade::prepare(fighter, warblade, history, readied, limit)?,
        Transition::CommitAbility {
            turns,
            cooldown,
            prepared,
            pools,
        } => {
            let balances = pools
                .into_iter()
                .map(|[balance, cost]| balance.checked_sub(cost).ok_or("insufficient resources"))
                .collect::<Result<Vec<_>, _>>()?;
            let expiry = if cooldown == 0 {
                None
            } else {
                Some(
                    turns
                        .checked_add(cooldown)
                        .and_then(|v| v.checked_add(1))
                        .ok_or("cooldown overflow")?,
                )
            };
            json!([balances, prepared, expiry])
        }
        Transition::AbilityAvailability {
            spent,
            cooldown_until,
            turns,
            pools,
            reactions,
            required_reactions,
        } => {
            let rejection = if spent || cooldown_until > turns {
                Some("spent or cooling down")
            } else if pools.iter().any(|[balance, cost]| balance < cost) {
                Some("insufficient resources")
            } else if required_reactions.is_some_and(|needed| reactions < needed) {
                Some("recovery reaction cost")
            } else {
                None
            };
            json!(rejection)
        }
        Transition::PowerAttack { amount, category } => {
            let factor = match category.as_deref().unwrap_or("") {
                "light" => 0,
                "unarmed" | "natural" | "one_hand" => 1,
                "two_hand" => 2,
                _ => return Err("Power Attack needs an explicit melee category".into()),
            };
            json!([amount, u64::from(amount) * factor])
        }
        Transition::Damage { hp, amount } => {
            json!(hp.checked_sub_unsigned(amount).ok_or("hp overflow")?)
        }
        Transition::NonlethalCondition { hp, nonlethal } => {
            if hp <= 0 || nonlethal == 0 || nonlethal < hp as u64 {
                Value::Null
            } else if nonlethal == hp as u64 {
                json!("staggered")
            } else {
                json!("unconscious")
            }
        }
        Transition::InjuryPacket {
            hp,
            nonlethal,
            lethal_damage,
            nonlethal_damage,
        } => json!([
            hp.checked_sub_unsigned(lethal_damage)
                .ok_or("hp overflow")?,
            nonlethal
                .checked_add(nonlethal_damage)
                .ok_or("nonlethal overflow")?
        ]),
        Transition::DisarmContest {
            attacks,
            grips,
            size_difference,
            accuracy,
            improved,
            locked,
            faces,
        } => {
            if !faces.iter().all(|face| (1..=20).contains(face)) {
                return Err("invalid disarm die".into());
            }
            let mut bonuses = [0_i64; 2];
            for i in 0..2 {
                let size = i64::from(size_difference) * if i == 0 { 1 } else { -1 };
                let grip = match grips[i].as_str() {
                    "light" => -4,
                    "one_hand" => 0,
                    "two_hand" => 4,
                    _ => return Err("invalid weapon grip".into()),
                };
                bonuses[i] =
                    i64::from(attacks[i]) + i64::from(accuracy[i]) + grip + 4 * size.max(0);
            }
            bonuses[0] += if improved { 4 } else { 0 };
            bonuses[1] += if locked { 10 } else { 0 };
            json!([
                bonuses,
                bonuses[0] + i64::from(faces[0]) > bonuses[1] + i64::from(faces[1])
            ])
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
        Transition::AttackRoll {
            raw,
            modifier,
            ac,
            threat_range,
            critical_immune,
            natural,
        } => {
            let total = raw.checked_add(modifier).ok_or("attack overflow")?;
            json!({
                "total": total,
                "hit": d20_success(raw, total, ac, natural),
                "threatened": !critical_immune && raw >= threat_range,
            })
        }
        Transition::D20Check {
            raw,
            total,
            target,
            natural,
        } => json!(d20_success(raw, total, target, natural)),
        Transition::TypedDamage {
            raw,
            resistance,
            immune,
        } => {
            if raw < 0 || resistance < 0 {
                return Err("invalid typed damage".into());
            }
            json!(if immune { 0 } else { (raw - resistance).max(0) })
        }
        Transition::ArmorDamage {
            raw,
            dr,
            ignores_armor,
            multiplier,
        } => {
            if dr < 0 || multiplier < 1 {
                return Err("invalid armor damage".into());
            }
            let (applied, after) = if ignores_armor {
                (0, raw)
            } else {
                (dr.min(raw), (raw - dr).max(0))
            };
            let total = after.checked_mul(multiplier).ok_or("damage overflow")?;
            json!({"dr_applied": applied, "after_dr": after, "final": total})
        }
        Transition::LocationArmour {
            points,
            table,
            roll,
            pen,
            primitive_weapon,
            primitive_armour,
        } => location_armour(&points, table.as_deref(), roll, pen, primitive_weapon, primitive_armour)?,
        Transition::ActionWindow {
            window,
            free,
            own_turn,
            swift,
            swift_debt,
            reactions,
        } => {
            let blocker = if window == "swift" && !swift {
                Some("swift unavailable")
            } else if is_reaction(&window) && !free {
                if swift_debt && reactions == 1 {
                    Some("swift debt")
                } else if reactions <= 0 {
                    Some("no reactions")
                } else if own_turn && reactions == 1 && !swift {
                    Some("own swift spent")
                } else {
                    None
                }
            } else {
                None
            };
            json!(blocker)
        }
        Transition::SpendWindow {
            window,
            free,
            own_turn,
            swift,
            swift_debt,
            reactions,
        } => {
            let (mut swift, mut debt, mut left) = (swift, swift_debt, reactions);
            if window == "swift" {
                swift = false;
            }
            if is_reaction(&window) && !free {
                if left <= 0 {
                    return Err("no reactions".into());
                }
                left -= 1;
                if left == 0 {
                    if own_turn {
                        swift = false;
                    } else {
                        debt = true;
                    }
                }
            }
            json!([swift, debt, left])
        }
        Transition::PayAction {
            action,
            staggered,
            moved,
            spent_main,
        } => {
            // A move action can be paid with the main (standard) action, as
            // Temple+'s turn status converts a standard into a move.
            if staggered {
                if moved || spent_main {
                    return Err("staggered: equipment action unavailable".into());
                }
                json!([true, true])
            } else if action == "main" {
                if spent_main {
                    return Err("main already spent".into());
                }
                json!([moved, true])
            } else if action != "move" {
                return Err("unsupported transition action".into());
            } else if !moved {
                json!([true, spent_main])
            } else if !spent_main {
                json!([moved, true])
            } else {
                return Err("transition actions unavailable".into());
            }
        }
        Transition::Expire { at, turns, mods } => json!(mods
            .iter()
            .map(|(until, expiry)| *until != at || *expiry > turns)
            .collect::<Vec<_>>()),
        Transition::ModExpiry {
            turns,
            duration,
            until,
            own_turn,
        } => json!(turns + duration - i64::from(until == "end" && own_turn)),
        Transition::TurnUpkeep {
            turns,
            swift_debt,
            pools,
        } => {
            let balances: Vec<i64> = pools
                .iter()
                .map(|(left, max, reset, regen)| {
                    if reset == "turn" {
                        *max
                    } else {
                        (*max).min(left + regen)
                    }
                })
                .collect();
            json!({"turns": turns + 1, "swift": !swift_debt, "swift_debt": false, "pools": balances})
        }
        Transition::RoundUpkeep {
            reactions,
            opportunity_max,
            hp,
            max_hp,
            recovery,
            pools,
        } => {
            let restored = if recovery > 0 && hp < max_hp {
                recovery.min(max_hp - hp)
            } else {
                0
            };
            let balances: Vec<i64> = pools
                .iter()
                .map(|(left, max, reset)| if reset == "round" { *max } else { *left })
                .collect();
            json!({"reactions": reactions, "opportunity_left": opportunity_max,
                   "restored": restored, "pools": balances})
        }
        Transition::SaveOutcome {
            saved,
            half,
            evasion_window,
            evasion,
            improved,
        } => json!(if saved && !half {
            "negated"
        } else if evasion_window && saved && (improved || evasion) {
            "evaded"
        } else if saved || (evasion_window && improved) {
            "half"
        } else {
            "full"
        }),
        Transition::Halve { value, halve } => {
            json!(if halve { value.div_euclid(2) } else { value })
        }
        Transition::Heal {
            hp,
            max_hp,
            value,
            pool,
        } => {
            let (value, pool) = match pool {
                Some(left) => {
                    let used = value.min(max_hp - hp).min(left);
                    (used, Some(left - used))
                }
                None => (value, None),
            };
            json!([max_hp.min(hp + value), pool])
        }
        Transition::Restore { left, max, value } => json!(max.min(left + value)),
        Transition::WindowChoices {
            window,
            entries,
            chosen,
        } => {
            let mut legal = Vec::new();
            let mut rejected = serde_json::Map::new();
            for (name, reason) in entries {
                match reason {
                    None => legal.push(name),
                    Some(reason) => {
                        rejected.insert(name, json!(reason));
                    }
                }
            }
            let error = chosen.filter(|c| !legal.contains(c)).map(|c| {
                let reason = rejected
                    .get(&c)
                    .and_then(|r| r.as_str())
                    .unwrap_or("unavailable")
                    .to_string();
                format!("illegal {window} action {c} ({reason})")
            });
            json!({"legal": legal, "rejected": rejected, "error": error})
        }
        Transition::HurtSplit { choices } => {
            let primary = choices.iter().find(|(_, extra)| !extra).map(|(n, _)| n.clone());
            let additional: Vec<String> = choices
                .into_iter()
                .filter(|(_, extra)| *extra)
                .map(|(n, _)| n)
                .collect();
            json!([primary, additional])
        }
    };
    Ok(value)
}

/// fused_round.HIT_LOCATION_TABLES: (location, highest d100 roll).
fn hit_location_table(table: &str) -> Option<&'static [(&'static str, i64)]> {
    match table {
        "40k" => Some(&[("head", 10), ("arms", 30), ("body", 70), ("legs", 100)]),
        "wfrp" => Some(&[("head", 15), ("arms", 55), ("body", 80), ("legs", 100)]),
        _ => None,
    }
}

/// fused_round.location_armour: the Armour Points standing against one hit
/// (location roll, Primitive doubling or halving, then Penetration).
fn location_armour(
    points: &Value,
    table: Option<&str>,
    roll: Option<i64>,
    pen: i64,
    primitive_weapon: bool,
    primitive_armour: bool,
) -> Result<Value, String> {
    if pen < 0 {
        return Err("invalid penetration".into());
    }
    let int = |v: &Value| v.as_i64().filter(|n| *n >= 0 && (v.is_i64() || v.is_u64()));
    let (location, mut ap, reference) = match points {
        Value::Object(map) => {
            let rows = table.and_then(hit_location_table).ok_or("invalid location armour")?;
            let names = ["head", "arms", "body", "legs"];
            if map.len() != names.len() || !names.iter().all(|k| map.contains_key(*k)) {
                return Err("invalid location armour".into());
            }
            let roll = roll.filter(|r| (1..=100).contains(r)).ok_or("invalid hit location roll")?;
            let name = rows.iter().find(|(_, top)| roll <= *top).map(|(n, _)| *n).unwrap_or("legs");
            let ap = int(&map[name]).ok_or("invalid armour points")?;
            let reference = int(&map["body"]).ok_or("invalid armour points")?;
            (json!(name), ap, reference)
        }
        other => {
            if roll.is_some() {
                return Err("uniform armour takes no location roll".into());
            }
            let ap = int(other).ok_or("invalid armour points")?;
            (Value::Null, ap, ap)
        }
    };
    if primitive_weapon && !primitive_armour {
        ap *= 2;
    } else if primitive_armour && !primitive_weapon {
        ap = (ap + 1) / 2;
    }
    Ok(json!({"location": location, "points": (ap - pen).max(0), "reference": reference}))
}
