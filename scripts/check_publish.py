"""Check Git blobs for local data and common credential patterns; never print values."""

import argparse
import re
import subprocess
from pathlib import PurePosixPath

PATTERNS = [
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(rb"sk-(?:proj-)?[A-Za-z0-9_-]{24,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
SECRET_ASSIGNMENT = re.compile(
    r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)|DATABASE_URL)\s*=\s*(.*?)\s*$",
    re.IGNORECASE,
)


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def inspect_blob(path, data, mode="100644"):
    parts = PurePosixPath(path).parts
    name = PurePosixPath(path).name.lower()
    parts = tuple(part.lower() for part in parts)
    issues = []
    example = name.startswith(".env") and name.endswith(".example")
    if mode in {"120000", "160000"}:
        issues.append("symlink/submodule requires separate review")
    if (
        ((name == ".env" or name.startswith(".env.")) and not example)
        or any(
            p in {"data", "uploads", "backups", "node_modules", ".venv", ".next"}
            for p in parts
        )
        or name.endswith(
            (".bak", ".tmp", ".sqlite", ".sqlite3", ".dump", ".p12", ".pfx", ".key")
        )
    ):
        issues.append("local data, secret, or generated file")
    if len(data) > 5 * 1024 * 1024:
        issues.append("file exceeds 5MB review limit")
    if any(pattern.search(data) for pattern in PATTERNS):
        issues.append("credential-like content")
    if example:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            return issues + ["example must be UTF-8"]
        for line in text.splitlines():
            match = SECRET_ASSIGNMENT.match(line)
            if match and match[2].strip().strip("\"'"):
                issues.append("nonempty secret setting in env example")
                break
    return issues


def check_tree(revision):
    issues = []
    entries = git("ls-tree", "-r", "-z", revision).split(b"\0")
    for entry in entries:
        if not entry:
            continue
        info, raw_path = entry.split(b"\t", 1)
        mode, kind, oid = info.decode().split()
        path = raw_path.decode("utf-8")
        data = git("cat-file", "blob", oid) if kind == "blob" else b""
        for issue in inspect_blob(path, data, mode):
            issues.append(f"{path}: {issue}")
    return issues


def check_staged():
    return check_tree(git("write-tree").decode().strip())


def check_range(base):
    commits = git("rev-list", f"{base}..HEAD").decode().splitlines()
    issues = []
    for commit in commits:
        issues.extend(f"{commit[:8]} {issue}" for issue in check_tree(commit))
    return list(dict.fromkeys(issues))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--base")
    args = parser.parse_args()
    issues = (
        check_staged()
        if args.staged
        else check_range(args.base)
        if args.base
        else check_tree("HEAD")
    )
    for issue in issues:
        print(issue)
    if issues:
        print("Publish check failed. No credential values were printed.")
        return 1
    print("Publish check passed (heuristic; review the diff too).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
