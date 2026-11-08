"""Read-only CI polling. Always fails closed; never merges or deploys."""
import argparse
import json
import subprocess
import time

from gates import judge


def wait(pr: str, sha: str, timeout: int = 600) -> int:
    deadline = time.monotonic() + timeout
    while True:
        try:
            response = subprocess.run(
                ["gh", "pr", "view", pr, "--json", "headRefOid,mergeable,statusCheckRollup"],
                check=True, capture_output=True, text=True, timeout=30,
            )
            result, reason = judge(json.loads(response.stdout), sha)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
            print("PR_GATE=ERROR: GitHub query failed or returned malformed data")
            return 1
        print(f"PR_GATE={result}: {reason}", flush=True)
        if result == "PASS":
            return 0
        if result in {"FAIL", "ERROR"}:
            return 1
        if time.monotonic() >= deadline:
            print("PR_GATE=TIMEOUT")
            return 1
        time.sleep(15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pr")
    parser.add_argument("sha")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    raise SystemExit(wait(args.pr, args.sha, args.timeout))
