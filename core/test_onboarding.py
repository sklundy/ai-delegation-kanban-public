# TIMESTAMP START 2026-12-24T16:00:33-05:00 | REVISION R000097
import unittest
from onboarding import create_preview
class OnboardingTests(unittest.TestCase):
    def test_single_model(self):
        r=create_preview(["ChatGPT"],"ChatGPT")
        self.assertEqual(len(r["workers"]),1); self.assertFalse(r["native_dispatch_enabled"])
    def test_multiple_and_optional_hermes(self):
        r=create_preview(["ChatGPT","Gemini","Antigravity"],"Gemini",True)
        self.assertEqual(r["coordinator"],"Gemini");self.assertEqual(r["workers"][-1]["runtime_status"],"unverified")
        self.assertTrue(all(x.get("included_quota_status")!="verified" for x in r["workers"]))
    def test_custom_provider(self):self.assertEqual(create_preview(["custom-model"],"custom-model")["coordinator"],"custom-model")
    def test_duplicates_invalid_coordinator_and_bad_provider(self):
        for args in [(["A","a"],"A"),(["A"],"B"),(["https://bad"],"https://bad"),([],"A")]:
            with self.assertRaises(ValueError):create_preview(*args)
    def test_hermes_not_duplicated(self):
        with self.assertRaises(ValueError):create_preview(["Hermes"],"Hermes",True)
# TIMESTAMP END 2026-12-24T16:00:33-05:00 | REVISION R000097
