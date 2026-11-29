#!/usr/bin/env python
"""Drill of one account of a run: what the landing decides, what the PR prints and what `hb where` says are
read from the same record. A finding only the owner answers holds a granted merge and prints in the PR, and
the PR still opens (T1). A finding an earlier read left open is still open after a re-read that never names it
(T2). A push git refuses refuses the landing, and the next landing at the same tip sends it again (T3). A
config change the landing branch brought is not the run's (T4). The title is the session's, sent whole (T5).
A read of the same tip against the same ask stands (T6). A landing that opened no PR does not exit clean (T7).
`hb wait` answers when what the run waits on has happened, and a film whose maker went quiet is not waited on (T8).
A run whose verbs ran on two engines says so (T9). A seat that started long ago and never ended is not running (T10).
Run:

    python drills/gates/landing_tells_the_truth.py

Throwaway repo with a bare origin; gh is a stub that keeps the PRs and CI's word in a file.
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
from fixture.common import FAIL, HB, PASS, check, journal, last_json, make_repo, with_ci  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# CI at any tip is green, or still running while <state>.pending exists; each branch's PR is opened, edited and
# merged in a state file
GH_STUB = """import json, os, sys
argv = sys.argv[1:]
with open(os.environ["HB_GH_LOG"], "a", encoding="utf-8") as f:
    print(json.dumps(argv), file=f)
path = os.environ["HB_GH_STATE"]
state = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"prs": {}, "merged": []}
def flag(name):
    return argv[argv.index(name) + 1] if name in argv else None
if argv[:1] == ["api"] and "/check-runs" in argv[1]:
    suite = {"id": 9}
    print(json.dumps({"check_runs": [
        {"id": 1, "name": "CI Gate", "status": "in_progress" if os.path.exists(path + ".pending") else "completed",
         "conclusion": "success", "check_suite": suite, "html_url": "u/1"}]}))
elif argv[:2] == ["pr", "list"]:
    url = state["prs"].get(flag("--head"))
    print(json.dumps([{"url": url}] if url and url not in state["merged"] else []))
elif argv[:2] == ["pr", "create"]:
    url = "https://github.com/drill/drill/pull/%d" % (len(state["prs"]) + 1)
    state["prs"][flag("--head")] = url
    print(url)
elif argv[:2] == ["pr", "merge"]:
    state["merged"].append(argv[2])
    print("merged")
else:
    print("{}")
json.dump(state, open(path, "w", encoding="utf-8"))
"""


def finding(fid, cls="broken", severity="P1", status="open", **more):
    return dict({"id": fid, "axis": "goal", "severity": severity, "class": cls, "confidence": 8, "status": status,
                 "title": f"{fid} is wrong", "summary": f"{fid}: the change does the wrong thing", "rule": "the ask",
                 "quote": {"file": "src/a.py", "line": 1, "text": "x"}}, **more)


def git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=d@d", "-c", "user.name=d", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout.strip()


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-truth-drill-"))
    try:
        repo = with_ci(make_repo(tmp))
        cfg_path = repo / ".claude" / "harness-config.json"
        c = json.loads(cfg_path.read_text(encoding="utf-8"))
        c["landing"] = {"merge": "when-clean"}
        cfg_path.write_text(json.dumps(c, indent=2), encoding="utf-8")
        git(repo, "commit", "-qam", "the CI config and the merge grant")
        git(repo, "push", "-q", "origin", "dev")
        stub, log, state, script = tmp / "gh_stub.py", tmp / "gh.log", tmp / "gh_state.json", tmp / "fake.json"
        stub.write_text(GH_STUB, encoding="utf-8")
        env = {"HB_GH_STUB": str(stub), "HB_GH_LOG": str(log), "HB_GH_STATE": str(state), "FAKE_SCRIPT": str(script)}

        def hb(cwd, *args):
            p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd), encoding="utf-8",
                               errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **env})
            return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-600:], "_err": p.stderr[-600:]}

        def gh_calls(verb):
            rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
            return [a for a in rows if a[:2] == ["pr", verb]]

        def review_says(*findings, met=True):
            script.write_text(json.dumps({"review": {"mode": "ok", "report": {
                "findings": list(findings), "goal_verdict": {"met": met, "misses": []}}}}), encoding="utf-8")

        def opened(slug):
            rc, d = hb(repo, "worktree", "open", slug, "--no-venue")
            wt = Path(d.get("worktree") or tmp)
            (wt / "src").mkdir(exist_ok=True)
            return wt

        def commit(wt, name, text):
            (wt / "src" / name).write_text(text, encoding="utf-8")
            git(wt, "add", "-A")
            git(wt, "commit", "-qm", f"change {name}")
            return git(wt, "rev-parse", "HEAD")

        def body(run_id):
            return (repo / ".context" / "harness" / "runs" / run_id / "evidence" / "pr-body.md").read_text(encoding="utf-8")

        print("drill T1 - a finding only the owner answers holds a granted merge and prints, and the PR still opens")
        wt = opened("ruling")
        commit(wt, "a.py", "x = 1\n")
        review_says(finding("F1", cls="nonwaivable", stop_kind="contradiction"))
        hb(wt, "review", "--here", "x is one")
        rc, one = hb(wt, "land", "--changelog", "X is one.")
        check("ruling: the landing lands, with the ruling in its stops and nothing merged",
              rc == 0 and one.get("landed") is True and "F1" in str(one.get("stops")) and not gh_calls("merge")
              and len(gh_calls("create")) == 1, str(one)[:500])
        text = body("here-ruling")
        asks = text.split("## Needs your ruling")[1].split("##")[0] if "## Needs your ruling" in text else ""
        check("ruling: the PR body prints it under what needs the owner's ruling, never Nothing",
              "F1" in asks and "Nothing." not in asks, asks[:300])
        check("ruling: the merge is left for the owner, naming the open stop",
              (one.get("merge") or {}).get("merged") is False and "stop" in str(one.get("holds")), str(one.get("merge")))
        rc, where = hb(repo, "where")
        told = str(where.get("_raw") or where)
        check("ruling: `hb where` names the ruling and that the run waits on the owner",
              "needs the owner's ruling: [F1]" in told and "waiting on: owner" in told, told[-600:])
        commit(wt, "a.py", "x = 1  # as ruled\n")
        review_says(finding("F1", cls="nonwaivable", stop_kind="contradiction", status="fixed"))
        hb(wt, "review", "--here", "x is one")
        rc, two = hb(wt, "land", "--changelog", "X is one.")
        check("ruling: once a read marks it fixed, the grant merges", (two.get("merge") or {}).get("merged") is True
              and not two.get("stops"), str(two)[:400])

        print("drill T2 - a finding an earlier read left open is still open after a re-read that never names it")
        wt = opened("ledger")
        commit(wt, "a.py", "x = 2\n")
        review_says(finding("F7"), met=False)
        hb(wt, "review", "--here", "x is two")
        commit(wt, "b.py", "y = 2\n")
        review_says()  # the re-read says the goal is met and names no finding
        hb(wt, "review", "--here", "x is two")
        rc, d = hb(wt, "land", "--changelog", "X is two.")
        check("ledger: the landing counts F7 open at P1 and merges nothing",
              rc == 0 and "F7" in str(d.get("holds")) and (d.get("merge") or {}).get("merged") is False, str(d)[:500])
        check("ledger: the PR's review section lists F7 open", "open F7" in body("here-ledger"), body("here-ledger")[-600:])

        print("drill T3 - a push git refuses refuses the landing, and the next landing at the same tip sends it again")
        wt = opened("push")
        tip = commit(wt, "a.py", "x = 3\n")
        origin = tmp / "origin.git"
        hooks = origin / "hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-receive").write_text("#!/bin/sh\necho 'the remote refuses this push' >&2\nexit 1\n", encoding="utf-8",
                                           newline="\n")
        os.chmod(hooks / "pre-receive", 0o755)
        before = len(gh_calls("create"))
        rc, d = hb(wt, "land", "--changelog", "X is three.")
        check("push: a refused push refuses the landing, opens no PR and exits 2",
              rc == 2 and d.get("verdict") == "refused" and "push" in str(d.get("why")) and len(gh_calls("create")) == before,
              str(d)[:500])
        (hooks / "pre-receive").unlink()
        rc, d = hb(wt, "land", "--changelog", "X is three.")
        check("push: with the remote taking pushes again, the same tip is pushed and the PR opens",
              rc == 0 and d.get("landed") is True and git(repo, "ls-remote", "origin", "here/push").startswith(tip)
              and len(gh_calls("create")) == before + 1, str(d)[:500])

        print("drill T4 - a config change the landing branch brought is not the run's own")
        wt = opened("measures")
        commit(wt, "a.py", "x = 4\n")
        c = json.loads(cfg_path.read_text(encoding="utf-8"))
        c["pictures"] = {"viewports": [{"name": "desktop", "width": 1440, "height": 900}]}
        cfg_path.write_text(json.dumps(c, indent=2), encoding="utf-8")
        git(repo, "commit", "-qam", "dev changes the viewports")
        git(repo, "push", "-q", "origin", "dev")
        git(wt, "fetch", "-q", "origin")
        git(wt, "merge", "-q", "--no-edit", "origin/dev")
        rc, d = hb(wt, "land", "--shadow", "--changelog", "X is four.")
        facts = json.loads((repo / ".context" / "harness" / "runs" / "here-measures" / "phase.json").read_text(encoding="utf-8"))
        check("measures: a merge of the landing branch that changed the config prints nothing under the run's measures",
              not facts.get("measures"), str(facts.get("measures")))
        mine = json.loads((wt / ".claude" / "harness-config.json").read_text(encoding="utf-8"))
        mine["stops"] = {"extra": ["pricing"]}
        (wt / ".claude" / "harness-config.json").write_text(json.dumps(mine, indent=2), encoding="utf-8")
        git(wt, "commit", "-qam", "the run changes the stop list")
        rc, d = hb(wt, "land", "--shadow", "--changelog", "X is four.")
        facts = json.loads((repo / ".context" / "harness" / "runs" / "here-measures" / "phase.json").read_text(encoding="utf-8"))
        check("measures: a key the run itself changed is named, and only that key",
              "stops" in str(facts.get("measures")) and "pictures" not in str(facts.get("measures")), str(facts.get("measures")))

        print("drill T5 - the title is the session's, sent whole, and kept for the next landing")
        wt = opened("title")
        commit(wt, "a.py", "x = 5\n")
        review_says()
        hb(wt, "review", "--here", "x is five")
        long_line = "The weekly total now reads the same on the schedule, the labor card and the export, to one decimal."
        rc, d = hb(wt, "land", "--changelog", long_line, "--title", "fix(totals): one weekly total on every screen")
        made = gh_calls("create")[-1]
        check("title: the PR is created with the session's title, with no word of the harness's own in it",
              made[made.index("--title") + 1] == "fix(totals): one weekly total on every screen", str(made)[:300])
        wt = opened("headline")
        commit(wt, "a.py", "x = 6\n")
        rc, d = hb(wt, "land", "--changelog", long_line)
        made = gh_calls("create")[-1]
        check("title: with none given, the first changelog line is the title, whole and uncut",
              made[made.index("--title") + 1] == long_line, str(made)[:300])

        print("drill T6 - a read of the same tip against the same ask stands; a read of a new ask sits again")
        seats = lambda: sum(1 for e in journal(repo, "here-title") if e.get("kind") == "seat" and e.get("state") == "started")
        n = seats()
        rc, again = hb(Path(str(wt).replace("here-headline", "here-title")), "review", "--here", "x is five")
        check("stands: the second read answers that the first stands and sits no seat",
              rc == 0 and again.get("verdict") == "stands" and seats() == n, str(again)[:300])
        rc, other = hb(Path(str(wt).replace("here-headline", "here-title")), "review", "--here", "x is five, and stays five")
        check("stands: a different ask at the same tip is read", other.get("verdict") == "ok" and seats() == n + 1, str(other)[:300])

        print("drill T8 - `hb wait` answers when what the run waits on has happened, and never waits on a dead film")
        wt = opened("waits")
        commit(wt, "a.py", "x = 8\n")
        review_says()
        hb(wt, "review", "--here", "x is eight")
        pending = Path(str(state) + ".pending")
        pending.write_text("", encoding="utf-8")
        rc, d = hb(wt, "land", "--changelog", "X is eight.")
        check("wait: a landing whose CI has not concluded says the run waits on CI, and names the wait",
              d.get("waiting") == "ci" and "hb wait here-waits" in str(d.get("next")), str(d)[:400])
        rc, w = hb(wt, "wait", "--timeout-min", "0.02", "--poll-s", "1")
        check("wait: while CI runs it answers still-waiting at its timeout, exit 10",
              rc == 10 and w.get("verdict") == "still-waiting", str(w)[:300])
        pending.unlink()
        rc, w = hb(repo, "wait", "here-waits", "--timeout-min", "0.2", "--poll-s", "1")
        check("wait: once CI concludes it answers what happened and the next verb, booking nothing",
              rc == 0 and w.get("verdict") == "happened" and "CI concluded" in str(w.get("what")) and "hb land" in str(w.get("next"))
              and sum(1 for e in journal(repo, "here-waits") if e.get("kind") == "pr-tip") == 1, str(w)[:300])
        rc, w = hb(repo, "wait", "here-ledger")
        check("wait: a run whose next verb is the session's waits on nothing and says the verb",
              rc == 0 and w.get("verdict") == "nothing-to-wait-on" and "hb land" in str(w.get("next")), str(w)[:300])
        from hb.record import view
        quiet = view._film({"verdict": "filming", "ts": "2020-01-01T00:00:00+00:00"}, {"demo": {"launched": {"pid": 1}}}, None)
        fresh = view._film({"verdict": "filming", "ts": view.datetime.now(view.timezone.utc).isoformat()},
                           {"demo": {"launched": {"pid": 1}}}, None)
        check("wait: a film whose maker left no word past the fuse reads as not made; one just started is still being made",
              quiet.get("verdict") == "no-demo" and "demo-launch" in quiet.get("why") and fresh.get("verdict") == "filming",
              str(quiet))

        print("drill T9 - a run whose verbs ran on two engines says so, in order")
        opened_on = next(e.get("harness") for e in journal(repo, "here-waits") if e.get("harness"))
        check("engine: a run records the engine it opened on, a checkout by its commit", str(opened_on).startswith("working at "), str(opened_on))
        log_ = repo / ".context" / "harness" / "runs" / "here-waits" / "journal.jsonl"
        with open(log_, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": "2020-01-01T00:00:00Z", "run_id": "here-waits", "v": 2, "kind": "record", "engines": ["0.1.0"]}) + "\n")
        hb(wt, "land", "--changelog", "X is eight.")
        told = subprocess.run([sys.executable, HB, "where"], capture_output=True, text=True, cwd=str(repo), encoding="utf-8",
                              errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **env}).stdout
        facts = json.loads((repo / ".context" / "harness" / "runs" / "here-waits" / "phase.json").read_text(encoding="utf-8"))
        check("engine: a verb on another engine adds it to the run's engines, and `hb where` says the run changed engines",
              facts.get("engines") == ["0.1.0", opened_on] and "ran on more than one engine" in told, f"{facts.get('engines')} | {told[-300:]}")

        print("drill T10 - a seat that started and never ended is running until its fuse, and gone after")
        from hb.record import view as view_
        start = lambda ts: {"kind": "seat", "key": "review-1", "seat": "review", "state": "started", "ts": ts}
        fresh = view_.datetime.now(view_.timezone.utc).isoformat()
        check("running: a fresh start with no end row is running; one from long ago is not",
              [r["what"] for r in view_._running([start(fresh)])] == ["review"] and view_._running([start("2020-01-01T00:00:00+00:00")]) == [],
              str(view_._running([start(fresh)])))

        print("drill T7 - a landing that opened no PR does not exit clean")
        c = json.loads(cfg_path.read_text(encoding="utf-8"))
        c["ci"].pop("checks")
        cfg_path.write_text(json.dumps(c, indent=2), encoding="utf-8")
        wt = opened("no-ci")
        commit(wt, "a.py", "x = 7\n")
        rc, d = hb(wt, "land", "--changelog", "X is seven.")
        check("no CI: the landing says it stopped with no PR, and exits 2",
              rc == 2 and d.get("landed") is False and d.get("verdict") == "stopped" and not d.get("pr"), str(d)[:400])
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for p in PASS:
        print("PASS", p)
    for f in FAIL:
        print("FAIL", f[:700])
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    print(f"TRUE_EXIT={0 if not FAIL else 1}")
    sys.exit(0 if not FAIL else 1)


if __name__ == "__main__":
    main()
