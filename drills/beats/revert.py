#!/usr/bin/env python
"""Drill of `hb revert`: a merged change is taken back through the same lander it came in by.
Pins: a merge-commit PR reverts on revert/<PR> off the landing branch and its PR body names the
PR it takes back and why; a PR not merged, a squash without --squash, and a range adding a
migration with no down step are each refused by name; the landing branch is never pushed."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))

import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

from fixture.common import HB, PASS, FAIL, check, journal, last_json, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
GH_STUB = str(ROOT / "drills" / "fixture" / "gh_stub.py")


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-revert-drill-"))
    repo = make_repo(tmp)
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    cfg_path = repo / ".claude" / "harness-config.json"
    c = json.loads(cfg_path.read_text(encoding="utf-8"))
    c["migrations"] = {"dir": "migrations", "down_marker": r"^-- down"}
    cfg_path.write_text(json.dumps(c, indent=2), encoding="utf-8")
    (repo / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    g("add", "-A"); g("commit", "-qm", "config and changelog")

    def merged_branch(name, files, squash=False):
        g("checkout", "-qb", name)
        for path, text in files.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text, encoding="utf-8")
            g("add", path)
        g("commit", "-qm", f"{name}: work")
        g("checkout", "-q", "dev")
        if squash:
            g("merge", "-q", "--squash", name); g("commit", "-qm", f"{name} squashed")
        else:
            g("merge", "-q", "--no-ff", "-m", f"merge {name}", name)
        return g("rev-parse", "HEAD")

    good = merged_branch("feature/greeting", {"docs/greeting.md": "hello there\n"})
    bad = merged_branch("feature/table", {"migrations/0002_table.sql": "create table t (id int);\n"})
    squashed = merged_branch("feature/squash", {"docs/squash.md": "one commit\n"}, squash=True)
    g("push", "-q", "origin", "dev")
    dev_before = g("rev-parse", "origin/dev")
    prs = {"12": {"state": "MERGED", "title": "Greets the visitor", "baseRefName": "dev", "mergeCommit": {"oid": good}},
           "13": {"state": "MERGED", "title": "Adds a table", "baseRefName": "dev", "mergeCommit": {"oid": bad}},
           "14": {"state": "OPEN", "title": "Still open", "baseRefName": "dev", "mergeCommit": None},
           "15": {"state": "MERGED", "title": "Squashed work", "baseRefName": "dev", "mergeCommit": {"oid": squashed}}}
    prs_file = tmp / "prs.json"
    prs_file.write_text(json.dumps(prs), encoding="utf-8")
    env = {"HB_GH_STUB": GH_STUB, "HB_GH_STUB_PRS": str(prs_file)}

    print("drill R1 - a PR not merged is refused by name")
    rc, d = hb(repo, "revert", "14", "--why", "it broke the page", env=env)
    check("not merged: refused, naming the state", rc == 2 and "is not merged" in str(d.get("why")) and "OPEN" in str(d.get("why")), str(d)[:300])

    print("drill R2 - a squash is taken back only when --squash says so")
    rc, d = hb(repo, "revert", "15", "--why", "it broke the page", "--shadow", env=env)
    check("squash: refused without --squash, naming the flag", rc == 2 and "--squash" in str(d.get("why")), str(d)[:300])

    print("drill R3 - a range adding a migration with no down step is refused, because git cannot undo data")
    rc, d = hb(repo, "revert", "13", "--why", "the table is wrong", env=env)
    check("migration: refused, naming the file with no down step",
          rc == 2 and d.get("migrations") == ["migrations/0002_table.sql"] and "no down step" in str(d.get("why")), str(d)[:300])

    print("drill R4 - a merged merge-commit PR lands its revert through the one lander")
    rc, d = hb(repo, "revert", "12", "--why", "the greeting confused people", "--shadow", env=env)
    run_dir = repo / ".context" / "harness" / "runs" / "revert-12"
    body = (run_dir / "evidence" / "pr-body.md").read_text(encoding="utf-8") if (run_dir / "evidence" / "pr-body.md").exists() else ""
    wt = repo / ".claude" / "worktrees" / "revert-12"
    check("revert: it lands on revert/<PR>, journaled as its own run", rc == 0 and d.get("branch") == "revert/12"
          and d.get("run_id") == "revert-12", str(d)[:400])
    check("revert: the PR body's headline takes back the PR's headline", body.startswith("Takes back Greets the visitor"), body[:200])
    check("revert: the PR body names the PR it takes back, its merge and why",
          "## What this takes back" in body and f"PR #12, Greets the visitor, merged as {good[:9]}" in body
          and "Why: the greeting confused people" in body, body[:900])
    check("revert: the record says the migrations check ran and found none", "migrations check: the range adds none" in body, body[:900])
    tree = subprocess.run(["git", "-C", str(wt), "log", "-3", "--format=%s"], capture_output=True, text=True).stdout
    check("revert: the worktree's branch carries the revert and leaves the changelog file alone",
          not (wt / "docs" / "greeting.md").exists() and f"Revert \"merge feature/greeting\"" in tree
          and (wt / "CHANGELOG.md").read_text(encoding="utf-8") == "# Changelog\n", tree)
    check("revert: the PR body carries the take-back line under the one Changelog heading",
          "## Changelog\n\n- Takes back Greets the visitor\n" in body, body[:900])
    evs = journal(repo, "revert-12")
    check("revert: the run opens on the revert beat", any(e.get("kind") == "phase" and e.get("beat") == "revert" for e in evs),
          str([e.get("kind") for e in evs][:10]))
    check("revert: nothing was pushed to the landing branch", g("rev-parse", "origin/dev") == dev_before, "origin/dev moved")
    rc2, d2 = hb(repo, "revert", "12", "--why", "the greeting confused people", "--shadow", env=env)
    commits = subprocess.run(["git", "-C", str(wt), "log", "--format=%s", f"{dev_before}..HEAD"], capture_output=True, text=True).stdout
    check("revert: a second call reverts once", rc2 == 0 and commits.count("Revert ") == 1, commits)

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed" + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
