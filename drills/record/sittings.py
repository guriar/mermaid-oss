#!/usr/bin/env python
"""Drills for hb.record.sittings: where a sitting keeps its own files, a landing, and a close that
refuses an unpushed studio.

Offline: a temp product repo with a studio worktree.
Run: python drills/record/sittings.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(f"{name}{(': ' + detail) if detail and not cond else ''}")


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True).stdout.strip()


tmp = Path(tempfile.mkdtemp())
if True:
    repo = tmp / "product"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "dev")
    git(repo, "-c", "user.name=d", "-c", "user.email=d@d", "commit", "-q", "--allow-empty", "-m", "root")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "harness-config.json").write_text(json.dumps({
        "repo": "d/d", "state_dir": ".context/harness",
        "paths": {"manifest_dir": "docs/manifests"}, "branches": {"landing": "dev", "promotion_base": "main"}}), encoding="utf-8")
    os.chdir(repo)
    from hb.record import sittings

    record = repo / ".context" / "harness"
    check("a sitting keeps its own files in the product's state, on this machine",
          sittings.sitting_dir("t").resolve() == (record / "sittings" / "t").resolve(), str(sittings.sitting_dir("t")))

    slug = sittings.mark_landed("studio/t", "docs/manifests/t-ground.json", "run-1", "7", "abc")
    rows = json.loads((record / "sittings" / "t" / "landed.json").read_text(encoding="utf-8"))
    check("a landing writes one row to the sitting's landed.json", slug == "t" and len(rows) == 1 and rows[0]["pr"] == "7")
    sittings.mark_landed("studio/t", "docs/manifests/t-ground.json", "run-1", "7", "abc")
    rows = json.loads((record / "sittings" / "t" / "landed.json").read_text(encoding="utf-8"))
    check("the same manifest landed twice is one row", len(rows) == 1)
    check("a branch that is not a studio marks nothing", sittings.mark_landed(None, "m", "r", "1", "s") is None)

    git(repo, "worktree", "add", "-q", "-b", "studio/t", str(tmp / "wt-studio"))
    git(repo, "worktree", "add", "-q", "-b", "feature/x", str(tmp / "wt-feature"))
    found = sittings._sitting_worktrees(repo, "t")
    check("the sitting's worktrees are those on studio/<slug> and sitting/<slug>",
          [w["branch"] for w in found] == ["studio/t"], str(found))

    r = sittings.close("t", dry_run=True)
    check("a studio not on the remote is left, never removed", r["worktrees"] == [] and any("not on the remote" in x for x in r["left"]), json.dumps(r))
    check("the close names its verdict", r["verdict"] == "dry-run")

    calls = []
    sittings.adapter.up = lambda name, worktree, **k: (calls.append(("up", name)), (None, "venue down for the drill"))[1]
    sittings.adapter.down = lambda name, **k: (calls.append(("down", name)), (True, ""))[1]
    r = sittings.studio_up("t", str(tmp / "wt-studio"))
    check("a studio that fails to come up is still declared, so its close can take it down",
          r["verdict"] == "not-up" and sittings.declared_venues("t") == ["studio-t"], json.dumps(r))
    sittings.studio_up("t", str(tmp / "wt-studio"))
    check("a studio stood twice is declared once", sittings.declared_venues("t") == ["studio-t"])
    r = sittings.studio_down("t")
    check("studio-down takes the declared venue down and keeps the worktree",
          r["verdict"] == "down" and ("down", "studio-t") in calls and (tmp / "wt-studio").is_dir(), json.dumps(r))
    os.chdir(ROOT)  # leave the temp tree before it is removed
shutil.rmtree(tmp, ignore_errors=True)  # a worktree's handles may outlive the drill on Windows

for p in PASS:
    print("PASS", p)
for f in FAIL:
    print("FAIL", f)
print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
print(f"TRUE_EXIT={1 if FAIL else 0}")
sys.exit(1 if FAIL else 0)
