from copy import deepcopy
import unittest

from scripts.gm_table_forecast import (
    forecast_cross_lane_clocks, forecast_project_critical_path, preview_world_moves_while_waiting,
)


MAIN = {"universe": "synthetic", "lane": "home", "id": "boatyard-8"}
OTHER = {"universe": "synthetic", "lane": "away", "id": "causeway-2"}


def source(name, context=MAIN):
    return {"kind": "fixture", "url": "fixture:" + name, "locator": name, "context": dict(context)}


def clock_request():
    return {
        "context": dict(MAIN),
        "sources": {"home": source("home"), "away": source("away", OTHER), "rate": source("rate")},
        "advance": {"clock": "harbor", "kind": "wait", "ticks": 3, "source": "home"},
        "clocks": {"harbor": {"now": 4, "source": "home"}, "causeway": {"now": 9, "source": "away"}},
        "conversions": [{"id": "road-rate", "from": "harbor", "to": "causeway", "from_at": 4,
                         "to_at": 9, "ratio": [3, 2], "source": "rate"}],
        "events": [{"id": "departure", "clock": "causeway", "at": 12, "source": "away"},
                   {"id": "return", "clock": "causeway", "at": 14, "source": "away"}],
    }


def project_request():
    return {
        "context": dict(MAIN), "sources": {"yard": source("yard")},
        "project": "dock repair", "clock": "yard hours", "now": 12, "source": "yard",
        "tasks": [
            {"id": "survey", "state": "complete", "depends_on": [], "completed_at": 11, "source": "yard"},
            {"id": "timber", "state": "pending", "depends_on": ["survey"], "remaining": 5, "source": "yard"},
            {"id": "rope", "state": "in_progress", "depends_on": ["survey"], "remaining": 2, "source": "yard"},
            {"id": "assembly", "state": "pending", "depends_on": ["timber", "rope"], "remaining": 2,
             "source": "yard", "gates": [{"id": "yard access", "state": "closed", "opens_at": 16, "source": "yard"}]},
        ],
    }


def world_moves_request():
    request = clock_request()
    del request["events"]
    request["viewpoint"] = {"id": "navigator", "clock": "harbor", "source": "home"}
    request["moves"] = [{
        "id": "delegate", "actor": "yard foreman", "kind": "npc", "clock": "causeway", "at": 12,
        "source": "away", "prerequisites": [{"id": "runner free", "state": "met", "at": 9, "source": "away"}],
        "deliveries": [{"id": "message", "recipient": "navigator", "clock": "harbor", "channel": "runner",
                        "state": "scheduled", "at": 7, "source": "home", "wording": "The runner has departed."}],
    }]
    return request


class ClockForecastTests(unittest.TestCase):
    def test_exact_fraction_and_events_on_their_own_clock(self):
        request = clock_request()
        original = deepcopy(request)
        result = forecast_cross_lane_clocks(request)
        self.assertEqual(result["status"], "forecast")
        self.assertEqual(result["clocks"]["harbor"]["to"], 7)
        self.assertEqual(result["clocks"]["causeway"]["to"], {"numerator": 27, "denominator": 2})
        self.assertEqual([event["status"] for event in result["events"]], ["crossed", "future"])
        self.assertEqual(result["writes"], 0)
        self.assertEqual(request, original)
        self.assertEqual(result, forecast_cross_lane_clocks(original))

    def test_unattested_inverse_and_frozen_clock_stay_distinct(self):
        request = clock_request()
        request["conversions"][0] |= {"from": "causeway", "to": "harbor", "from_at": 9, "to_at": 4}
        request["events"][:0] = [{"id": "already-due", "clock": "causeway", "at": 8, "source": "away"}]
        result = forecast_cross_lane_clocks(request)
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["clocks"]["causeway"]["to"])
        self.assertEqual([event["status"] for event in result["events"]], ["overdue", "unknown", "unknown"])
        request = clock_request()
        request["conversions"][0]["ratio"] = [0, 1]
        result = forecast_cross_lane_clocks(request)
        self.assertEqual(result["clocks"]["causeway"]["to"], 9)
        self.assertEqual(result["events"][0]["status"], "future")

    def test_crossing_only_and_conflicting_attestations(self):
        request = clock_request()
        request["conversions"][0]["kinds"] = ["crossing"]
        self.assertEqual(forecast_cross_lane_clocks(request)["status"], "partial")
        request["advance"] |= {"kind": "crossing", "destination_clock": "causeway"}
        self.assertEqual(forecast_cross_lane_clocks(request)["status"], "forecast")
        request["conversions"].append(request["conversions"][0] | {"id": "rival-rate", "ratio": [1, 1]})
        result = forecast_cross_lane_clocks(request)
        self.assertEqual(result["clocks"]["causeway"]["status"], "conflict")
        self.assertEqual(result["clocks"]["harbor"]["to"], 7)
        self.assertEqual(result["events"][0]["status"], "unknown")

    def test_cross_universe_clock_source_rejected(self):
        request = clock_request()
        request["sources"]["away"]["context"]["universe"] = "another"
        self.assertEqual(forecast_cross_lane_clocks(request)["status"], "invalid_request")

    def test_timed_path_needs_every_anchored_conversion(self):
        request = clock_request()
        request["clocks"]["mill"] = {"now": 2, "source": "away"}
        request["conversions"].append({"id": "mill-rate", "from": "causeway", "to": "mill", "from_at": 9,
                                       "to_at": 2, "ratio": [2, 3], "source": "rate"})
        result = forecast_cross_lane_clocks(request)
        self.assertEqual(result["clocks"]["mill"]["to"], 5)
        self.assertEqual([link["id"] for link in result["clocks"]["mill"]["path"]], ["road-rate", "mill-rate"])
        request["conversions"][1]["from_at"] = 8
        result = forecast_cross_lane_clocks(request)
        self.assertIsNone(result["clocks"]["mill"]["to"])
        self.assertEqual(result["clocks"]["mill"]["conflicts"][0]["reason"], "opening anchors do not match")


class ProjectForecastTests(unittest.TestCase):
    def test_parallel_work_and_binding_dependency(self):
        request = project_request()
        result = forecast_project_critical_path(request)
        self.assertEqual(result["status"], "forecast")
        self.assertEqual(result["earliest_finish"], 19)
        self.assertEqual(result["critical_tasks"], ["timber", "assembly"])
        self.assertEqual(result["tasks"]["assembly"]["critical_dependencies"], ["timber"])
        request["tasks"][-1]["gates"][0]["opens_at"] = 21
        result = forecast_project_critical_path(request)
        self.assertEqual(result["earliest_finish"], 23)
        self.assertEqual(result["tasks"]["assembly"]["binding_constraints"][0]["id"], "yard access")

    def test_unknown_work_and_unopened_gate_propagate_exact_blockers(self):
        request = project_request()
        del request["tasks"][1]["remaining"]
        del request["tasks"][-1]["gates"][0]["opens_at"]
        result = forecast_project_critical_path(request)
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["earliest_finish"])
        self.assertEqual({(row["id"], row["reason"]) for row in result["blockers"]},
                         {("timber", "remaining duration missing"), ("yard access", "gate closed")})
        self.assertEqual(result["tasks"]["rope"]["finish"], 14)

    def test_missing_and_circular_dependencies_do_not_get_scheduled(self):
        request = project_request()
        request["tasks"][1]["depends_on"] = ["assembly"]
        request["tasks"][2]["depends_on"] = ["absent"]
        result = forecast_project_critical_path(request)
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["tasks"]["assembly"]["finish"])
        self.assertEqual(result["tasks"]["rope"]["blockers"][0]["id"], "absent")
        self.assertTrue(any("circular" in row["reason"] for row in result["blockers"]))


class WorldMoveForecastTests(unittest.TestCase):
    def test_move_and_report_have_independent_statuses(self):
        request = world_moves_request()
        result = preview_world_moves_while_waiting(request)
        self.assertEqual(result["status"], "forecast")
        self.assertEqual(result["moves"][0]["status"], "eligible")
        self.assertEqual(result["opportunities"][0]["status"], "could_learn")
        self.assertEqual(result["known"], [])
        self.assertFalse(result["moves"][0]["fired_by_preview"])
        self.assertNotIn("wording", result["opportunities"][0])
        request["moves"][0]["deliveries"][0]["at"] = 8
        result = preview_world_moves_while_waiting(request)
        self.assertEqual(result["opportunities"], [])
        self.assertEqual(result["moves"][0]["deliveries"][0]["status"], "after_wait")

    def test_scope_order_gates_and_other_recipients(self):
        request = world_moves_request()
        delivery = request["moves"][0]["deliveries"][0]
        request["moves"][0]["deliveries"].append(delivery | {"id": "secret", "recipient": "someone-else"})
        delivery["at"] = 5
        result = preview_world_moves_while_waiting(request)
        self.assertEqual(result["status"], "partial")
        self.assertEqual([item["status"] for item in result["moves"][0]["deliveries"]], ["conflict"])
        delivery["at"] = 7
        request["moves"][0]["prerequisites"][0]["state"] = "blocked"
        result = preview_world_moves_while_waiting(request)
        self.assertEqual(result["moves"][0]["status"], "blocked")
        self.assertEqual(result["opportunities"], [])

    def test_confirmed_knowledge_needs_played_move_and_actual_delivery(self):
        request = world_moves_request()
        move = request["moves"][0]
        move["deliveries"][0].update(state="confirmed", at=4)
        self.assertEqual(preview_world_moves_while_waiting(request)["known"], [])
        move.update(state="resolved", resolved_at=8)
        result = preview_world_moves_while_waiting(request)
        self.assertEqual(result["known"][0]["wording"], "The runner has departed.")
        self.assertEqual(result["writes"], 0)
        move["deliveries"][0]["at"] = 3
        self.assertEqual(preview_world_moves_while_waiting(request)["known"], [])

    def test_expired_prerequisite_remains_unresolved_at_due_time(self):
        request = world_moves_request()
        request["moves"][0]["prerequisites"][0]["valid_through"] = 11
        result = preview_world_moves_while_waiting(request)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["moves"][0]["status"], "unknown")
        self.assertEqual(result["opportunities"], [])


if __name__ == "__main__":
    unittest.main()
