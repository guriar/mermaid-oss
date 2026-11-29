"""hb.run.firstscreen - what the owner reads first, as data.

One reading of a finished run in the order the owner ruled: the verdict, what this is, the
changelog lines for the product's user, what needs a ruling, what the session decided under the
owner's grant, what does not work (broken apart from could-not-be-tested), how to try it, and
what it cost. The PR body and the run page
both render this and nothing else above the fold, so the two never disagree.
"""
import re

from hb.contract import policy
from hb.record.manager_notes import CHANGELOG_HEADING
from hb.record.journal import MERGEABLE, RUN_COMPLETE, STOPPED

READY, KNOWN_REDS, NOT_READY = "Ready", "Known reds", "Not ready"
DECISIONS = "Decisions the session made"
MEASURES = "How this run changed its own measures"
AMENDMENTS = "The contract as the run amended it"
UNREAD = "Unread by any reviewer"


def first_sentence(text, limit=220):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    s = m.group(1) if m and len(m.group(1)) >= 20 else t
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"


def _then(item_id, items):
    it = next((x for x in items or [] if x.get("item") == item_id), None)
    return first_sentence((it or {}).get("then") or item_id, 110)


def verdict(receipts, items, goals=(), review=None, gates=(), preexisting=(), stops=()):
    """Ready when every item works and nothing waits on the owner. Not ready when a goal
    row is red or a stop is open. Anything else red, the review's word that the goal was missed
    among it, is Known reds: mergeable, each red named."""
    from hb.gates import gating
    by_item = {r.get("item"): r for r in receipts or []}
    goal_red = [g["item"] for g in goals or [] if g.get("drivable") is not False
                and by_item.get(g["item"], {}).get("state") != "WORKS"]
    missed = bool(review) and not ((review.get("goal_verdict") or {}).get("met", True))
    if stops or goal_red:
        return {"word": NOT_READY, "why": "a stop is waiting on you" if stops else f"goal red: {', '.join(goal_red)}"}
    red = policy.blocking_red(receipts, items)
    unmeasured_gates = gating.unmeasured_gate_names(gates)
    if red or unmeasured_gates or gating.gates_red(gates, preexisting) or missed:
        n = len(red)
        return {"word": KNOWN_REDS, "why": f"{n} item{'s' if n != 1 else ''} red" if n else
                "the review says the goal was missed" if missed else "a check measured nothing"}
    return {"word": READY, "why": ""}


def score(receipts, items, review=None, gates=(), preexisting=(), stops=(), record="published", changed=True, goals=()):
    """Merge readiness as five facts from receipts, never a seat's estimate (ruling 18): nothing P1 open
    and no goal row red, CI's gate green at the tip with no job red, no measured row BROKEN, nothing
    waiting on the owner, the record published. A row nothing measured, a row still waiting on CI, a P2
    and the review's word on the goal ride the record for the owner and hold nothing.
    {n, facts: [{fact, ok, receipt}]}; the loop fixes only a false fact."""
    from hb.gates import gating
    receipts, items, gates, stops = list(receipts or []), list(items or []), list(gates or []), list(stops or [])
    preexisting, goals = list(preexisting or []), list(goals or [])
    gv = (review or {}).get("goal_verdict") if review else None
    open_p1 = [f.get("id") for f in (review or {}).get("findings") or []
               if f.get("status") not in ("fixed", "refuted") and str(f.get("severity") or "P1").upper() in ("P0", "P1")]
    riding = [f.get("id") for f in (review or {}).get("findings") or []
              if f.get("status") not in ("fixed", "refuted") and str(f.get("severity") or "P1").upper() not in ("P0", "P1")]
    by_item = {r.get("item"): r for r in receipts or []}
    goal_red = [g["item"] for g in goals or [] if g.get("drivable") is not False
                and by_item.get(g["item"], {}).get("state") != "WORKS"]
    missed = bool(review) and not ((gv or {}).get("met", True))
    facts = []
    facts.append({"fact": "nothing P1 open", "ok": not open_p1 and not goal_red,
                  "receipt": (f"P1 open: {', '.join(map(str, open_p1))}" if open_p1 else
                              f"goal red: {', '.join(goal_red)}" if goal_red else
                              "the review says the goal was missed, with nothing P1 open" if missed else
                              "the review says the goal is met" if review else "no review read the change")
                  + (f"; riding for the owner: {', '.join(map(str, riding))}" if riding else "")})
    green, why_not = gating.ci_green(gates, preexisting)
    facts.append({"fact": "CI green at the tip", "ok": green, "receipt": why_not or f"{len(gates)} gates green"})
    broken = [r for r in receipts if r.get("state") == "BROKEN"]
    facts.append({"fact": "no measured row BROKEN", "ok": not broken,
                  "receipt": f"{len(broken)} item{'s' if len(broken) != 1 else ''} BROKEN" if broken else
                  f"{sum(1 for r in receipts if r.get('state') == 'WORKS')} of {len(receipts)} rows WORKS, "
                  f"{sum(1 for r in receipts if r.get('state') == 'UNMEASURED')} measured by nothing"})
    facts.append({"fact": "nothing waiting on the owner", "ok": not stops,
                  "receipt": f"{len(stops)} stop{'s' if len(stops) != 1 else ''} open" if stops else "no stop open"})
    facts.append({"fact": "the record published", "ok": record == "published" and changed,
                  "receipt": "record not published" if record != "published" else
                  "nothing to merge: the branch carries no change" if not changed else "published"})
    return {"n": sum(1 for f in facts if f["ok"]), "of": len(facts), "facts": facts}


def yours_to_rule(stops):
    """What only the owner can answer, one line each: every open stop."""
    from hb.runner import stops as stop_ids
    return [x[2:] if x.startswith("- ") else x for x in stop_ids.open_lines(stops)]


def decision_lines(decisions):
    """The session's decisions (`hb decide`), one line each with the tip it was made at; the page, the
    record and the PR body print these lines and no reading of their own."""
    return [f"{d.get('text')} (at {str(d.get('tip') or '')[:9] or 'no tip'})" for d in decisions or []
            if d.get("kind") != "pin"]


def build(contract, receipts, note, review, gates, preexisting=(), goals=(), stops=(), headline="", size=None):
    """The first screen as one dict. Every list holds plain sentences ready to print."""
    note = note or {}
    receipts = receipts or []
    items = list(contract.get("items") or []) + list(goals or [])
    works = sum(1 for r in receipts if r.get("state") == "WORKS")
    v = verdict(receipts, contract.get("items"), goals, review, gates, preexisting, stops)
    ruling = yours_to_rule(stops)
    decided = decision_lines(note.get("decisions"))
    broken = [f"{_then(r.get('item'), items)}: {first_sentence(r.get('seen') or r.get('observed'), 160)}"
              for r in receipts if r.get("state") in ("BROKEN", "DIVERGED")]
    untested = [f"{_then(r.get('item'), items)}: {first_sentence(r.get('seen') or r.get('observed'), 160)}"
                for r in receipts if r.get("state") == "UNMEASURED"]
    untested += [f"{p.get('gate')}: also red without this change" for p in preexisting or []]
    tries = []
    for r in receipts:
        it = next((x for x in items if x.get("item") == r.get("item")), None)
        if r.get("state") == "WORKS" and it and it.get("proof") != "test" and (it.get("kind") or "") not in ("measure", "api", "goal"):
            when = re.sub(r"\s+", " ", it.get("when") or "").strip().rstrip(",")
            if when:
                tries.append(when[0].upper() + when[1:])
        if len(tries) == 3:
            break
    sc = score(receipts, items, review, gates, preexisting, stops, "published", True, goals)
    return {"verdict": v["word"], "why": v["why"], "headline": headline, "score": sc,
            "summary": f"{works} of {len(receipts)} items work" if receipts else "Nothing was measured on a stand-in",
            "for_user": [str(x) for x in note.get("for_user") or []] or ([headline] if headline else []),
            "underneath": [str(x) for x in note.get("underneath") or []]
                          or [f"{f.get('path')}: {f.get('owns')}" for f in (note.get("files") or [])[:5]],
            "changelog": [str(x) for x in note.get("changelog_lines") or []]
                         or ([str(note["changelog"])] if note.get("changelog") else []),
            "studio": contract.get("studio"),
            "measures": [str(x) for x in note.get("measures") or []],
            "amendments": [str(x) for x in note.get("amendments") or []],
            "unread": [str(x) for x in note.get("unread") or []],
            "ruling": ruling, "size": list((size or {}).get("reasons") or []), "decided": decided, "broken": broken, "untested": untested, "try": tries}


def markdown(fs, record=None):
    """The first screen as the top of a PR body. With `record` ({link}) the broken and
    untested rows are counted and the rows live in the record, so the body's size does not
    grow with the item count."""
    def block(title, rows, empty="Nothing."):
        return [f"## {title}", ""] + ([f"- {x}" for x in rows] if rows else [empty]) + [""]
    lines = [f"**{fs['verdict']}.** {fs['summary']}." + (f" {fs['why'][0].upper() + fs['why'][1:]}." if fs.get("why") else ""), ""]
    sc = fs.get("score")
    if sc:
        lines += [f"Merge readiness {sc['n']}/{sc['of']}", ""]
        lines += [f"- {'yes' if f['ok'] else 'no'}: {f['fact']} ({f['receipt']})" for f in sc["facts"]] + [""]
    lines += ["## What this is", ""]
    lines += ["For the user:", ""] + [f"- {x}" for x in fs["for_user"]] + [""]
    if fs["underneath"]:
        lines += ["Underneath:", ""] + [f"- {x}" for x in fs["underneath"]] + [""]
    if fs.get("studio"):
        lines += [f"Starts from the frozen studio screens: `{fs['studio'].get('branch')}` at "
                  f"`{fs['studio'].get('commit')}`.", ""]
    if fs.get("changelog"):
        lines += block(CHANGELOG_HEADING, fs["changelog"])
    lines += block("Needs your ruling", fs["ruling"])
    if fs.get("size"):
        lines += block("Grew past the size limit", fs["size"])
    if fs.get("measures"):
        lines += block(MEASURES, fs["measures"])
    if fs.get("amendments"):
        lines += block(AMENDMENTS, fs["amendments"])
    if fs.get("unread"):
        lines += block(UNREAD, fs["unread"])
    if fs["decided"]:
        lines += block(DECISIONS, fs["decided"])
    lines += ["## What does not work", ""]
    if record is not None:
        lines += [f"{len(fs['broken'])} broken, {len(fs['untested'])} could not be tested; every row is in the record: {record['link']}", ""]
    else:
        lines += ["Broken:", ""] + ([f"- {x}" for x in fs["broken"]] or ["- Nothing."]) + [""]
        lines += ["Could not be tested:", ""] + ([f"- {x}" for x in fs["untested"]] or ["- Nothing."]) + [""]
    if fs["try"]:
        lines += block("Try it", fs["try"])
    return lines


# ── the three finish states ──────────────────────────────────────────────


def finish_state(stops, receipts, items, record, gates=(), preexisting=(), review=None, goals=(), extra_why=(),
                 harness=None, changed=True, stopped=None):
    """Finished is three states, never one: the record is published (truthful, may be red),
    the run is complete, and the PR is mergeable: every blocking row green, CI green at the tip,
    nothing waiting on the owner. `stops` is everything open that only the owner answers; `stopped`
    says the landing itself could not go on (a red gate at the tip, a PR that did not open), and
    defaults to any stop being open. `state` is the furthest reached: stopped, run-complete or
    mergeable; a red record is never 'finished'."""
    sc = score(receipts, items, review, gates, preexisting, stops, record, changed, goals)  # the one decider of ready
    # a false fact's receipt is the why, in the words the record has always used
    why = [f["receipt"].split("; riding")[0] for f in sc["facts"] if not f["ok"]] + [w for w in extra_why or () if w]
    stopped = bool(stops) if stopped is None else bool(stopped)
    run = "stopped" if stopped else "complete"
    merge = "eligible" if run == "complete" and not why else "not-eligible"
    state = STOPPED if stopped else MERGEABLE if merge == "eligible" else RUN_COMPLETE
    return {"state": state, "record": record, "run": run, "merge": merge,
            "merge_state": MERGEABLE if merge == "eligible" else "not-mergeable", "why": why, "harness": harness,
            "score": sc}
