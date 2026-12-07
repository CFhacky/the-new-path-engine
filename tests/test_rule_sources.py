import base64, gzip, json, tempfile, unittest
from pathlib import Path
from scripts import rule_sources as r, sheets, kernel_bridge as bridge


class Evidence(unittest.TestCase):
    def test_registry(self):
        c = r.Catalog(r.registry())
        self.assertTrue(c.evidence("35", "Stunning Fist")["matches"])
        self.assertFalse(c.evidence("pf2", "Stunning Fist")["matches"])

    def test_export(self):
        rows = [
            dict(sys=s, name="Sample", fam="test", full="private text")
            for s in ["Pathfinder 2e", "D&D 4e", "D&D 4e"]
        ]
        data = json.dumps(rows)
        payload = base64.b64encode(gzip.compress(data.encode())).decode()
        with tempfile.TemporaryDirectory() as d:
            for text in [
                data,
                '<script id="engine-data" type="text/plain">' + payload + "</script>",
            ]:
                path = Path(d) / "local"
                path.write_text(text)
                c = r.Catalog(r.exported(path))
                self.assertEqual(c.evidence("4e", "Sample")["status"], "ambiguous")
                sheet = dict(name="test", system="pf2", features=["Sample"])
                report = sheets.compile_sheet(sheet, catalog=c)
                evidence = report.pop("source_evidence")
                self.assertEqual(evidence[0]["status"], "candidate")
                self.assertNotIn("private text", str(evidence))
                self.assertEqual(report, sheets.compile_sheet(sheet))


def check_tape(case):
    s = dict(tape=[[6, 4], [20, 19]])
    case.assertEqual(bridge.draw(s, 6), 4)
    with case.assertRaises(ValueError):
        bridge.finish_tape(s)
    with case.assertRaises(ValueError):
        bridge.draw(s, 6)
    case.assertEqual(s["cursor"], 1)
    case.assertEqual(bridge.draw(s, 20), 19)
    bridge.finish_tape(s)
    with case.assertRaises(ValueError):
        bridge.draw(s, 20)
    for bad in [0, 7, True, 1.5]:
        with case.assertRaises(ValueError):
            bridge.draw(dict(tape=[[6, bad]]), 6)


class Tape(unittest.TestCase):
    def test_python(self):
        check_tape(self)
