from inspect import signature
import unittest

from scripts.gm_hosted_binding_guidance import with_continuity_binding_guidance


class HostedBindingGuidanceTests(unittest.TestCase):
    def test_only_the_authorized_scope_receives_its_exact_binding(self):
        calls = []

        def preview(scope: str, entity: str, place: str, start: int, end: int, clock: str,
                    custodian: str | None = None, assignment: str | None = None) -> dict:
            calls.append((scope, entity, place, start, end, clock, custodian, assignment))
            return {"status": "existing_response", "writes": 0}

        scope = "universe-2-readonly"
        clock = "S076 Hell Day 7 midday checkpoint"
        wrapped = with_continuity_binding_guidance(preview, scope, {"clock": clock, "checkpoint": [0, 1]})
        self.assertEqual(signature(wrapped), signature(preview))
        wrong = wrapped(scope, "Arik", "Skyreach Castle", 7, 7, "Hell Day")
        self.assertEqual((wrong["status"], wrong["clock"], wrong["checkpoint_interval"], wrong["writes"]),
                         ("binding_mismatch", clock, [0, 1], 0))
        self.assertEqual(calls, [])
        response = wrapped("hosted-acceptance", "Arik", "Skyreach Castle", 7, 7, "Hell Day")
        self.assertEqual(response, {"status": "existing_response", "writes": 0})
        self.assertNotIn("clock", response)
        wrapped(scope=scope, entity="Arik", place="Skyreach Castle", start=0, end=1, clock=clock)
        self.assertEqual(len(calls), 2)
