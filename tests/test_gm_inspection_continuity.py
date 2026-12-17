import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import gm_tools
from scripts.gm_inspection_continuity import (
    inspect_adventure_itinerary,
    inspect_authority_discrepancies,
    inspect_event_collisions,
    inspect_retcon_impacts,
)
from scripts.gm_table_evidence import evidence_digest


CONTEXT = {"universe": "Fixture", "lane": "Quay", "id": "Q1"}
HILL = CONTEXT | {"lane": "Hill", "id": "H4"}


def source(key, context=CONTEXT, kind="fixture", url=None, **kwargs):
    return {"kind": kind, "url": url or "fixture:" + key, "locator": key, "context": context, **kwargs}


def packet(**kwargs):
    return {"context": CONTEXT, "sources": {"origin": source("origin"), "hill": source("hill", HILL)}, **kwargs}


def event(identifier, clock, start, end, place, state="confirmed"):
    return {"id": identifier, "clock": clock, "start": start, "end": end, "state": state,
            "source": "origin" if clock == "local" else "hill",
            "resources": [{"kind": "actor", "id": "pilot", "mode": "shared", "place": place}]}


class ContinuityInspection(TestCase):
    def check_boundary(self, result):
        self.assertEqual((0, 0, False, False), tuple(result[key] for key in ("writes", "rolls", "played", "time_advanced")))
        receipt = result.pop("receipt_sha256")
        self.assertEqual(receipt, evidence_digest(result))

    def test_aligned_event_collision_and_unverified_unbound_clocks(self):
        forecast = {"advance": {"clock": "local", "kind": "wait", "ticks": 10, "source": "origin"},
                    "clocks": {"local": {"now": 10, "source": "origin"}, "hill": {"now": 100, "source": "hill"}}}
        request = packet(forecast=forecast, events=[event("a", "local", 12, 14, "dock"),
                                                    event("b", "hill", 105, 107, "hill"),
                                                    event("c", "hill", 105, 107, "market", "cancelled")])
        unknown = inspect_event_collisions(request)
        self.assertEqual(unknown["findings"][0]["reason"], "clock_order_unverified")
        forecast["conversions"] = [{"id": "transit", "from": "local", "to": "hill", "from_at": 10, "to_at": 100,
                                    "ratio": [2, 1], "source": "origin"}]
        result = inspect_event_collisions(request)
        self.assertEqual(result["status"], "collision")
        self.assertEqual(result["findings"][0]["interval"], [{"numerator": 5, "denominator": 2},
                                                             {"numerator": 7, "denominator": 2}])
        self.assertEqual(result["excluded_events"], ["c"])
        self.check_boundary(result)

    def test_touching_intervals_reuse_travel_minimum_and_preserve_held_event(self):
        forecast = {"advance": {"clock": "local", "kind": "wait", "ticks": 10, "source": "origin"},
                    "clocks": {"local": {"now": 10, "source": "origin"}}}
        request = packet(forecast=forecast, events=[event("b", "local", 13, 14, "town", "held"),
                                                    event("a", "local", 10, 13, "dock")],
                         routes=[{"from": "dock", "to": "town", "minimum": 2, "clock": "local", "source": "origin"}])
        result = inspect_event_collisions(request)
        self.assertEqual(result["status"], "review_required")
        self.assertEqual((result["findings"][0]["reason"], result["findings"][0]["gap"], result["findings"][0]["from"]),
                         ("insufficient_travel", 0, "dock"))
        self.check_boundary(result)

    def test_discrepancy_needs_authority_order_and_preserves_source_claims(self):
        def claim(identifier, value, proof, authority):
            return {"id": identifier, "subject": "Pilot", "field": "quota", "value": value, "excerpt": proof,
                    "version": identifier, "authority": authority, "source": identifier, "affected": ["Opening"]}

        request = packet(claims=[claim("sheet", 12, "Quota is 12", "Ratified"),
                                 claim("resume", 10, "Quota is 10", "Resume")])
        request["sources"].update(sheet=source("sheet", text="Quota is 12"), resume=source("resume", text="Quota is 10"),
                                  ruling=source("ruling", kind="ruling", text="Use the ratified sheet for opening quota."))
        self.assertEqual(inspect_authority_discrepancies(request)["discrepancies"][0]["status"], "authority_unresolved")
        request["precedence"] = [{"higher": "sheet", "lower": "resume", "source": "ruling",
                                  "excerpt": "Use the ratified sheet for opening quota."}]
        result = inspect_authority_discrepancies(request)
        discrepancy = result["discrepancies"][0]
        self.assertEqual(discrepancy["controlling_claims"], ["sheet"])
        self.assertEqual([claim["excerpt"] for claim in discrepancy["claims"]], ["Quota is 12", "Quota is 10"])
        self.assertEqual(discrepancy["affected"], ["Opening"])
        self.check_boundary(result)
        request["precedence"].append(request["precedence"][0] | {"higher": "resume", "lower": "sheet"})
        self.assertEqual(inspect_authority_discrepancies(request)["discrepancies"][0]["status"], "disputed_precedence")
        request["claims"][0]["excerpt"] = "Invented quote"
        self.assertEqual(inspect_authority_discrepancies(request)["status"], "invalid_request")

    def test_retcon_dependency_paths_and_literal_only_match(self):
        request = packet(correction={"id": "order", "source": "origin", "old": "at fifth bell", "new": "at sixth bell"},
                         records=[{"id": "trigger", "kind": "trigger_gate", "source": "origin", "excerpt": "See [[order]]."},
                                  {"id": "later", "kind": "scene", "source": "hill", "excerpt": "Close the gate.",
                                   "depends_on": ["trigger", "missing"]},
                                  {"id": "note", "kind": "prior_note", "source": "origin", "excerpt": "Meet at fifth bell."}])
        result = inspect_retcon_impacts(request)
        self.assertEqual([row["id"] for row in result["impacts"]], ["trigger", "later"])
        self.assertEqual([edge["basis"] for edge in result["impacts"][1]["path"]], ["source_link", "cited_dependency"])
        self.assertEqual([row["id"] for row in result["wording_matches"]], ["note"])
        self.assertEqual(result["unresolved_references"], [{"id": "later", "references": ["missing"]}])
        self.check_boundary(result)

    def test_adventure_catalog_runs_per_leg_and_enforces_private_reveal(self):
        url, text = "https://example.test/bridge", "A permit is required before crossing."
        with TemporaryDirectory() as folder:
            index, profile = Path(folder) / "index.md", Path(folder) / "profile.json"
            index.write_text(f"| The bridge | Day 4 | Gated | Wait for permit | Quay | [Primary]({url}) |", encoding="utf-8")
            profile.write_text(json.dumps({"The bridge": {"lanes": ["Quay"], "places": ["Quay"], "clock": {"day": [4]},
                              "requires": {"permit": True}, "anchor": text, "skill": "world-texture-engine"}}), encoding="utf-8")
            env = {"GM_TOOLS_ADVENTURE_INDEX": str(index), "GM_TOOLS_ROUTE_PROFILE": str(profile)}
            request = packet(source_reads={url: {"source": "primary", "text": text, "complete": True}})
            request["sources"].update(primary=source("primary", url=url),
                                      second=source("second", CONTEXT | {"id": "Q2"}))
            request["legs"] = []
            for identifier, proof, watch, reveal in [("first", "origin", 4, "public"), ("second", "second", 5, "held")]:
                request["legs"].append({"id": identifier, "lane": "Quay", "location": "Quay", "source": proof,
                                        "clock": {"domain": "harbor day", "day": 4},
                                        "facts": {"permit": {"value": True, "source": proof}},
                                        "gates": [{"adventure": "The bridge", "source": "origin", "clock": "quay watch",
                                                   "at": watch, "at_source": proof, "expires": 5,
                                                   "reveal": {"state": reveal, "source": proof}}]})
            with patch.dict(os.environ, env), patch.object(gm_tools, "github_file", return_value=("skill body", "sha", "digest")):
                gm = inspect_adventure_itinerary(request)
                player = inspect_adventure_itinerary(request | {"view": "player"})
                request["legs"][1]["gates"][0]["at_source"] = "origin"
                wrong_anchor = inspect_adventure_itinerary(request)
            self.assertEqual([leg["index_entries"] for leg in gm["legs"]], [1, 1])
            self.assertEqual([leg["matches"][0]["status"] for leg in gm["legs"]], ["available", "expired"])
            self.assertIn("world-texture-engine", gm["legs"][0]["skills_opened"])
            self.assertEqual([leg["matches"] for leg in player["legs"]], [[{"title": "The bridge", "status": "available"}], []])
            self.assertNotIn(url, json.dumps(player))
            self.assertEqual(wrong_anchor["status"], "invalid_request")
            self.check_boundary(gm)
