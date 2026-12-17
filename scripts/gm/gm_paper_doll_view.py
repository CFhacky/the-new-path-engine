"""Render a paper-doll receipt as an offline, read-only character view."""

from html import escape


STYLES = """
:root{color-scheme:light;--ink:#202b2a;--muted:#52615b;--paper:#f7f7f0;--accent:#28594b;--line:#d7ddd1}
*{box-sizing:border-box}body{margin:0;background:#e9ede5;color:var(--ink);font:1rem/1.5 system-ui,sans-serif}
main{max-width:75rem;margin:0 auto;padding:clamp(1rem,4vw,3rem)}
h1,h2,h3,p{margin:0}h1{font:clamp(2rem,5vw,3.25rem)/1.1 Georgia,serif}
h2{font-size:1.35rem;margin-bottom:.7rem}h3{font-size:.95rem;margin-bottom:.4rem}
header p{color:var(--muted);margin-top:.65rem}section{margin-top:1.4rem}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:1rem;padding:1.15rem}
.equipment{display:grid;grid-template-columns:1fr minmax(7rem,13rem) 1fr;gap:1rem;align-items:center}
.worn,.uncertain{display:grid;gap:.55rem}.card{border:1px solid var(--line);border-left:3px solid var(--accent);padding:.6rem .75rem;border-radius:.5rem;background:#fff}
.uncertain .card{border-left-color:#8a6245}.card small{display:block;color:var(--muted)}.figure{width:100%;max-width:9rem;margin:auto;text-align:center;color:var(--muted)}
.figure .head{width:33%;height:2.5rem;margin:0 auto .35rem;border-radius:50%;background:#c3d3c5}
.figure .body{height:5rem;background:#a7c0ad;border-radius:28% 28% 38% 38% / 20% 20% 15% 15%;margin:auto;width:59%}
.figure .arms{height:4rem;margin:-4.4rem auto .4rem;width:88%;border-left:.7rem solid #a7c0ad;border-right:.7rem solid #a7c0ad;border-radius:18%;transform:perspective(16rem) rotateX(15deg)}
.figure .legs{height:4.3rem;width:49%;margin:.25rem auto .5rem;background:linear-gradient(90deg,#a7c0ad 44%,transparent 44%,transparent 56%,#a7c0ad 56%);border-radius:0 0 .55rem .55rem}
.meters{display:flex;flex-wrap:wrap;gap:.45rem .7rem;margin-bottom:.75rem}.meter{border:1px solid var(--line);border-radius:.5rem;padding:.35rem .6rem}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left}th,td{padding:.45rem;border-bottom:1px solid var(--line);vertical-align:top}
ul{padding-left:1.2rem;margin:.25rem 0 0}a{color:#135848;text-underline-offset:.15em}details{margin-top:1rem}code{overflow-wrap:anywhere}
@media(max-width:620px){.equipment{grid-template-columns:1fr 1fr}.figure{display:none}}
@media(max-width:410px){.equipment{grid-template-columns:1fr}}
"""


def _label(value):
    return escape(str(value).replace("_", " ")) if value is not None else "Unknown"


def _item(item):
    state = _label(item["state"])
    slot = _label(item["slot"]) if item.get("slot") else "Slot unverified"
    layer = f" · {_label(item['layer'])}" if item.get("layer") else ""
    condition = " · inactive" if item.get("durability") == 0 else ""
    return (f'<div class="card"><strong>{_label(item["name"])}</strong>'
            f'<small>{slot}{layer} · {state}{condition}</small></div>')


def _table(headers, rows):
    head = "".join(f'<th scope="col">{label}</th>' for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{_label(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _protection(protection):
    if not protection:
        return ""
    values = []
    if "ac_35e" in protection:
        values.append(("3.5e AC", protection["ac_35e"]))
    if protection.get("intrinsic_dr") is not None:
        values.append(("Intrinsic GURPS DR", protection["intrinsic_dr"]))
    values.extend((f"DR · {region}", amount) for region, amount in protection["localized_dr"].items())
    metrics = "".join(f'<span class="meter">{_label(key)} <strong>{_label(value)}</strong></span>'
                      for key, value in values)
    return f'<div class="meters">{metrics}</div>' if metrics else ""


def render_paper_doll(result):
    """Display the already-validated projection. The view never changes state."""
    context = result["context"]
    worn = "".join(_item(item) for item in result["items"] if item["applies"])
    other = "".join(_item(item) for item in result["items"] if not item["applies"])
    effects = [(row["system"], row["target"], row["type"], row.get("region"), row["amount"])
               for row in result["typed_effects"]]
    comparison = result.get("comparison")
    compare = ""
    if comparison is not None:
        changes = [(d["system"], d["target"], d["type"], d.get("region"), d["before"], d["after"])
                   for d in comparison["effect_deltas"]]
        metrics = _protection(comparison["protection"])
        delta = (_table(("System", "Effect", "Type", "Region", "Current", "Preview"), changes)
                 if changes else "<p>No supported contribution changes.</p>")
        compare = f'<section class="panel"><h2>Loadout preview</h2>{metrics}{delta}</section>'
    source_rows = "".join(
        f'<li><a href="{escape(ref["url"], quote=True)}">{_label(key)}</a> · {_label(ref["locator"])}</li>'
        if ref["url"].startswith("https://") else f'<li>{_label(key)} · {_label(ref["locator"])}</li>'
        for key, ref in result["sources"].items()
    )
    questions = "".join(f"<li>{_label(reason)}</li>" for reason in result["unknowns"])
    unresolved = f'<section class="panel"><h2>Unresolved</h2><ul>{questions}</ul></section>' if questions else ""
    condition_rows = "".join(f'<li>{_label(item.get("name") or item.get("id"))} · {_label(item.get("state"))}</li>'
                             for item in result.get("conditions", []))
    conditions = (f'<section class="panel"><h2>Conditions</h2><ul>{condition_rows}</ul></section>'
                  if condition_rows else "")
    active_form = result.get("active_form")
    form = f" · {_label(active_form.get('name') or active_form.get('id'))}" if isinstance(active_form, dict) else ""
    totals = (_table(("System", "Effect", "Type", "Region", "Contribution"), effects)
              if effects else "<p>No active equipment contributions are established.</p>")
    worn = worn or "<p>No active equipment recorded.</p>"
    other = other or "<p>No carried or inactive items recorded.</p>"
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Campaign Paper Doll</title>
<style>{STYLES}</style></head><body><main>
<header><h1>Campaign Paper Doll</h1><p>{_label(result["actor"])}{form} · {_label(context["universe"])} ·
{_label(context["lane"])} · {_label(context["id"])} · {_label(result["mode"])} · read-only</p></header>
<section class="panel"><h2>Equipment</h2><div class="equipment">
<div class="worn"><h3>Active</h3>{worn}</div>
<div class="figure" aria-hidden="true"><div class="head"></div><div class="body"></div><div class="arms"></div><div class="legs"></div></div>
<div class="uncertain"><h3>Carried, assigned or inactive</h3>{other}</div></div></section>
{conditions}<section class="panel"><h2>Mechanical effects</h2>{_protection(result["protection"])}{totals}</section>
{compare}{unresolved}<details><summary>Sources and receipt</summary><ul>{source_rows}</ul>
<p>SHA-256 <code>{_label(result.get("receipt_sha256"))}</code></p></details></main></body></html>'''
