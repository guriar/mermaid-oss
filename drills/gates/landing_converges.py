#!/usr/bin/env python
"""Drill of a landing that converges with no person: from a pushed tip `hb land` opens the PR ready, and
nothing it writes lands on the run's branch, so the commit CI measured is the commit that merges. While
CI runs, a second landing at the tip changes nothing (LV1). Once CI's gate is green, a test case closes
WORKS from it with no flag, and the merge grant merges (LV2). /promote's fold takes the run's rows from
its record (LV3). The PR body fits GitHub's limit whatever the contract's size (LV4). Run:

    python drills/gates/landing_converges.py

Throwaway repo with a bare origin; gh is a stub that keeps the PR and CI's state in a file.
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
from fixture.common import FAIL, HB, PASS, check, journal, last_json, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# CI at any tip is HB_GH_CI's word (pending or green); the PR is opened, edited and merged in a state file
GH_STUB = """import json, os, sys
argv = sys.argv[1:]
with open(os.environ["HB_GH_LOG"], "a", encoding="utf-8") as f:
    print(json.dumps(argv), file=f)
path = os.environ["HB_GH_STATE"]
state = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"prs": []}
url = "https://github.com/drill/drill/pull/7"
if argv[:1] == ["api"] and "/check-runs" in argv[1]:
    suite = {"id": 9}
    if os.environ.get("HB_GH_CI") != "green":
        print(json.dumps({"check_runs": [{"id": 1, "name": "CI Gate", "status": "in_progress", "check_suite": suite}]}))
    else:
        print(json.dumps({"check_runs": [
            {"id": 1, "name": "CI Gate", "status": "completed", "conclusion": "success", "check_suite": suite, "html_url": "u/1"},
            {"id": 2, "name": "backend", "status": "completed", "conclusion": "success", "check_suite": suite, "html_url": "u/2"}]}))
elif argv[:2] == ["pr", "list"]:
    print(json.dumps([{"url": u} for u in state["prs"] if u not in state.get("merged", [])]))
elif argv[:2] == ["pr", "create"]:
    state["prs"].append(url)
    print(url)
elif argv[:2] == ["pr", "merge"]:
    state.setdefault("merged", []).append(argv[2])
    print("merged")
else:
    print("{}")
json.dump(state, open(path, "w", encoding="utf-8"))
"""

CONTRACT = {"schema": "contract/v2", "rulings": ["a week is solved once"], "states": [], "crops": [],
            "rules": [{"id": "R-T1", "rev": 1, "says": "The solver writes one draft per week.", "proof": "test",
                       "states": ["all"], "crop": None,
                       "cases": [{"id": "T-01", "by": "owner", "when": "a week is solved twice", "then": "one draft stands"}]}]}


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd), encoding="utf-8",
                       errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-600:], "_err": p.stderr[-600:]}


def git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=d@d", "-c", "user.name=d", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout.strip()


def calls(log, verb):
    return [a for a in (json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()) if a[:2] == ["pr", verb]] \
        if log.exists() else []


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-converge-drill-"))
    try:
        repo = make_repo(tmp)
        cfg_path = repo / ".claude" / "harness-config.json"
        c = json.loads(cfg_path.read_text(encoding="utf-8"))
        c["ci"] = {"gate_check": "CI Gate", "checks": "gh pr checks"}
        c["landing"] = {"merge": "when-clean"}
        cfg_path.write_text(json.dumps(c, indent=2), encoding="utf-8")
        (repo / "docs" / "manifests").mkdir(parents=True)
        (repo / "docs" / "manifests" / "once.json").write_text(json.dumps(CONTRACT, indent=1), encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "the contract and the CI config")
        git(repo, "push", "-q", "origin", "dev")
        stub, log, state = tmp / "gh_stub.py", tmp / "gh.log", tmp / "gh_state.json"
        stub.write_text(GH_STUB, encoding="utf-8")
        env = {"HB_GH_STUB": str(stub), "HB_GH_LOG": str(log), "HB_GH_STATE": str(state), "HB_GH_CI": "pending"}
        rc, d = hb(repo, "worktree", "open", "once", "--contract", str(repo / "docs" / "manifests" / "once.json"), "--no-venue")
        wt = Path(d.get("worktree") or tmp)
        (wt / "src").mkdir(exist_ok=True)
        (wt / "src" / "solve.py").write_text("def solve(week):\n    return [week]\n", encoding="utf-8")
        git(wt, "add", "src/solve.py")
        git(wt, "commit", "-qm", "one draft per week")
        tip = git(wt, "rev-parse", "HEAD")
        count = git(wt, "rev-list", "--count", "HEAD")

        print("drill LV1 - CI pending: the landing opens the PR ready, and a second landing at the tip changes nothing")
        rc, one = hb(wt, "land", "--changelog", "A week is solved once.", env=env)
        check("pending: the landing lands, refusing nothing, with the case waiting on CI",
              rc == 0 and one.get("verdict") != "refused" and (one.get("receipts") or {}).get("UNMEASURED") == 1, str(one)[:400])
        check("pending: the PR opens ready, once, and nothing asks for a draft or to leave one",
              len(calls(log, "create")) == 1 and "--draft" not in calls(log, "create")[0] and not calls(log, "ready"),
              str(calls(log, "create"))[:300])
        finish = [e for e in journal(repo, "here-once") if e.get("kind") == "finish" and e.get("merge")]
        why = " | ".join((finish[-1] if finish else {}).get("why") or [])
        check("pending: CI still running is not a red, and a case waiting on it holds nothing",
              "red" not in why and "has not concluded" in why, why)
        rc, two = hb(wt, "land", "--changelog", "A week is solved once.", env=env)
        check("pending: the tip the PR carries is the tip the session pushed, on the branch and on origin",
              git(wt, "rev-parse", "HEAD") == tip and git(wt, "rev-list", "--count", "HEAD") == count
              and git(repo, "rev-parse", "origin/here/once") == tip and two.get("tip") == tip, str(two)[:300])
        check("pending: the second landing sends nothing to the PR and merges nothing",
              rc == 0 and len(calls(log, "create")) == 1 and not calls(log, "edit") and not calls(log, "merge"),
              str([a[:2] for a in json.loads("[" + ",".join(log.read_text(encoding="utf-8").splitlines()) + "]")]))

        print("drill LV2 - CI green: the test case closes from it with no flag, and the grant merges the PR a review read")
        rc, unread = hb(wt, "land", "--changelog", "A week is solved once.", env=dict(env, HB_GH_CI="green"))
        check("green, unread: the grant merges nothing no review read, and says so",
              (unread.get("merge") or {}).get("merged") is False and "no review read the change" in str(unread.get("merge"))
              and not calls(log, "merge"), str(unread.get("merge")))
        hb(wt, "review", "--here", "A week is solved once.", env=env)
        rc, three = hb(wt, "land", "--changelog", "A week is solved once.", env=dict(env, HB_GH_CI="green"))
        check("green: the test case closes WORKS from CI's result at the tip, with no --item",
              rc == 0 and (three.get("receipts") or {}).get("WORKS") == 1, str(three)[:400])
        check("green: the grant merges the PR, once, at the tip CI measured",
              (three.get("merge") or {}).get("merged") is True and len(calls(log, "merge")) == 1
              and git(repo, "rev-parse", "origin/here/once") == tip and three.get("tip") == tip, str(three.get("merge")))

        print("drill LV3 - /promote's fold takes the merged run's rows from its record")
        git(repo, "fetch", "-q", "origin")
        git(repo, "merge", "-q", "--no-ff", "--no-edit", "origin/here/once")
        rc, fold = hb(repo, "ledger", "fold", "--head", "dev")
        check("fold: the run's record carries its row at the merged tip, and the fold names it",
              rc == 0 and fold.get("records") == ["here-once"] and fold.get("rows") == 1, str(fold)[:300])
        rc, kept = hb(repo, "ledger", "fold", "--head", "origin/dev")
        check("fold: a record whose tip the release does not carry folds nothing", rc == 0 and kept.get("records") == [],
              str(kept)[:300])

        print("drill LV4 - the PR body fits GitHub's limit whatever the contract's size")
        from hb.record import prbody
        text = ("Headline\n\n## Changelog\n\n- A line.\n\n## The list\n\n" + "| step | " + "words " * 30 + "|\n") * 1 \
            + "".join(f"| T-{n} | " + "words " * 30 + "|\n" for n in range(3000)) + "\n## Record\n\n- the record: link\n"
        fitted = prbody.fit(text, "https://github.com/drill/drill/blob/abc/evidence/here-once/record.md")
        check("fit: a body of thousands of steps fits under GitHub's 65,536 characters and keeps the Changelog whole",
              len(text) > 65536 and len(fitted) <= prbody.BODY_LIMIT and "## Changelog\n\n- A line.\n" in fitted
              and "every one is in the record: https://github.com/drill/drill/blob/abc/" in fitted, str(len(fitted)))
        long_head = "Headline\n\n**run-complete.** not mergeable: " + "; ".join(f"red: job {n}" for n in range(9000)) + "\n\n"
        many = "## Changelog\n\n" + "".join(f"- Line {n} of what changed for whoever uses it.\n" for n in range(2000))
        tail = "\n## What holds the merge\n\n- red: the gate\n\n## Record\n\n- the record: link\n"
        fitted = prbody.fit(long_head + many + tail, "https://github.com/drill/drill/blob/abc/evidence/here-once/record.md")
        check("fit: a head and a Changelog too long on their own keep their first lines, say the record holds the rest, "
              "and never cut or hide what follows them",
              len(fitted) <= prbody.BODY_LIMIT and fitted.startswith("Headline\n\n**run-complete.** not mergeable: red: job 0;")
              and "- Line 0 of what changed" in fitted and "## What holds the merge\n\n- red: the gate\n" in fitted
              and fitted.rstrip().endswith("- the record: link") and fitted.count("the record holds the rest") == 2,
              f"{len(fitted)} {fitted[-200:]!r}")
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f[:600])
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={0 if not FAIL else 1}")
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
