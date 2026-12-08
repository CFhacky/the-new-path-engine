"""Offline cross-GM handoff. Run from the repository root after building gm-scene:
python -m unittest discover -s tests -p test_gm_campaign_handoff.py -v

Each worker is a new Python process. Campaign mechanics, scene SQLite, recorder SQLite,
shared-close planning and skill selection are real. Only GitHub file reads, Notion page
operations and the host's shared-register edit are local fixtures. No model is invoked.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import gm_close, gm_planning, gm_recorder, gm_rules, gm_scene, gm_shared_close, gm_tools

SOURCE = "8c332752-f0ae-4655-a69c-4f367d9cc680"
SHEET = "03a19fb9-dd0a-4579-9713-a4389dc8f71e"
LOG = "fbf8e8ae-140a-471f-a466-38620e176a11"
SUBJECT = dict(lane="U2/fixture/Arik/days", subject="Slate Ford chandler")
FACT = "The clerk left a parcel at the landing"
R = "fixture-survey-05"
E = "fixture-seal-05"
TAG = "[[CHAR:Oren]]"
REGISTER = "https://example.test/fixture-register"


def data(path):
    return json.loads(path.read_text(encoding="utf-8"))


def put(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def page(key, **props):
    return dict(id=key, url=f"https://example.test/{key}", properties=props,
                last_edited_time="2000-01-01T00:00:00Z")


class Pages:
    """Persistent provider boundary. Simulate one lost reply after a successful PATCH."""
    def __init__(self, root):
        self.file = root / "provider.json"

    def __call__(self, path, body=None, *, method=None):
        state = data(self.file)
        if path.endswith("/query"):
            return dict(results=[state["log"]] if state["log"] else [], has_more=False, next_cursor=None)
        if path == "/pages" and body:
            summary = body["properties"]["Summary"]["rich_text"][0]["text"]["content"]
            state["log"] = page(LOG, Summary={"type":"rich_text","rich_text":[{"type":"text","plain_text":summary}]})
            state["creates"] += 1
            put(self.file, state)
            return state["log"]
        if path == f"/pages/{SOURCE}" and method is None:
            return page(SOURCE)
        assert path == f"/pages/{SHEET}", path
        if method == "PATCH":
            state["seals"] = body["properties"]["Seals"]["number"]
            state["patches"] += 1
            put(self.file, state)
            if state["patches"] == 1:
                raise gm_tools.ProviderError("fixture: reply lost after sealed entry was saved")
        return page(SHEET, Seals={"type":"number","number":state["seals"]})


def index_and_ground(root):
    url = "https://app.notion.com/p/" + SOURCE.replace("-", "")
    (root/"hooks.md").write_text(f"| Ferry trial | Day 5 | Gated | Needs a ferry | Arik | [Source]({url}) |", encoding="utf-8")
    put(root/"profile.json", {"Ferry trial":{"lanes":["Arik"],"places":["High Quay"],
        "clock":{"day":[5]},"requires":{"permit":True},"anchor":"A permit is required","skill":"world-texture-engine"}})
    def github(repo, revision, path):
        body = f"Fixture content for {path}\n"
        raw = body.encode()
        return (body, hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest(), hashlib.sha256(raw).hexdigest())
    with patch.object(gm_tools, "github_file", side_effect=github):
        route = gm_planning.check_adventure_branch(lane="Arik", location="Slate Ford", clock={"day":5}, source_reads={})
    assert route["matches"] == [] and route["sources_to_open"] == [], route
    skill = route["skills_opened"]["world-texture-engine"]
    _, revision, directory = gm_tools.SKILLS["world-texture-engine"]
    assert skill["complete"] and skill["revision"] == revision
    assert {f["path"] for f in skill["files"]} == {directory+"/"+p for p in
        ("SKILL.md","references/social-texture.md","references/travel-communication.md")}
    assert all(f["content"] == f"Fixture content for {f['path']}\n" for f in skill["files"])


def remember(at, event_id, event):
    req = SUBJECT | dict(at=at, event_id=event_id, event=event)
    preview = gm_scene.remember_scene(**req)
    return gm_scene.remember_scene(**req, confirm=preview["confirmation"])


def choice(at):
    def option(action, *, evidence=False, conflict=False):
        return dict(action=action, serves=["keep promises"] if evidence or conflict else [],
                    requires=[{"fact":FACT,"value":True,"basis":"hearsay"}] if evidence else [],
                    conflicts=["ferry order"] if conflict else [], cost="none")
    choices = [option("repeat the clerk's report with attribution", evidence=True),
               option("keep working and say I cannot identify the parcel"),
               option("leave the promised ferry delivery to search", conflict=True)]
    result = gm_scene.decide_npc(**SUBJECT, at=at, ask=dict(kind="request",topic="Where is the parcel?",responses=choices))
    assert result["assessed"][2]["conflicting_obligations"] == ["ferry order"] and not result["committed"]
    return result["action"]


DEVELOPMENTS = [
    ("Character", f"{TAG} trained as a register clerk."),
    ("Faction", "[[FACTION:Ferry Guild]] elected the landing clerk."),
    ("Infrastructure", "[[SITE:Slate Ford]] reopened its register office."),
    ("Character", f"{TAG} took the evening watch at the landing."),
]


def section(n, roll=None):
    h = f"[[SESSION:U2-{n:03}:Fixture]]"
    future = f"An inspection of shed {n} is planned."
    if n == 5:
        outcome = "passed" if roll["result"]["success"] else "failed"
        area, excerpt = "Character", f"{TAG} spent one survey seal and {outcome} the survey check."
    else:
        area, excerpt = DEVELOPMENTS[n-1]
    md = f"# {h}\n**Day:** {n}, Fixture Month\n## {area}\n- {excerpt}\n## Future plans\n- {future}\n"
    return h, future, area, excerpt, md


def close_req(root, n, handoff=None):
    h, future, area, excerpt, _ = section(n, handoff["roll"] if handoff else None)
    claims = [dict(excerpt=future, area="Infrastructure", status="plan"),
              dict(excerpt=excerpt, area=area, status="confirmed")]
    args = {}
    if n == 5:
        roll, event = handoff["roll"], handoff["event"]
        claims[1].update(kind="RESOURCE", effect_id=E, amount=-1, roll_id=R, success=roll["result"]["success"])
        args.update(changes=[dict(session="S005",receipt=handoff["receipt"],effects=event["effects"])],
                    rolls=[dict(id=R,receipt=roll)])
    return dict(session=f"S{n:03}", heading=h, source="Fixture master.md", played=True, reviewed=True,
                save=True, register_url=REGISTER, claims=claims, **args)


def apply_close(root, req):
    path = root/"register.md"
    before = path.read_text(encoding="utf-8")
    result = gm_close.reconcile_session_close(**req, shared_register=before)
    assert result["status"] == "shared_edit_ready", result
    edit = result["content_update"]
    assert before.count(edit["old_str"]) == 1
    path.write_text(before.replace(edit["old_str"],edit["new_str"]), encoding="utf-8")
    return result


def start(root):
    put(root/"provider.json",dict(seals=4,patches=0,creates=0,log=None))
    (root/"register.md").write_text("U2 CLOSE CURSOR 000000", encoding="utf-8")
    index_and_ground(root)
    master = root/"Fixture master.md"
    master.write_text("".join(section(n)[4] for n in range(1,5)), encoding="utf-8")
    for n in range(1,5):
        assert apply_close(root, close_req(root,n))["milestone_id"] is None
    area = data(ROOT/"examples/gm_tools/wharf_area.json")
    profile = gm_scene.engage_npc(**SUBJECT, at=0, role="chandler", area=area)["proposed_event"]
    assert remember(0,"first-meeting",profile)["status"] == "recorded"
    assert choice(0) == "keep working and say I cannot identify the parcel"
    assert remember(1,"clerk-note",dict(kind="belief",observer=SUBJECT["subject"],basis="hearsay",fact=FACT,
                                        value=True,source="the clerk's signed note"))["status"] == "recorded"
    pages = Pages(root)
    roll = gm_rules.resolve_rule(pages,"check_gurps",dict(actor="Oren",label="Surveying",skill=13,
        modifiers={"unstable footing":-1}),{"Oren":SHEET},costs=[dict(actor="Oren",resource="Seals",amount=1,source=SOURCE)])
    assert roll["status"] == "resolved", roll
    dice = [die["result"] for die in roll["dice"]]
    assert len(dice) == 3 and all(d["sides"] == 6 and 1 <= d["result"] <= 6 for d in roll["dice"])
    assert roll["result"]["rolls"] == dice and roll["result"]["roll_3d6"] == sum(dice)
    assert roll["result"]["effective_skill"] == 12 and roll["result"]["success"] == (sum(dice) <= 12)
    cost, balance = roll["costs_proposed"][0], data(pages.file)["seals"]
    event = dict(event_id="fixture-survey-event",universe="Universe 2",arc="Arik",lane=SUBJECT["lane"],
                 session="S005",in_world_date="Day 5",source=SOURCE,summary="Oren attempted the survey.",played=True,
                 effects=[dict(effect_id=E,kind="RESOURCE",description="Surveying consumes one seal",page_id=SHEET,
                               property=cost["resource"],before=balance,after=balance-cost["amount"])])
    preview = gm_recorder.record_campaign_change(pages,event)
    assert preview["status"] == "preview", preview
    with master.open("a",encoding="utf-8") as stream:
        stream.write(section(5,roll)[4])
    put(root/"handoff.json",dict(roll=roll,event=event,confirm=preview["confirmation"],
                                 master_sha256=hashlib.sha256(master.read_bytes()).hexdigest()))
    partial = gm_recorder.record_campaign_change(pages,event,preview["confirmation"])
    assert partial["status"] == "incomplete" and data(pages.file)["patches"] == 1, partial


def recover(root):
    handoff = data(root/"handoff.json")
    assert choice(1) == "repeat the clerk's report with attribution"
    assert choice(0) == "keep working and say I cannot identify the parcel"
    pages = Pages(root)
    receipt = gm_recorder.record_campaign_change(pages,handoff["event"],handoff["confirm"])
    assert receipt["status"] == "recorded", receipt
    handoff["receipt"] = receipt
    put(root/"handoff.json",handoff)
    req = close_req(root,5,handoff)
    bad = dict(req,rolls=[])
    blocked = gm_close.reconcile_session_close(**bad,shared_register=(root/"register.md").read_text(encoding="utf-8"))
    assert blocked["status"] == "needs_review" and any("dice receipt" in f for f in blocked["findings"]), blocked
    result = apply_close(root,req)
    assert result["milestone_id"] == "U2-window-1"
    (root/"milestone.md").write_text(result["milestone_markdown"],encoding="utf-8")


def retry(root):
    handoff = data(root/"handoff.json")
    pages = Pages(root)
    assert gm_recorder.record_campaign_change(pages,handoff["event"],handoff["confirm"])["status"] == "already_recorded"
    backing = data(pages.file)
    assert (backing["seals"],backing["patches"],backing["creates"]) == (3,1,1)
    raw = (root/"register.md").read_text(encoding="utf-8")
    assert raw.count("## Five-session milestone ") == 1 and len(gm_shared_close.state(raw)[1]) == 5
    for n in range(1,6):
        req = close_req(root,n,handoff)
        got = gm_close.reconcile_session_close(**req, shared_register=raw)
        assert got["status"] == "already_closed" and got["ordinal"] == n and "content_update" not in got, got
    md = (root/"milestone.md").read_text(encoding="utf-8")
    assert got["milestone_markdown"] == md and got["milestone_id"] == "U2-window-1"
    for n, entry in enumerate(md.split("\n## ")[1:],1):
        confirmed, plans = entry.split("### Confirmed in play")[1].split("### Future plans")
        assert f"[[SESSION:U2-{n:03}:Fixture]]" in entry and f"**Day:** {n}," in entry
        assert section(n,handoff["roll"])[3] in confirmed and "inspection" not in confirmed and f"inspection of shed {n}" in plans
        assert f"lines {(n-1)*6+1}-{n*6}" in entry.replace("\u2013","-")
    assert hashlib.sha256((root/"Fixture master.md").read_bytes()).hexdigest() == handoff["master_sha256"]
    assert md.count("### Confirmed in play") == 5


BINARY = Path(os.environ.get("GM_SCENE_BIN", ROOT / "native/target/release" / ("gm-scene.exe" if os.name == "nt" else "gm-scene")))


@unittest.skipUnless(BINARY.is_file(), "Build gm-scene with cargo build --release --locked --manifest-path native/Cargo.toml --bin gm-scene")
class CampaignHandoff(unittest.TestCase):
    def test_lost_reply_restart_and_fifth_close(self):
        with tempfile.TemporaryDirectory() as folder:
            for phase in ("start","recover","retry"):
                child = subprocess.run([sys.executable, __file__, phase, folder], capture_output=True, text=True,timeout=70)
                self.assertEqual(child.returncode,0,f"{phase}\n{child.stderr}\n{child.stdout}")


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] in ("start","recover","retry"):
    if not __debug__:
        raise SystemExit("Handoff assertions require normal Python mode")
    root = Path(sys.argv[2])
    env = {"GM_SCENE_JOURNAL":str(root/"scene.sqlite"),"GM_TOOLS_EVENT_JOURNAL":str(root/"events.sqlite"),
           "GM_TOOLS_MASTER_LOG":str(root/"Fixture master.md"),"GM_TOOLS_WRITABLE_PAGES":SHEET,"GM_TOOLS_ADVENTURE_INDEX":str(root/"hooks.md"),
           "GM_TOOLS_ROUTE_PROFILE":str(root/"profile.json")}
    with patch.dict(os.environ,env), patch("socket.socket.connect",side_effect=AssertionError("network forbidden")):
        {"start":start,"recover":recover,"retry":retry}[sys.argv[1]](root)
