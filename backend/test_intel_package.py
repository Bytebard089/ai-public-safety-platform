import unittest

from detector import analyze
from main import IntelPackageRequest, build_intel_package

RING = {
    "report_ids": ["R1", "R2"],
    "shared_entities": ["fraud.verify@oksbi"],
    "cities": ["Delhi"],
    "cluster_size": 2,
}


class IntelPackageTest(unittest.TestCase):
    def rings_for(self, transcript):
        request = IntelPackageRequest(transcript=transcript, clusters=[RING])
        return build_intel_package(request)["fraud_ring_intelligence"]

    def test_unrelated_ring_is_left_out(self):
        self.assertEqual(self.rings_for("Your electricity bill is ready."), [])

    def test_ring_sharing_an_entity_is_included(self):
        rings = self.rings_for("Send the fee to Fraud.Verify@oksbi now")
        self.assertEqual(rings[0]["shared_entities"], ["fraud.verify@oksbi"])


class RuleReasonTest(unittest.TestCase):
    def test_reason_names_the_rules_that_fired(self):
        reason = analyze("This is Inspector Sharma from CBI.", use_llm=False).reason
        self.assertIn("authority impersonation", reason)


if __name__ == "__main__":
    unittest.main()
