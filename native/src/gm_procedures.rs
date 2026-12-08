use super::*;
fn object<'a>(v: &'a V, k: &str) -> Result<&'a serde_json::Map<String, V>, String> {
    v[k].as_object().ok_or_else(|| format!("Supply object {k}"))
}
fn ids(v: &V, k: &str) -> Result<Vec<String>, String> {
    arr(v, k)?
        .iter()
        .map(|w| {
            w.as_str()
                .filter(|s| !s.is_empty())
                .map(str::to_owned)
                .ok_or_else(|| format!("Invalid ID in {k}"))
        })
        .collect()
}
pub(super) fn run(x: &V) -> R {
    let op = s(x, "op")?;
    let q = &x["facts"];
    let log = arr(x, "episodes")?;
    let now = n(x, "at")?;
    s(q, "source")?;
    let r = match op {
        "first_contact" => {
            let mut views = serde_json::Map::new();
            let mut roster = vec![];
            for a in arr(q, "observations")? {
                let viewer = s(a, "observer")?;
                let target = s(a, "target")?;
                let mut seen = vec![];
                let mut found = false;
                let mut identified = false;
                let mut aware = false;
                let mut checks = vec![];
                for c in arr(a, "cues")? {
                    let applicable = one(c, "resolution", &["blocked", "pending", "perceived"])?;
                    if applicable == "pending" {
                        checks.push(s(c, "check")?);
                        continue;
                    }
                    if applicable == "blocked" {
                        continue;
                    }
                    seen.push(s(c, "percept")?);
                    aware = true;
                    identified |= b(c, "identifies")?;
                    found |= b(c, "pinpoints")?;
                }
                let loc = if found { Some(s(a, "location")?) } else { None };
                let known = if identified {
                    Some(s(a, "perceived_identity")?)
                } else {
                    None
                };
                let entry = json!({"cues":seen,"identity":known,"location":loc});
                views
                    .entry(viewer)
                    .or_insert_with(|| json!([]))
                    .as_array_mut()
                    .unwrap()
                    .push(entry);
                roster.push(json!({"observer":viewer,"target":target,"aware":aware,"located":found,"pending_checks":checks}));
            }
            let mut opening = serde_json::Map::new();
            for a in &roster {
                let viewer = s(a, "observer")?;
                let prev = opening.get(viewer).and_then(V::as_str);
                let v = if a["aware"] == true || prev == Some("aware") {
                    "aware"
                } else if !arr(a, "pending_checks")?.is_empty() || prev == Some("pending check") {
                    "pending check"
                } else {
                    "unaware"
                };
                opening.insert(viewer.to_owned(), json!(v));
            }
            let mut eligible = vec![];
            let mut uncertain = vec![];
            let use_core = q["opening_rule"] == "dmg35_surprise";
            if use_core {
                for (id, level) in &opening {
                    if level == "aware" {
                        eligible.push(id)
                    } else if level == "pending check" {
                        uncertain.push(id)
                    }
                }
            }
            let surprise = if !use_core || opening.is_empty() || !uncertain.is_empty() {
                None
            } else {
                let count = eligible.len();
                Some(count > 0 && count < opening.len())
            };
            json!({"views":views,"roster":roster,"opening_awareness":opening,"surprise_round":surprise,"aware_eligible_if_surprise_round":eligible,"pending_observers":uncertain,"initiative":"apply governing combat sheet after pending checks","handoff":"scene roster"})
        }
        "divination" => {
            for k in ["ability", "question", "answer_source"] {
                s(q, k)?;
            }
            let range = one(q, "reach", &["yes", "no", "unknown"])?;
            let ward = one(q, "ward", &["blocks", "clear", "unknown"])?;
            let knows = one(q, "knowledge", &["knows", "does_not_know", "unknown"])?;
            let (reason, answer) = if range == "no" {
                ("outside effect", None)
            } else if ward == "blocks" {
                s(q, "ward_source")?;
                ("ward blocks", None)
            } else if range == "unknown" || ward == "unknown" {
                ("requires ruling", None)
            } else if knows == "does_not_know" {
                ("source does not know", None)
            } else if knows == "unknown" {
                ("source knowledge unverified", None)
            } else {
                ("supported answer", Some(s(q, "permitted_answer")?))
            };
            json!({"private_reason":reason,"player":{"answer":answer},"answer_source":q["answer_source"],"governing_ability":q["ability"]})
        }
        "exposure" => {
            let actor = s(q, "actor")?;
            let hazard = s(q, "hazard")?;
            let clock = s(q, "clock")?;
            let start = n(q, "start")?;
            let step = n(q, "interval")?;
            if step == 0 || start > now {
                return Err("Invalid start or interval".into());
            }
            let end = if q["end"].is_null() {
                now
            } else {
                n(q, "end")?.min(now)
            };
            if end < start {
                return Err("End precedes start".into());
            }
            let spans = arr(q, "protected")?;
            let mut protected = vec![];
            for z in spans {
                let from = n(z, "from")?;
                let to = n(z, "until")?;
                if to <= from {
                    return Err("Protection interval is empty".into());
                }
                protected.push((from, to));
            }
            if (end - start) / step > 10000 {
                return Err("Evaluate at most 10000 intervals per call".into());
            }
            let mut due = vec![];
            let mut t = start + step;
            while t <= end {
                let key = serde_json::to_string(&(actor, hazard, clock, start, t)).unwrap();
                if !protected.iter().any(|(a, b)| *a <= t && t < *b)
                    && !log.iter().any(|e| e["kind"] == "effect" && e["key"] == key)
                {
                    due.push(json!({"at":t,"key":key,"rule":s(q,"check")?}));
                }
                t += step;
            }
            json!({"due":due,"next_boundary":if q["end"].is_null()||q["end"].as_i64().is_some_and(|z|z>=t){Some(t)}else{None},"residual_effects":"resolve separately","rolls_made":0,"handoff":"resolve_rule then remember effect once"})
        }
        "pursuit" => {
            let f = b(q, "fleeing")?;
            let p = b(q, "pursuer_follows")?;
            if !f || !p {
                json!({"status":"inactive"})
            } else {
                let lead = n(q, "lead")?;
                let ticks = n(q, "elapsed")?;
                let fixed = b(q, "continuous_contact")?;
                if !fixed {
                    json!({"status":"search","last_known":s(q,"last_known")?,"possible_routes":ids(q,"routes")?,"fixed_location":null})
                } else {
                    let m = n(q, "fugitive_speed")? - n(q, "pursuer_speed")?;
                    let gap = (lead + m * ticks).max(0);
                    json!({"status":if gap==0{"interception opportunity"}else{"pursuit"},"gap":gap,"unit":s(q,"unit")?})
                }
            }
        }
        "planar_arrival" => {
            let mode = one(q, "crossing", &["voluntary", "forced", "already_present"])?;
            let permit = one(q, "entry", &["allowed", "denied", "unverified"])?;
            let forced = if mode == "forced" {
                one(
                    q,
                    "displacement_result",
                    &["passed", "blocked", "unverified"],
                )?
            } else {
                "passed"
            };
            let outcome = if mode == "already_present" {
                "present"
            } else if forced == "blocked" || permit == "denied" {
                "blocked"
            } else if permit == "unverified" || forced == "unverified" {
                "needs evidence"
            } else {
                "may enter"
            };
            let mut traits = serde_json::Map::new();
            for key in ids(q, "requested_traits")? {
                traits.insert(key.clone(), q["destination_traits"][&key].clone());
            }
            json!({"entry":outcome,"destination":s(q,"destination")?,"traits":traits,"apply_traits":matches!(outcome,"present"|"may enter"),"return_route":q["known_return"],"displacement_handoff":"use existing displacement result for forced transit"})
        }
        "unusual_action" => {
            let state = one(q, "feasibility", &["impossible", "certain", "uncertain"])?;
            let intention = s(q, "intent")?;
            let roll = if state == "uncertain" {
                Some(
                    json!({"rule":s(q,"rule")?,"difficulty_or_opponent":s(q,"difficulty")?,"cause":s(q,"uncertainty")?,"failure_cost":s(q,"failure_cost")?,"retry":s(q,"retry")?}),
                )
            } else {
                None
            };
            json!({"intent":intention,"feasibility":state,"check":roll,"rolls_made":0})
        }
        "site_feature" => {
            let key = s(q, "feature")?;
            let who = s(q, "observer")?;
            let event = one(
                q,
                "action",
                &[
                    "inspect", "discover", "bypass", "trigger", "disable", "reset",
                ],
            )?;
            let initial = one(q, "initial", &["armed", "spent", "disabled"])?;
            let state = log
                .iter()
                .rev()
                .find(|e| e["kind"] == "feature_state" && e["feature"] == key)
                .map(|e| s(e, "state"))
                .transpose()?
                .unwrap_or(initial);
            let known = log
                .iter()
                .any(|e| e["kind"] == "discovery" && e["feature"] == key && e["observer"] == who);
            let next = match (event, state) {
                ("trigger", "armed") if b(q, "trigger_met")? => {
                    if b(q, "auto_reset")? {
                        "armed"
                    } else {
                        "spent"
                    }
                }
                ("disable", "armed") if b(q, "successful")? => "disabled",
                ("reset", _) if b(q, "reset_performed")? => "armed",
                (_, _) => state,
            };
            if event == "bypass" && !b(q, "bypass_valid")? {
                return Err("Bypass unverified; evaluate actual trigger".into());
            }
            let discovered = event == "discover" && b(q, "successful")?;
            let mut changes = vec![];
            if next != state {
                changes.push(json!({"kind":"feature_state","feature":key,"state":next}));
            }
            if discovered && !known {
                changes.push(json!({"kind":"discovery","feature":key,"observer":who}));
            }
            let mut reachable = vec![];
            if event == "trigger" && state == "armed" && b(q, "trigger_met")? {
                for a in q["responders"].as_array().into_iter().flatten() {
                    if b(a, "received")? && n(a, "travel")? <= n(a, "elapsed")? {
                        reachable.push(s(a, "name")?);
                    }
                }
            }
            json!({"was":state,"now":next,"known_to_observer":known||discovered,"responders_in_reach":reachable,"proposed_events":changes})
        }
        "encounter_review" => {
            let stage = one(q, "stage", &["prep", "played"])?;
            let enemies = ids(q, "opposition")?;
            let party = ids(q, "participants")?;
            let objective = s(q, "objective")?;
            if stage == "prep" {
                let mut concerns = vec![];
                if party.len() == 1 {
                    concerns.push("single participant: loss of one action can decide the encounter")
                }
                if enemies.len() > party.len() {
                    concerns.push("opposing actors outnumber participants")
                }
                if q["depleted"] == true {
                    concerns.push("supplied resource state is depleted")
                }
                json!({"objective":objective,"opposition":enemies,"participants":party,"resource_pressure":s(q,"resources")?,"terrain":s(q,"terrain")?,"review":concerns,"award":null})
            } else {
                let overcome = b(q, "overcome")?;
                let mut proposals = vec![];
                if overcome {
                    for who in &party {
                        let key =
                            serde_json::to_string(&(s(q, "encounter")?, objective, who)).unwrap();
                        if !log.iter().any(|e| e["kind"] == "award" && e["key"] == key) {
                            proposals.push(json!({"key":key,"participant":who,"amount":n(&q["per_participant"],who)?}));
                        }
                    }
                }
                json!({"objective":objective,"recommended":proposals,"awarded":false,"handoff":"record_campaign_change after review"})
            }
        }
        "item_conflict" => {
            let id = s(q, "item")?;
            let act = s(q, "action")?;
            let perceived = b(q, "perceived")?;
            let trig = ids(q, "triggers")?;
            let prior = log.iter().rev().find(|e| {
                e["kind"] == "item_outcome"
                    && e["item"] == id
                    && e["wielder"] == q["wielder"]
                    && e["until"].as_i64().is_some_and(|v| v > now)
            });
            if let Some(e) = prior {
                json!({"status":"bound outcome","outcome":e["outcome"]})
            } else if !perceived || !trig.iter().any(|t| t == act) {
                json!({"status":"inactive"})
            } else {
                json!({"status":"contest due","wielder":s(q,"wielder")?,"wielder_test":s(q,"wielder_test")?,"item_test":s(q,"item_test")?,"duration_rule":s(q,"duration_rule")?,"handoff":"resolve_rule"})
            }
        }
        "local_market" if q["mode"] == "settle_accepted_offer" => super::settlement::preview(q, now)?,
        "local_market" if !q["mode"].is_null() => return Err("Unknown local_market mode".into()),
        "local_market" => {
            let qty = n(q, "quantity")?;
            let stock = n(q, "stock")?;
            let locked = n(q, "committed")?;
            if locked > stock {
                return Err("Commitments exceed inventory".into());
            }
            let price = n(q, "unit_price")?;
            let liquid = n(q, "buyer_funds")?;
            let supply = stock - locked;
            let deadline = n(q, "deadline")?;
            let mut leads = vec![];
            for l in arr(q, "suppliers")? {
                if n(l, "arrival")? <= deadline {
                    leads.push(json!({"who":s(l,"who")?,"quantity":n(l,"quantity")?,"source":s(l,"source")?}));
                }
            }
            json!({"available_now":supply.min(qty),"shortfall_now":(qty-supply).max(0),"leads_by_deadline":leads,"buyer_can_pay":liquid>=price*qty,"never_committed":true})
        }
        "item_work" => {
            let id = s(q, "item")?;
            match one(q, "action", &["examine", "commission"])? {
                "examine" => {
                    let holder = s(q, "holder")?;
                    let known: Vec<_> = log
                        .iter()
                        .filter(|e| {
                            e["kind"] == "identification"
                                && e["item"] == id
                                && e["holder"] == holder
                        })
                        .map(|e| &e["property"])
                        .collect();
                    json!({"player":{"clues":ids(q,"observed_clues")?,"identified":known},"private_properties":ids(q,"properties")?})
                }
                _ => {
                    let requirements = object(q, "prerequisites")?;
                    let waiting: Vec<_> = requirements
                        .iter()
                        .filter(|(_, v)| **v != true)
                        .map(|(k, _)| k)
                        .collect();
                    let maker = s(q, "maker")?;
                    let funded = b(q, "funded")?;
                    let elapsed = n(q, "worked")?;
                    let required = n(q, "required")?;
                    let finished = b(q, "completion_verified")?;
                    json!({"maker":maker,"cost":n(q,"cost")?,"waiting":waiting,"stage":if !waiting.is_empty(){"blocked"}else if !funded{"estimate"}else if elapsed<required||!finished{"funded order"}else{"verified complete"}})
                }
            }
        }
        "social_advancement" => match one(q, "action", &["social_request", "training"])? {
            "social_request" => {
                json!({"handoff":"decide_npc or npc_decision_brief","request":s(q,"request")?,"risk":s(q,"risk")?,"loyalties":ids(q,"loyalties")?,"attitude":s(q,"attitude")?,"leverage":s(q,"leverage")?})
            }
            _ => {
                let adopted = b(q, "training_adopted")?;
                if !adopted {
                    json!({"status":"no adopted training procedure","grant":false})
                } else {
                    let missing = object(q, "requirements")?
                        .iter()
                        .filter(|(_, v)| **v != true)
                        .map(|(k, _)| k)
                        .collect::<Vec<_>>();
                    json!({"status":if !missing.is_empty()||n(q,"spent")?<n(q,"required")?{"incomplete"}else{"eligible for review"},"teacher":s(q,"teacher")?,"missing":missing,"grant":false})
                }
            }
        },
        _ => return Err(format!("Unknown procedure {op}")),
    };
    Ok(r)
}
