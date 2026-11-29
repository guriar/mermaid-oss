#!/usr/bin/env python
"""Drill suite for the engine's long-standing seams: the docket, the worktree sweep and the
gate clock. Run:

    python drills/record/docket_sweep_and_gate_clock.py

Creates an isolated throwaway git repo + state dir per run; never touches real state.
Network-dependent behaviours (ci-watch outage classification, deploy-watch) are
exercised live instead, and are named LIVE-ONLY at the end.
"""
import sys
from pathlib import Path

ALONE = True  # times the host's own waits; runs after the parallel set
HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
FIXTURE = ROOT / "drills" / "fixture"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ROOT / "drills"))

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HB_SRC = ENGINE / "hb.py"
HB_PKG = ENGINE / "hb"
PASS, FAIL = [], []


def copy_hb(repo):
    """The engine is an entry file plus the package of seams beside it. Copying
    only the entry gives the drill repo a script that cannot import itself, so
    every drill would measure the copy failing, not the engine."""
    shutil.copy(HB_SRC, repo / "hb.py")
    shutil.copytree(HB_PKG, repo / "hb", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    # the guard is where hb reads the namespaces it may delete from, two levels up from the package
    shutil.copytree(HB_PKG.parent.parent / "hooks", repo.parent / "hooks", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail[:400]})" if detail and not cond else ""))


def hb(repo, *args, expect_rc=None, env_extra=None):
    p = subprocess.run([sys.executable, str(repo / "hb.py"), *args],
                       capture_output=True, text=True, cwd=repo,
                       encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env_extra or {})})
    try:
        data = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except json.JSONDecodeError:
        data = {"_raw": p.stdout, "_err": p.stderr}
    if expect_rc is not None and p.returncode != expect_rc:
        print(f"    [rc {p.returncode} != {expect_rc}] {p.stderr[-200:]}")
    return p.returncode, data


def backdate(path, minutes):
    t = time.time() - minutes * 60
    os.utime(path, (t, t))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-drills-"))
    repo = tmp / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, capture_output=True)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "seed"], cwd=repo,
                   capture_output=True, env={**os.environ, "GIT_AUTHOR_NAME": "d", "GIT_AUTHOR_EMAIL": "d@d",
                                             "GIT_COMMITTER_NAME": "d", "GIT_COMMITTER_EMAIL": "d@d"})
    copy_hb(repo)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "harness-config.json").write_text(json.dumps({
        "repo": "drill/drill", "state_dir": ".context/harness",
        "paths": {"manifest_dir": "docs/manifests", "ledger_file": "docs/ledger/delivery.jsonl"},
        "branches": {"landing": "dev", "promotion_base": "main"},
        "ci": {"gate_check": "CI Gate"},
        "dep_parity": {"venv_python": sys.executable},
    }))
    sd = repo / ".context" / "harness"
    sd.mkdir(parents=True)

    print("drill 18: docket: the owner queue, born with a cause block (docket/v3)")
    cause = ["--cause", "engine/hb/cli.py:80 lists the verb as retired",
             "--desired", "the walk files it under the lane the ruling names",
             "--cause-class", "defect", "--lane", "factory",
             "--plain", "The owner would notice nothing yet; doing nothing leaves the queue lying."]
    rc, d = hb(repo, "docket", "add", "--type", "PROPOSAL", "--title", "Supersede ADR drill",
               "--rec", "approve verbatim", "--discovered-by", "#90", *cause)
    check("add returns id + counts", d.get("added", "").startswith("dk-")
          and d.get("open_by_type", {}).get("PROPOSAL") == 1, str(d)[:400])
    pid = d.get("added")
    retired = [x if x != "factory" else "slice" for x in cause]
    rc, d = hb(repo, "docket", "add", "--type", "PROPOSAL", "--title", "a slice", *retired, expect_rc=2)
    check("the retired slice lane is refused at add, naming the lanes",
          rc == 2 and any("factory" in v for v in d.get("violations") or []), str(d)[:400])
    retired = [x if x != "factory" else "hotfix" for x in cause]
    rc, d = hb(repo, "docket", "add", "--type", "PROPOSAL", "--title", "a hotfix", *retired, expect_rc=2)
    check("the retired hotfix lane is refused at add, and the lanes name the one findings list",
          rc == 2 and any("findings list" in v for v in d.get("violations") or []), str(d)[:400])
    rc, d = hb(repo, "docket", "add", "--type", "PROPOSAL", "--title", "no cause",
               "--plain", "The owner sees a stale queue.", expect_rc=2)
    check("an item with no measured cause is refused", rc == 2
          and "cause block rejected" in d.get("error", ""), str(d)[:400])
    rc, d = hb(repo, "docket", "add", "--type", "PROPOSAL", "--title", "same line again",
               "--cause", "engine/hb/cli.py:80 lists the verb as retired",
               "--desired", "one cause, one item", "--cause-class", "defect", "--lane", "factory",
               "--plain", "The owner would notice nothing; a second entry for one fault splits the record.",
               expect_rc=2)
    check("a second OPEN item at the same file:line is refused as a duplicate cause",
          rc == 2 and d.get("verdict") == "duplicate-cause" and pid in d.get("open_items", []), str(d)[:400])
    rc, d = hb(repo, "docket", "verdict", "--id", pid, "--verdict", "parked", expect_rc=2)
    check("parked without --revisit refused (anti-graveyard)", rc == 2 and "revisit" in d.get("error", ""), str(d)[:400])
    rc, d = hb(repo, "docket", "verdict", "--id", pid, "--verdict", "parked",
               "--revisit", "when onboarding feature unparks")
    check("parked with revisit ok", rc == 0 and d.get("status") == "parked", str(d)[:400])
    rc, d = hb(repo, "docket", "verdict", "--id", "dk-0", "--verdict", "approved", expect_rc=3)
    check("verdict on unknown id refused", rc != 0, str(d)[:400])
    rc, d = hb(repo, "docket", "retype", "--id", pid, "--type", "RULE")
    check("retype works (migration sitting tool)",
          (d.get("changed") or {}).get("type") == "RULE", str(d)[:400])

    print("drill 20: worktree-gc: a squash-landed branch with no merged PR read is kept, never swept on a guess")
    subprocess.run(["git", "branch", "-M", "main"], cwd=repo, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", str(repo)], cwd=repo, capture_output=True)
    env_git = {**os.environ, "GIT_AUTHOR_NAME": "d", "GIT_AUTHOR_EMAIL": "d@d",
               "GIT_COMMITTER_NAME": "d", "GIT_COMMITTER_EMAIL": "d@d"}
    subprocess.run(["git", "checkout", "-q", "-b", "here/93-x"], cwd=repo, capture_output=True)
    (repo / "landed.txt").write_text("content\n")
    subprocess.run(["git", "add", "landed.txt"], cwd=repo, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "the run's work"], cwd=repo, capture_output=True, env=env_git)
    subprocess.run(["git", "checkout", "-q", "main"], cwd=repo, capture_output=True)
    (repo / "landed.txt").write_text("content\n")  # the squash: same content, different SHA
    subprocess.run(["git", "add", "landed.txt"], cwd=repo, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "squash: the run's work (Issue: #93)"], cwd=repo,
                   capture_output=True, env=env_git)
    subprocess.run(["git", "fetch", "origin", "-q"], cwd=repo, capture_output=True)
    wt_gc = tmp / "wt-93"
    subprocess.run(["git", "worktree", "add", "-q", str(wt_gc), "here/93-x"], cwd=repo, capture_output=True)
    rc, d = hb(repo, "worktree-gc", "--apply")
    check("a squash-landed branch gh could not read as merged is KEPT (unmerged), not removed",
          any("wt-93" in x and "unmerged" in x for x in d.get("kept_reasons", [])) and not d.get("removed"), str(d)[:400])

    print("drill 33: docket add: no lost entries under concurrent writers")
    before = len(json.loads((sd / "docket.json").read_text(encoding="utf-8"))["entries"])
    procs = [subprocess.Popen([sys.executable, str(repo / "hb.py"), "docket", "add",
                               "--type", "REVIEW", "--title", f"concurrent {i}", "--plain", "The owner notices nothing.",
                               "--cause", f"engine/hb/x.py:{i + 1} reads the wrong row", "--desired", "the right row",
                               "--cause-class", "defect", "--lane", "factory"],
                              cwd=repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for i in range(6)]
    for p in procs:
        p.wait()
    after = json.loads((sd / "docket.json").read_text(encoding="utf-8"))["entries"]
    check("6 concurrent docket adds all landed with unique ids", len(after) == before + 6
          and len({e["id"] for e in after}) == len(after), f"{before}->{len(after)}")

    print("\nLIVE-ONLY (exercised in the pilot, not drillable offline): ci-watch "
          "green/failed/outage and deploy-watch; the gh paths are "
          "drilled offline via HB_GH_STUB, only its live gh transport stays pilot-verified.")
    print(f"\n{'='*52}\n  {len(PASS)} passed · {len(FAIL)} failed"
          + (f"  → {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'='*52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


def seed_repo(prefix):
    """A throwaway repo with hb.py and the smallest config hb reads. Returned so a
    drill group can stand on its own tree instead of a shared one - a group that
    cannot run when an earlier drill crashes proves nothing about its own code."""
    tmp = Path(tempfile.mkdtemp(prefix=prefix))
    repo = tmp / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, capture_output=True)
    copy_hb(repo)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "harness-config.json").write_text(json.dumps({
        "repo": "drill/drill", "state_dir": ".context/harness",
        "paths": {"manifest_dir": "docs/manifests", "ledger_file": "docs/ledger/delivery.jsonl"},
        "branches": {"landing": "dev", "promotion_base": "main"},
    }), encoding="utf-8")
    return tmp, repo


def drill_gate_clock():
    print("drill TZ: run-gate runs the child under UTC by default")
    tmp, repo = seed_repo("hb-drills-tz-")

    def gate(*extra):
        p = subprocess.run([sys.executable, str(repo / "hb.py"), "run-gate", "--issue", "9801",
                            *extra, "--",
                            sys.executable, "-c",
                            "import os;print('TZ_SEEN=' + str(os.environ.get('TZ')))"],
                           capture_output=True, text=True, cwd=repo,
                           encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        art = [ln.split("=", 1)[1] for ln in p.stdout.splitlines()
               if ln.startswith("GATE_OUTPUT=")]
        return p, (Path(art[0]).read_text(encoding="utf-8") if art else "")

    p, blob = gate()
    check("default gate: the child sees TZ=UTC", "TZ_SEEN=UTC" in blob, blob[:400])
    check("default gate: the artifact header carries TZ=UTC",
          any(ln == "TZ=UTC" for ln in blob.splitlines()), blob[:400])
    check("default gate: TRUE_EXIT=0", "TRUE_EXIT=0" in blob, blob[-200:])
    p, blob = gate("--tz", "machine")
    check("--tz machine: no TZ override reaches the child",
          "TZ_SEEN=UTC" not in blob, blob[:400])
    check("--tz machine: the artifact says so", "TZ=machine" in blob, blob[:400])
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    drill_gate_clock()
    main()
