"""Read-only staffing windows and finite route stocks from synthetic records."""

from copy import deepcopy
import unittest

from scripts.gm_table_logistics import check_crew_availability, forecast_route_supply


CONTEXT = {"universe": "Synthetic", "lane": "upper-river", "id": "logistics-01"}
CLOCK = "River watches"


def sources(*keys):
    return {key: {"kind": "fixture", "url": "fixture:gm-logistics/" + key,
                  "locator": key, "context": dict(CONTEXT)} for key in keys}


def row(source, **value):
    return {"clock": CLOCK, "source": source} | value


def crew_request():
    return {
        "context": dict(CONTEXT), "clock": CLOCK, "at": 3,
        "sources": sources("roster", "watch", "relief", "crossing", "coverage", "next-duty"),
        "request": {"location": "east landing", "start": 7, "end": 9, "minimum": 1,
                    "role": "helm", "unit": "river watch"},
        "coverage": row("coverage", start=3, through=12),
        "members": [
            row("roster", id="Nell", unit="river watch", roles=["helm"], location="west landing", ready_at=3),
            row("roster", id="Perrin", unit="river watch", roles=["helm"], location="west landing", ready_at=3),
            row("roster", id="Nessa", unit="ridge watch", roles=["helm"], location="east landing", ready_at=3),
        ],
        "commitments": [
            row("watch", id="post-01", member="Nell", location="west landing", start=2, end=None,
                relief=row("relief", member="Perrin", at=5, until=10, accepted=True)),
        ],
        "travel": [
            row("crossing", **{"from": "west landing", "to": "east landing"}, duration=2),
            row("crossing", **{"from": "east landing", "to": "west landing"}, duration=2),
        ],
    }


def route_request():
    return {
        "context": dict(CONTEXT), "clock": CLOCK, "start": 3, "load_unit": "load marks",
        "sources": sources("carrier", "opening", "first-leg", "second-leg", "stock-lot-A"),
        "carrier": row("carrier", capacity=23, load_unit="load marks"),
        "stock": {
            "water": row("opening", quantity=6, unit="jars", load_each=2, use_per_tick=2, reserve=1),
            "cordage": row("opening", quantity=2, unit="coils", load_each=1, use_per_tick=0),
        },
        "legs": [
            row("first-leg", id="eastbound", **{"from": "west landing", "to": "islet"},
                duration=2, capacity=16, load_unit="load marks"),
            row("second-leg", id="upstream", **{"from": "islet", "to": "upper landing"},
                duration=3, capacity=19, load_unit="load marks"),
        ],
        "resupplies": [
            row("stock-lot-A", id="stock-lot-A", location="islet", at=5,
                supply="water", amount=6, available=8, unit="jars"),
        ],
    }


class CrewAvailabilityTests(unittest.TestCase):
    def test_accepted_relief_and_travel_releases_one_qualified_member(self):
        request = crew_request()
        original = deepcopy(request)
        result = check_crew_availability(request)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["available_count"], 1)
        self.assertEqual({item["id"]: item["status"] for item in result["members"]},
                         {"Nell": "available", "Perrin": "unavailable"})
        self.assertEqual(result["members"][0]["evidence"][-1]["required_time"], 2)
        self.assertEqual(result["members"][1]["commitment"]["relieves"], "Nell")
        self.assertEqual(result["members"][1]["commitment"]["source"]["id"], "relief")
        self.assertEqual(result["writes"], 0)
        self.assertEqual(result, check_crew_availability(request))
        self.assertEqual(original, request)

    def test_unaccepted_relief_never_releases_the_assigned_person(self):
        request = crew_request()
        request["commitments"][0]["relief"]["accepted"] = False
        result = check_crew_availability(request)
        self.assertEqual(result["members"][0]["status"], "unavailable")
        self.assertIsNone(result["members"][0]["commitment"]["end"])

    def test_relief_cannot_release_a_member_when_replacement_is_busy(self):
        request = crew_request()
        request["commitments"].append(row("next-duty", id="post-02", member="Perrin",
                                          location="west landing", start=4, end=8))
        result = check_crew_availability(request)
        self.assertEqual(result["status"], "shortfall")
        self.assertEqual(result["relief_reviews"][0]["status"], "unavailable")
        self.assertIsNone(result["members"][0]["commitment"]["end"])

    def test_missing_replacement_travel_never_turns_accepted_relief_into_available_crew(self):
        request = crew_request()
        request["members"][1]["location"] = "unmapped landing"
        result = check_crew_availability(request)
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(result["relief_reviews"][0]["status"], "unverified")
        self.assertEqual(result["available_lower_bound"], 0)
        self.assertEqual(result["unresolved_count"], 2)

    def test_exact_end_and_start_do_not_overlap_but_next_duty_needs_travel(self):
        request = crew_request()
        request["commitments"].append(row("next-duty", id="post-02", member="Nell", location="west landing",
                                          start=9, end=12))
        result = check_crew_availability(request)
        self.assertEqual(result["status"], "shortfall")
        self.assertEqual(result["shortfall"], 1)
        self.assertEqual(result["members"][0]["reason"], "cannot verify travel to next commitment")

    def test_missing_travel_or_coverage_leaves_available_count_open(self):
        request = crew_request()
        request["travel"].clear()
        result = check_crew_availability(request)
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(result["unresolved_count"], 1)
        self.assertIsNone(result["available_count"])
        request = crew_request()
        del request["coverage"]
        result = check_crew_availability(request)
        self.assertEqual(result["status"], "needs_evidence")
        self.assertIsNone(result["available_lower_bound"])

    def test_rejects_duplicate_roster_member_and_mixed_clocks(self):
        request = crew_request()
        request["members"].append(request["members"][0])
        self.assertEqual(check_crew_availability(request)["status"], "invalid_request")
        request = crew_request()
        request["travel"][1]["clock"] = "Wall watches"
        self.assertEqual(check_crew_availability(request)["status"], "invalid_request")


class RouteSupplyTests(unittest.TestCase):
    def test_consumption_resupply_and_limits_follow_exact_itinerary(self):
        request = route_request()
        original = deepcopy(request)
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "feasible")
        self.assertEqual(result["arrival"], {"location": "upper landing", "at": 8})
        self.assertEqual(result["remaining"], {"water": 2, "cordage": 2})
        self.assertEqual(result["legs"][0]["remaining"]["water"], 2)
        self.assertEqual(result["legs"][1]["departure_load"], 18)
        self.assertEqual(result["resupplied"][0]["available"], 8)
        self.assertEqual(result["writes"], 0)
        self.assertEqual(result, forecast_route_supply(request))
        self.assertEqual(original, request)

    def test_insufficient_stock_cannot_complete_leg_and_identifies_first_unfunded_tick(self):
        request = route_request()
        request["resupplies"].clear()
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["last_reached"], {"location": "islet", "at": 5})
        self.assertEqual(result["blocker"]["shortages"][0]["first_unfunded_tick"], 6)
        self.assertNotIn("arrival", result)

    def test_leg_capacity_after_resupply_blocks_departure(self):
        request = route_request()
        request["legs"][1]["capacity"] = 17
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["blocker"]["required_load"], 18)
        self.assertEqual(len(result["legs"]), 1)

    def test_lot_remains_finite_and_draw_is_atomic(self):
        request = route_request()
        request["resupplies"][0]["available"] = 5
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["resupplied"], [])
        self.assertEqual(result["remaining"]["water"], 2)
        request["resupplies"].append(request["resupplies"][0])
        self.assertEqual(forecast_route_supply(request)["status"], "invalid_request")

    def test_late_resupply_does_not_make_the_route_work(self):
        request = route_request()
        request["resupplies"][0]["at"] = 6
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([row["id"] for row in result["unvisited_resupply"]], ["stock-lot-A"])
        self.assertEqual(result["resupplied"], [])

    def test_explicit_wait_accounts_for_stock_until_the_later_draw(self):
        request = route_request()
        request["resupplies"][0]["at"] = 6
        request["stock"]["water"]["quantity"] = 8
        request["legs"][0]["capacity"] = 18
        request["legs"].insert(1, row("first-leg", id="wait-at-islet",
                                      **{"from": "islet", "to": "islet"}, duration=1,
                                      capacity=19, load_unit="load marks"))
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "feasible")
        self.assertEqual(result["legs"][1]["remaining"]["water"], 2)
        self.assertEqual(result["arrival"]["at"], 9)

    def test_missing_stock_or_leg_duration_stops_at_last_cited_boundary(self):
        request = route_request()
        request["legs"][1]["duration"] = None
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(len(result["legs"]), 1)
        request = route_request()
        request["stock"]["water"]["quantity"] = None
        result = forecast_route_supply(request)
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(result["legs"], [])
        self.assertIsNone(result["remaining"]["water"])

    def test_rejects_mixed_load_units_and_foreign_scope(self):
        request = route_request()
        request["legs"][1]["load_unit"] = "foreign marks"
        self.assertEqual(forecast_route_supply(request)["status"], "invalid_request")
        request = route_request()
        request["sources"]["stock-lot-A"]["context"]["id"] = "elsewhere"
        self.assertEqual(forecast_route_supply(request)["status"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
