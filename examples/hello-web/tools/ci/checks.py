"""The CI check reader `ci.checks` names: what the "CI Gate" check concluded at a commit.

hello-web keeps no store of reusable passes, so every PR runs the whole gate
(.github/workflows/ci.yml). Standard library and `gh` only.

    python tools/ci/checks.py lookup [--rev REV]
"""
import argparse
import json
import subprocess
import sys

GATE = "CI Gate"


def check_runs(rev):
    done = subprocess.run(["gh", "api", f"repos/{{owner}}/{{repo}}/commits/{rev}/check-runs?per_page=100"],
                          capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        sys.exit(f"gh api failed: {done.stderr.strip()[:300]}")
    return json.loads(done.stdout).get("check_runs") or []


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("lookup").add_argument("--rev", default="HEAD")
    args = parser.parse_args()
    rev = subprocess.run(["git", "rev-parse", args.rev], capture_output=True, text=True, check=True).stdout.strip()
    runs = [{"name": r["name"], "status": r["status"], "conclusion": r.get("conclusion"), "url": r.get("html_url")}
            for r in check_runs(rev) if r["name"] == GATE]
    print(json.dumps({"rev": rev, "gate": GATE, "runs": runs}))


if __name__ == "__main__":
    main()
