"""Replay a fictional witness case in a fresh private temporary directory."""
import argparse
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

if __package__:
    from ..gm import gm_scene
else:
    import gm_scene


def replay(case):
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"GM_SCENE_JOURNAL":str(Path(folder)/"witness.sqlite3")}):
        base={k:case[k] for k in ("lane","subject")}
        for row in case["records"]:
            args=dict(base,at=row["at"],event_id=row["event_id"],event={"kind":"witness_evidence",
                      "source":row["source"],"evidence":row["evidence"]})
            p=gm_scene.remember_scene(**args)
            if p["status"]=="preview":
                gm_scene.remember_scene(**args,confirm=p["confirmation"])
        view=dict(base,at=case["at"],topics=case["topics"])
        bad=gm_scene.prepare_witness_statement(**view,draft=case["draft"])
        checked=gm_scene.prepare_witness_statement(**view,draft=bad["source_backed_wording"])
        return {"input":case["draft"],"review":bad,"recheck_status":checked["status"]}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("fixture",nargs="?",type=Path,default=gm_scene.ROOT/"examples/gm_tools/witness_return.json")
    result=replay(json.loads(cli.parse_args().fixture.read_text(encoding="utf-8")))
    print(json.dumps(result,indent=2,ensure_ascii=True))
