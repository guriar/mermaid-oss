"""hb.record.view - a factory run as the owner reads it, from its journal and the files it left.

One reader for the record page and the closeout: the run's list with each step's state, the session's
decisions, the review's findings, the gates the landing booked, the audit's rows with their red
pictures, and the landing. It writes nothing and decides nothing: a line the PR body also prints comes
from the function that prints it there (prbody, firstscreen, pictures, steps).
"""
import contextlib
import functools
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from hb.record import firstscreen
from hb.record import pictures
from hb.record import prbody
from hb.record import steps
from hb.record.journal import fold, runs_dir
from hb.rig import gitops
from hb.rig.common import report_text

# the beats whose runs the page lists: a factory run (`hb worktree open`) and a revert (`hb revert`)
FACTORY = ("here", "revert")
CLOSED = ("WORKS", "BROKEN", "UNMEASURED")
NOT_BOOKED = "not measured yet: the landing books the gates"


@functools.lru_cache(maxsize=1)
def _own_root():
    """The runs folder of the product the caller stands in, found once: finding it asks git."""
    return runs_dir()


# another product's runs folder and the address its files are served under, while the map reads it
_AT = {"root": None, "files": "/file"}


def root():
    return _AT["root"] or _own_root()


@contextlib.contextmanager
def at(runs, files):
    """Read another product's runs inside the block: the one page shows every product on the machine."""
    was = dict(_AT)
    _AT.update(root=Path(runs), files=files)
    try:
        yield
    finally:
        _AT.update(was)


def _file(run_id, rel):
    return f"{_AT['files']}/{run_id}/{rel}"


def _events(run_dir):
    p = Path(run_dir) / "journal.jsonl"
    evs = []
    for line in (p.read_text(encoding="utf-8").splitlines() if p.is_file() else []):
        try:
            evs.append(json.loads(line))
        except ValueError:
            continue
    return evs


def _json(path):
    try:
        return json.loads(report_text(path))
    except (OSError, ValueError):
        return None


def finish_of(events):
    """The run's finish states as the journal holds them: the last `finish` event of each
    state (record-published, run-complete or run-stopped, mergeable or not-mergeable), and
    `state`, the furthest one reached."""
    out = {"record": None, "run": None, "merge": None, "state": None}
    for ev in events:
        if ev.get("kind") != "finish":
            continue
        st = ev.get("state")
        if st == "record-published":
            out["record"] = ev.get("record")
        elif st in ("run-complete", "run-stopped"):
            out["run"] = ev.get("run")
        elif st in ("mergeable", "not-mergeable"):
            out["merge"], out["why"] = ev.get("merge"), ev.get("why")
        out["state"] = st
    return out


def overlaid_findings(run_dir, until=None):
    """Every review's findings overlaid by id in the order the reports were written, so a later review
    that marks one fixed closes it and one it never mentions stays open; and the last review report.
    `until` names a review seat: the overlay stops there."""
    seats = Path(run_dir) / "seats"
    by_id, last = {}, None
    stop = seats / str(until) / "report.json" if until else None
    reviews = [d for d in seats.iterdir() if d.name.startswith("review-") and (d / "report.json").exists()] \
        if seats.exists() else []
    if stop is not None and stop.exists():
        reviews = [d for d in reviews if (d / "report.json").stat().st_mtime <= stop.stat().st_mtime]
    # in the order the reports were written: a review seeded by hand carries any number
    for d in sorted(reviews, key=lambda x: (x / "report.json").stat().st_mtime):
        rep = _json(d / "report.json")
        if rep is None:
            continue
        for f in rep.get("findings") or []:
            if f.get("id"):
                by_id[f["id"]] = f
        # a claim a later read refuted leaves that read's findings; the earlier copy closes with it
        for r in rep.get("refuted") or []:
            if r.get("id") in by_id:
                by_id[r["id"]] = dict(by_id[r["id"]], status="refuted")
        last = rep
    return list(by_id.values()), last


CLOSED_FINDING = ("fixed", "refuted")


def review_now(run_dir):
    """The review as it stands across every read, or None when none ran: the last report, carrying every
    finding any read raised with its latest status. The landing, the PR body, `hb where` and the page all
    read this, so a narrow re-read never drops a finding an earlier read left open."""
    found, last = overlaid_findings(run_dir)
    return dict(last, findings=found) if last else None


def open_stops(run_dir):
    """What only the owner can answer, as the reviews hold it now: each finding of the owner's stop list
    (`class: nonwaivable`) that no later read marked fixed or refuted, as its id line. It holds a granted
    merge and prints under what needs the owner's ruling; the owner's own merge is the answer."""
    from hb.runner import stops as stop_ids
    found, _ = overlaid_findings(run_dir)
    return [stop_ids.line(f["id"], f"nonwaivable {f['id']}: {f.get('summary') or f.get('title') or ''}".strip())
            for f in found if f.get("class") == "nonwaivable" and f.get("status") not in CLOSED_FINDING]


def _rel(path, evidence):
    """A path as the page serves it, relative to the run's evidence folder, or None outside it."""
    try:
        return Path(path).resolve().relative_to(Path(evidence).resolve()).as_posix() if path else None
    except ValueError:
        return None


def _list(facts, evidence):
    """(items, dropped, receipts): from the worktree's list, its closes and the audit's rows while the
    worktree stands, else as the last landing closed them."""
    wt = facts.get("worktree")
    if not (wt and Path(wt).is_dir()) and facts.get("landed"):
        landed = facts["landed"]
        return landed.get("items") or [], landed.get("dropped") or {}, landed.get("receipts") or []
    audit_rows = (_json(evidence / "audit-here.json") or {}).get("rows") or []
    if facts.get("opening") is None:
        ask = facts.get("ask") or "the change in this worktree"
        items, dropped = [{"item": "ASK", "kind": "code", "text": ask, "then": ask}], {}
        measured = {r.get("item"): r for r in audit_rows}
    else:
        path = steps.list_path(wt) if wt else None
        listed, dropped = steps.parse(path.read_text(encoding="utf-8")) if path and path.is_file() else (facts["opening"], {})
        items = steps.items(listed, facts.get("cases"))
        measured = steps.audited(items, audit_rows)
    closes, receipts = facts.get("closes") or {}, []
    for it in items:
        row = closes.get(it["text"]) or measured.get(it["item"]) or steps.OPEN_ROW
        receipts.append(dict(row, item=it["item"], receipt=row.get("receipt") or _rel(row.get("receipt_path"), evidence)))
    return items, dropped, receipts


def _tip(facts):
    wt = facts.get("worktree")
    return (gitops.head_of(wt) if wt and Path(wt).is_dir() else None) or facts.get("tip") or ""


def _review(run_dir, evidence, evs):
    receipt = _json(evidence / "review-here.json") or {}
    found, last = overlaid_findings(run_dir)
    if not receipt and not found:
        return None
    return {"tip": receipt.get("tip"), "goal_verdict": (last or {}).get("goal_verdict") or receipt.get("goal_verdict"),
            "riding": receipt.get("riding") or [],
            "findings": [{"id": f.get("id"), "severity": f.get("severity"), "status": f.get("status") or "open",
                          "line": prbody.finding_line(f)} for f in found or receipt.get("findings") or []],
            "readers": prbody.reader_lines(prbody.reads(evs)),
            "seats": sorted(p.parent.name for p in (Path(run_dir) / "seats").glob("review-*/report.json"))}


def _gates(evs):
    """The gates the last landing booked at its tip: CI's checks by name, or the one UNMEASURED row."""
    booked = next((e for e in reversed(evs) if e.get("kind") == "pr-tip"), None)
    if not booked:
        return {"tip": None, "lines": [NOT_BOOKED], "booked": None}
    # booked: `pending` while the gate check has not concluded at the tip, `ci` once it has, `none` with no CI
    return {"tip": booked.get("tip"), "lines": [prbody.gate_line(g) for g in booked.get("heavy") or []],
            "booked": booked.get("booked")}


def _audit(run_id, evidence, items):
    receipt = _json(evidence / "audit-here.json")
    if not receipt:
        return None
    rows = receipt.get("rows") or []
    pics = pictures.relative(pictures.collect(evidence, rows, items))
    url = lambda rel: _file(run_id, rel) if rel else None
    return {"verdict": receipt.get("verdict"), "why": receipt.get("why"), "tip": receipt.get("tip"),
            "rows": [{"item": r.get("item"), "state": r.get("state"), "seen": prbody.seen(r),
                      "receipt": url(_rel(r.get("receipt_path"), evidence)),
                      "red": url((pics.get(r.get("item")) or {}).get("red"))} for r in rows]}


def _counts(rows):
    return {"closed": sum(1 for r in rows if r["state"] in CLOSED and not r["open"]), "total": len(rows)}


# the stages of a factory run, in the order a run reaches them
STAGES = ("open", "build", "review", "audit", "land", "ci", "merge", "closeout", "demo")


# a seat's fuse, in minutes: a start older than this with no end row is a process that died without one
RUNNING_FUSE_MIN = 360


def _minutes_since(ts):
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(ts).replace("Z", "+00:00"))).total_seconds() / 60
    except ValueError:
        return None


def _running(evs):
    """The seats and engine steps the journal shows started and not ended, oldest first: what is running now.
    A seat's rows share its key, an op's its own; a start with no later row under the key is still going,
    until it is older than any seat's fuse: a process killed with its session writes no end row."""
    live = {}
    for e in evs:
        kind, key = e.get("kind"), e.get("key")
        if kind not in ("seat", "op") or not key:
            continue
        if e.get("state") == "started":
            live[(kind, key)] = {"what": e.get("seat") if kind == "seat" else str(key).split("@")[0], "kind": kind,
                                 "since": e.get("ts")}
        else:
            live.pop((kind, key), None)
    return [r for r in live.values() if (_minutes_since(r["since"]) or 0) <= RUNNING_FUSE_MIN]


# the deploy wait's fuse plus the demo seat's, in minutes: a film with no word for longer has no maker
FILM_FUSE_MIN = 480
FILMING = (None, "waiting-for-deploy", "filming")


def _film(demo, closeout, last):
    """The film's record as every reader sees it. One still being made whose maker left no word for
    FILM_FUSE_MIN reads as not made, so no run waits on a film for ever."""
    launched = bool(((closeout or {}).get("demo") or {}).get("launched"))
    since = (demo or {}).get("ts") or last
    if not launched or (demo or {}).get("verdict") not in FILMING or not since:
        return demo
    idle = _minutes_since(since)
    if idle is None or idle <= FILM_FUSE_MIN:
        return demo
    return dict(demo or {}, verdict="no-demo", why=f"the film's maker left no word after {since}; `hb demo-launch <run id>` "
                                                   "films it again")


def stage(v, evs):
    """Where a run is, what it waits on and who acts next, from the same record everything else reads:
    {stage, done, waiting, next, running}. `waiting` is `owner` (a finding only the owner decides, or a merge
    the product's config does not grant), `ci` (the PR's checks have not concluded at the tip), `film` (the
    demo is being made) or `session` (the next verb is the session's). `hb where`, the page and `hb wait`
    read this and derive nothing of their own."""
    landing, review, audit = v.get("landing") or {}, v.get("review"), v.get("audit")
    finish = landing.get("finish") or {}
    merged = next((e for e in reversed(evs) if e.get("kind") == "merge" and e.get("state") == "merged"), None)
    closed, pr = v.get("closeout"), landing.get("pr")
    booked = (v.get("gates") or {}).get("booked")
    pending = bool(pr) and booked == "pending"
    unfixed = [f for f in (review or {}).get("findings") or [] if f.get("status") not in CLOSED_FINDING]
    serious = [f for f in unfixed if str(f.get("severity") or "P1").upper() in ("P0", "P1")]
    # the film is being made from the closeout's start until its launch record reads a last word
    filming = (bool(closed) and bool(((closed or {}).get("demo") or {}).get("launched"))
               and (v.get("demo") or {}).get("verdict") in FILMING)
    done = ["open"] + [s for s, ok in (("build", review or audit or pr or finish.get("state")), ("review", review),
                                        ("audit", audit), ("land", pr or finish.get("state")),
                                        ("ci", pr and booked == "ci"), ("merge", merged or closed),
                                        ("closeout", closed), ("demo", closed and not filming)) if ok]
    if closed:
        at, waiting = "demo", "film" if filming else None
        nxt = f"`hb wait {v['id']}` until the film is made, then show it to the owner" if filming else None
    elif v.get("stops") and not merged:
        at, waiting, nxt = "review", "owner", "the owner rules on " + ", ".join(s.split("]")[0].lstrip("[") for s in v["stops"])
    elif merged:
        at, waiting, nxt = "closeout", "session", f"`hb closeout {v['id']} --pr <N>`"
    elif pr and pending:
        at, waiting, nxt = "ci", "ci", f"`hb wait {v['id']}` until CI concludes at the tip, then `hb land`"
    elif pr and finish.get("merge") == "eligible":
        at, waiting, nxt = "merge", "owner", "the owner merges the PR, or `hb land` merges it where the config grants it"
    elif pr:
        at, waiting, nxt = "land", "session", "fix what holds the merge, then `hb land`"
    elif not review:
        at, waiting, nxt = "build", "session", "`hb review --here` when the work is ready to read"
    elif serious:
        at, waiting, nxt = "review", "session", "fix the open findings at P1, then `hb review --here`"
    elif not audit:
        at, waiting, nxt = "audit", "session", "`hb audit --here` when a screen or the model's answers changed, then `hb land`"
    else:
        at, waiting, nxt = "land", "session", "`hb land`"
    return {"stage": at, "done": [s for s in STAGES if s in done], "waiting": waiting, "next": nxt, "running": _running(evs)}


def run(run_id):
    """Everything the record page shows for one factory run, or None when there is no such run."""
    d = root() / run_id
    evs = _events(d)
    if not evs:
        return None
    facts = fold(evs)
    evidence = d / "evidence"
    tip = _tip(facts)
    items, dropped, receipts = _list(facts, evidence)
    rows = prbody.step_rows(items, receipts, tip)
    for r in rows:
        r["receipt"] = _file(run_id, r["receipt"]) if r.get("receipt") else None
    fs = _json(evidence / "first-screen.json") or {}
    v = {"id": run_id, "kind": facts.get("beat"), "slug": facts.get("slug"), "branch": facts.get("branch"),
         "worktree": facts.get("worktree"), "base_sha": facts.get("base_sha"), "tip": tip, "ask": facts.get("ask"),
         "contract": (facts.get("contract") or {}).get("manifest"), "studio": (facts.get("contract") or {}).get("studio"),
         "started": evs[0].get("ts"), "last": evs[-1].get("ts"),
         "opening": facts.get("opening"), "steps": rows, "dropped": dropped, **_counts(rows),
         "decisions": firstscreen.decision_lines(facts.get("decisions")),
         "measures": [str(x) for x in facts.get("measures") or []],
         "review": _review(d, evidence, evs), "gates": _gates(evs), "audit": _audit(run_id, evidence, items),
         "stops": open_stops(d), "thread": facts.get("thread"), "session": facts.get("session"),
         "issues": facts.get("issues") or [], "title": facts.get("title"),
         "engines": facts.get("engines") or [facts.get("harness")],
         "landing": {"changelog": facts.get("changelog") or [], "pr": facts.get("pr"), "finish": finish_of(evs),
                     "record_url": facts.get("record_url"), "verdict": fs.get("verdict"), "why": fs.get("why"),
                     "score": fs.get("score"),
                     "pr_body": _file(run_id, "pr-body.md") if (evidence / "pr-body.md").is_file() else None},
         "closeout": _json(evidence / "closeout.json")}
    v["demo"] = _film(_json(evidence / "demo" / "launch.json"), v["closeout"], evs[-1].get("ts"))
    return dict(v, **stage(v, evs))


# a run with no event for this long is listed as quiet: open, and nobody is driving it
QUIET_AFTER_DAYS = 3
CARD = ("id", "slug", "branch", "worktree", "tip", "closed", "total", "started", "last", "stage", "done", "waiting",
        "next", "running", "stops", "thread", "session", "issues", "ask")


def card(v):
    """One run as the map shows it: where it stands, what it waits on, and who drives it."""
    landing = v["landing"]
    words = v.get("title") or next(iter(landing["changelog"]), None) or v.get("ask") or v.get("slug") or v["id"]
    return {k: v.get(k) for k in CARD} | {
        "title": str(words), "left": [s for s in STAGES if s not in v["done"]], "finish": landing["finish"]["state"],
        "pr": landing["pr"], "closed_out": bool(v["closeout"]), "film": (v.get("demo") or {}).get("verdict"),
        "states": [s.get("state") if not s.get("open") else "OPEN" for s in v.get("steps") or []]}


def home(recent=6):
    """The factory runs of one product: `live`, each open run touched in the last days, the most recent first;
    `quiet`, how many open runs nobody has touched since; `finished`, the last few closed out."""
    live, quiet, done = [], 0, []
    cutoff = time.time() - QUIET_AFTER_DAYS * 86400
    for d in root().iterdir() if root().is_dir() else []:
        journal = d / "journal.jsonl"
        if not journal.is_file():
            continue
        closed = d / "evidence" / "closeout.json"
        if closed.is_file():
            done.append((closed.stat().st_mtime, d.name))
        elif journal.stat().st_mtime >= cutoff:
            live.append(d.name)
        else:
            with open(journal, encoding="utf-8") as f:
                quiet += any(f'"{beat}"' in f.readline() for beat in FACTORY)
    rows = lambda cards: sorted((c for c in cards if c), key=lambda r: str(r["last"] or ""), reverse=True)
    return {"live": rows(_card_of(name) for name in live), "quiet": quiet,
            "finished": rows(_closed_card(str(root()), name, _stamp(root() / name)) for _, name in sorted(done, reverse=True)[:recent])}


def _card_of(name):
    v = run(name)
    return card(v) if v and v.get("kind") in FACTORY else None


def _stamp(d):
    """When a closed-out run last changed: its journal, its closeout and its film's record."""
    return tuple(p.stat().st_mtime_ns if p.is_file() else 0
                 for p in (d / "journal.jsonl", d / "evidence" / "closeout.json", d / "evidence" / "demo" / "launch.json"))


@functools.lru_cache(maxsize=256)
def _closed_card(runs, name, stamp):
    """A closed-out run's card, read once per change: the map asks every few seconds and such a run is still."""
    return _card_of(name)
