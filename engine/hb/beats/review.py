"""hb.beats.review - the review seat and the battery, as the factory's verbs call them.

`review_once` reads the diff with the configured readers (one adjudicator over several, `read`) and
routes its findings; `open_findings` reads every
review's findings overlaid by id. `run_battery` tries each golden case the change adds or rewrites once
in a run, under the config's dollar ceiling (Q4), and `_at_once` runs a set of lanes side by side.
"""

import json
import threading
from pathlib import Path

from hb.record import view
from hb.rig.common import cfg
from hb.runner import adapters
from hb.contract import battery
from hb.beats import drive as drive_mod
from hb.rig import gitops
from hb.contract import policy
from hb.runner import seating
from hb.venue import adapter
from hb.runner import stops as stop_ids

def readers_of(c, override=None):
    """(readers, adjudicator, rereads) from the config's `review` block (docs/config.md); a `--runtime`
    names the one reader of every read. Raises ValueError naming the key a bad block gets wrong."""
    if override:
        return [override], override, [override]
    block = (c or {}).get("review") or {}
    readers = list(dict.fromkeys(block.get("readers") or [adapters.seat_runtime("review")[0]]))
    adjudicator = block.get("adjudicator") or readers[0]
    if adjudicator not in readers:
        raise ValueError(f"`review.adjudicator` `{adjudicator}` is not one of `review.readers` {readers}")
    return readers, adjudicator, list(block.get("rereads") or [adjudicator])


def claim_key(f):
    """What a claim is about, by its evidence: the quote's file, line and text, or the absence's place
    and search. Two readers quoting the same thing make one claim."""
    q = f.get("quote") or {}
    if q.get("file"):
        return ("quote", q.get("file"), q.get("line"), " ".join(str(q.get("text") or "").split()))
    a = f.get("absence") or {}
    return ("absence", a.get("where"), a.get("search"))


def fold(reads, known=()):
    """The readers' findings as one list of claims, each `found_by` every reader that quoted it. A claim
    an earlier read already named keeps that id; a new one takes the next free `F<n>`."""
    ids = {claim_key(f): f.get("id") for f in known}
    taken = [int(i[1:]) for i in ids.values() if str(i or "")[1:].isdigit()]
    by_key = {}
    for runtime, report in reads:
        for f in report.get("findings") or []:
            claim = by_key.get(claim_key(f))
            if claim is None:
                by_key[claim_key(f)] = dict(f, found_by=[runtime])
                continue
            if runtime not in claim["found_by"]:
                claim["found_by"].append(runtime)
            if not f.get("bundle_only"):
                claim.pop("bundle_only", None)  # a reader that read the tree found it too
    claims, n = list(by_key.values()), max(taken or [0])
    for c in claims:
        if ids.get(claim_key(c)):
            c["id"] = ids[claim_key(c)]
        else:
            n += 1
            c["id"] = f"F{n}"
    return claims


def adjudicated(claims, report, adjudicator, known=()):
    """(the review report, the refuted claims): each claim the adjudicator adopted under its id, carrying
    the readers that found it; a claim it refuted with a reason leaves the findings for `refuted`; a
    claim it said nothing of stands, since one reader quoting a defect is a finding."""
    by_id = {c["id"]: c for c in claims}
    before = {f.get("id"): f for f in known}
    findings = [dict(f, found_by=(by_id.get(f.get("id")) or before.get(f.get("id")) or {}).get("found_by") or [adjudicator])
                for f in report.get("findings") or []]
    adopted = {f.get("id") for f in findings}
    refuted = [dict(by_id[r["id"]], reason=str(r["reason"]).strip()) for r in report.get("refuted") or []
               if isinstance(r, dict) and r.get("id") in by_id and r.get("id") not in adopted and str(r.get("reason") or "").strip()]
    gone = adopted | {r["id"] for r in refuted}
    findings += [dict(c, unanswered=True) for c in claims if c["id"] not in gone]
    return dict(report, findings=findings, refuted=refuted), refuted


def _why(res):
    return f"{res.get('result')}: " + str(res.get("why") or (res.get("launch") or {}).get("why")
                                           or "; ".join(res.get("problems") or []) or "no reason given")


def _keep(j, res, report):
    """The engine's word on a read written into the review seat's own report, the one file every later reader opens."""
    res["report"] = report
    (j.dir / "seats" / res["seat"] / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False),
                                                               encoding="utf-8")


def read(j, facts, wt, issue, base_sha, seat_kw, readers, adjudicator, known):
    """One read of the diff. Every reader sits blind to the others, side by side; with more than one, the
    adjudicator reads their folded claims at the tip and adopts or refutes each. Returns (the review
    seat's result, the read's record: readers configured, ran and not run by name, and what was refuted)."""
    kw = {k: v for k, v in seat_kw.items() if k != "runtime"}
    record = {"configured": readers, "ran": [], "not_run": [], "adjudicator": None, "refuted": []}
    if len(readers) == 1:
        res = seating.sit(j, "review", facts, wt, base_sha, issue, runtime=readers[0], **kw)
        if res["result"] != "ok":
            record["not_run"].append({"runtime": readers[0], "why": _why(res)})
            return res, record
        record["ran"] = readers
        _keep(j, res, adjudicated([], res["report"], readers[0], known)[0])
        return res, record
    results = {}

    def lane(name):
        def sit_one():
            try:
                results[name] = seating.sit(j, "review", facts, wt, base_sha, issue, runtime=name,
                                            label=f"review.{name}", **kw)
            except Exception as ex:  # a reader that dies is named as not run, never a silent two of three
                results[name] = {"result": "crashed", "why": str(ex)}
        return sit_one
    _at_once(*[lane(name) for name in readers])
    record["ran"] = [r for r in readers if results[r]["result"] == "ok"]
    record["not_run"] = [{"runtime": r, "why": _why(results[r])} for r in readers if r not in record["ran"]]
    if not record["ran"]:
        return {"result": "not-run", "why": "no reader ran"}, record
    claims = fold([(r, results[r]["report"]) for r in record["ran"]], known)
    misses = {r: (results[r]["report"].get("goal_verdict") or {}).get("misses") or [] for r in record["ran"]}
    record["adjudicator"] = adjudicator
    res = seating.sit(j, "review", dict(facts, **{"Claims to adjudicate": claims, "Goal misses the readers named": misses}),
                      wt, base_sha, issue, runtime=adjudicator, adjudicate=True, **kw)
    if res["result"] != "ok":
        record["adjudication_not_run"] = _why(res)
        return res, record
    report, record["refuted"] = adjudicated(claims, res["report"], adjudicator, known)
    _keep(j, res, report)
    return res, record


def review_once(j, contract, note, wt, base_sha, seat_kw, extra, stops, scope=None):
    """One read of the diff by the configured readers; the findings it leaves open for the builder, its
    stop findings raised, and the ones that ride the record journaled by id (ruling 18). The first read
    fans out to `review.readers`; a read after it gets the diff since the last read and the findings so
    far, and uses `review.rereads`. `scope` is the set of paths the round touched."""
    facts = seating.facts_common(contract, {"The ask, verbatim": contract.get("body"),
                                            "The builder's note": note, **extra})
    readers, adjudicator, rereads = readers_of(cfg(), seat_kw.get("runtime"))
    known, _ = view.overlaid_findings(j.dir)
    last = next((e for e in reversed(j.events()) if e.get("kind") == "read"), None)
    if last:
        facts["Diff since your last read"] = f"{str(last.get('tip'))[:9]}..{gitops.head_of(wt)[:9]}"
        facts["Findings so far"] = known
    review, record = read(j, facts, wt, contract["issue"], base_sha, seat_kw, rereads if last else readers,
                          adjudicator, known)
    j.append("readers", seat=review.get("seat"), read="re-read" if last else "first", **record)
    review["readers"] = dict(record, read="re-read" if last else "first")
    findings = (review.get("report") or {}).get("findings") or [] if review["result"] == "ok" else []
    if review["result"] == "ok":
        j.append("read", tip=gitops.head_of(wt), seat=review.get("seat"))
    report = review.get("report") or {}
    fix, stop, ride = policy.route_findings(findings, {}, goal_met=policy.goal_met(report), scope=scope)
    if ride:
        j.append("findings-ride", seat=review.get("seat"), ids=[f.get("id") for f in ride],
                 why={f.get("id"): f.get("rides") for f in ride})
    for f in stop:
        stop_ids.raise_stop(j, stops, "finding", f.get("id"), f"nonwaivable {f.get('id')}: {f.get('summary')}")
    if review["result"] != "ok":
        text = f"review seat: {review['result']}; the diff is unreviewed"
        stop_ids.raise_stop(j, stops, "other", stop_ids.other_id(text), text)
    return review, fix


def open_findings(j, until=None):
    """The run's findings ledger: every review's findings overlaid by id in seat order, so a
    later review that marks one fixed closes it and one it never mentions stays open.
    Returns (open fix-class findings, the last review report). `until` names a review seat:
    the ledger stops there, so a later pass walking an early round sees what that round saw."""
    found, last = view.overlaid_findings(j.dir, until)
    found = [f for f in found if str(f.get("id")) not in riding(j)]
    return policy.route_findings(found, {}, goal_met=policy.goal_met(last))[0], last


def riding(j):
    """The finding ids a review left riding the record (ruling 18), never handed to a builder."""
    return {str(i) for e in j.events() if e.get("kind") == "findings-ride" for i in e.get("ids") or []}


def _at_once(*lanes):
    """Run each lane in its own thread; the first error any lane raised is raised once all end."""
    errors = []

    def one(lane):
        try:
            lane()
        except BaseException as ex:  # a pause, a usage limit or a rig fault, raised after the others end
            errors.append(ex)

    threads = [threading.Thread(target=one, args=(lane,), daemon=True) for lane in lanes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]


def _ceiling(c):
    try:
        return float(((c or {}).get("battery") or {}).get("ceiling_usd"))
    except (TypeError, ValueError):
        return None


def _spent(j):
    return round(sum(float(e.get("usd") or 0) for e in j.events() if e.get("kind") == "battery-spend"), 4)


def _journal_spend(j, item, row):
    """The spend one run of a set reported on its summary line (`usd`), or `unmeasured`."""
    usd = None
    for path in (row or {}).get("evidence") or []:
        try:
            _cases, summary = battery.parse_output(Path(path).read_text(encoding="utf-8", errors="replace"))
            usd = summary.get("usd")
        except (OSError, ValueError):
            continue
    if isinstance(usd, (int, float)):
        j.append("battery-spend", item=item["item"], set=battery.case_set(item), usd=float(usd))
    else:
        j.append("battery-spend", item=item["item"], set=battery.case_set(item), usd=None, state="unmeasured",
                 why="the runner printed no `usd` on its summary line; the ceiling never stops on it")


def _budget(j, wt):
    """The paid-call budget the run's contract signs, or None when it signs none or the run took no contract."""
    from hb.contract import rules
    slug = (j.fact("contract") or {}).get("slug")
    doc = rules.read(slug, wt)[0] if slug else None
    return (doc or {}).get("paid_calls")


def _not_run(item, why):
    return {"item": item, "state": "UNMEASURED", "substate": "no-battery", "observed": why, "seen": why,
            "paths_tried": ["battery"], "evidence": [], "no_venue": "the battery did not run"}


def run_battery(j, c, items, venue_facts, wt, evidence, base_sha, timeout_min):
    """{item: (row, says)} for each model item of `items`: one try of each golden case it cites that the
    change adds or rewrites and this run has not tried, until the spend the runner reported passes the
    config's `battery.ceiling_usd`; the rest read "not run" and are never green. A kept case runs only on
    the owner's own start, and a case tried once is never tried again by the run, so an earlier failure
    keeps the rule from reading WORKS. When the contract signs `paid_calls` and the cases already tried plus the
    ones about to run would pass it, nothing runs and every item reads not run, naming both numbers. Without the
    venue's `model` capability nothing runs and every item reads not offered."""
    ceiling, out = _ceiling(c), {}
    tried, changed, tip = dict(j.fact("golden_tried") or {}), battery.changed_ids(wt, c, base_sha), gitops.head_of(wt)
    if items and not adapter.offers("model"):
        j.append("battery-run", items=[it["item"] for it in items], state="not-run", why=adapter.not_offered("model"))
        return {r["item"]: (dict(r, paths_tried=["battery"], evidence=[]), {})
                for r in drive_mod.not_offered_rows([it["item"] for it in items], "model")}
    planned = sum(1 for it in items if battery.case_set(it) and battery.command(c)
                  for i in battery.cited_ids(it) if (changed is None or i in changed) and i not in tried)
    budget = _budget(j, wt)
    if budget is not None and planned and len(tried) + planned > budget:
        why = (f"not run: the battery would run {planned} golden cases, {len(tried)} tried before, and the contract "
               f"signs paid_calls {budget}; no case was run, and the owner raises the budget in a sitting")
        j.append("battery-run", items=[it["item"] for it in items], state="not-run", why="budget", planned=planned,
                 tried=len(tried), budget=budget)
        return {it["item"]: (_not_run(it["item"], why), {}) for it in items}
    for it in items:
        spent = _spent(j)
        if ceiling is not None and spent > ceiling:
            why = f"not run: ceiling: the run's battery spend ${spent:.2f} is past its ceiling ${ceiling:.2f}"
            j.append("battery-run", item=it["item"], set=battery.case_set(it) or None, state="not-run", why="ceiling")
            out[it["item"]] = (_not_run(it["item"], why), {})
            continue
        cited = battery.cited_ids(it)
        new = [i for i in cited if changed is None or i in changed]
        again = [i for i in new if i in tried]
        fresh = [i for i in new if i not in tried]
        earlier = "; ".join(f"{i} tried once at {tried[i]['at'][:9]}, {'passed' if tried[i]['ok'] else 'failed'}" for i in again)
        if cited and not fresh:
            kept = [i for i in cited if i not in new]
            why = "not run: " + "; ".join(
                ([f"golden cases {', '.join(kept)} are kept unchanged, and a kept case runs only on the owner's own start"]
                 if kept else []) + ([f"{earlier}; a golden case is one try in a run"] if again else []))
            j.append("battery-run", item=it["item"], set=battery.case_set(it) or None, state="not-run", why="once")
            out[it["item"]] = (_not_run(it["item"], why), {})
            continue
        row, says = battery.run_one(j, c, dict(it, k=battery.ONE_TRY, ids=fresh), venue_facts, wt, evidence, timeout_min,
                                    base_sha)
        b = row.get("battery") or {}
        tried.update({i: {"at": tip, "ok": i not in (b.get("failed") or [])} for i in b.get("case_ids") or []})
        j.record(golden_tried=tried)
        if row.get("state") == "WORKS" and any(not tried[i]["ok"] for i in again):
            row = dict(row, state="BROKEN", substate="failed", observed=f"{row['observed']}; {earlier}")
        if battery.case_set(it) and battery.command(c):
            _journal_spend(j, it, row)
        out[it["item"]] = (row, says)
    return out
