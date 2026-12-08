"""Ordinary GM record readback. All fixture IDs and content here are synthetic."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.gm_record_check import check

SRC = "https://app.notion.com/p/" + "a" * 32
RECEIPT = "https://app.notion.com/p/" + "b" * 32
FORM = f"""## Scope and source
Record ID: FERRY-14
Universe / lane / branch: Universe 2 / Arik / synthetic ferry
As of: Afternoon watch, date and exact minute unknown
Source: [Opening entry]({SRC}), scene 1
## Confirmed in play
- The keeper held the chain. She said that a runner had reported a crack.
## Pending and proposed
- Pending — The accepted request for a work slot has no receipt.
- Proposed — The engineer may inspect the pier tomorrow.
## Authority and corrections
Controlling record: FERRY-14
Effect receipt: None
Supersedes: None
Superseded by: None
"""


class OrdinaryRecordTests(unittest.TestCase):
    def test_unknown_date_and_unsettled_request_are_valid(self):
        r = check(FORM, expected_source=SRC, unsettled_effects=["JOB-14:seal"])
        self.assertEqual((r["status"], r["writes"], r["record_id"]), ("valid_structure", 0, "FERRY-14"))

    def test_confirmation_without_source(self):
        self.assertEqual(check(FORM.replace(f"[Opening entry]({SRC}), scene 1", "Unknown"))["errors"][0]["field"], "Source")

    def test_wrong_page_rejected(self):
        self.assertEqual(check(FORM, expected_source=RECEIPT)["errors"][0]["field"], "Source")

    def test_controlled_resource_requires_independent_evidence(self):
        charge = FORM.replace("Effect receipt: None", f"Effect receipt: {RECEIPT} | event ID: JOB-14 | effect ID: JOB-14:seal")
        self.assertEqual(check(charge)["status"], "valid_structure")
        self.assertIn("no applied write", check(charge, unsettled_effects=["JOB-14:seal"])["errors"][0]["reason"])
        self.assertIn("superseded", check(charge, superseded_receipts=[RECEIPT])["errors"][0]["reason"])
        self.assertIn("Missing stable effect", check(charge.replace("effect ID: JOB-14:seal", ""))["errors"][0]["reason"])

    def test_plan_cannot_be_recategorized_as_completed(self):
        wrong = FORM.replace("The keeper held the chain.", "Proposed — The keeper will hand over the chain.")
        self.assertEqual(check(wrong)["errors"][0]["field"], "Confirmed in play")
        both = FORM.replace("The keeper held the chain. She said that a runner had reported a crack.", "The engineer may inspect the pier tomorrow.")
        self.assertEqual(check(both)["errors"][0]["field"], "Confirmed in play")
        promoted = FORM.replace("The keeper held the chain.", "The engineer completed the inspection.")
        self.assertEqual(check(promoted, proposed_only=["engineer completed the inspection"])["errors"][0]["field"], "Confirmed in play")

    def test_supersession_is_directional(self):
        self.assertFalse(check(FORM.replace("Supersedes: None", "Supersedes: FERRY-02"))["superseded"])
        inactive = FORM.replace("Superseded by: None", "Superseded by: FERRY-15")
        self.assertTrue(check(inactive)["superseded"])
        self.assertEqual(check(inactive)["status"], "valid_structure")
        retained = inactive.replace("Effect receipt: None", f"Effect receipt: {RECEIPT} | event JOB-14 | effect JOB-14:seal")
        self.assertEqual(check(retained)["status"], "valid_structure")
        wrong = retained.replace("Record ID: FERRY-14", "Record ID: "+RECEIPT)
        self.assertIn("cannot itself", check(wrong)["errors"][0]["reason"])

    def test_master_markdown_with_line_locator(self):
        self.assertEqual(check(FORM.replace(f"[Opening entry]({SRC}), scene 1", "U2 master.md, lines 7–11"))["status"], "valid_structure")

    def test_template_placeholders_are_not_evidence(self):
        self.assertEqual(check(FORM.replace(f"[Opening entry]({SRC}), scene 1", "[stable URL or master file and exact heading, lines or event]"))["errors"][0]["field"], "Source")

    def test_actual_notion_render_and_authenticated_wrappers(self):
        raw = FORM.replace("[Opening entry]("+SRC+")", f'<mention url="{SRC}">Opening entry</mention>').replace("Record ID:", "<b>Record ID:</b>").replace("\nUniverse /", "<br />Universe /")
        payload = {"text":"<page url=\"https://app.notion.com/p/"+"c"*32+"\">\n<content>"+raw+"</content>\n</page>"}
        self.assertEqual(check(json.dumps({"structuredContent":payload}))["status"], "valid_structure")
        self.assertEqual(check(json.dumps({"content":[{"type":"text","text":json.dumps(payload)}]}))["status"], "valid_structure")
        self.assertEqual(check(json.dumps(dict(payload,truncated=True)))["status"], "invalid")

    def test_native_session_gets_no_new_template_and_code_example_is_not_record(self):
        self.assertEqual(check("## Opening rolls\n## Scene log\nCanon log: LOG-123")["status"], "outside_template")
        self.assertEqual(check("```markdown\n"+FORM+"```")["status"], "outside_template")

    def test_explicitly_unplayed_referee_evidence_uses_authority_section(self):
        audit = "Referee evidence (GM-only, not played) — The clerk later checked the order book."
        wrong = FORM.replace("The keeper held the chain.", audit)
        self.assertEqual(check(wrong)["errors"][0]["field"], "Confirmed in play")
        fixed = FORM + "\n- " + audit
        self.assertEqual(check(fixed)["status"], "valid_structure")
        played = FORM.replace("The keeper held the chain.", "The keeper received and read a clerk's report. She was not told how the clerk learned it.")
        self.assertEqual(check(played)["status"], "valid_structure")

    def test_separate_audit_blocks_do_not_extend_an_effect_field(self):
        note = FORM.replace("Effect receipt: None\nSupersedes:", "Effect receipt: None\n\n"
                "Correction C1 — harbor bell time\n\n- Earlier claim: the bell sounded at noon.\n"
                "- Corrected fact: the clock keeper later supplied a corrected time.\n\n"
                "Evidence E1 — ledger entry (not played)\n\n- Effective time: Unknown.\n"
                "- Learned: the keeper outside play.\n\nSupersedes:")
        self.assertEqual(check(note)["status"], "valid_structure")
        self.assertEqual(check(FORM.replace("Effect receipt: None", "Effect receipt: None<br />Correction (archive date): the filing spelling changed."))["status"], "valid_structure")
        self.assertEqual(check(note.replace("Effect receipt: None", "Effect receipt: missing"))["status"], "invalid")
        self.assertEqual(check(note.replace("Supersedes: None", "Effect receipt: None\nSupersedes: None"))["status"], "invalid")

    def test_cli_reads_source_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "synthetic.md"
            f.write_text(FORM, encoding="utf8")
            run = subprocess.run([sys.executable, "-m", "scripts.gm_record_check", str(f)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["writes"], 0)
            self.assertEqual(f.read_text(encoding="utf8"), FORM)


if __name__ == "__main__":
    unittest.main()
