#!/usr/bin/env python
"""Drill of many readers, one adjudicator: the first read of a diff fans out to every configured reader,
their claims fold by evidence, and the adjudicator adopts or refutes each; a reader that cannot run is
named; a re-read uses `review.rereads`; an OpenAI-compatible endpoint reads a bundle trimmed by whole files."""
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
import threading  # noqa: E402
import time  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

from fixture.common import ENGINE, FAIL, HB, PASS, check, free_port, last_json, make_repo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
FAKE_SEAT = str(ENGINE / "hb" / "runner" / "fake_seat.py")
KEY = "drill-key-never-written"


def hb(cwd, *args, env=None):
    p = subprocess.run([sys.executable, HB, *args], capture_output=True, text=True, cwd=str(cwd),
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})})
    return p.returncode, last_json(p.stdout) or {"_raw": p.stdout[-400:], "_err": p.stderr[-400:]}


def commit(tree, msg, files):
    g = ["git", "-C", str(tree), "-c", "user.email=d@d", "-c", "user.name=d"]
    for rel, text in files.items():
        (Path(tree) / rel).write_text(text, encoding="utf-8")
    subprocess.run(g + ["add", *files], capture_output=True)
    subprocess.run(g + ["commit", "-qm", msg, "--", *files], capture_output=True)


def configure(repo, **keys):
    path = repo / ".claude" / "harness-config.json"
    c = json.loads(path.read_text(encoding="utf-8"))
    c.update(keys)
    path.write_text(json.dumps(c, indent=2), encoding="utf-8")


def finding(fid, title, quote=None, absence=None, **extra):
    return {"id": fid, "severity": "P1", "class": None, "title": title, "summary": title, "quote": quote,
            "absence": absence, "status": "open", "fixed_at": None, **extra}


class Endpoint(BaseHTTPRequestHandler):
    """An OpenAI-compatible stand-in: the first call is a rate limit with Retry-After, the next a canned reply."""
    calls = []
    reply = ""

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Endpoint.calls.append({"at": time.time(), "auth": self.headers.get("Authorization"), "body": body})
        if len(Endpoint.calls) == 1:
            self.send_response(429)
            self.send_header("Retry-After", "1")
            self.end_headers()
            self.wfile.write(b'{"error": "slow down"}')
            return
        data = json.dumps({"choices": [{"message": {"content": Endpoint.reply}}],
                           "usage": {"prompt_tokens": 10, "completion_tokens": 5}}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="hb-readers-drill-"))
    repo = make_repo(tmp)
    commit(repo, "a large file", {"docs/big.md": "".join(f"line {n} of a file too large for the bundle\n" for n in range(2000))})
    subprocess.run(["git", "-C", str(repo), "push", "-q", "origin", "dev"], capture_output=True)
    configure(repo, review={"readers": ["fake", "fake_b", "ghost"], "adjudicator": "fake"},
              runtimes={"fake_b": {"cmd": ["python", FAKE_SEAT], "brief": "stdin", "browser": "none", "usage": "none"},
                        "ghost": {"cmd": ["no-such-reader-cli"], "brief": "stdin"}})
    rc, d = hb(repo, "worktree", "open", "two-readers", "--no-venue")
    wt = Path(d.get("worktree") or "")
    run_dir = repo / ".context" / "harness" / "runs" / (d.get("run_id") or "x")
    commit(wt, "the fix", {"docs/fix.md": "breaks are counted once\nthe total is cached\n"})
    shared = {"file": "docs/fix.md", "line": 1, "text": "breaks are counted once"}
    script = {
        "review.fake": {"mode": "ok", "report": {"findings": [
            finding("F1", "The count is hard-coded.", quote=shared),
            finding("F2", "The cache never expires.", quote={"file": "docs/fix.md", "line": 2, "text": "the total is cached"})]}},
        "review.fake_b": {"mode": "ok", "report": {"findings": [
            finding("F1", "Breaks are counted by a constant.", quote=dict(shared, text="breaks  are counted once")),
            finding("F2", "No test pins the count.", absence={"where": "tests/", "search": "counted once", "hits": 0})]}},
        "review.1": {"mode": "ok", "report": {"findings": [finding("F1", "The count is hard-coded.", quote=shared)],
                                             "refuted": [{"id": "F2", "reason": "the cache is cleared on every write two lines down"}]}},
        "review.2": {"mode": "ok", "report": {"findings": [finding("F1", "The count is hard-coded.", quote=shared, status="fixed",
                                                                   fixed_at="docs/fix.md:1 @ tip")]}},
    }
    sp = tmp / "fake-script.json"
    sp.write_text(json.dumps(script), encoding="utf-8")
    env = {"FAKE_SCRIPT": str(sp)}

    print("drill R1 - the first read fans out: two readers fold by evidence, one adjudicates, one cannot run")
    rc, r = hb(wt, "review", "--here", "breaks are counted once", "--rate-limit-wait-min", "0", env=env)
    by_id = {f.get("id"): f for f in r.get("findings") or []}
    readers = r.get("readers") or {}
    check("fan-out: the review read and the adjudicator's report is the receipt", rc == 0 and r.get("verdict") == "ok", str(r)[:400])
    check("fan-out: the shared quote is one finding found by both readers",
          (by_id.get("F1") or {}).get("found_by") == ["fake", "fake_b"], str(by_id.get("F1"))[:300])
    check("fan-out: a claim the adjudicator refuted leaves the findings and stays in the record with its reason",
          "F2" not in by_id and [(c.get("id"), c.get("found_by"), c.get("reason")) for c in readers.get("refuted") or []]
          == [("F2", ["fake"], "the cache is cleared on every write two lines down")], str(readers.get("refuted"))[:300])
    check("fan-out: a claim the adjudicator said nothing of stands, found by its one reader",
          (by_id.get("F3") or {}).get("found_by") == ["fake_b"] and (by_id.get("F3") or {}).get("unanswered") is True, str(by_id.get("F3"))[:300])
    check("fan-out: the reader that cannot run is named, never a silent two of three",
          readers.get("ran") == ["fake", "fake_b"] and [n.get("runtime") for n in readers.get("not_run") or []] == ["ghost"]
          and "no-such-reader-cli" in str(readers.get("not_run")), str(readers)[:400])
    reader_brief = (run_dir / "seats" / "review.fake_b-1" / "brief.md").read_text(encoding="utf-8")
    adj_brief = (run_dir / "seats" / "review-1" / "brief.md").read_text(encoding="utf-8")
    check("fan-out: a reader's brief says it may be one of several and carries no adjudication section",
          "one of several" in reader_brief and "## Adjudication" not in reader_brief, reader_brief[:300])
    check("fan-out: the adjudicator's brief carries its section and the folded claims",
          "## Adjudication" in adj_brief and "## Claims to adjudicate" in adj_brief, adj_brief[:300])

    print("drill R2 - a re-read uses review.rereads, sees the diff since its last read, and keeps who found what")
    commit(wt, "the fix, again", {"docs/fix.md": "breaks are counted by the shift\nthe total is cached\n"})
    rc, r2 = hb(wt, "review", "--here", "breaks are counted once", "--rate-limit-wait-min", "0", env=env)
    readers2 = r2.get("readers") or {}
    reread_brief = (run_dir / "seats" / "review-2" / "brief.md").read_text(encoding="utf-8")
    check("re-read: one reader, the adjudicator, and no second fan-out",
          rc == 0 and readers2.get("read") == "re-read" and readers2.get("configured") == ["fake"]
          and not (run_dir / "seats" / "review.fake_b-2").exists(), str(readers2)[:300])
    check("re-read: the brief carries the diff since the last read and the findings so far",
          "## Diff since your last read" in reread_brief and "## Findings so far" in reread_brief, reread_brief[:200])
    check("re-read: a finding keeps the readers that first found it",
          [(f.get("id"), f.get("found_by")) for f in r2.get("findings") or []] == [("F1", ["fake", "fake_b"])], str(r2.get("findings"))[:300])

    print("drill R3 - the PR body and the record page print who found what, the readers that ran, and the refuted")
    rc, ld = hb(wt, "land", "--shadow", env=dict(env, HB_GH_STUB=str(ROOT / "drills" / "fixture" / "gh_stub.py")))
    body = (run_dir / "evidence" / "pr-body.md").read_text(encoding="utf-8") if (run_dir / "evidence" / "pr-body.md").exists() else ""
    check("pr body: each read's count of readers that ran against those configured, and the not run by name",
          "- first read: 2 of 3 readers ran (fake, fake_b), adjudicated by fake" in body and "- not run: ghost: missing:" in body
          and "- re-read read: 1 of 1 readers ran (fake)" in body, body[-1200:])
    check("pr body: each finding prints its readers, and a refuted claim its reason",
          "found by 2: fake, fake_b" in body and "- refuted F2 (P1): The cache never expires. (found by 1: fake): the cache is" in body, body[-1200:])
    page = subprocess.run([sys.executable, "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); from hb.record import view; "
                           "print(json.dumps(view.run(sys.argv[2])['review']))", str(ENGINE), d.get("run_id") or "x"],
                          capture_output=True, text=True, cwd=str(repo), encoding="utf-8")
    page_review = last_json(page.stdout)
    check("page: the record page prints the same lines through the one function",
          "first read: 2 of 3 readers ran (fake, fake_b), adjudicated by fake" in (page_review.get("readers") or [])
          and any("found by 2: fake, fake_b" in f.get("line", "") for f in page_review.get("findings") or []), page.stdout[-400:] + page.stderr[-400:])

    print("drill R4 - an OpenAI-compatible reader: a bundle trimmed by whole files, one retry after Retry-After")
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Endpoint)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Endpoint.reply = "Here is the report.\n```json\n" + json.dumps({"scope": "the bundle", "goal_verdict": {"met": True, "misses": []},
        "findings": [finding("F1", "The small file says nothing yet.", quote={"file": "docs/small.md", "line": 1, "text": "small"})]}) + "\n```\n"
    configure(repo, review={"readers": ["endpoint"]},
              runtimes={"endpoint": {"kind": "openai-compatible", "base_url": f"http://127.0.0.1:{port}/v1", "model": "stub",
                                     "key_env": "HB_DRILL_ENDPOINT_KEY", "context_tokens": 10000}})
    rc, a = hb(repo, "worktree", "open", "endpoint-read", "--no-venue")
    awt = Path(a.get("worktree") or "")
    big = (awt / "docs" / "big.md").read_text(encoding="utf-8").replace("line 7 of", "line seven of")
    commit(awt, "a small change", {"docs/small.md": "small\n", "docs/big.md": big})
    rc, r4 = hb(awt, "review", "--here", "the small file exists", "--rate-limit-wait-min", "0",
                env={"HB_DRILL_ENDPOINT_KEY": KEY})
    server.shutdown()
    arun = repo / ".context" / "harness" / "runs" / (a.get("run_id") or "x")
    bundle = (arun / "seats" / "review-1" / "bundle.md").read_text(encoding="utf-8") if (arun / "seats" / "review-1" / "bundle.md").exists() else ""
    f4 = (r4.get("findings") or [{}])[0]
    check("endpoint: the report parsed from the fenced reply is the review, its finding bundle-only",
          rc == 0 and r4.get("verdict") == "ok" and f4.get("bundle_only") is True and f4.get("found_by") == ["endpoint"], str(r4)[:400])
    check("endpoint: a 429 is retried once, after the Retry-After it named, with the key from the environment",
          len(Endpoint.calls) == 2 and Endpoint.calls[1]["at"] - Endpoint.calls[0]["at"] >= 1.0
          and all(c["auth"] == f"Bearer {KEY}" for c in Endpoint.calls) and Endpoint.calls[1]["body"]["model"] == "stub",
          str([(c["at"], c["auth"]) for c in Endpoint.calls]))
    check("endpoint: the bundle carries the diff and the touched file, and names the file it left out whole",
          "## Diff" in bundle and "## File docs/small.md" in bundle and "## File docs/big.md" not in bundle
          and "## Left out of this bundle" in bundle and "`docs/big.md`" in bundle, bundle[-600:])
    leaked = [p for p in arun.rglob("*") if p.is_file() and KEY in p.read_text(encoding="utf-8", errors="replace")]
    check("endpoint: the key is written nowhere in the run's record", not leaked, str(leaked))

    print(f"\n{'=' * 52}\n  {len(PASS)} passed · {len(FAIL)} failed" + (f"  -> {FAIL}" if FAIL else "  SUITE GREEN") + f"\n{'=' * 52}")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"TRUE_EXIT={1 if FAIL else 0}")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
