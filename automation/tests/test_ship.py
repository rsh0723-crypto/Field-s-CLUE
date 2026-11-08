import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pr_gate  # noqa: E402
import ship  # noqa: E402


class ShipSafety(unittest.TestCase):
    def test_sensitive_gate_stops_before_remote_write(self):
        def run(*args, **kwargs):
            if args[:3] == ("git", "branch", "--show-current"):
                return "feat/test\n"
            return ""
        with patch.object(sys, "argv", ["ship.py"]), patch.object(ship, "run", side_effect=run) as command, patch.object(ship, "check", return_value=False):
            with self.assertRaises(RuntimeError):
                ship.main()
            self.assertFalse(any(call.args[:2] == ("git", "push") for call in command.call_args_list))

    def test_failed_validation_never_pushes_or_creates_pr(self):
        def run(*args, **kwargs):
            if args[:3] == ("git", "branch", "--show-current"):
                return "feat/test\n"
            if args[:2] == ("git", "rev-parse"):
                return "abc\n"
            if args[:2] == ("git", "rev-list"):
                return "abc\n"
            if args[0] == "uv":
                raise subprocess.CalledProcessError(1, args)
            return ""
        with tempfile.TemporaryDirectory() as folder:
            body = Path(folder) / "body.md"
            body.write_text("test")
            argv = ["ship.py", "--publish", "--title", "test", "--body-file", str(body)]
            with patch.object(sys, "argv", argv), patch.object(ship, "run", side_effect=run) as command, patch.object(ship, "check", return_value=True):
                with self.assertRaises(subprocess.CalledProcessError):
                    ship.main()
                self.assertFalse(any(call.args[:2] in [("git", "push"), ("gh", "pr")] for call in command.call_args_list))

    def test_api_error_is_not_success(self):
        with patch.object(pr_gate.subprocess, "run", side_effect=OSError()):
            self.assertEqual(pr_gate.wait("1", "abc", 0), 1)

    def test_missing_checks_timeout(self):
        response = subprocess.CompletedProcess([], 0, stdout='{"headRefOid":"abc","mergeable":"MERGEABLE","statusCheckRollup":[]}')
        with patch.object(pr_gate.subprocess, "run", return_value=response):
            self.assertEqual(pr_gate.wait("1", "abc", 0), 1)
