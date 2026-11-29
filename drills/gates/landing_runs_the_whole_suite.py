#!/usr/bin/env python
"""Drill for the landing's whole local suite: `hb land` runs the product's `gates.suite` at the tree it is
about to push and refuses on a red, naming the failures and pushing nothing; a green lands; a green at an
unchanged tree is read back, never run twice; a suite `hb suite` ran at the tip writes the receipt the landing
reads, and one still running refuses the landing; a product with no suite lands with that gate UNMEASURED. Run:

    python drills/gates/landing_runs_the_whole_suite.py

Throwaway repo and state dir; the suite command is a script that prints a test runner's lines.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "drills"))
from fixture.common import FAIL, HB, PASS, check, last_json, make_repo, with_ci, sh  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# the suite stand-in: red or green as its mode file says, one line per run in its log
SUITE = """import sys
from pathlib import Path
here = Path(__file__).parent
with open(here / "suite-runs.log", "a", encoding="utf-8") as f:
    f.write("ran\\n")
mode = (here / "suite-mode").read_text(encoding="utf-8").strip()
if mode == "hold":
    sys.stdin.read()  # held until the drill closes the pipe, so a landing meets it still running
if mode == "red":
    print("FAILED tests/test_invariants.py::test_every_route_is_scoped - assert 1 == 2")
    print("1 failed, 3 passed")
    sys.exit(1)
print("4 passed")
"""


def set_suite(repo, suite):
    path = repo / ".claude" / "harness-config.json"
    c = json.loads(path.read_text(encoding="utf-8"))
    c["gates"] = dict(c.get("gates") or {}, suite=suite)
    if not suite:
        c["gates"].pop("suite")
    path.write_text(json.dumps(c, indent=2), encoding="utf-8")


def hb(cwd, *args):
    rc, o, e = sh([sys.executable, HB, *args], cwd=str(cwd),
                  env={"HB_GH_STUB": str(ROOT / "drills" / "fixture" / "gh_stub.py"), "PYTHONIOENCODING": "utf-8"})
    return rc, last_json(o) or {"_raw": o[-400:], "_err": e[-400:]}


def pushed(repo, branch):
    return bool(sh(["git", "-C", str(repo), "ls-remote", "origin", branch])[1].strip())


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-landing-suite-drill-"))
    try:
        repo = with_ci(make_repo(tmp))
        suite = tmp / "suite.py"
        suite.write_text(SUITE, encoding="utf-8")
        mode, runs = tmp / "suite-mode", tmp / "suite-runs.log"
        set_suite(repo, [{"name": "backend", "argv": ["python", str(suite)]}])
        rc, d = hb(repo, "worktree", "open", "whole-suite")
        wt = Path(d.get("worktree") or "")
        branch = "here/whole-suite"
        g = ["git", "-C", str(wt), "-c", "user.email=d@d", "-c", "user.name=d"]
        (wt / "docs" / "fix.md").write_text("the fix\n", encoding="utf-8")
        subprocess.run(g + ["add", "docs/fix.md"], capture_output=True)
        subprocess.run(g + ["commit", "-qm", "the fix", "--", "docs/fix.md"], capture_output=True)
        count = lambda: len(runs.read_text(encoding="utf-8").splitlines()) if runs.exists() else 0  # noqa: E731

        print("drill LS1 - a red whole suite: the landing refuses, names the failure, and pushes nothing")
        mode.write_text("red", encoding="utf-8")
        rc, ld = hb(wt, "land")
        failures = ld.get("failures") or [{}]
        check("red: the landing refuses", rc == 2 and ld.get("verdict") == "refused" and "local suite" in str(ld.get("why")),
              str(ld)[:400])
        check("red: the failure is named by its gate, its exit and its red test id",
              failures[0].get("name") == "suite: backend" and failures[0].get("true_exit") == 1
              and failures[0].get("red_ids") == ["tests/test_invariants.py::test_every_route_is_scoped"]
              and Path(failures[0].get("artifact") or "").is_file(), str(failures)[:400])
        check("red: nothing reached CI, the branch is not pushed", not pushed(repo, branch))

        print("drill LS2 - a green whole suite: the landing pushes and lands; at an unchanged tree it reads the green back")
        mode.write_text("green", encoding="utf-8")
        before = count()
        rc, ld = hb(wt, "land")
        check("green: the landing lands and pushes", rc == 0 and ld.get("verdict") != "refused" and pushed(repo, branch),
              str(ld)[:400])
        check("green: a red at the same tree ran again, it was not read back", count() == before + 1, str(count()))
        rc, ld = hb(wt, "land")
        check("unchanged: a second landing at the same tree reuses the green and runs nothing",
              rc == 0 and count() == before + 1, f"rc={rc} runs={count()} {str(ld)[:300]}")
        (wt / "docs" / "fix.md").write_text("the fix, amended\n", encoding="utf-8")
        subprocess.run(g + ["commit", "-qm", "amend", "--", "docs/fix.md"], capture_output=True)
        rc, ld = hb(wt, "land")
        check("moved: a new tip runs the suite again", rc == 0 and count() == before + 2, f"rc={rc} runs={count()}")

        print("drill LS4 - `hb suite` beside the audit writes the receipt the landing reads; a stale or red one is run again")
        def commit(text):
            (wt / "docs" / "fix.md").write_text(text, encoding="utf-8")
            subprocess.run(g + ["commit", "-qm", text, "--", "docs/fix.md"], capture_output=True)
        commit("a final tip")
        rc, sd = hb(wt, "suite")
        check("suite alone: green at the tip", rc == 0 and sd.get("verdict") == "green" and count() == before + 3, str(sd)[:300])
        rc, ld = hb(wt, "land")
        check("suite alone, then land: the landing reads its receipt and runs nothing", rc == 0 and count() == before + 3,
              f"rc={rc} runs={count()} {str(ld)[:300]}")
        commit("a later tip")
        rc, sd = hb(wt, "suite")
        (wt / "docs" / "fix.md").write_text("an edit after the suite", encoding="utf-8")
        rc, ld = hb(wt, "land")
        check("an uncommitted edit after the suite: the landing runs it again", rc == 0 and count() == before + 5,
              f"rc={rc} runs={count()}")
        subprocess.run(g + ["checkout", "--", "docs/fix.md"], capture_output=True)
        commit("a red tip")
        mode.write_text("red", encoding="utf-8")
        rc, sd = hb(wt, "suite")
        check("suite alone, red: it says so", rc == 2 and sd.get("verdict") == "not green", str(sd)[:300])
        mode.write_text("green", encoding="utf-8")
        rc, ld = hb(wt, "land")
        check("a red receipt is never read back: the landing runs it again", rc == 0 and count() == before + 7,
              f"rc={rc} runs={count()}")
        commit("a held tip")
        mode.write_text("hold", encoding="utf-8")
        held = subprocess.Popen([sys.executable, HB, "suite"], cwd=str(wt), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        deadline = time.time() + 60
        while count() < before + 8 and time.time() < deadline:
            time.sleep(0.2)
        rc, ld = hb(wt, "land")
        check("a landing while the suite still runs at this tree refuses, saying so, and starts no second run",
              rc == 2 and "still running" in str(ld.get("failures")) and count() == before + 8, f"rc={rc} runs={count()} {str(ld)[:300]}")
        held.communicate(input=b"", timeout=120)
        mode.write_text("green", encoding="utf-8")
        rc, ld = hb(wt, "land")
        check("once it ends green, the landing reads its receipt and runs nothing", rc == 0 and count() == before + 8,
              f"rc={rc} runs={count()} {str(ld)[:300]}")

        print("drill LS3 - no suite declared: the landing lands with the gate UNMEASURED, never a pass")
        set_suite(repo, None)
        (wt / "docs" / "fix.md").write_text("the fix, again\n", encoding="utf-8")
        subprocess.run(g + ["commit", "-qm", "again", "--", "docs/fix.md"], capture_output=True)
        rc, ld = hb(wt, "land")
        record = Path(ld.get("record") or "")
        text = record.read_text(encoding="utf-8") if record.is_file() else ""
        check("no suite: the landing lands and the record says the suite is unmeasured, by name",
              rc == 0 and "no local suite: gates.suite is not set" in text, f"rc={rc} {str(ld)[:300]}")
        check("no suite: nothing ran", count() == before + 8, str(count()))
    except Exception as ex:  # noqa: BLE001 - a raise is a named failure of the drill
        import traceback
        traceback.print_exc()
        FAIL.append(f"raised {ex.__class__.__name__}: {ex}")
    finally:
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
