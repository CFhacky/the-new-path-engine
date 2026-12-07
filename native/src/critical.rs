use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Critical {
    version: u8,
    scope: String,
    location: String,
    severity: i64,
    packet: u64,
    max_hp: u64,
    no_brain: bool,
}
pub fn resolve(line: &str) -> Result<Value, String> {
    let x: Critical = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if x.version != 1 || !matches!(x.scope.as_str(), "simulation" | "replay") {
        return Err("unsupported protocol or scope".into());
    }
    let loc = x.location.as_str();
    let threshold = x.max_hp.div_ceil(2);
    let packet = x.packet;
    let result = if x.severity >= 7 {
        json!({"effect":"lethal","note":"Lethal — instant severe consequence (unchanged)"})
    } else if x.severity < 5 {
        json!({"effect":"wound","note":"no Critical result"})
    } else if loc == "Head" && x.no_brain {
        json!({"effect":"none","note":"No Brain — head result treated as face, no effect"})
    } else if matches!(loc, "Head" | "Neck" | "Torso") {
        json!({"effect":"incapacitated","note":format!("Critical {} — loses next own turn; no active defenses until it ends",loc.to_lowercase())})
    } else {
        let note=match loc{
 "Leg"=>"crippled leg — half speed; no run, charge or withdraw; a flier cannot launch from the ground",
 "Arm/Weapon Hand"=>"crippled arm/claw/wing — no attacks or parries with it; anything held in it is dropped",
 _=>return Err("unknown location".into())};
        if packet >= threshold {
            json!({"effect":"crippled","limb":loc,"threshold":threshold,"note":format!("packet {packet} >= half max HP {threshold}: {note}")})
        } else {
            json!({"effect":"wound","limb":loc,"threshold":threshold,"note":format!("limb Critical, packet {packet} < half max HP {threshold}: wound only, no lost turn, no cripple")})
        }
    };
    Ok(json!({"result":result}))
}
