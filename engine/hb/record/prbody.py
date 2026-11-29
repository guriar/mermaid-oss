"""hb.record.prbody - the PR body the owner reads.

The headline, the three finish states, the first screen (hb.run.firstscreen) with its row
lists folded to counts, and a synopsis that links the record (hb.run.record) by commit sha.
Everything an agent or a retro needs, every item, gate, cause, decision and test, is in the
record, so a section too long for GitHub's limit gives its lines to a link to the record (fit).
"""
import json
from hb.record.journal import MERGEABLE
import re
from pathlib import Path

from hb.contract import battery
from hb.record import firstscreen
from hb.venue import adapter
from hb.runner import usage




def journal_allowance(j):
    """What the run cost, from the journal: seat minutes by role, the fullest context any one seat ran with,
    the battery's spend and the wall time."""
    evs = j.events()
    s = usage.spent(evs)
    spends = [e for e in evs if e.get("kind") == "battery-spend"]
    return {"minutes": round(s["minutes"]), "usd": round(s["usd"]), "wall_min": wall_minutes(evs), "by_role": s["by_role"],
            "peak_context_tokens": s["peak_context_tokens"],
            "battery_usd": round(sum(float(e.get("usd") or 0) for e in spends), 2) if spends else None}


def numbers_lines(al):
    """The run in numbers: seat hours by the roles that sat, peak context, battery spend, wall clock. A number
    nobody measured reads unmeasured, never zero."""
    al = al or {}
    by_role = {r: m for r, m in (al.get("by_role") or {}).items() if m}
    hours = lambda m: f"{(m or 0) / 60:.1f} h"
    rows = ["Seat hours: " + (", ".join(f"{r} {hours(m)}" for r, m in sorted(by_role.items(), key=lambda kv: -kv[1])) or "no seat sat"),
            "Peak context: " + (f"{al['peak_context_tokens'] // 1000}k tokens" if al.get("peak_context_tokens") else "unmeasured"),
            "Battery spend: " + (f"${al['battery_usd']}" if al.get("battery_usd") is not None else "unmeasured"),
            "Wall clock: " + (hours(al["wall_min"]) if al.get("wall_min") is not None else "unmeasured")]
    if al.get("minutes") is not None:
        rows.append(f"{al['minutes']} minutes of agent work, about ${al.get('usd')} at list price, "
                    "nothing billed beyond the subscription")
    return ["## Time and cost", ""] + [f"- {x}" for x in rows] + [""]


def wall_minutes(evs):
    """Minutes the run's passes were open: each pass from its `opened` to its last event, so
    the hours a stopped run waited for an answer are not counted as work."""
    from datetime import datetime
    stamp = lambda e: datetime.fromisoformat(str(e.get("ts")).replace("Z", "+00:00"))
    total, start, last = 0.0, None, None
    for e in evs:
        if not e.get("ts"):
            continue
        if e.get("kind") == "phase" and e.get("phase") == "opened":
            if start is not None:
                total += (stamp(last) - stamp(start)).total_seconds()
            start = e
        last = e
    if start is not None:
        total += (stamp(last) - stamp(start)).total_seconds()
    return round(total / 60)


def seen(receipt, limit=150):
    """What the owner reads beside an item: the first sentence of what the tester saw."""
    return firstscreen.first_sentence(receipt.get("seen") or receipt.get("observed"), limit)


def finding_line(f):
    """A review finding as one line: its id and severity, the first sentence of what is wrong, and the
    readers that found it; agreement is a count the owner reads, never a vote."""
    what = firstscreen.first_sentence(f.get("title") or f.get("summary") or f.get("rule"), 220)
    head = " ".join(x for x in (f.get("id"), f"({f.get('severity')})" if f.get("severity") else None) if x)
    line = f"{head}: {what}" if head else what
    if f.get("found_by"):
        line += f" (found by {len(f['found_by'])}: {', '.join(f['found_by'])}" + ("; from the bundle only" if f.get("bundle_only") else "") + ")"
    return line


def reads(events):
    """Every read of the diff the journal holds, in order, each with its readers configured, ran and not
    run by name, its adjudicator and the claims it refuted."""
    return [e for e in events or [] if e.get("kind") == "readers"]


def reader_lines(review_reads):
    """Each read as the record page and the PR body print it: how many readers ran of how many were
    configured, every reader that did not run and why, and every refuted claim with its reason."""
    lines = []
    for r in review_reads:
        ran = r.get("ran") or []
        lines.append(f"{r.get('read')} read: {len(ran)} of {len(r.get('configured') or [])} readers ran"
                     + (f" ({', '.join(ran)})" if ran else "") + (f", adjudicated by {r['adjudicator']}" if r.get("adjudicator") else ""))
        lines += [f"not run: {n.get('runtime')}: {n.get('why')}" for n in r.get("not_run") or []]
        if r.get("adjudication_not_run"):
            lines.append(f"adjudication not run: {r.get('adjudicator')}: {r['adjudication_not_run']}")
        lines += [f"refuted {finding_line(c)}: {c.get('reason')}" for c in r.get("refuted") or []]
    return lines


def headline(contract, note):
    """The one line the PR title and its first line carry: the changelog line the builder
    wrote for the product's user, else the run's own headline, else the contract's goal."""
    return (str((note or {}).get("changelog") or "").strip() or str(contract.get("headline") or "").strip()
            or str(contract.get("goal") or "").strip())


def _cell(text):
    """Text whole in one table cell: a pipe or a line break would end the cell or the row."""
    return str(text or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _proof(row, record_url):
    """A step's proof: its receipt as the published record holds it, linked when the record is published,
    else what the close said, whole."""
    rel = row.get("receipt")
    if rel and record_url and record_url.endswith("/record.md"):
        return f"[{rel}]({record_url[:-len('record.md')]}{rel})"
    return _cell(rel or row.get("observed"))


def _walked(row, tip):
    """Where the audit measured a row: on this tip, on an earlier one, or carried from one; blank for a
    row the session closed."""
    sha = str(row.get("walked_at") or "")
    if row.get("carried_from"):
        return f"carried from {str(row['carried_from'])[:9]}"
    if not sha:
        return ""
    return "this tip" if tip.startswith(sha[:9]) or sha.startswith(tip[:9]) else f"walked at {sha[:9]}"


def step_rows(items, receipts, tip):
    """Each step of the list with its state, where the audit walked it, and its proof: the receipt's path
    inside the record when it has one, else what the close said. The PR's table and the run page both
    print these rows."""
    by_item = {r.get("item"): r for r in receipts or []}
    return [{"item": it["item"], "text": it["text"], "state": (by_item.get(it["item"]) or {}).get("state") or "",
             "walked": _walked(by_item.get(it["item"]) or {}, tip), "receipt": (by_item.get(it["item"]) or {}).get("receipt"),
             "observed": (by_item.get(it["item"]) or {}).get("observed") or "",
             "open": bool((by_item.get(it["item"]) or {}).get("open"))} for it in items or []]


def gate_line(g):
    """One gate as the record and the run page print it: its name and TRUE_EXIT line, or why it measured nothing."""
    return (f"{g.get('name')}: TRUE_EXIT={g.get('true_exit')}" + (f" (UNMEASURED: {g['unmeasured']})" if g.get("unmeasured") else "")
            + (f" ({g['fallback']})" if g.get("fallback") else ""))


def goals_met(goals, receipts):
    """(met, drivable, grey): a goal the anchor filed grey is not a miss; it is named."""
    by_item = {r.get("item"): r for r in receipts or []}
    grey = [g for g in goals or [] if g.get("drivable") is False]
    drivable = [g for g in goals or [] if g.get("drivable") is not False]
    met = sum(1 for g in drivable if by_item.get(g["item"], {}).get("state") == "WORKS")
    return met, len(drivable), len(grey)


def render(contract, tip, run_id, gates, review, receipts, note, evidence, finish, record, retired=(),
           preexisting=None, allowance=None, goals=None, stops=None, issues=None, size=None):
    """The PR body: the headline, the three finish states, the first screen with its row
    lists folded to counts, and a synopsis that links the record by commit, fitted to GitHub's limit."""
    note = note or {}
    receipts = receipts or []
    counts = {s: sum(1 for r in receipts if r.get("state") == s) for s in ("WORKS", "BROKEN", "UNMEASURED", "DIVERGED")}
    fs = firstscreen.build(contract, receipts, note, review, gates, preexisting=preexisting, goals=goals,
                           stops=stops, headline=headline(contract, note), size=size)
    try:
        (Path(evidence) / "first-screen.json").write_text(json.dumps(fs, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    link = record.get("url") or "not published: " + str(record.get("error") or "no repo")
    lines = [headline(contract, note), "", finish_line(finish, record), ""]
    lines += note_sections(note)
    lines += firstscreen.markdown(fs, record={"link": link})
    lines += numbers_lines(allowance)
    missing = [t["path"] for t in retired or [] if not t.get("proven")]
    if goals:
        met, total, grey = goals_met(goals, receipts)
        lines += [f"GOALS MET {met}/{total}" + (f" ({grey} not testable here)" if grey else ""), ""]
    for title, rows in battery.report_lines(receipts):
        lines += [f"## {title}", ""] + [f"- {x}" for x in rows] + [""]
    # at most six lines, one per capability: bounded like the rest of the body
    skipped = adapter.not_offered_lines()
    if skipped:
        lines += ["## Not offered by the venue", ""] + [f"- {x}" for x in skipped] + [""]
    if contract.get("listed"):
        lines += ["## The list", "", "| step | words | state | walked | proof |", "| --- | --- | --- | --- | --- |"]
        lines += [f"| {r['item']} | {_cell(r['text'])} | {r['state']} | {r['walked']} | {_proof(r, record.get('url'))} |"
                  for r in step_rows(contract["items"], receipts, tip)]
        lines += [f"- dropped: {step}; {why}" for step, why in contract["dropped"].items()] + [""]
    if review and (review.get("reads") or review.get("findings")):
        lines += ["## Review", ""] + [f"- {x}" for x in reader_lines(review.get("reads"))]
        lines += [f"- {f.get('status') or 'open'} {finding_line(f)}" for f in review.get("findings") or []] + [""]
    lines += ["## Record", "",
              f"- {counts['WORKS']} WORKS, {counts['BROKEN']} BROKEN, {counts['UNMEASURED']} UNMEASURED, {counts['DIVERGED']} DIVERGED",
              f"- retired tests: {len(retired or [])}" + (f", {len(missing)} without a replacement shown failing: " + ", ".join(f"`{m}`" for m in missing) if missing else ""),
              f"- gates: {sum(1 for g in gates or [] if g.get('true_exit') == 0)} of {len(gates or [])} green",
              f"- code tip {tip[:9]}, harness {finish.get('harness') or 'unknown'}, run {run_id}",
              f"- the record, at its exact revision: {link}", ""]
    # `Issue: #N`, never `Closes`: a trailer lets GitHub close the issue at merge and race the
    # review gate; the closeout closes it after the merge
    tail = [f"Issue: #{str(n).lstrip('#')}" for n in issues or []] + ([""] if issues else [])
    return fit("\n".join(lines), link) + "\n".join([""] + tail if tail else [])


# GitHub refuses a PR body past 65,536 characters; the footer, the Issue line and a margin ride under it
BODY_LIMIT = 60000
# /promote reads the Changelog block from the merged PR's body, so it is never folded
KEPT = ("## Changelog",)


def fit(text, link, limit=BODY_LIMIT):
    """The body under GitHub's limit whatever the contract's size: while it is over, the largest section
    but the Changelog gives its lines to one line linking the record, which holds every line. Should the
    head and the Changelog alone still be over, each keeps its first lines and says the record holds the
    rest; nothing is ever cut mid-body."""
    sections = re.split(r"(?m)^(?=## )", text)

    def folded(section):
        heading, _, rest = section.partition("\n")
        n = sum(1 for line in rest.splitlines() if line.strip())
        return f"{heading}\n\n{n} lines, more than a PR body holds; every one is in the record: {link}\n\n"

    while sum(map(len, sections)) > limit:
        # a section shorter than its fold stays whole: folding it would hide it and save nothing
        open_ = [i for i, s in enumerate(sections) if i and not s.startswith(KEPT) and len(folded(s)) < len(s)]
        if not open_:
            break
        i = max(open_, key=lambda n: len(sections[n]))
        sections[i] = folded(sections[i])
    if sum(map(len, sections)) > limit:
        # the head and the Changelog share what is left: the shorter keeps all it has, the longer its first lines
        whole = sorted((i for i, s in enumerate(sections) if not i or s.startswith(KEPT)), key=lambda n: len(sections[n]))
        room = limit - sum(len(s) for i, s in enumerate(sections) if i not in whole)
        for n, i in enumerate(whole):
            share = room // (len(whole) - n)
            if len(sections[i]) > share:
                sections[i] = _first_lines(sections[i], share, link)
            room -= len(sections[i])
    return "".join(sections)


def _first_lines(block, room, link):
    """The block's first lines that fit `room`, the line that does not fit ended at its last whole clause where
    it has one, then one line saying the record holds the rest."""
    more = f"\n\nMore than a PR body holds; the record holds the rest: {link}\n\n"
    room = max(0, room - len(more))
    kept, used = [], 0
    for line in block.splitlines(keepends=True):
        if used + len(line) > room:
            # the finish state is one long line of clauses; a list row is dropped whole, never cut mid-row
            start = line[:room - used]
            if "; " in start:
                kept.append(start.rsplit("; ", 1)[0])
            break
        kept.append(line)
        used += len(line)
    return "".join(kept).rstrip("\n") + more


def note_sections(note):
    """What a revert takes back, the obligations a landing owes, and a contract's hand-back to the owner; the PR body
    and the record print these lines."""
    lines = []
    for title, key in (("What this takes back", "takes_back"), ("Obligations", "obligations"),
                       ("Found different from the sitting", "found_different"), ("Paid model calls", "paid_calls"),
                       ("How each rule was proven", "proven"), ("Not covered", "not_covered")):
        if (note or {}).get(key):
            lines += [f"## {title}", ""] + [f"- {x}" for x in note[key]] + [""]
    return lines


def finish_line(finish, record):
    """The first line after the headline: which of the three states the run is in, and why
    it is not further. A red record is never written in the words of a finished one."""
    rec = f"record published at {record['commit'][:9]}" if record.get("commit") else "record not published"
    merge = MERGEABLE if finish.get("merge") == "eligible" else "not mergeable: " + "; ".join(finish.get("why") or ["unknown"])
    return f"**{finish.get('state')}.** {rec}; run {finish.get('run')}; {merge}."


def title(given, head):
    """The PR's title: the one the session wrote, whole, else the changelog headline. The engine writes
    no title of its own and cuts nothing; GitHub holds 256 characters."""
    return re.sub(r"\s+", " ", str(given or head or "")).strip()[:256]
