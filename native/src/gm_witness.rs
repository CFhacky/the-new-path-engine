//! Limit a proposed statement to the signer’s selected, dated journal evidence.
use super::{arr, n, s, R, V};
use serde::Deserialize;
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Deserialize, PartialEq)]
#[serde(tag = "basis", rename_all = "snake_case", deny_unknown_fields)]
enum Fact {
    Count {
        quantity: u32,
        noun: String,
        descriptors: Vec<String>,
        occasion: String,
    },
    Observation {
        observed: String,
    },
    Report {
        attribution: String,
        content: String,
    },
}
#[derive(Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Record {
    observer: String,
    topic: String,
    occurred_at: u64,
    fact: Fact,
}
fn key(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 100
        && id
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_-.".contains(&c))
}
fn fragment(x: &str) -> bool {
    !x.is_empty()
        && x.len() <= 500
        && x.trim() == x
        && !x.chars().any(|c| c.is_control() || ".!?".contains(c))
}
fn parse(v: &V, who: &str, at: u64) -> Result<Record, String> {
    let r: Record = serde_json::from_value(v.clone()).map_err(|e| e.to_string())?;
    if !key(&r.topic) || r.observer != who || r.occurred_at > at {
        return Err("Evidence requires a topic ID, the actual observer, and an occurrence by the time they learned it".into());
    }
    let valid = match &r.fact {
        Fact::Count {
            quantity,
            noun,
            descriptors,
            occasion,
        } => {
            *quantity <= 1_000_000_000
                && fragment(noun)
                && fragment(occasion)
                && descriptors.len() <= 8
                && descriptors.iter().all(|d| fragment(d))
                && descriptors.iter().collect::<BTreeSet<_>>().len() == descriptors.len()
        }
        Fact::Observation { observed } => fragment(observed),
        Fact::Report {
            attribution,
            content,
        } => fragment(attribution) && fragment(content),
    };
    if !valid {
        return Err("Use bounded, single-clause evidence fragments without final punctuation; each count descriptor must be distinct".into());
    }
    Ok(r)
}
pub(super) fn validate(x: &V) -> R {
    parse(&x["evidence"], s(x, "subject")?, n(x, "at")? as u64)?;
    Ok(json!({"status":"valid"}))
}
fn number(v: u32) -> String {
    [
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve",
    ]
    .get(v as usize)
    .map(|x| x.to_string())
    .unwrap_or_else(|| v.to_string())
}
impl Fact {
    fn basis(&self) -> &'static str {
        match self {
            Self::Report { .. } => "attributed_report",
            _ => "firsthand",
        }
    }
    fn clauses(&self) -> Vec<String> {
        match self {
            Self::Count {
                quantity,
                noun,
                descriptors,
                occasion,
            } => {
                let mut out = vec![];
                let bare = format!("I counted {} {} {}.", number(*quantity), noun, occasion);
                if !descriptors.is_empty() {
                    out.push(format!(
                        "I counted {} {} {} {}.",
                        number(*quantity),
                        descriptors.join(" "),
                        noun,
                        occasion
                    ));
                }
                out.push(bare);
                out
            }
            Self::Observation { observed } => vec![format!("I observed {observed}.")],
            Self::Report {
                attribution,
                content,
            } => vec![format!("According to {attribution}, {content}.")],
        }
    }
}
fn norm(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}
#[derive(Deserialize)]
#[serde(tag = "step", rename_all = "snake_case", deny_unknown_fields)]
enum Change {
    Sign {
        wording: String,
    },
    Amend {
        previous_event_id: String,
        wording: String,
    },
    Deliver {
        previous_event_id: String,
        recipient: String,
    },
    Return {
        previous_event_id: String,
        from: String,
    },
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DocumentEvent {
    id: String,
    signer: String,
    change: Change,
}

fn apply_document(v: &V, who: &str, prior: &V) -> R {
    let d: DocumentEvent = serde_json::from_value(v.clone()).map_err(|e| e.to_string())?;
    if !key(&d.id) || d.signer != who {
        return Err("Invalid document ID or different signer".into());
    }
    let (before,wording,holder)=match d.change{
        Change::Sign{wording} if prior.is_null()=>(None,wording,who.to_owned()),
        Change::Amend{previous_event_id,wording} if prior["holder"]==who=>(Some(previous_event_id),wording,who.to_owned()),
        Change::Deliver{previous_event_id,recipient} if prior["holder"]==who && !recipient.trim().is_empty() && recipient.trim()==recipient && recipient!=who=>
            (Some(previous_event_id),s(prior,"wording")?.into(),recipient),
        Change::Return{previous_event_id,from} if from!=who && prior["holder"]==from=>(Some(previous_event_id),s(prior,"wording")?.into(),who.to_owned()),
        _=>return Err("Cannot perform that change: check the existing signature and who physically holds the document".into()),
    };
    if before.as_deref().is_some_and(|id| prior["event_id"] != id) {
        return Err("Document changed; refer to its latest event ID".into());
    }
    if wording.trim().is_empty() || wording.len() > 24_000 {
        return Err("Supply the exact bounded wording that was actually signed".into());
    }
    Ok(json!({"id":d.id,"signer":who,"wording":wording,"holder":holder}))
}
fn document_at(x: &V, who: &str, id: &str, now: u64) -> R {
    if !key(id) {
        return Err("Invalid document ID".into());
    }
    let mut state = V::Null;
    for row in arr(x, "episodes")?.iter().filter(|v| {
        v["kind"] == "witness_document"
            && v["document"]["id"] == id
            && v["document"]["signer"] == who
    }) {
        let at = n(row, "at")? as u64;
        if at > now {
            continue;
        }
        state = apply_document(&row["document"], who, &state)?;
        state["event_id"] = json!(s(row, "event_id")?);
        state["source"] = json!(s(row, "source")?);
        state["at"] = json!(at);
    }
    Ok(state)
}
pub(super) fn validate_document(x: &V) -> R {
    let who = s(x, "subject")?;
    let d = &x["document"];
    let prior = document_at(x, who, s(d, "id")?, n(x, "at")? as u64)?;
    apply_document(d, who, &prior)?;
    Ok(json!({"status":"valid"}))
}
pub(super) fn prepare(x: &V) -> R {
    let who = s(x, "subject")?;
    let now = n(x, "at")? as u64;
    let topics = arr(x, "topics")?;
    let mut seen = BTreeSet::new();
    let mut order = vec![];
    if topics.is_empty() || topics.len() > 64 {
        return Err("Select one to 64 occasion-specific topic IDs".into());
    }
    for t in topics {
        let id = t.as_str().filter(|id| key(id)).ok_or("Invalid topic ID")?;
        if !seen.insert(id) {
            return Err("Duplicate topic ID".into());
        }
        order.push(id);
    }
    let prior = match x.get("document_id").filter(|v| !v.is_null()) {
        Some(id) => {
            let prior = document_at(x, who, id.as_str().ok_or("Supply a document ID")?, now)?;
            if prior.is_null() {
                return Err(
                    "No signed document with this ID is recorded for this signer, lane and time"
                        .into(),
                );
            }
            prior
        }
        None => V::Null,
    };
    let supplied = x["draft"]
        .as_str()
        .ok_or("Supply the draft as plain text, or an empty string to compose one")?;
    let draft = if supplied.trim().is_empty() && !prior.is_null() {
        s(&prior, "wording")?
    } else {
        supplied
    };
    let changed = !prior.is_null() && !supplied.is_empty() && prior["wording"] != supplied;
    if draft.len() > 24_000 {
        return Err("Draft too long".into());
    }
    let mut grouped: BTreeMap<&str, Vec<(Record, V)>> = BTreeMap::new();
    for row in arr(x, "episodes")?
        .iter()
        .filter(|v| v["kind"] == "witness_evidence")
    {
        let e = &row["evidence"];
        let Some(topic) = e["topic"].as_str() else {
            continue;
        };
        if !seen.contains(topic) || e["observer"] != who {
            continue;
        }
        let at = n(row, "at")? as u64;
        if at > now {
            continue;
        }
        let rec = parse(e, who, at)?;
        let proof = json!({"event_id":s(row,"event_id")?,"source":s(row,"source")?,"learned_at":at,"occurred_at":rec.occurred_at,"basis":rec.fact.basis()});
        grouped.entry(topic).or_default().push((rec, proof));
    }
    let mut allowed = BTreeSet::new();
    let mut words = vec![];
    let mut trace = vec![];
    let mut missing = vec![];
    let mut contested = vec![];
    for topic in order {
        let Some(records) = grouped.get(topic) else {
            missing.push(topic);
            continue;
        };
        let proofs: Vec<_> = records.iter().map(|r| &r.1).collect();
        if records.iter().any(|(r, _)| r != &records[0].0) {
            contested.push(json!({"topic":topic,"sources":proofs}));
            continue;
        }
        let clauses = records[0].0.fact.clauses();
        words.push(clauses[0].clone());
        trace.push(json!({"topic":topic,"clause":clauses[0],"sources":proofs}));
        for clause in clauses {
            allowed.insert(norm(&clause));
        }
    }
    let mut rejected = vec![];
    for sentence in draft
        .split_inclusive(['.', '!', '?'])
        .map(norm)
        .filter(|s| !s.is_empty())
    {
        if !allowed.contains(&sentence) {
            rejected.push(sentence);
        }
    }
    let status = if !rejected.is_empty() {
        "revise_draft"
    } else if !missing.is_empty() || !contested.is_empty() {
        "evidence_incomplete"
    } else if changed {
        "amendment_required"
    } else if draft.trim().is_empty() {
        "wording_prepared"
    } else {
        "draft_supported"
    };
    Ok(
        json!({"status":status,"source_backed_wording":words.join(" "),"clauses":trace,"unverified_wording":rejected,"missing_topics":missing,
        "conflicting_topics":contested,"existing_document":prior,"proposed_change_to_signed_wording":changed,
        "signature_recorded":false,"handover_recorded":false,"committed":false}),
    )
}
