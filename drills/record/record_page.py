#!/usr/bin/env python
"""Drill of the live map: every product's open runs are readable at one address while they are live.
Pins: `hb decide` keeps each decision once with its tip, the page's JSON for the run carries the list
with each step's state, the decisions and the landing, and the PR body carries the same decisions (RP1 to
RP3); the map lists each product on the machine with its runs, the stage each is at, and the thread and
session that drive it, and reads the inside of a session off its transcript (RP4)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "drills"))

import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

from fixture.common import HB, PASS, FAIL, check, last_json, make_repo  # noqa: E402

ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "HB_GH_STUB": str(ROOT / "drills" / "fixture" / "gh_stub.py"),
       "HB_THREAD_ID": "thread-7", "HB_SESSION_ID": "5e55105e-0000-4000-8000-000000000001"}
SESSION = ENV["HB_SESSION_ID"]
# a session's transcript as its host writes it: one line per message, each tool call among them
TRANSCRIPT = [
    {"type": "mode", "mode": "normal", "sessionId": SESSION},
    {"type": "assistant", "timestamp": "2026-01-01T10:00:00.000Z", "message": {"model": "a-model", "usage": {"input_tokens": 1200},
     "content": [{"type": "text", "text": "Reading the brief."},
                 {"type": "tool_use", "name": "Read", "input": {"file_path": "C:/repo/docs/BRIEF.md"}}]}},
    {"type": "assistant", "timestamp": "2026-01-01T10:01:00.000Z", "message": {"model": "a-model", "usage": {"input_tokens": 2400},
     "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "pytest -q", "description": "Run the tests"}},
                 {"type": "tool_use", "name": "Skill", "input": {"skill": "tdd"}},
                 {"type": "tool_use", "name": "mcp__browser__navigate", "input": {"url": "http://localhost"}}]}},
]


def hb(cwd, *args):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env=ENV)
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}


def get(port, path):
    deadline = time.time() + 20
    while True:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except OSError:
            if time.time() > deadline:
                return None, ""
            time.sleep(0.2)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-record-page-drill-"))
    repo = make_repo(tmp)
    # the machine's product list and the host's transcripts are the drill's own, never the owner's
    ENV.update(HB_VERSIONS_DIR=str(tmp / "home"), CLAUDE_CONFIG_DIR=str(tmp / "host"))
    port = json.loads((repo / ".claude" / "harness-config.json").read_text(encoding="utf-8"))["page"]["port"]
    brief = tmp / "BRIEF.md"
    brief.write_text("1. Count breaks once.\n2. Say why in the lore.\n", encoding="utf-8")
    rc, opened = hb(repo, "worktree", "open", "record-page", "--brief", str(brief))
    wt, run_id = Path(opened.get("worktree") or ""), opened.get("run_id") or ""
    (wt / "docs" / "fix.md").write_text("breaks are counted once\n", encoding="utf-8")
    g = ["git", "-C", str(wt), "-c", "user.email=d@d", "-c", "user.name=d"]
    subprocess.run(g + ["add", "docs/fix.md"], capture_output=True)
    subprocess.run(g + ["commit", "-qm", "the fix", "--", "docs/fix.md"], capture_output=True)

    print("drill RP1 - hb decide keeps the session's decisions in the journal, each once, with its tip")
    rc1, d1 = hb(wt, "decide", "Kept the old name for the column; renaming it breaks two readers.")
    rc2, d2 = hb(wt, "decide", "Counted a split break as one break, as the brief's example reads.")
    rc3, d3 = hb(wt, "decide", "Kept the old name for the column; renaming it breaks two readers.")
    rce, de = hb(wt, "decide", "   ")
    check("decide: two decisions, the repeat kept once, each with the tip it was made at",
          rc1 == rc2 == rc3 == 0 and [x.get("text") for x in d3.get("decisions") or []]
          == ["Kept the old name for the column; renaming it breaks two readers.",
              "Counted a split break as one break, as the brief's example reads."]
          and all(len(x.get("tip") or "") == 40 for x in d3.get("decisions") or []), str(d3)[:400])
    check("decide: an empty line is refused", rce == 2 and de.get("verdict") == "refused", str(de)[:200])

    print("drill RP2 - land --shadow carries the decisions in the PR body")
    receipt = tmp / "suite.log"
    receipt.write_text("TRUE_EXIT=0\n", encoding="utf-8")
    rc, ld = hb(wt, "land", "--shadow", "--item", "B1", "WORKS", str(receipt), "--changelog", "Breaks are counted once.")
    body_path = repo / ".context" / "harness" / "runs" / run_id / "evidence" / "pr-body.md"
    body = body_path.read_text(encoding="utf-8") if body_path.exists() else ""
    check("land: the shadow landing books the step nothing measured UNMEASURED, refusing nothing",
          rc == 0 and ld.get("gaps") == [] and (ld.get("receipts") or {}).get("UNMEASURED") == 1, str(ld)[:300])
    check("land: the PR body has the Decisions section with both lines and their tips",
          "## Decisions the session made" in body and "- Kept the old name for the column; renaming it breaks two readers. (at " in body
          and "- Counted a split break as one break" in body, body[:1200])

    print("drill RP3 - the page's JSON for the run carries the steps, the decisions and the landing")
    other = make_repo(tmp / "second")
    cfg_path = other / ".claude" / "harness-config.json"
    cfg_path.write_text(json.dumps(dict(json.loads(cfg_path.read_text(encoding="utf-8")), repo="drill/second")), encoding="utf-8")
    hb(other, "worktree", "open", "elsewhere", "--no-venue")
    (tmp / "home").mkdir(exist_ok=True)
    (tmp / "home" / "products.json").write_text(json.dumps([str(repo), str(other), str(tmp / "gone")]), encoding="utf-8")
    (tmp / "home" / "page.json").write_text(json.dumps({"thread_url": "http://host.invalid/t/{thread}"}), encoding="utf-8")
    said = tmp / "host" / "projects" / "some-folder" / f"{SESSION}.jsonl"
    said.parent.mkdir(parents=True)
    said.write_text("\n".join(json.dumps(x) for x in TRANSCRIPT) + "\n", encoding="utf-8")
    server = subprocess.Popen([sys.executable, HB, "page", "--port", str(port)], cwd=str(repo), env=ENV,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        st, text = get(port, f"/api/run/drill/{run_id}")
        v = json.loads(text) if st == 200 else {}
        rows = [(s.get("item"), s.get("text"), s.get("state"), s.get("open")) for s in v.get("steps") or []]
        check("page: each step with its state, B1 closed and B2 still open",
              rows == [("B1", "Count breaks once.", "WORKS", False), ("B2", "Say why in the lore.", "UNMEASURED", True)]
              and v.get("closed") == 1 and v.get("total") == 2, str(rows) + str(st))
        b1 = (v.get("steps") or [{}])[0]
        st_r, served = get(port, b1.get("receipt") or "/none")
        check("page: B1's receipt is linked and served from the run's evidence", st_r == 200 and served.strip() == "TRUE_EXIT=0",
              str(b1.get("receipt")))
        check("page: the decisions read as the PR body prints them",
              len(v.get("decisions") or []) == 2 and all(f"- {line}" in body for line in v["decisions"]), str(v.get("decisions")))
        landing = v.get("landing") or {}
        check("page: the landing's changelog, finish states and the PR body link",
              landing.get("changelog") == ["Breaks are counted once."] and (landing.get("finish") or {}).get("state")
              and landing.get("pr_body") == f"/file/drill/{run_id}/pr-body.md", str(landing)[:400])
        check("page: the gates read the landing's UNMEASURED line by name",
              any("UNMEASURED" in line for line in (v.get("gates") or {}).get("lines") or []), str(v.get("gates")))
        st_p, html = get(port, "/")
        check("page: one HTML file with no em dash in its copy", st_p == 200 and "<html" in html and "\u2014" not in html, str(st_p))
        st_x, _ = get(port, f"/file/drill/{run_id}/../journal.jsonl")
        check("page: nothing outside the run's evidence is served", st_x == 404, str(st_x))

        print("drill RP4 - the map: every product on the machine, each run's stage, its thread and its session")
        st_m, map_text = get(port, "/api/map")
        m = json.loads(map_text) if st_m == 200 else {}
        by = {p_["name"]: p_ for p_ in m.get("products") or []}
        row = next((r for r in (by.get("drill") or {}).get("live") or [] if r.get("id") == run_id), {})
        check("map: both products are listed with their open runs, and a product whose checkout is gone is not",
              sorted(by) == ["drill", "second"] and [r.get("id") for r in by["second"]["live"]] == ["here-elsewhere"], str(sorted(by)))
        check("map: the run's card says the stage it is at, what is done and left, and what it waits on",
              row.get("stage") in ("land", "audit", "build", "review") and "open" in (row.get("done") or [])
              and "demo" in (row.get("left") or []) and row.get("waiting") == "session" and row.get("next")
              and (row.get("closed"), row.get("total")) == (1, 2) and row.get("title") == "Breaks are counted once.", str(row)[:500])
        check("map: the card carries the thread and session that drive the run, and the machine's thread address",
              row.get("thread") == "thread-7" and row.get("session") == SESSION and m.get("thread_url") == "http://host.invalid/t/{thread}",
              f"{row.get('thread')} {row.get('session')} {m.get('thread_url')}")
        st_s, s_text = get(port, f"/api/session/{SESSION}")
        seen = json.loads(s_text) if st_s == 200 else {}
        kinds = {k: d.get("count") for k, d in (seen.get("kinds") or {}).items() if d.get("count")}
        check("session: what the session touched is read off its transcript, by kind, with the last call and its words",
              seen.get("found") and kinds == {"files": 1, "shell": 1, "skills": 1, "browser": 1}
              and (seen.get("now") or {}).get("kind") == "browser" and seen.get("saying") == "Reading the brief."
              and seen.get("mode") == "normal" and seen["kinds"]["shell"]["recent"] == ["Run the tests"], str(seen)[:500])
        st_n, n_text = get(port, "/api/session/no-such-session-0000")
        check("session: a session with no transcript on this machine says so", st_n == 200 and json.loads(n_text).get("found") is False, n_text[:200])
    finally:
        server.terminate()
        server.wait(timeout=20)

    print("drill RP5 - a server an older engine left running gives way to the caller's engine")
    sys.path.insert(0, str(ROOT / "engine"))
    here = os.getcwd()
    os.chdir(repo)
    try:
        from hb.record import pagehost
        calls, up = [], [True]
        pagehost.answering = lambda _port: up[0]
        pagehost.task_installed = lambda _port: False
        pagehost.stop = lambda _port: (calls.append("stop"), up.__setitem__(0, False), 1)[2]

        class Started:
            pid = 4242

            def poll(self):
                return None
        pagehost.spawn = lambda cmd, **kw: (calls.append("start"), up.__setitem__(0, True), Started())[2]
        pagehost.serving = lambda _port: str(pagehost.entry_path())
        same = pagehost.ensure_running(port)
        check("host: a server on this engine is left running", same.get("started") is None and calls == [], str(calls))
        pagehost.serving = lambda _port: "an/older/engine/hb.py"
        took = pagehost.ensure_running(port)
        check("host: a server on another engine is stopped and this engine's started in its place",
              calls == ["stop", "start"] and took.get("started") == 4242 and took.get("up") is True, f"{calls} {took}")
    finally:
        os.chdir(here)

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed" + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
