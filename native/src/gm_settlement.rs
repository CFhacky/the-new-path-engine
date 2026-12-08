//! Preview a service receipt from an identified offer and played events. No state changes.
use super::{R, V};
use serde::Deserialize;
use serde_json::json;
use std::collections::BTreeSet;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Offer {
    id: String,
    source: String,
    at: u64,
    seller: String,
    service: String,
    currency: String,
    price: u64,
    commission: u64,
    rebate: u64,
    receipt_requires: Vec<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Acceptance {
    offer_id: String,
    buyer: String,
    source: String,
    at: u64,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Payment {
    offer_id: String,
    payer: String,
    payee: String,
    currency: String,
    amount: u64,
    source: String,
    at: u64,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Proof {
    term: String,
    source: String,
    at: u64,
    offer_id: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    mode: String,
    source: String,
    offer: Offer,
    acceptance: Acceptance,
    payment: Payment,
    proposed_receipt_conditions: Vec<String>,
    fulfilled: Vec<Proof>,
}
fn labels(xs: &[String]) -> Result<BTreeSet<&str>, String> {
    let set: BTreeSet<_> = xs.iter().map(String::as_str).collect();
    if set.len() != xs.len() || set.iter().any(|x| x.trim().is_empty() || *x != x.trim()) {
        return Err(
            "Condition IDs must be nonempty, distinct and have no surrounding whitespace".into(),
        );
    }
    Ok(set)
}
pub(super) fn preview(q: &V, now: i64) -> R {
    let x: Input = serde_json::from_value(q.clone()).map_err(|e| e.to_string())?;
    let (o, a, p) = (&x.offer, &x.acceptance, &x.payment);
    if x.mode != "settle_accepted_offer"
        || [
            &x.source,
            &o.id,
            &o.source,
            &o.seller,
            &o.service,
            &o.currency,
            &a.buyer,
            &a.source,
            &p.source,
        ]
        .iter()
        .any(|s| s.trim().is_empty())
    {
        return Err("Supply the service, parties, denomination, offer ID and sources".into());
    }
    if o.id != a.offer_id
        || o.id != p.offer_id
        || a.buyer != p.payer
        || o.seller != p.payee
        || o.currency != p.currency
    {
        return Err("Offer, acceptance and payment must refer to the same transaction, parties and currency".into());
    }
    let end = u64::try_from(now).map_err(|_| "Invalid scene time")?;
    if !(o.at <= a.at && a.at <= p.at && p.at <= end) {
        return Err("Offer, acceptance and payment must be in order and already played".into());
    }
    if o.price > 1_000_000_000
        || p.amount > 1_000_000_000
        || o.rebate > o.commission
        || o.commission > o.price
    {
        return Err("Amounts exceed supported limits or the seller's commission".into());
    }
    let terms = labels(&o.receipt_requires)?;
    let demands = labels(&x.proposed_receipt_conditions)?;
    let mut met = BTreeSet::new();
    for f in &x.fulfilled {
        if f.source.trim().is_empty()
            || f.offer_id != o.id
            || f.at < o.at
            || f.at > end
            || !terms.contains(f.term.as_str())
            || !met.insert(f.term.as_str())
        {
            return Err(
                "A fulfilled condition needs a unique agreed term and dated source for this offer"
                    .into(),
            );
        }
    }
    let missing: Vec<_> = terms.difference(&met).copied().collect();
    let excluded: Vec<_> = demands.difference(&terms).copied().collect();
    let exact = p.amount == o.price;
    let ready = exact && missing.is_empty();
    let receipt = ready.then(||json!({"offer_id":o.id,"buyer":a.buyer,"seller":o.seller,"service":o.service,"currency":o.currency,"gross_paid":p.amount,"agreed_rebate":o.rebate,"offer_source":o.source,"acceptance_source":a.source,"payment_source":p.source}));
    Ok(
        json!({"status":if !exact {"review_payment"} else if !missing.is_empty() {"await_agreed_condition"} else {"receipt_ready"},
        "missing_agreed_conditions":missing,"excluded_new_conditions":excluded,"receipt":receipt,
        "handed_over":null,"rebate_transferred":null,"goods_received":null,"committed":false}),
    )
}
