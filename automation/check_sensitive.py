"""Check staged, untracked and committed paths before a commit/push."""
import argparse
import subprocess

from gates import sensitive


def paths(*args):
    return subprocess.check_output(["git", *args], text=True).split("\0")


def check(base: str) -> bool:
    names = set(paths("diff", "--name-only", "-z", base, "HEAD"))
    names.update(paths("diff", "--cached", "--name-only", "-z"))
    names.update(paths("ls-files", "--others", "--exclude-standard", "-z"))
    blocked = sorted(name for name in names if name and sensitive(name))
    if blocked:
        print("SENSITIVE_GATE=FAIL: prohibited file paths found (contents not printed)")
        # Do not print paths that might contain user names or farm identifiers.
        return False
    print("SENSITIVE_GATE=PASS")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="origin/main")
    raise SystemExit(0 if check(parser.parse_args().base) else 1)
