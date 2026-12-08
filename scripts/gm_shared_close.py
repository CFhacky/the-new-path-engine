"""Prepare a targeted Notion edit. A receipt becomes final only after a host read-back."""
import base64
import json
import re
import zlib
from .gm_close import milestone, reconcile_session_close, same_review


def state(text):
    lines = [s.strip() for s in text.splitlines()]
    cursors = [s for s in lines if re.fullmatch(r"U2 CLOSE CURSOR [0-9]{6}", s)]
    if len(cursors) != 1:
        raise ValueError("Read the complete shared register with exactly one cursor")
    seq = int(cursors[0][-6:])
    pieces, native = {}, {}
    for s in lines:
        m = re.fullmatch(r"U2J ([0-9]{6}) (.+)",s)
        if m:
            n = int(m[1])
            if n in native:
                raise ValueError("Duplicate native close number")
            req = json.loads(m[2])
            if req.get("played") is not True or req.get("reviewed") is not True or req.get("universe") != "Universe 2":
                raise ValueError("Native close lacks played U2 review")
            first = req.get("source_first_line",1)
            if type(first) is not int or not 1 <= first <= 1000000:
                raise ValueError("Invalid original source line")
            query = {k:req[k] for k in ("session","heading","source","master_markdown","claims","changes","rolls","played","reviewed","universe") if k in req}
            query["master_markdown"] = "\n"*(first-1)+query["master_markdown"]
            if re.search(r"\b(?:prep|preparation|unplayed|hypothetical|rehearsal)\b",query["heading"],re.I) or not any(
                    x.strip() for x in req["master_markdown"].splitlines()[1:]):
                raise ValueError("Native register entry is empty or identifies unplayed material")
            result = reconcile_session_close(**query,save=False)
            if result["status"] != "preview" or not result["record"]["fingerprint"]:
                raise ValueError("Native close needs source or receipt reconciliation")
            version = req.get("clock_metadata_version", 0)
            if type(version) is not int or version not in {0, 1}:
                raise ValueError("Unsupported native session clock metadata version")
            if version == 0:
                # Old native inputs are reconstructed on read. Keep their issued index.
                result["record"].pop("session_clock", None)
            native[n] = [result["session"],result["record"]]
        m = re.fullmatch(r"U2R ([0-9]{6}) ([0-9]{4}) ([A-Za-z0-9+/=]+)", s)
        if m:
            key = int(m[1]),int(m[2])
            if key in pieces:
                raise ValueError("Duplicate receipt fragment")
            pieces[key] = m[3]
    keys = {n for n,_ in pieces}
    if keys & native.keys() or keys | native.keys() != set(range(1,seq+1)):
        raise ValueError("Register has missing or unexpected receipts")
    out = []
    for n in range(1,seq+1):
        if n in native:
            out.append(native[n])
            continue
        parts = [pieces[n,k] for k in range(sum(i==n for i,j in pieces))]
        out.append(json.loads(zlib.decompress(base64.b64decode("".join(parts),validate=True))))
    sessions, sections, fingerprints, effects = set(), set(), set(), set()
    for key,r in out:
        section = (r["source"],r["heading"])
        if key in sessions or section in sections or r["fingerprint"] in fingerprints or effects.intersection(r["effect_ids"]):
            raise ValueError("Conflicting receipts in shared register; reconcile before counting")
        sessions.add(key)
        sections.add(section)
        fingerprints.add(r["fingerprint"])
        effects.update(r["effect_ids"])
    return cursors[0], out


def plan(url, before, key, record):
    if before is None:
        return {"status":"read_shared_register","url":url,"session":key,"writes":0}
    cursor, rows = state(before)
    for i,(other,prior) in enumerate(rows,1):
        if key==other and same_review(prior, record):
            ans = {"status":"already_closed","ordinal":i,"session":key,"url":url,"writes":0}
            if not i%5:
                ans.update(milestone_id=f"U2-window-{i//5}",milestone_markdown=milestone(i//5,rows[i-5:i]))
            return ans
        if (key==other or record["fingerprint"]==prior["fingerprint"]
                or (record["source"],record["heading"])==(prior["source"],prior["heading"])
                or set(record["effect_ids"]) & set(prior["effect_ids"])):
            return {"status":"conflict","session":key,"existing_session":other,"url":url,"writes":0}
    n = len(rows)+1
    data = base64.b64encode(zlib.compress(json.dumps([key,record],ensure_ascii=False,
                             sort_keys=True,separators=(",",":")).encode())).decode()
    chunks = [data[i:i+900] for i in range(0,len(data),900)]
    body = [f"### Played close {n} — {key}", f"Source section • {record['source']} • {record['heading']}"]
    body.append("Session excerpts for the GM")
    summary = milestone(0,[(key,record)]).splitlines()[2:]
    body.append("\n".join("> "+line for line in summary))
    body.extend(f"U2R {n:06} {i:04} {part}" for i,part in enumerate(chunks))
    answer = {"status":"shared_edit_ready","session":key,"ordinal":n,"url":url,"writes":0,
              "until_next_milestone":5-n%5,"milestone_id":None}
    if not n%5:
        md = milestone(n//5,(rows+[(key,record)])[-5:])
        answer.update(milestone_id=f"U2-window-{n//5}",milestone_markdown=md)
        body.append("## Five-session milestone "+str(n//5))
        body.append("\n".join("> "+line for line in md.splitlines()))
    body.append(f"U2 CLOSE CURSOR {n:06}")
    answer["content_update"]={"old_str":cursor,"new_str":"\n\n".join(body)}
    answer["confirm"]="Apply this exact update once. Fetch and repeat to verify already_closed. Re-read on contention."
    return answer
