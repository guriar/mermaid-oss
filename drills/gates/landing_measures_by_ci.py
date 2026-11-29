#!/usr/bin/env python
"""Drill for the landing's gates: the product's CI is the one measurement of a PR's tip. With
`ci.checks` set CI's jobs at the tip are booked as the gates, the PR opens ready so CI runs every job
once, and CI is green for a merge only when its gate check passed with no job red; without it, and on a
shadow landing, the gates read one UNMEASURED row saying why, and no gate runs. Run:

    python drills/gates/landing_measures_by_ci.py

Throwaway repo and state dir; gh is a stub that answers the check runs.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "drills"))
from fixture.common import FAIL, PASS, check, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# the check runs of the tip: the gate check concluded, one job green, one red, one CI skipped
GH_STUB = """import json, os, sys
argv = sys.argv[1:]
with open(os.environ["HB_GH_LOG"], "a", encoding="utf-8") as f:
    print(json.dumps(argv), file=f)
if argv[:1] == ["api"] and "/check-runs" in argv[1]:
    suite = {"id": 9}
    if os.environ.get("HB_GH_CI") == "running":
        print(json.dumps({"check_runs": [{"id": 1, "name": "CI Gate", "status": "in_progress", "check_suite": suite}]}))
        sys.exit(0)
    print(json.dumps({"check_runs": [
        {"id": 1, "name": "CI Gate", "status": "completed", "conclusion": "failure", "check_suite": suite},
        {"id": 2, "name": "backend", "status": "completed", "conclusion": "success", "check_suite": suite, "html_url": "u/2"},
        {"id": 3, "name": "dashboard", "status": "completed", "conclusion": "failure", "check_suite": suite, "html_url": "u/3"},
        {"id": 4, "name": "lint", "status": "completed", "conclusion": "skipped", "check_suite": suite}]}))
elif argv[:2] == ["pr", "list"]:
    print("[]")
elif argv[:2] == ["pr", "create"]:
    print("https://example.invalid/pr/1")
else:
    print("{}")
"""


def config(repo, **ci):
    path = repo / ".claude" / "harness-config.json"
    c = json.loads(path.read_text(encoding="utf-8"))
    c["ci"] = dict(c.get("ci") or {}, **ci)
    path.write_text(json.dumps(c, indent=2), encoding="utf-8")
    return c


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-landing-ci-drill-"))
    here = os.getcwd()
    try:
        repo = make_repo(tmp)
        os.chdir(str(repo))
        stub = tmp / "gh_stub.py"
        stub.write_text(GH_STUB, encoding="utf-8")
        os.environ["HB_GH_STUB"] = str(stub)
        log = tmp / "gh.log"
        os.environ["HB_GH_LOG"] = str(log)
        from hb.beats import landing
        from hb.gates import gating, verdict
        from hb.record.journal import Journal

        print("drill LC1 - no ci.checks: one UNMEASURED row by name, no suite, nothing measured the tip")
        c = config(repo)
        j = Journal("drill-no-ci")
        rows = landing.measure_pr_tip(j, SimpleNamespace(shadow=False), c, repo, [])
        v = verdict.classify(rows[-1]) if rows else {}
        check("no ci.checks: the one row is UNMEASURED and says why", [r["name"] for r in rows] == ["ci"]
              and v.get("outcome") == "UNMEASURED" and v.get("signature") == "no-ci"
              and "ci.checks is not set" in rows[0]["unmeasured"], str(rows))
        check("no ci.checks: the record names the gate UNMEASURED", gating.unmeasured_gate_names(rows) == ["ci"])
        check("no ci.checks: no CI is green, so nothing merges", gating.ci_green(rows)[0] is False, str(gating.ci_green(rows)))
        check("no ci.checks: no PR opens on a tip no CI measures",
              "no CI measures the tip" in str(landing.open_pr(j, repo, "here/x", {}, c, False, "body").get("refused")))
        check("no ci.checks: no gate ran", not (repo / ".context" / "harness" / "evidence").exists()
              or not list((repo / ".context" / "harness" / "evidence").rglob("gates/*.txt")))

        print("drill LC2 - ci.checks set: CI's jobs at the tip are the gates, and the PR opens ready")
        c = config(repo, checks="python ci/registry.py")
        j = Journal("drill-ci")
        rows = landing.measure_pr_tip(j, SimpleNamespace(shadow=False), c, repo, [])
        by = {r["name"]: r for r in rows}
        check("ci: every job that ran is booked, a skipped one is not", sorted(by) == ["CI Gate", "backend", "dashboard"], str(sorted(by)))
        check("ci: a green job is green and a red one red", by.get("backend", {}).get("true_exit") == 0
              and by.get("dashboard", {}).get("true_exit") == 1, str(by))
        check("ci: a red job is red for the merge, by name", gating.ci_green(rows) == (False, "red: CI Gate, dashboard"),
              str(gating.ci_green(rows)))
        green = [dict(r, true_exit=0) if r["name"] == "CI Gate" else r for r in rows if r["name"] != "dashboard"]
        check("ci: the gate check passed with no job red is green",
              gating.ci_green(green) == (True, None), str(gating.ci_green(green)))
        cancelled = green + [{"name": "lint", "cmd": ["ci", "u"], "true_exit": None, "unmeasured": "CI: lint was cancelled"}]
        check("ci: a job CI cancelled measured nothing and is no red", gating.ci_green(cancelled)[0] is True,
              str(gating.ci_green(cancelled)))
        skipped = [dict(r, true_exit=None, unmeasured="CI: CI Gate was skipped at x") if r["name"] == "CI Gate" else r for r in green]
        check("ci: a gate check skipped is not green, and says so", gating.ci_green(skipped) == (False, "CI: CI Gate was skipped at x"),
              str(gating.ci_green(skipped)))
        pr = landing.open_pr(j, repo, "here/x", {}, c, False, "head\n\nbody", beat="here", head="head")
        created = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if '"create"' in x]
        check("ci: the PR opens ready, so CI runs every job once at the tip",
              pr.get("url") and bool(created) and not any("--draft" in x for x in created), str(created)[:300])
        check("ci: nothing asks GitHub to mark a draft ready", '"ready"' not in log.read_text(encoding="utf-8"))

        print("drill LC4 - CI still running: the landing reads it once and returns, the gate UNMEASURED as pending")
        import time as _time
        os.environ["HB_GH_CI"] = "running"
        j = Journal("drill-ci-running")
        started = _time.time()
        rows = landing.measure_pr_tip(j, SimpleNamespace(shadow=False), c, repo, [])
        del os.environ["HB_GH_CI"]
        check("running: one row, the gate, UNMEASURED and pending, read without waiting",
              [r["name"] for r in rows] == ["CI Gate"] and rows[0]["true_exit"] is None and "has not concluded" in rows[0]["unmeasured"]
              and _time.time() - started < 50, str(rows))
        check("running: CI still running is not green yet, and is no red",
              gating.ci_green(rows)[0] is False and "has not concluded" in gating.ci_green(rows)[1]
              and all(r.get("true_exit") != 1 for r in rows), str(gating.ci_green(rows)))

        print("drill LC3 - a shadow landing with ci.checks set books no CI and says so")
        j = Journal("drill-ci-shadow")
        rows = landing.measure_pr_tip(j, SimpleNamespace(shadow=True), c, repo, [])
        check("shadow: one UNMEASURED row naming the shadow", [r["name"] for r in rows] == ["ci"]
              and "shadow" in rows[0]["unmeasured"] and verdict.classify(rows[0])["outcome"] == "UNMEASURED", str(rows))
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
        os.chdir(here)
        shutil.rmtree(tmp, ignore_errors=True)
    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={0 if not FAIL else 1}")
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
