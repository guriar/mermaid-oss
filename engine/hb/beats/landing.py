"""hb.run.landing - what a factory run leaves for the owner.

`land` is the one lander `hb land` calls: the product's whole local suite at the tree it is about to
push (local_suite, refused on a red), the run's own booking (ledger rows), the gates at the PR tip as the
product's CI measures them (measure_pr_tip), the one record published (hb.run.record), the PR body in the
owner's shape that links it, and the PR, opened once and refreshed after.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from hb.record.journal import STOPPED

from hb.rig.common import HB_ENTRY, branch_setting, gh, out, run, state_dir
from hb.gates.gates import size_hold
from hb.runner import stops as stop_ids
from hb.rig import gitops


def issues_of(contract):
    """The issues a PR names, by number: the ones the run was opened for (`hb worktree open --issue N`,
    `hb land --issue N`). The closeout closes each after the merge."""
    return [n for n in (str(x).lstrip("#") for x in contract.get("closes") or []) if n.isdigit()]


def pr_body(contract, tip, run_id, gates, review, receipts, note, evidence, finish, record, retired=(),
            preexisting=None, allowance=None, goals=None, stops=None, size=None):
    """The PR body is for the owner (see prbody): the headline, the finish state, the first
    screen, and a bounded synopsis that links the record by commit."""
    from hb.record.prbody import render
    return render(contract, tip, run_id, gates, review, receipts, note, evidence, finish, record,
                  retired=retired, preexisting=preexisting, allowance=allowance, goals=goals,
                  stops=stops, issues=issues_of(contract), size=size)


def land(j, a, c, contract, wt, branch, base_sha, slug, evidence, st, beat, note, stops, book=None, head=None):
    """The one landing: the whole local suite (a red refuses before anything is booked or pushed),
    `book()` (the beat's ledger rows into the record, returning
    {"refused": [...], "extra_why": [...]}), the push (a refused push refuses the landing), CI at the tip
    (`st["ci"]` when the caller already read it), the record published, the PR body and the PR; then the
    venue goes and the final phase is journaled. `stops` arrives holding what only the owner answers: it
    holds the merge and prints, and stops nothing. A stop the landing raises itself (no CI to measure the
    tip, a PR that did not open) is appended to it. Returns the verdict for the caller to print; `landed`
    says whether a PR carries the tip (or, in shadow, the record was written)."""
    from hb.record import record
    from hb.venue import standin
    from hb.record.prbody import headline, journal_allowance
    gates, preexisting, review_report = st["gates"], st["preexisting"], st["review_report"]
    receipts, venue = st["receipts"], st["venue"]
    asked = len(stops)  # the owner's open rulings the caller found; anything past them is the landing's own
    suite = [] if a.shadow else local_suite(j, c, wt)
    failed = [r for r in suite if r.get("true_exit") != 0 and r.get("unmeasured") != NO_SUITE]
    if failed:
        out({"verdict": "refused", "run_id": j.run_id,
             "why": f"the whole local suite is not green at {gitops.head_of(wt)[:9]}, so nothing is pushed to CI",
             "failures": [{k: r.get(k) for k in ("name", "true_exit", "red_ids", "unmeasured", "artifact", "tail")}
                          for r in failed]}, 2)
    booked = (book() if book else None) or {}
    refused = booked.get("refused") or []
    pushed = gitops.push(j, wt, branch, a.shadow, "push-final")
    if not a.shadow and pushed.get("rc") != 0:
        out({"verdict": "refused", "run_id": j.run_id,
             "why": f"the push of {branch} was refused, so CI and the PR would not read the tip measured here "
                    f"({gitops.head_of(wt)[:9]}); nothing was opened",
             "git": ((pushed.get("err") or "") + (pushed.get("out") or "")).strip()[-400:],
             "next": "bring the remote branch's commits in or fix what git names, then `hb land`"}, 2)
    gates = measure_pr_tip(j, a, c, wt, gates, st.get("ci")) + suite
    # a refused ledger row is a rig defect for the docket; it rides the record only
    extra = [("Ledger rows refused (rig, for the docket)", [f"{x['item']}: {x['why'][:200]}" for x in refused])] if refused else []
    allowance = journal_allowance(j)
    fs, published, retired = record.land(j, wt, c, contract, evidence, base_sha, branch, receipts, gates,
                                         preexisting, review_report, note, a.shadow, stops,
                                         extra_why=list(booked.get("extra_why") or [])
                                         + ([f"{len(refused)} ledger rows refused"] if refused else []),
                                         stopped=False, extra=extra or None)
    pr_text = pr_body(contract, gitops.head_of(wt), j.run_id, gates, review_report, receipts, note, evidence, fs, published,
                      retired=retired, preexisting=preexisting, allowance=allowance,
                      stops=stops, size=size_hold(base_sha, "HEAD", cwd=wt))
    (evidence / "pr-body.md").write_text(pr_text, encoding="utf-8")
    pr = open_pr(j, wt, branch, dict(contract), c, a.shadow, pr_text, beat=beat,
                 head=head or headline(contract, note), stops=stops, title=contract.get("title"))
    landed = bool(a.shadow or (pr or {}).get("url"))
    if venue and not a.keep_venue:
        standin.venue_down(j, venue, wt, key=st.get("down_key", "venue-down"))
    merged = merge_if_granted(j, c, wt, pr, fs, note, a.shadow)
    # a stop the landing raised itself ends it stopped; an owner's ruling still open leaves the run complete
    final = STOPPED if stops[asked:] else fs["state"]
    j.phase(final, tip=gitops.head_of(wt), pr=(pr or {}).get("url"), stops=stops,
            finish=fs, record=published.get("commit"), ledger_refused=len(refused))
    return {"verdict": final, "run_id": j.run_id, "branch": branch, "tip": gitops.head_of(wt),
            "pr": (pr or {}).get("url") if pr else None, "shadow": bool(a.shadow), "landed": landed,
            "stops": stops, "merge": merged, "holds": [] if (merged or {}).get("merged") else list(fs.get("why") or []),
            "receipts": {s_: sum(1 for r in receipts if r.get("state") == s_) for s_ in ("WORKS", "BROKEN", "DIVERGED", "UNMEASURED")},
            "ledger_refused": refused, "record": str(evidence / "record.md"), "journal": str(j.path)}

def merge_if_granted(j, c, wt, pr, fs, note, shadow, run_gh=None):
    """The run's own merge to the landing branch, only where the product's config grants it
    (`landing.merge: "when-clean"`) and only on a PR the record calls mergeable with nothing printed under
    how the run changed its own measures and no file changed since the last review read the branch; every
    other PR is the owner's or waits on that re-read. None where nothing is granted.
    Never to the protected branch: a landing branch that is the promotion base is the owner's alone."""
    grant = str(((c or {}).get("landing") or {}).get("merge") or "owner")
    if grant != "when-clean" or shadow or not (pr or {}).get("url"):
        return None
    why = []
    if (fs or {}).get("merge") != "eligible":
        why.append("not mergeable: " + "; ".join((fs or {}).get("why") or ["unknown"]))
    if (note or {}).get("measures"):
        why.append("the run changed its own measures, which the owner reads before a merge")
    if (note or {}).get("unread"):
        # the PR is open and CI has run; only the merge waits, for a read of what no review read
        none_read = next((str(x) for x in note["unread"] if str(x).startswith("no review read")), None)
        why.append(none_read or "files changed since the last review read the branch; `hb review --here` reads what moved")
    branches = (c or {}).get("branches") or {}
    if branches.get("promotion_base") and branches.get("landing") == branches["promotion_base"]:
        why.append("the landing branch is the protected branch, which only the owner merges to")
    if why:
        j.append("merge", state="left-for-owner", why=why)
        return {"merged": False, "why": why}
    # a refused merge is tried again on the next landing; a merge that landed is never sent twice
    key = j.fresh_key(f"merge@{gitops.head_of(wt)[:12]}", lambda r: isinstance(r, list) and bool(r) and r[0] == 0)
    rc, out, err = j.op(key, lambda: list((run_gh or gh)(["pr", "merge", pr["url"], "--merge"])))
    done = {"merged": rc == 0, "pr": pr["url"], "why": [] if rc == 0 else [(err or out or "").strip()[:300]]}
    j.append("merge", state="merged" if rc == 0 else "refused", **{k: v for k, v in done.items() if k != "merged"})
    return done


FOOTER = "\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n"


# the one row a landing books where no CI measures the tip; verdict reads it as UNMEASURED, by name
NO_CI = ("no CI: ci.checks is not set, so no CI measures this tip; to land, add a CI workflow that posts the check named in ci.gate_check on every pull request, and set ci.checks in .claude/harness-config.json on this branch (docs/config.md, the hello-web example), then land again")
NO_CI_SHADOW = "no CI: a shadow landing opens no PR, so no CI measures this tip"


# the one row a landing books where the product names no local suite; verdict reads it as UNMEASURED, by name
NO_SUITE = ("no local suite: gates.suite is not set, so nothing ran the checks CI runs before this push; name "
            "them in .claude/harness-config.json (docs/config.md) and the landing runs them")


def local_suite(j, c, wt):
    """The product's whole local suite (`gates.suite`, the checks its CI runs), each through run-gate at the
    tree about to be pushed, as gate rows; `hb suite` and `hb land` both run it, under one receipt per tree. A green
    suite at an unchanged tree reads back its receipt, a red one runs again, and one still running at this tree reads
    UNMEASURED saying so. A product that names no suite books one UNMEASURED row, never a pass."""
    from hb.gates.gates import gates_block, read_true_exit
    suite = gates_block(c).get("suite") or []
    if not suite:
        return [{"name": "local suite", "cmd": [], "true_exit": None, "red_ids": [], "unmeasured": NO_SUITE}]
    # the tree is the tip plus anything uncommitted, so an edit after a green run is measured again
    _, diff, _ = gitops.git(wt, "diff", "HEAD")
    tree = hashlib.sha1(json.dumps([gitops.head_of(wt), suite, diff]).encode("utf-8")).hexdigest()[:12]

    def run_all():
        rows = []
        for gate in suite:
            p = subprocess.run([sys.executable, HB_ENTRY, "run-gate", "--", *gate["argv"]], cwd=str(wt),
                               env=dict(os.environ, HB_GATE=gate["name"]), capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            text = (p.stdout or "") + (p.stderr or "")
            code = read_true_exit(text)
            artifact = re.search(r"^GATE_OUTPUT=(.+)$", text, re.M)
            row = {"name": f"suite: {gate['name']}", "cmd": gate["argv"], "true_exit": code,
                   "red_ids": re.findall(r"^RED_NODEID=(\S+)", text, re.M)[:50],
                   "artifact": artifact.group(1).strip() if artifact else None}
            if code is None:
                row["unmeasured"] = f"run-gate printed no TRUE_EXIT line: {text.strip()[-300:]}"
            if code != 0:
                row["tail"] = text.strip().splitlines()[-15:]
            rows.append(row)
        return rows
    key = j.fresh_key(f"local-suite@{tree}", lambda rows: bool(rows) and all(r.get("true_exit") == 0 for r in rows))
    state, facts = j.op_state(key)
    pid = (facts or {}).get("pid") if state == "started" else None
    if pid and _running(pid):
        return [{"name": "local suite", "cmd": [], "true_exit": None, "red_ids": [],
                 "unmeasured": f"the whole local suite is still running at this tree (pid {pid}); when it ends, "
                               "`hb land` reads its receipt"}]
    return j.op(key, run_all, pid=os.getpid())


def _running(pid):
    """Whether the process that started a suite is still alive; one that crashed left a suite nobody finishes."""
    if os.name == "nt":
        rc, o, _ = run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], timeout=30)
        return rc == 0 and f'"{pid}"' in o
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def measure_pr_tip(j, a, c, wt, gates, ci_rows=None):
    """The gates at the tip as the product's CI measures them.
    With `ci.checks` set, CI's results at the tip are the gates: `ci_rows`, the caller's one read of
    them, else ci.book. A shadow landing opens no PR, and a product with no `ci.checks` has no CI to
    book, so either reads one UNMEASURED row saying why."""
    from hb.gates import ci, store
    tip = gitops.head_of(wt)
    if a.shadow or not store.configured(c):
        why = NO_CI_SHADOW if a.shadow else NO_CI
        row = {"name": "ci", "cmd": [], "true_exit": None, "red_ids": [], "unmeasured": why}
        j.append("pr-tip", tip=tip, booked="none", parity=[], heavy=[{"name": "ci", "true_exit": None, "unmeasured": why}])
        return [g for g in gates or [] if g.get("name") != "ci"] + [row]
    return ci_rows if ci_rows is not None else ci.book(j, c, tip)


def open_pr(j, wt, branch, contract, c, shadow, pr_text, beat="here", head=None, stops=None, title=None):
    """Open the PR, or refresh the one already open on the branch: the body, and the title the session
    wrote (`title`, else the changelog headline `head`). It opens ready for review, so the product's CI
    runs every job once at the tip, and CI still running never holds it shut; the body arrives fitted to
    GitHub's limit (prbody.fit) and is sent again only when it changed. A create gh refuses is a stop in
    `stops`, named by the branch, and the next `hb land` tries the create again."""
    from hb.record.prbody import title as _title
    from hb.gates import store
    tip = gitops.head_of(wt)
    if shadow:
        return {"skipped": "shadow"}
    if not store.configured(c):
        why = f"no CI measures the tip {str(tip)[:9]} the PR would carry; {NO_CI.split('; ', 1)[1]}"
        j.append("pr-refused", tip=tip, why=why)
        if stops is not None:
            stop_ids.raise_stop(j, stops, "pr", stop_ids.other_id(f"pr-tip {tip}"), why)
        return {"refused": why}
    default = branch_setting(c, "landing")
    title = _title(title, head or (pr_text.splitlines() or [contract.get("goal") or ""])[0])
    # written as bytes: a text write on Windows turns each newline into CRLF, which GitHub counts
    body = state_dir() / "runs" / j.run_id / "pr-body.md"
    sent = (pr_text + FOOTER).encode("utf-8")

    def check():
        rc, o, _ = gh(["pr", "list", "--head", branch, "--state", "open", "--json", "url"])
        try:
            rows = json.loads(o or "[]")
        except json.JSONDecodeError:
            rows = []
        return {"url": rows[0]["url"]} if rows else None

    def do():
        body.write_bytes(sent)
        cmd = ["pr", "create", "--base", default, "--head", branch, "--title", title, "--body-file", str(body),
               "--label", beat]
        rc, o, e = gh(cmd, timeout=120)
        if rc != 0 and "label" in (e or "") and "not found" in (e or ""):
            # the beat's label is made once per repo, never typed by hand (run 20260922-010153)
            gh(["label", "create", beat, "--description", f"opened by the {beat} door", "--force"], timeout=60)
            rc, o, e = gh(cmd, timeout=120)
        return {"url": o.strip() if rc == 0 else None, "error": None if rc == 0 else e.strip()[:300]}
    existing = check()
    if existing and existing.get("url"):
        # a later landing refreshes the body and the title the owner reads; one at the same record sends nothing
        if body.exists() and body.read_bytes() == sent and j.fact("pr_title") in (None, title):
            return existing
        body.write_bytes(sent)
        rc, o, e = gh(["pr", "edit", existing["url"], "--title", title, "--body-file", str(body)], timeout=120)
        j.append("pr-edit", url=existing["url"], title=title, rc=rc, error=None if rc == 0 else (e or "")[-200:])
        if rc == 0:
            j.record(pr_title=title)
        return existing
    res = j.op(j.fresh_key("pr", lambda p: bool((p or {}).get("url"))), do, check=check)
    if (res or {}).get("url"):
        j.record(pr_title=title)
    elif stops is not None:
        stop_ids.raise_stop(j, stops, "pr", stop_ids.other_id(f"pr {branch}"),
                            f"the PR did not open: {(res or {}).get('error')}; `hb land` again tries the create")
    return res
