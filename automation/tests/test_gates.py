import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gates import REQUIRED, judge, sensitive  # noqa: E402


class Gates(unittest.TestCase):
    def view(self):
        return {
            "headRefOid": "abc", "mergeable": "MERGEABLE",
            "statusCheckRollup": [
                {"name": name, "status": "COMPLETED", "conclusion": "SUCCESS"}
                for name in REQUIRED
            ],
        }

    def test_sensitive_and_shared_examples(self):
        for name in [".env", "backend/.env.local", "data/local/farm.json", "uploads/a.jpg",
                     "key.pem", ".codex/config.toml", r"backend\.env", "id_rsa"]:
            self.assertTrue(sensitive(name), name)
        for name in [".env.example", "frontend/.env.example", "backend/app/main.py",
                     ".agents/skills/ship/SKILL.md", "frontend/package-lock.json"]:
            self.assertFalse(sensitive(name), name)

    def test_success(self):
        self.assertEqual(judge(self.view(), "abc")[0], "PASS")

    def test_missing_checks_never_pass(self):
        view = self.view()
        view["statusCheckRollup"] = []
        self.assertEqual(judge(view, "abc")[0], "PENDING")
        del view["statusCheckRollup"]
        self.assertEqual(judge(view, "abc")[0], "ERROR")

    def test_fail_pending_skipped_conflict_and_changed_head(self):
        for conclusion in ["FAILURE", "CANCELLED", "SKIPPED", "NEUTRAL", None]:
            view = self.view()
            view["statusCheckRollup"][0]["conclusion"] = conclusion
            self.assertEqual(judge(view, "abc")[0], "FAIL")
        view = self.view()
        view["statusCheckRollup"][0]["status"] = "IN_PROGRESS"
        self.assertEqual(judge(view, "abc")[0], "PENDING")
        self.assertEqual(judge(self.view(), "new-head")[0], "FAIL")
        view = self.view()
        view["mergeable"] = "CONFLICTING"
        self.assertEqual(judge(view, "abc")[0], "FAIL")

    def test_extra_failed_check_is_blocking(self):
        view = self.view()
        view["statusCheckRollup"].append({"context": "extra", "state": "FAILURE"})
        self.assertEqual(judge(view, "abc")[0], "FAIL")

    def test_malformed_checks_fail_closed(self):
        view = self.view()
        view["statusCheckRollup"] = [{}]
        self.assertEqual(judge(view, "abc")[0], "ERROR")


if __name__ == "__main__":
    unittest.main()
