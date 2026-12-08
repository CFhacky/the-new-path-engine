"""Read the GM's Markdown catalogs in place. No live-state or write side effects."""
import base64
import hashlib
import html
import json
import os
import re
import unicodedata
from pathlib import Path
from collections import Counter
from urllib.parse import urlsplit


def norm(value):
    s = unicodedata.normalize("NFKD", value.casefold().replace("’", "").replace("'", ""))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(x for x in s if not unicodedata.combining(x))))


def rows(path):
    heading = ""
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
        if line.startswith("|") and line.endswith("|"):
            yield heading, [s.strip() for s in line[1:-1].split("|")]


def skills(path):
    result = {}
    for _, cols in rows(path):
        if len(cols) != 6 or not re.fullmatch(r"`[a-z0-9-]+`", cols[0]):
            continue
        m = re.search(r"\[(?:Atlas|Vault)\]\(https://github\.com/([^/]+/[^/]+)/blob/([a-f0-9]{40})/([^()]+?)/SKILL\.md\)", cols[2])
        if m:
            name = cols[0][1:-1]
            if name in result:
                raise ValueError("Duplicate skill in preferred catalog: " + name)
            result[name] = m.groups()
    if not result:
        raise ValueError("No pinned skill entries in configured catalog")
    return result


def cached_skill(root, url):
    """The manifest maps the exact repository/revision/path to a Git object ID."""
    folder = Path(root)
    sha = json.loads((folder / "manifest.json").read_text(encoding="utf-8")).get(url)
    if sha is None:
        return None
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid pinned file manifest")
    raw = base64.b64decode((folder / (sha + ".b64")).read_text().strip(), validate=True)
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest()
    if actual != sha:
        raise ValueError("Cached skill file failed Git blob verification")
    return raw.decode("utf-8"), sha, hashlib.sha256(raw).hexdigest()


def adventures(path):
    out = {}
    for section, c in rows(path):
        if len(c) != 6 or c[2] not in {"Prepared","Continuation","Gated","Lead","Development","Check"}:
            continue
        urls = re.findall(r"\]\((https://[^) ]+)\)", c[5])
        if not urls or c[0] in out:
            raise ValueError("Missing source or duplicate adventure: " + c[0])
        out[c[0]] = dict(title=c[0], section=section, chronology=c[1], preparation=c[2], gate=c[3],
                         party=c[4], sources=urls)
    if not out:
        raise ValueError("No adventure entries in configured index")
    return out


def open_source(url, packets):
    from .gm_notion import page_text
    from .gm_tools import github_file, notion_call, ProviderError
    supplied = (packets or {}).get(url)
    if supplied is not None:
        if not isinstance(supplied, dict) or not isinstance(supplied.get("text"),str) or not supplied["text"].strip():
            return "", {"url":url,"method":"host","complete":False,"error":"No page text supplied"}
        body = supplied["text"]
        complete = supplied.get("complete") is True
        method = "host-supplied source read"
    else:
        try:
            p = urlsplit(url)
            if p.hostname == "app.notion.com" and re.fullmatch(r"/p/[a-fA-F0-9]{32}",p.path):
                _, _, blocks, complete = page_text(notion_call,p.path.rsplit("/",1)[-1])
                body = "\n".join(x["text"] for x in blocks)
                method = "Notion API"
            elif p.hostname == "github.com" and (m:=re.fullmatch(r"/([^/]+/[^/]+)/blob/([^/]+)/(.+)",p.path)):
                body, _, _ = github_file(*m.groups())
                method, complete = "GitHub file", True
            else:
                raise ValueError("Open this governing source with the connected host")
        except (ProviderError, ValueError, KeyError, OSError) as e:
            return "", {"url":url,"method":"unavailable","complete":False,"error":str(e)}
    return html.unescape(re.sub("<[^>]+>","",body)), {"url":url,"method":method,"complete":bool(body.strip() and complete),
             "sha256":hashlib.sha256(body.encode()).hexdigest(), "characters_read":len(body)}


def route(lane, location, clock, facts=None, source_reads=None, reviews=None):
    """Clock keys are domain, year, month, day, night. Every evaluation is a read-only preview."""
    path, profile = os.getenv("GM_TOOLS_ADVENTURE_INDEX"), os.getenv("GM_TOOLS_ROUTE_PROFILE")
    if not path or not profile:
        return {"status":"configuration_required","required":["GM_TOOLS_ADVENTURE_INDEX","GM_TOOLS_ROUTE_PROFILE"]}
    if not isinstance(lane,str) or not norm(lane) or not isinstance(location,str) or not norm(location) or not isinstance(clock,dict):
        raise ValueError("Supply lane, location and a clock object. Use {} if the clock is unknown.")
    if set(clock)-{"domain","year","month","day","night"} or any(type(v) is not int for k,v in clock.items() if k in ("year","day","night")) or any(not isinstance(v,str) for k,v in clock.items() if k in ("domain","month")):
        raise ValueError("Clock accepts domain/month text and numeric year/day/night")
    places, names = norm(location), norm(lane)
    names = {"arik north":"arik","arik baen":"arik","shivan waterdeep":"shivan","shivan baenund":"shivan"}.get(names,names)
    idx = adventures(path)
    rules = json.loads(Path(profile).read_text(encoding="utf-8-sig"))
    unknown, pending, results, read, unplaced = [],[],[],{},[]
    known = {k:v for k,v in (facts or {}).items() if type(v) is bool}
    if len(known) != len(facts or {}):
        raise ValueError("Use true or false for a preview fact; omit unknown facts")
    for title,row in idx.items():
        r = rules.get(title)
        if not r:
            unknown.append(title)
            continue
        if names not in [norm(x) for x in r["lanes"]] and "regional" not in r["lanes"]:
            continue
        if not r["places"]:
            unplaced.append({"title":title,"scope":row["chronology"],"source":row["sources"][0]})
            continue
        if not any(" "+norm(x)+" " in " "+places+" " for x in r["places"]):
            continue
        failed, missing = [], []
        for k, values in r.get("clock",{}).items():
            if k not in clock:
                missing.append("clock."+k)
            elif norm(str(clock[k])) not in {norm(str(x)) for x in values}:
                failed.append("clock."+k)
        url = row["sources"][0]
        if url not in read:
            read[url] = open_source(url,source_reads)
        body, receipt = read[url]
        proof = r.get("anchor","")
        text_matches = bool(proof and norm(proof) in norm(body))
        status, why = "uncertain", []
        if failed:
            status, why = "blocked", ["Different indexed clock"]
        elif row["preparation"] == "Development":
            status, why = "blocked", ["Index records unfinished development or an outstanding ruling"]
        elif not receipt["complete"]:
            why.append("Open the complete governing source")
        elif r.get("requires") and text_matches:
            for f, wanted in r["requires"].items():
                if f not in known:
                    missing.append(f)
                elif known[f] != wanted:
                    failed.append(f)
            status = "blocked" if failed else "uncertain" if missing else "available"
            why.append("Matched the indexed rule to its governing text")
        else:
            # A manual assessment must quote the opened primary and identify its state evidence.
            review = (reviews or {}).get(title,{})
            quote = review.get("quote","")
            if (review.get("source")==url and isinstance(quote,str) and len(norm(quote))>=20
                    and norm(quote) in norm(body) and review.get("state_evidence")
                    and review.get("status") in ("available","blocked","uncertain") and review.get("checked_all_gates") is True):
                status = review["status"] if not missing or review["status"]=="blocked" else "uncertain"
                why.append("GM assessment: "+str(review["state_evidence"]))
            else:
                why.append("Check the source gate against current state" if not proof else "Rule wording changed; review the source")
        item = dict(row,status=status,failed=failed,missing=missing,reasons=why,
                    source_receipt=receipt,skill=r["skill"],governing_excerpt=(proof if text_matches else body[:1200]))
        if receipt["complete"] and text_matches and not any(x.startswith("clock.") for x in failed+missing):
            if status == "available":
                item["stage"] = "Eligible to present in this preview"
            else:
                for stage in r.get("stages",[]):
                    if all(known.get(k) is v for k,v in stage["requires"].items()):
                        item["stage"] = stage["label"]
                        break
        results.append(item)
        if not receipt["complete"]:
            pending.append(url)
    return {"mode":"preview","writes":0,"index_entries":len(idx),"lane":lane,"location":location,"clock":clock,
            "matches":results,"counts":dict(Counter(x["status"] for x in results)),
            "unplaced_in_lane":unplaced,"unmapped_entries":unknown,"sources_to_open":sorted(set(pending)),
            "next_skills":list(dict.fromkeys(x["skill"] for x in results if x["status"]!="blocked"))}
