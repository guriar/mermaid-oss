#!/usr/bin/env python
"""Offline drill for the ledger receipt: a DIVERGED row needs a ruling and is counted apart, and
the tenant id follows the item's kind; the append rewrites the run's own file whole (T3) and the fold
appends every run's file to paths.ledger_file once and removes it (T4). Run:

    python drills/record/ledger_receipt.py

Throwaway git repo + state dir per run; never touches real state, never calls gh.
"""
import sys
from pathlib import Path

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
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HB_SRC = ENGINE / "hb.py"
HB_PKG = ENGINE / "hb"
PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail[:300]})" if detail and not cond else ""))


def hb(repo, *args, cwd=None):
    p = subprocess.run([sys.executable, str(repo / "hb.py"), *args], capture_output=True,
                       text=True, cwd=cwd or repo, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        data = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except json.JSONDecodeError:
        data = {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}
    return p.returncode, data


def git(repo, *args, env=None):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, env=env)


def rule(rid, proof, **more):
    return dict({"id": rid, "rev": 1, "says": f"rule {rid} holds", "proof": proof, "states": ["all"],
                 "cases": [{"id": f"{rid}-C", "when": "the venue opens", "then": "it holds", "boundary": "screen"}]}, **more)


# a contract file as products carry it: the slice carve's keys ride along and are read past
MANIFEST = json.dumps({"schema": "contract/v2", "wave": "drill", "slices": [{"key": "one", "gets": "x"}],
                       "states": [], "rulings": [],
                       "rules": [rule("DR-01", "eyes", slice="one"), rule("DR-02", "model", slice="one"),
                                 rule("DR-06", "test", slice="one")]})


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-train1-drill-"))
    repo = tmp / "repo"
    repo.mkdir()
    genv = {**os.environ, "GIT_AUTHOR_NAME": "d", "GIT_AUTHOR_EMAIL": "d@d",
            "GIT_COMMITTER_NAME": "d", "GIT_COMMITTER_EMAIL": "d@d"}
    git(repo, "init", "-q")
    (repo / ".gitignore").write_text("hb.py\nhb/\n.claude/\n.context/\n", encoding="utf-8")
    (repo / "docs" / "manifests").mkdir(parents=True)
    (repo / "docs" / "manifests" / "drill.json").write_text(MANIFEST, encoding="utf-8")
    (repo / "docs" / "ledger").mkdir(parents=True)
    (repo / "docs" / "ledger" / "delivery.jsonl").write_text("", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "seed", env=genv)
    git(repo, "branch", "-M", "main")
    shutil.copy(HB_SRC, repo / "hb.py")
    shutil.copytree(HB_PKG, repo / "hb", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    (repo / ".claude").mkdir()
    (repo / ".claude" / "harness-config.json").write_text(json.dumps({
        "repo": "drill/drill", "default_branch": "main",
        "state_dir": ".context/harness", "engine_dir": ".claude/harness",
        "commands_dir": ".claude/commands",
        "paths": {"manifest_dir": "docs/manifests", "ledger_file": "docs/ledger/delivery.jsonl"},
        "deploy": {"workflow_on_main": "Deploy", "readiness": "run-conclusion"},
        "ci": {"gate_check": "CI Gate", "watch_backoff_s": [1],
               "outage_probe": "https://api.github.com/rate_limit",
               "status_page": "https://www.githubstatus.com/api/v2/status.json"},
        "tiers": {}, "watchdog": {"stale_min": 15, "ago_red_s": 90, "max_slice_wall_h": 3,
                                  "context_window_by_model": {"fable": 15000000, "opus": 1000000}},
        "review_gate": {"enabled": True, "critical_paths": [],
                        "size_hold": {"file_lines": 30, "function_lines": 10}},
        "dep_parity": {"requirements": "req.txt", "venv_python": sys.executable,
                       "critical_pins": ["pip"]},
        "qa": {"mock_llm": {"script": "mock.py", "base_url": "", "min_turn_window_s": 8}},
        "parallel": {"builder_slots": 3},
    }), encoding="utf-8")
    state = repo / ".context" / "harness"
    (state / "evidence" / "9001").mkdir(parents=True)
    (state / "evidence" / "9001" / "tree.txt").write_text("tree", encoding="utf-8")

    print("drill T2 - ledger receipt: DIVERGED needs a ruling and is counted apart")
    common = ["ledger", "receipt", "--issue", "9001", "--slug", "drill", "--item", "DR-01", "--sha", "deadbeef",
              "--tenant-id", "tenant-1", "--situation", "a fresh venue", "--observed", "built to R7",
              "--evidence", str(state / "evidence" / "9001" / "tree.txt")]
    rc, d = hb(repo, *common, "--state", "DIVERGED")
    check("DIVERGED without --ruling refused", rc == 2 and d.get("verdict") == "diverged-without-ruling", str(d)[:300])
    rc, d = hb(repo, *common, "--state", "DIVERGED", "--ruling", "dk-7")
    check("DIVERGED with --ruling files", rc == 0, str(d)[:300])
    rows = [json.loads(ln) for ln in (state / "evidence" / "9001" / "receipts.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    check("the row carries the ruling", rows and rows[-1].get("state") == "DIVERGED" and rows[-1].get("ruling") == "dk-7", str(rows[-1:])[:300])
    check("a row with no --served-sha records the served sha as not given",
          (rows[-1].get("env_identity") or {}).get("served_sha") == "not given", str(rows[-1:])[:300])
    check("a row joins its rule at the contract's rev and writes no wave or source",
          rows[-1].get("rev") == 1 and rows[-1].get("manifest", "").endswith("drill.json")
          and "wave" not in rows[-1] and "source" not in rows[-1], str(rows[-1:])[:300])
    rc, d = hb(repo, *common, "--state", "DIVERGED", "--ruling", "dk-7", "--substate", "failed")
    check("DIVERGED refuses a substate", rc == 2, str(d)[:200])

    print("drill T2b - ledger receipt: the tenant id follows the item's kind")
    receipts = state / "evidence" / "9001" / "receipts.jsonl"
    # T3 counts this file's rows; the rows booked here are put back after
    kept = receipts.read_text(encoding="utf-8")
    plain = ["ledger", "receipt", "--issue", "9001", "--slug", "drill", "--sha", "deadbeef", "--state", "WORKS",
             "--situation", "the parity test seeds its own venue state", "--observed", "every diff empty",
             "--evidence", str(state / "evidence" / "9001" / "tree.txt")]
    rc, d = hb(repo, *plain, "--item", "DR-06", "--no-venue", "read from a unit pin")
    rows = [json.loads(ln) for ln in (state / "evidence" / "9001" / "receipts.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    ident = (rows[-1].get("env_identity") or {}) if rows else {}
    check("a test rule read from a unit pin books with no tenant id", rc == 0 and rows[-1].get("item") == "DR-06", str(d)[:300])
    check("its row names no tenant and says why", ident.get("tenant_id") is None and ident.get("tenant_basis") == "no-venue"
          and ident.get("no_venue"), str(ident)[:300])
    rc, d = hb(repo, *plain, "--item", "DR-02")
    check("a chat-verb item with no tenant id is still refused", rc == 2 and d.get("verdict") == "no-tenant-identity", str(d)[:300])
    rc, d = hb(repo, *plain, "--item", "DR-02", "--no-venue", "read from a unit pin")
    check("--no-venue never excuses a venue-driven kind", rc == 2 and d.get("verdict") == "no-tenant-identity", str(d)[:300])
    rc, d = hb(repo, *plain, "--item", "DR-01", "--tenant-id", "tenant-1", "--served-sha", "e39accb7")
    rows = [json.loads(ln) for ln in (state / "evidence" / "9001" / "receipts.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    ident = (rows[-1].get("env_identity") or {}) if rows else {}
    check("a screen row with its tenant books as measured", rc == 0 and ident.get("tenant_basis") == "measured",
          str(rows[-1:])[:300])
    check("the served sha the caller gave is the row's", ident.get("served_sha") == "e39accb7"
          and ident.get("status") == "measured", str(ident)[:300])
    receipts.write_text(kept, encoding="utf-8")

    print("drill T3 - ledger append: the named run's receipts are the run's own file, rewritten whole")
    ledger = repo / "docs" / "ledger" / "delivery.jsonl"
    run_file = repo / "docs" / "ledger" / "runs" / "here-drill.jsonl"
    lines = lambda p: [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()] if p.exists() else []  # noqa: E731
    rc, d = hb(repo, "ledger", "append")
    check("an append that names no run is refused", rc == 2 and d.get("verdict") == "append-unscoped", str(d)[:300])
    rc, d = hb(repo, "ledger", "append", "--issues", "9001")
    check("an append that names no run file is refused", rc == 2 and d.get("verdict") == "append-no-run", str(d)[:300])
    rc, d = hb(repo, "ledger", "append", "--issues", "9001", "--run", "here-drill")
    events = lines(run_file)
    check("the latest row per item is written to the run's own file, carrying no wave or source",
          rc == 0 and d.get("appended") == 1 and len(events) == 1 and events[-1].get("item") == "DR-01"
          and "wave" not in events[-1] and "source" not in events[-1], str(d)[:300])
    check("the append never writes paths.ledger_file", ledger.read_bytes() == b"", str(ledger.read_bytes()[:200]))
    rc, d = hb(repo, "ledger", "append", "--issues", "9001", "--run", "here-drill")
    check("a second append rewrites the run's file, one row per item, never a second copy",
          rc == 0 and [e.get("item") for e in lines(run_file)] == ["DR-01"], str(lines(run_file))[:300])

    print("drill T4 - ledger fold: every run's file appended to paths.ledger_file once, and removed")
    booked = lines(run_file)
    rc, d = hb(repo, "ledger", "fold")
    check("dry run: names the run files and the rows, and touches nothing",
          rc == 0 and d.get("verdict") == "dry run" and d.get("runs") == ["docs/ledger/runs/here-drill.jsonl"]
          and d.get("rows") == 1 and run_file.exists() and ledger.read_bytes() == b"", str(d)[:300])
    rc, d = hb(repo, "ledger", "fold", "--write")
    check("write: the run's rows go onto the end of paths.ledger_file and the run's file goes",
          rc == 0 and d.get("verdict") == "folded" and lines(ledger) == booked and not run_file.exists(), str(d)[:300])
    folded = ledger.read_bytes()
    again = repo / "docs" / "ledger" / "runs" / "here-again.jsonl"
    fresh = dict(booked[0], event_id="e-fresh", receipt_id="r-fresh", item="DR-06")
    again.write_text(json.dumps(booked[0]) + "\n" + json.dumps(fresh) + "\n", encoding="utf-8")
    rc, d = hb(repo, "ledger", "fold", "--write")
    check("write: a row the ledger already holds by its receipt is not appended twice, the file before is kept",
          rc == 0 and d.get("already") == 1 and d.get("rows") == 1 and ledger.read_bytes().startswith(folded)
          and [e.get("item") for e in lines(ledger)] == ["DR-01", "DR-06"] and not again.exists(), str(d)[:300])
    rc, d = hb(repo, "ledger", "fold", "--write")
    check("write: with no run files there is nothing to fold", rc == 0 and d.get("verdict") == "nothing to fold", str(d)[:300])
    rc, d = hb(repo, "ledger", "append", "--issues", "9001", "--run", "here-drill")
    check("append: a receipt already folded into a ledger that carries rows is not booked again",
          rc == 0 and d.get("appended") == 0 and d.get("already_present") == 1 and lines(run_file) == [], str(d)[:300])

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed"
          + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
