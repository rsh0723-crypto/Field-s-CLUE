"""Deterministic ship gates. No network calls or mutations in this module."""
from pathlib import PurePosixPath

REQUIRED = {"backend-sqlite", "backend-postgres", "frontend", "secrets", "harness"}


def sensitive(path: str) -> bool:
    normalized = path.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    name = PurePosixPath(normalized).name.lower()
    if name.startswith(".env") and not (name == ".env.example" or name.endswith(".example")):
        return True
    if name.endswith((".pem", ".key", ".p12", ".pfx", ".dump", ".sqlite", ".sqlite3")):
        return True
    if name in {".mcp.json", "settings.local.json", "id_rsa", "id_ed25519"}:
        return True
    if normalized.endswith(".codex/config.toml"):
        return True
    return any(p in {"uploads", "backups"} for p in parts) or "data/local/" in normalized


def judge(view: dict, expected_sha: str) -> tuple[str, str]:
    if view.get("headRefOid") != expected_sha:
        return "FAIL", "PR head changed; validate the new commit"
    if view.get("mergeable") == "CONFLICTING":
        return "FAIL", "merge conflict"
    checks = view.get("statusCheckRollup")
    if not isinstance(checks, list):
        return "ERROR", "missing check data"
    names = set()
    pending = False
    for check in checks:
        if not isinstance(check, dict):
            return "ERROR", "malformed check"
        name = check.get("name") or check.get("context")
        if not name:
            return "ERROR", "missing check name"
        names.add(name)
        if "context" in check:
            state = check.get("state")
            if state not in {"SUCCESS", "PENDING", "EXPECTED"}:
                return "FAIL", "commit status failed"
            pending |= state != "SUCCESS"
        else:
            status = check.get("status")
            if status not in {"COMPLETED", "IN_PROGRESS", "QUEUED", "WAITING", "PENDING", "REQUESTED"}:
                return "ERROR", "unknown check status"
            if status == "COMPLETED":
                if check.get("conclusion") != "SUCCESS":
                    return "FAIL", "check failed, cancelled or skipped"
            else:
                pending = True
    if REQUIRED - names or pending or view.get("mergeable") != "MERGEABLE":
        return "PENDING", "waiting for all required checks and mergeability"
    return "PASS", "all checks succeeded on the validated commit"
