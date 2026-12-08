import unittest

from scripts.gm_milestone_view import verify_milestone


BODY = ("# Universe 2 milestone index — window 1\n\n"
        "## s005 — The counting room\n\nMaster · lines 12–24\n\nDay: 5\n[[CHAR:Tess]]\n\n"
        "### Confirmed in play\n\n- **Character** · L13 · Tess & Ren opened the room.\n\n"
        "### Future plans\n\n- **Other** · L22 · Tess might hire a clerk.\n")
HEADER = "## Five-session milestone 1\n\n"
CURSOR = "U2 CLOSE CURSOR 000005"


def page(body):
    return HEADER + body + "\n\n" + CURSOR


class MilestoneViewTests(unittest.TestCase):
    def test_native_and_notion_forms(self):
        verify_milestone(page("\n".join("> " + s for s in BODY.splitlines())), BODY, 5)
        notion = BODY.replace("&", "&amp;").replace("Day: 5\n", "Day: 5<br />")
        notion = notion.replace("[", "\\[").replace("]", "\\]")
        for label in ("Character", "Other"):
            notion = notion.replace(f"**{label}**", f"<b>{label}</b>")
        verify_milestone(page("<quote>\n<p />\n" + notion + "</quote>"), BODY, 5)

    def test_changed_content_is_never_a_confirmed_delivery(self):
        cases = {
            "wrong section": BODY.replace("### Confirmed in play", "### Future plans"),
            "unrecorded consequence": BODY + "Tess spent an extra seal.",
            "clock moved": BODY.replace("Day: 5\n", "").replace("### Future plans", "Day: 5\n### Future plans"),
            "lost tag": BODY.replace("[[CHAR:Tess]]", ""),
            "changed source": BODY.replace("L13", "L14"),
            "hidden fact": BODY.replace("Tess & Ren opened", "<!--Tess & Ren opened-->"),
            "missing plan": BODY.split("### Future plans")[0],
            "duplicate": BODY + "\n" + HEADER + BODY,
            "new label": BODY.replace("**Other**", "**Character**"),
        }
        for case, body in cases.items():
            with self.subTest(case), self.assertRaises(ValueError):
                verify_milestone(page(body), BODY, 5)

    def test_milestone_example_does_not_count_as_visible_heading(self):
        for opening, closing in [("```markdown", "```"), ("<!--", "-->"), ("<details>", "</details>"),
                                 ('<div style="display:none">', "</div>")]:
            with self.subTest(opening), self.assertRaises(ValueError):
                verify_milestone(opening + "\n" + HEADER + BODY + closing + "\n" + CURSOR, BODY, 5)
        verify_milestone("```\n" + HEADER + "```\n" + page(BODY), BODY, 5)

    def test_ignore_only_the_actual_subsequent_close(self):
        verify_milestone(HEADER + BODY + "\n### Played close 6 — s006\nAnother session\nU2 CLOSE CURSOR 000006", BODY, 5)
        for bad in ("### Played close 7 — s007", "invented material\n### Played close 6 — s006"):
            with self.subTest(bad), self.assertRaises(ValueError):
                verify_milestone(HEADER + BODY + "\n" + bad + "\nU2 CLOSE CURSOR 000006", BODY, 5)

    def test_wrong_window_or_cursor(self):
        for ordinal in (0, 4, 10, True):
            with self.subTest(ordinal), self.assertRaises(ValueError):
                verify_milestone(page(BODY), BODY, ordinal)
        with self.assertRaises(ValueError):
            verify_milestone(page(BODY) + "\n" + CURSOR, BODY, 5)
