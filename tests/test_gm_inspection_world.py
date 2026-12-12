import copy
import unittest

from scripts.gm_inspection_world import inspect_access_permissions, inspect_expedition_site, inspect_persistent_effects


CONTEXT = {"universe": "fixture-world", "lane": "western expedition", "id": "fixture-009"}


def source(name, context=CONTEXT):
    return {"kind": "fixture", "url": "fixture:" + name, "locator": name, "context": context.copy()}


def effects_packet():
    def effect(name, clock, duration, events, stack=None):
        return {"id": name, "actor": "Cora", "clock": clock, "starts_at": 0,
                "duration": duration | {"source": "rule"}, "source": "record",
                "coverage": {"through": 8 if clock == "home" else 10, "source": "record"},
                "events": [{"id": name + str(at), "effect": name, "kind": kind, "at": at,
                            "source": "record"} for at, kind in events]} | ({"stack": stack} if stack else {})

    def stack(rank):
        return {"group": "ward", "policy": "highest", "rank": rank, "source": "rule"}

    return {"context": CONTEXT.copy(), "sources": {name: source(name) for name in ("rule", "record", "route")},
            "actor": "Cora", "clocks": {"home": {"now": 8, "source": "record"}, "away": {"now": 10, "source": "record"}},
            "advance": {"clock": "home", "destination_clock": "away", "kind": "crossing", "ticks": 3, "source": "route"},
            "conversions": [{"id": "crossing", "from": "home", "to": "away", "from_at": 8, "to_at": 10,
                             "ratio": [1, 2], "source": "route"}],
            "effects": [
                effect("senior ward", "home", {"kind": "fixed", "ticks": 7, "allows_suspension": True},
                       [(3, "suspend"), (6, "resume")], stack(2)),
                effect("junior ward", "home", {"kind": "fixed", "ticks": 14}, [], stack(1)),
                effect("sensed aura", "away", {"kind": "fixed", "ticks": 12}, [(9, "suppress")]),
                effect("held image", "home", {"kind": "concentration"}, [(7, "concentration_lost")]),
            ]}


def site_packet(view="gm"):
    return {
        "context": CONTEXT.copy(), "sources": {name: source(name) for name in ("key", "state", "roster", "ledger", "revealed")},
        "clock": "dungeon turn", "at": 10, "site": "mill-catacomb", "party": "copper-team", "view": view,
        "key": {"site": "mill-catacomb", "source": "key",
                "rooms": [{"id": "entry", "label": "Secret listening post"},
                          {"id": "inner-lair", "label": "Unrevealed lair"}],
                "passages": [{"id": "secret-edge", "from": "entry", "to": "inner-lair"}]},
        "state": {"site": "mill-catacomb", "at": 10, "clock": "dungeon turn", "source": "state",
                  "rooms": {"entry": "cleared", "inner-lair": "occupied"},
                  "passages": {"secret-edge": "locked"},
                  "supplies": [{"id": "stored ropes", "quantity": 4, "unit": "rope"}],
                  "alarms": [{"id": "inner-signal", "state": "raised", "room": "inner-lair"}],
                  "occupants": [{"id": "unseen-occupant", "room": "inner-lair", "status": "stationed"}],
                  "complete": True},
        "expedition": {"site": "mill-catacomb", "party": "copper-team", "clock": "dungeon turn", "at": 10,
                       "room": "entry", "members": ["Cora"], "supplies": [{"id": "torch", "quantity": 2, "unit": "torch"}],
                       "roster_source": "roster", "ledger_source": "ledger", "revealed_source": "revealed",
                       "known_rooms": ["entry"], "known_passages": [], "revealed_room_labels": {"entry": "Narrow entrance"}},
    }


def permission_packet():
    request = {"context": CONTEXT.copy(), "sources": {name: source(name) for name in ("policy", "register", "office")},
               "clock": "bell", "at": 10, "actor": "Cora", "destination": "vault", "purpose": "inspect"}
    shared = {key: request[key] for key in ("actor", "destination", "purpose")}
    return request | {
        "policy": {"destination": request["destination"], "purpose": request["purpose"],
                   "source": "policy", "alternatives": [
            {"id": "invited", "requirements": [{"kind": "authority", "method": "invite"},
                                                {"kind": "means", "method": "key"}]},
            {"id": "official", "requirements": [{"kind": "authority", "method": "warden", "via": "office"},
                                                 {"kind": "means", "method": "escort"}]},
        ]},
        "evidence": [
            shared | {"id": "invitation", "kind": "authority", "method": "invite",
                      "state": "confirmed", "starts_at": 1, "ends_at": 10, "clock": "bell", "at": 10, "source": "register"},
            shared | {"id": "key-read", "kind": "means", "method": "key",
                      "state": "confirmed", "starts_at": 1, "ends_at": None, "clock": "bell", "at": 10, "source": "register"},
        ],
        "office_checks": {
            "warden": {"office": "warden", "rule": {"source": "office", "appointment_steps": [], "powers": [
                {"action": "inspect", "targets": ["vault"], "steps": [], "delegable": False}]},
                "initial": {"actor": "Cora", "at": 1, "source": "office"}, "events": []},
        },
    }


class WorldInspectionTest(unittest.TestCase):
    def assert_read_only(self, report):
        self.assertEqual(report["writes"], 0)
        self.assertEqual(report["rolls"], 0)
        self.assertIs(report["time_advanced"], False)
        self.assertRegex(report["receipt_sha256"], r"^[a-f0-9]{64}$")

    def test_effects_keep_native_expiry_and_only_preview_crossing(self):
        packet = effects_packet()
        before = copy.deepcopy(packet)
        report = inspect_persistent_effects(packet)
        self.assertEqual(report["status"], "inspected", report)
        self.assertEqual(packet, before)
        senior, junior, aura, image = report["effects"]
        self.assertEqual(senior["current"], {"status": "active", "expires_at": 10, "remaining": 2})
        self.assertEqual(senior["projection"]["status"], "expired")
        self.assertEqual(junior["current"]["status"], "suppressed_by_stack")
        self.assertEqual(junior["projection"]["status"], "active")
        self.assertEqual(aura["current"], {"status": "suppressed", "expires_at": 12, "remaining": 2})
        self.assertEqual(aura["projection"]["remaining"], {"numerator": 1, "denominator": 2})
        self.assertEqual(image["current"], {"status": "ended", "expires_at": 7, "remaining": None})
        self.assert_read_only(report)

    def test_missing_clock_or_incomplete_coverage_holds(self):
        packet = effects_packet()
        packet["conversions"] = []
        packet["effects"][1]["coverage"]["through"] = 7
        report = inspect_persistent_effects(packet)
        self.assertEqual(report["status"], "partial", report)
        self.assertEqual(report["effects"][2]["projection"]["status"], "unverified_clock")
        self.assertEqual(report["effects"][1]["current"]["status"], "unverified")
        self.assertEqual(report["effects"][0]["current"]["status"], "unverified_stacking")
        self.assert_read_only(report)

    def test_unknown_scope_or_wrong_effect_transition_cannot_bind(self):
        packet = effects_packet()
        packet["effects"][0]["events"][0]["effect"] = "wrong effect"
        result = inspect_persistent_effects(packet)
        self.assertEqual(result["status"], "invalid_request")
        self.assert_read_only(result)

    def test_gm_site_shows_snapshot_player_site_uses_only_revealed_labels(self):
        gm = inspect_expedition_site(site_packet())
        player = inspect_expedition_site(site_packet("party"))
        self.assertEqual(gm["status"], "inspected", gm)
        self.assertEqual(gm["site_state"]["passages"][0]["state"], "locked")
        self.assertEqual(gm["site_state"]["alarms"][0]["state"], "raised")
        self.assertEqual(player["status"], "inspected", player)
        self.assertEqual(player["expedition"]["rooms"], [{"id": "entry", "label": "Narrow entrance"}])
        for private_value in ("inner-lair", "secret-edge", "Secret listening post", "unseen-occupant", "stored ropes"):
            self.assertNotIn(private_value, repr(player))
        self.assert_read_only(gm)
        self.assert_read_only(player)

    def test_site_missing_state_unknown_and_wrong_party_held(self):
        packet = site_packet()
        del packet["state"]["rooms"]["inner-lair"]
        result = inspect_expedition_site(packet)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["site_state"]["rooms"][1]["state"], "unknown")
        packet["expedition"]["party"] = "silver-team"
        self.assertEqual(inspect_expedition_site(packet)["status"], "invalid_request")

    def test_authority_and_means_independent_and_mandate_routed(self):
        packet = permission_packet()
        # A pass grants authority and a key grants means. Here the pass has expired.
        result = inspect_access_permissions(packet)
        self.assertEqual(result["status"], "unverified", result)
        invited, official = result["alternatives"]
        self.assertEqual(invited["status"], "blocked")
        self.assertEqual(invited["checks"][0]["evidence"][0]["state"], "expired")
        self.assertEqual(official["checks"][0]["office_check"]["status"], "authorized")
        self.assertEqual(official["checks"][1]["status"], "unverified")
        escort = packet["evidence"][1] | {"id": "escort-read", "method": "escort"}
        packet["evidence"].append(escort)
        result = inspect_access_permissions(packet)
        self.assertEqual(result["status"], "eligible", result)
        self.assertEqual(result["alternatives"][1]["status"], "eligible")
        self.assert_read_only(result)

    def test_credentials_are_subject_and_destinations_exact(self):
        packet = permission_packet()
        packet["evidence"][1]["destination"] = "wrong-vault"
        result = inspect_access_permissions(packet)
        self.assertEqual(result["status"], "invalid_request")
        self.assert_read_only(result)

    def test_previous_snapshot_cannot_be_relabelled_current(self):
        for packet, reader, reference in ((site_packet(), inspect_expedition_site, "state"),
                                           (permission_packet(), inspect_access_permissions, "register")):
            packet["sources"][reference]["context"]["id"] = "earlier-fixture-006"
            self.assertEqual(reader(packet)["status"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
