"""On-demand local GM tools. Rust decides. SQLite preserves explicit played events."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from contextlib import closing

ROOT = Path(__file__).resolve().parents[2]
PROCEDURES = {
    "first_contact": "Two groups can perceive each other or a new participant arrives.",
    "divination": "A player declares an information effect and its target or question.",
    "exposure": "Exposure, protection, or an in-world clock boundary changes.",
    "pursuit": "Someone flees and another party chooses to follow.",
    "planar_arrival": "A crossing is attempted or a local planar trait matters.",
    "unusual_action": "An intended action does not have a ready procedure.",
    "site_feature": "A specific trap or keyed feature is examined or acted upon.",
    "encounter_review": "Encounter circumstances change, or a played objective is resolved.",
    "item_conflict": "A perceived action could violate a specific item's recorded demand.",
    "local_market": "A buyer names goods, quantity and deadline, or accepts a service. Use facts.mode=settle_accepted_offer to check paid receipts against the accepted terms.",
    "item_work": "An item is examined, commissioned, or reviewed for completion.",
    "social_advancement": "A risky request or actual training commitment occurs.",
}
def scene_tool_index() -> dict:
    """List play triggers. Call only the matching procedure at its decision point."""
    examples=json.loads((ROOT/"examples/gm_tools/scene_procedures.json").read_text(encoding="utf-8"))
    return {"procedures": PROCEDURES, "synthetic_input_examples":examples,"person": {"engage_npc": "player singles out an NPC",
            "decide_npc": "request, new information or an independent need",
            "prepare_witness_statement": "before reading aloud or signing an evidentiary statement; pass the proposed wording and topics from this witness's journal",
            "remember_scene": "a played observation, transaction or resolved effect"}}

def text(v, name):
    if not isinstance(v, str) or not v.strip() or len(v)>2048:
        raise ValueError(f"Supply a nonempty {name} (up to 2048 characters)")
    return v
def tick(v):
    if type(v) is not int or not 0<=v<=1_000_000_000:
        raise ValueError("Use a nonnegative integer in-world tick up to one billion")
    return v
def dbpath():
    return Path(os.environ.get("GM_SCENE_JOURNAL", str(Path.home()/".new-path"/"gm-scene.sqlite3"))).expanduser()
def pack(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",",":"),allow_nan=False)
def rows(lane,subject,at):
    text(lane,"lane and clock"); text(subject,"subject");tick(at)
    p=dbpath()
    if not p.is_file(): return []
    with closing(sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro",uri=True,timeout=10)) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='event'").fetchone():
            return []  # A concurrent first writer may still be creating the table.
        return [json.loads(v[0]) for v in c.execute(
            "SELECT body FROM event WHERE lane=? AND subject=? AND at<=? ORDER BY at, rowid",(lane,subject,at))]
def engine(op, **data):
    binary=Path(os.environ.get("GM_SCENE_BIN",str(ROOT/"native"/"target"/"release"/("gm-scene.exe" if os.name=="nt" else "gm-scene"))))
    if not binary.is_file():
        raise ValueError("Build cargo build --release --locked --manifest-path native/Cargo.toml --bin gm-scene, or set GM_SCENE_BIN")
    p=subprocess.run([str(binary.resolve())],input=pack({"op":op,**data})+"\n",capture_output=True,text=True,encoding="utf-8",timeout=12)
    if p.returncode: raise ValueError("Rust scene evaluator exited unsuccessfully")
    return json.loads(p.stdout)

def area_pack(key):
    """Only operator-registered keys may read a local file or Notion page."""
    text(key,"area key")
    registry=os.environ.get("GM_SCENE_AREAS")
    if not registry:raise ValueError("No area registry configured. Supply area material or configure GM_SCENE_AREAS")
    registry=Path(registry).resolve()
    cfg=json.loads(registry.read_text(encoding="utf-8-sig")).get(key)
    if not isinstance(cfg,dict):raise ValueError("Unknown registered area")
    if set(cfg)=={"file"}:
        return json.loads((registry.parent/cfg["file"]).read_text(encoding="utf-8-sig"))
    if set(cfg)=={"notion_page"}:
        from .gm_evidence import notion_id
        from .gm_notion import page_text
        from .gm_tools import notion_call
        page_id=notion_id(cfg["notion_page"])
        if not page_id:raise ValueError("Invalid registered Notion area page")
        _,_,blocks,complete=page_text(notion_call,page_id)
        packs=[]
        for block in blocks:
            try: record=json.loads(block["text"])
            except ValueError:continue
            if isinstance(record,dict) and record.get("roles") and record.get("name"):
                packs.append(dict(record,source=block["url"]))
        if not complete or len(packs)!=1:raise ValueError("Notion area needs one complete structured area pack")
        return packs[0]
    raise ValueError("Register exactly one file or notion_page for the area")
def engage_npc(lane:str,subject:str,at:int,role:str="",area:dict|None=None,area_key:str|None=None)->dict:
    """Retrieve the named civilian or generate a stable provisional profile from area role pools."""
    history=rows(lane,subject,at)
    existing=next((r["profile"] for r in history if r["kind"]=="profile"),None)
    if existing is None and area_key:
        if area is not None:raise ValueError("Choose supplied area or a registered area key")
        area=area_pack(area_key)
    r=engine("engage",existing=existing,area=area or {},role=role,identity=pack([lane,subject]))
    if "error" not in r and existing is None:
        r["proposed_event"]={"kind":"profile","profile":r["profile"],"source":r["profile"]["source"]}
    return r
def decide_npc(lane:str,subject:str,at:int,ask:dict,area:dict|None=None,role:str="",area_key:str|None=None)->dict:
    """Call when a player engages an NPC with a request, including a novel one.

    For free speech use ask={kind: request, topic: the request}. When the result
    is consider_responses, use its private evidence to compose responses and call
    again in the same turn. The player only hears what their character perceives.
    """
    r=engage_npc(lane,subject,at,role,area,area_key)
    if "error" in r:return r
    return decide_engaged_npc(lane, subject, at, r["profile"], ask)


def decide_engaged_npc(lane, subject, at, profile, ask):
    """Evaluate a request using a profile already retrieved at this subject and cutoff."""
    return engine("decide", profile=profile, episodes=rows(lane, subject, at), at=at, ask=ask)
def run_gm_procedure(procedure:str,lane:str,subject:str,at:int,facts:dict)->dict:
    """Run a registered DMG procedure in GM-only preview, returning scoped observations where applicable."""
    if procedure not in PROCEDURES:raise ValueError("Unknown procedure. Use scene_tool_index")
    history=rows(lane,subject,at)
    source_facts, homunculus, respiratory = facts, None, None
    if procedure=="exposure" and {"elemental_homunculus", "respiratory"}.intersection(facts):
        from .. import exposure_gear
        if "elemental_homunculus" in facts:
            source_facts, homunculus = exposure_gear.homunculus_schedule(source_facts, at)
        if "respiratory" in facts:
            source_facts, respiratory = exposure_gear.schedule(source_facts, at)
    result=engine(procedure,at=at,facts=source_facts,episodes=history)
    if respiratory is not None:
        exposure_gear.apply_checks(result,facts["respiratory"],respiratory)
    if homunculus is not None and "error" not in result:
        result["elemental_homunculus"] = homunculus
    return {"procedure":procedure,"lane":lane,"subject":subject,"at":at,"source":facts.get("source"),**result}
def prepare_witness_statement(lane:str, subject:str, at:int, topics:list[str]|None=None, draft:str="", document_id:str|None=None)->dict:
    """Omit topics to discover the witness's known topics privately. Select topics to compose wording or check a pasted draft. Never signs or writes."""
    history=[e for e in rows(lane,subject,at) if e["kind"] in {"witness_evidence","witness_document"}]
    if topics is None:
        if draft.strip():raise ValueError("Select the topics to check before submitting a draft")
        return {"status":"choose_topics","audience":"gm","topic_ids":sorted({e["evidence"]["topic"]
                for e in history if e["kind"]=="witness_evidence" and e["evidence"]["observer"]==subject}),
                "document_ids":sorted({e["document"]["id"] for e in history if e["kind"]=="witness_document"}),
                "committed":False}
    return engine("witness_statement",subject=subject,at=at,topics=topics,draft=draft,document_id=document_id,
                  episodes=history)

FIELDS={
    "witness_evidence":"evidence",
    "witness_document":"document",
    "profile":"profile","observation":"actor domain basis voluntary costly helped observer",
    "belief":"fact value basis observer","invoice":"actor good amount due","payment":"actor good invoice",
    "effect":"key","feature_state":"feature state","discovery":"feature observer",
    "award":"key","item_outcome":"item wielder until outcome","identification":"item holder property",
}
def validate(e,subject,at,history):
    text(e.get("source"),"evidence source"); kind=e.get("kind")
    if kind not in FIELDS:raise ValueError("Unknown played event kind")
    field=FIELDS[kind].split()
    if set(e)!={"kind","source",*field}:raise ValueError(f"{kind} needs exactly {field} plus kind and source")
    if kind=="witness_document":
        check=engine("witness_document_validate",subject=subject,at=at,document=e["document"],
                     episodes=[r for r in history if r["kind"]=="witness_document"])
        if check.get("status")!="valid":raise ValueError(check.get("error","Invalid document history"))
        return
    if kind=="witness_evidence":
        check=engine("witness_validate",subject=subject,at=at,evidence=e["evidence"])
        if check.get("status")!="valid":raise ValueError(check.get("error","Invalid witness evidence"))
        return
    for k in field:
        v=e[k]
        if k in ("voluntary","costly","helped","value"):
            if type(v) is not bool:raise ValueError(f"{k} must be boolean")
        elif k in ("until","due","amount"):tick(v)
        elif k=="profile":
            if not isinstance(v,dict):raise ValueError("profile must be an object")
            for f in ("name","work","home","activity","source"):text(v.get(f),f)
            for f in ("contacts","beliefs","options","values","obligations"):
                if not isinstance(v.get(f),list):raise ValueError(f"Missing profile {f}")
            if not isinstance(v.get("limits"),dict):raise ValueError("Missing profile limits")
        else:text(v,k)
    if kind in ("observation","belief"):
        if e["observer"]!=subject:raise ValueError("Record only this subject's own observed or reported evidence")
        if e["basis"] not in ("firsthand","hearsay","inference"):raise ValueError("Unknown basis")
    if kind=="profile" and any(x["kind"]=="profile" for x in history):raise ValueError("Identity already established")
    if kind=="invoice" and (e["amount"]<=0 or e["due"]<at):raise ValueError("Invalid invoice amount or due tick")
    if kind=="payment":
        if not any(x["kind"]=="invoice" and x["event_id"]==e["invoice"] and x["actor"]==e["actor"] and x["good"]==e["good"] for x in history):raise ValueError("No matching invoice")
        if any(x["kind"]=="payment" and x["invoice"]==e["invoice"] for x in history):raise ValueError("Already paid")
    if kind=="feature_state" and e["state"] not in ("armed","spent","disabled"):raise ValueError("Unknown feature state")
    if kind=="item_outcome" and e["until"]<=at:raise ValueError("Outcome has expired")
    if kind in ("effect","award") and any(x["kind"]==kind and x["key"]==e["key"] for x in history):raise ValueError("Effect or award already recorded")
def remember_scene(lane:str,subject:str,at:int,event_id:str,event:dict,confirm:str|None=None)->dict:
    """Preview a played scene-memory write. Commit only its exact confirmation. Never updates Notion."""
    for v,k in ((lane,"lane and clock"),(subject,"subject"),(event_id,"stable played event ID")):text(v,k)
    tick(at)
    if not isinstance(event,dict) or "at" in event or "event_id" in event:raise ValueError("Invalid event payload")
    body=pack({**event,"event_id":event_id,"at":at})
    def evaluate(records):
        old=next((r for r in records if r["event_id"]==event_id),None)
        if old is not None:
            if pack(old)!=body:raise ValueError("Conflicting reuse of event ID")
            return {"status":"already_recorded","event_id":event_id}
        if any(x["at"]>at for x in records):raise ValueError("Later records exist. Review the chronology before appending")
        validate(event,subject,at,records)
        token=hashlib.sha256(pack([lane,subject,at,event_id,event,[x["event_id"] for x in records]]).encode()).hexdigest()
        return {"status":"preview","event_id":event_id,"confirmation":token}
    preview=evaluate(rows(lane,subject,1_000_000_000))
    if confirm is None or preview["status"]=="already_recorded":return preview
    if confirm!=preview["confirmation"]:raise ValueError("Stale or mismatched confirmation")
    p=dbpath();p.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(p,timeout=10)) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("CREATE TABLE IF NOT EXISTS event(lane TEXT, subject TEXT, at INTEGER, eid TEXT, body TEXT, PRIMARY KEY(lane,subject,eid))")
        records=[json.loads(r[0]) for r in c.execute("SELECT body FROM event WHERE lane=? AND subject=? ORDER BY at,rowid",(lane,subject))]
        check=evaluate(records)
        if check["status"]=="already_recorded":return check
        if confirm!=check["confirmation"]:raise ValueError("Scene changed since preview")
        c.execute("INSERT INTO event VALUES(?,?,?,?,?)",(lane,subject,at,event_id,body));c.commit()
    return {"status":"recorded","event_id":event_id,"lane":lane,"subject":subject,"at":at}
SCENE_TOOLS=(scene_tool_index,engage_npc,decide_npc,remember_scene,run_gm_procedure,prepare_witness_statement)
