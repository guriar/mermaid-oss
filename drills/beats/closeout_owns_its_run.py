#!/usr/bin/env python
"""Drill of the closeout: a run owns what it made. After the merge the closeout removes its own run's
worktree and branch, here and on the remote, closes the issue the PR names, and leaves another open
run's worktree and branch alone (C1). A worktree holding tracked changes nobody committed stays, named,
and the closeout does not read clean (C2). The checkout-wide sweep deletes a landed remote branch and
never asks git for a branch named after the remote's HEAD (C3). Run:

    python drills/beats/closeout_owns_its_run.py

Throwaway repo with a bare origin; gh is a stub that answers every PR as merged.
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
sys.path.insert(0, str(ROOT / "drills"))
from fixture.common import FAIL, HB, PASS, check, last_json, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# every PR is merged, from the branch HB_GH_HEAD names; every call is logged
GH_STUB = """import json, os, sys
argv = sys.argv[1:]
with open(os.environ["HB_GH_LOG"], "a", encoding="utf-8") as f:
    print(json.dumps(argv), file=f)
if argv[:2] == ["pr", "view"]:
    print(json.dumps({"state": "MERGED", "mergedAt": "2020-01-01T00:00:00Z", "mergeCommit": {"oid": ""},
                      "mergedBy": {"login": "owner"}, "headRefName": os.environ.get("HB_GH_HEAD", "")}))
else:
    print("[]")
"""


def git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=d@d", "-c", "user.name=d", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout.strip()


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-closeout-drill-"))
    try:
        repo = make_repo(tmp)
        stub, log = tmp / "gh_stub.py", tmp / "gh.log"
        stub.write_text(GH_STUB, encoding="utf-8")

        def hb(cwd, *args, head=""):
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HB_GH_STUB": str(stub), "HB_GH_LOG": str(log), "HB_GH_HEAD": head}
            p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd), encoding="utf-8",
                               errors="replace", env=env)
            return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-600:], "_err": p.stderr[-600:]}

        def opened(slug):
            rc, d = hb(repo, "worktree", "open", slug, "--no-venue")
            wt = Path(d["worktree"])
            (wt / "apps" / "backend" / "x.py").write_text(f"x = '{slug}'\n", encoding="utf-8")
            git(wt, "commit", "-qam", f"change x for {slug}")
            git(wt, "push", "-q", "origin", f"here/{slug}")
            return wt

        heads = lambda: git(repo, "ls-remote", "--heads", "origin")
        local = lambda name: bool(git(repo, "branch", "--list", name))

        print("drill C1 - the closeout removes its own run's worktree and branch, and leaves another run's alone")
        mine, other = opened("mine"), opened("other")
        evidence = repo / ".context" / "harness" / "runs" / "here-mine" / "evidence"
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / "pr-body.md").write_text("The change.\n\nIssue: #7\n", encoding="utf-8")
        rc, d = hb(repo, "closeout", "here-mine", "--pr", "1", "--no-demo", head="here/mine")
        check("own: the closeout reads clean and exits 0", rc == 0 and d.get("verdict") == "closed" and d.get("clean") is True,
              str(d)[:600])
        check("own: the run's worktree, its branch and its remote branch are gone",
              not mine.exists() and not local("here/mine") and "refs/heads/here/mine" not in heads(), heads())
        check("own: another open run keeps its worktree, its branch and its remote branch",
              other.exists() and local("here/other") and "refs/heads/here/other" in heads(), heads())
        calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        check("own: the issue the PR names is closed after the merge", any(a[:3] == ["issue", "close", "7"] for a in calls),
              str([a[:3] for a in calls])[:300])

        print("drill C2 - a worktree holding tracked changes nobody committed stays, and the closeout says so")
        (other / "apps" / "backend" / "x.py").write_text("x = 'not committed'\n", encoding="utf-8")
        rc, d = hb(repo, "closeout", "here-other", "--pr", "2", "--no-demo", head="here/other")
        check("dirty: the closeout exits 1, names the worktree and removes neither it nor its branch",
              rc == 1 and d.get("verdict") == "left-behind" and other.exists() and local("here/other")
              and any("nobody committed" in str(x.get("what")) for x in d.get("cleaned") or []), str(d.get("cleaned"))[:500])

        print("drill C3 - the checkout-wide sweep deletes a landed remote branch and never one named after the remote's HEAD")
        git(repo, "push", "-q", "origin", "dev:refs/heads/fix/landed")
        git(repo, "fetch", "-q", "origin")
        git(repo, "remote", "set-head", "origin", "dev")
        rc, d = hb(repo, "branch-gc", "--apply")
        check("sweep: nothing is refused, and the landed branch is gone from the remote",
              not d.get("errors") and d.get("push_errors") == 0 and "refs/heads/fix/landed" not in heads(), str(d)[:500])
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f[:800])
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={0 if not FAIL else 1}")
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
