"""hb.ledger - the delivery ledger: one row per contract item, and what makes a row valid.

A landing writes its run's rows whole to `ledger.jsonl` in the run's record, which it publishes on the
run's evidence branch, so nothing it books lands on the run's code branch and moves a measured tip.
`/promote` folds into paths.ledger_file every record's rows booked at a commit the release carries, and
any run file an older landing committed under `runs/` beside it.

    hb ledger fold [--write] [--head <ref>] [--hold <PR>]
"""

import json
import os
import time
import uuid
from pathlib import Path

from hb.contract.manifest import _manifest_ids, _manifest_items, _manifest_read
from hb.rig.common import (_ledger_files, _ledger_path, _ledger_read, canon, cfg, die, doc_root, now_iso, out,
                           run_ledger_file, state_dir)


_LEDGER_STATES = ("WORKS", "BROKEN", "UNMEASURED", "DIVERGED")
_LEDGER_SUBSTATES = {
    "WORKS": (),                       # §0: WORKS carries no substate
    "BROKEN": ("failed", "mismatch", "not-built", "infeasible"),
    # the battery's two: no runner or no case set named (`no-battery`), and a runner that ran
    # and could not be read (`battery-runner`); each names why the number is missing (Q4)
    "UNMEASURED": ("not-driven", "verifier-failed", "stack-failed", "no-battery", "battery-runner"),
    # an item built ON PURPOSE to something other than its then-clause (a standing
    # ruling or the ruled mock contradicted the manifest sentence). Not a defect
    # and not a gap: a decision for the owner, so the
    # row carries the docket id that asks for it and is counted apart from red.
    "DIVERGED": (),
}


def _ledger_line_id(line):
    """The event id a raw ledger line carries, for naming rows in a refusal."""
    try:
        o = json.loads(line.decode("utf-8"))
        return str(o.get("event_id") or o.get("candidate_id") or "?")
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return "<unparseable line>"


def _ledger_compose(prior, rows):
    """The delivery ledger's NEXT content: the prior bytes VERBATIM, plus one JSON
    line per new row.

    It is its own function so the append-only property has something to be checked
    against, and so a mutation can prove the guard fires rather than assert it.
    """
    body = "".join(json.dumps(ev, ensure_ascii=False) + "\n"
                   for ev in rows).encode("utf-8")
    if prior and not prior.endswith(b"\n"):
        prior = prior + b"\n"
    return prior + body


def _ledger_append_guard(prior, nxt):
    """None when `nxt` preserves every row already on disk, else a NAMED refusal
    dict.

    The test is the PREFIX property. The ledger is append-only by contract, so any
    deletion line on it is a defect by construction, and a reordering is a deletion
    wearing a rewrite. The count and the ids that would be lost are computed too,
    because "rows would be lost" and "which rows" route differently for whoever
    has to repair it.
    """
    if nxt.startswith(prior):
        return None
    old_lines = [ln for ln in prior.splitlines() if ln.strip()]
    kept = set(ln for ln in nxt.splitlines() if ln.strip())
    lost = [ln for ln in old_lines if ln not in kept]
    return {"why": f"{len(old_lines)} row(s) were on disk and the composed content "
                   "is not a prefix-preserving extension of them; "
                   f"{len(lost)} of those row(s) appear nowhere in it.",
            "prior_rows": len(old_lines), "would_lose": len(lost),
            "lost_row_ids": [_ledger_line_id(ln) for ln in lost[:10]]}


def _receipts_path(c, issue):
    """ONE receipts file per run, under its evidence: a second tree of pending rows could
    disagree with it, and a host-wide one let one run's fold sweep another's rows."""
    return state_dir(c) / "evidence" / str(issue).lstrip("#") / "receipts.jsonl"


# The served sha is the venue record's `served_sha`, which the venue's own receipt gave;
# the caller passes it with --served-sha. The engine never probes for it and never guesses it.
SERVED_SHA_NOT_GIVEN = "not given"


def _viewport_widths(c):
    """The widths of config `pictures.viewports`, joined, or None when the product names none."""
    viewports = (c.get("pictures") or {}).get("viewports") or []
    widths = [str(v.get("width")) for v in viewports if isinstance(v, dict) and v.get("width")]
    return ",".join(widths) or None


# The item kinds whose drive reads a venue: a row for one always names the tenant it read.
VENUE_DRIVEN_KINDS = ("screen", "form", "list", "chat-verb", "api")


def resolve_evidence(paths, under):
    """Each cited path as given, else under `under`: (the resolved paths, the missing ones named)."""
    resolved, missing = [], []
    for p in paths:
        cand = Path(p)
        if not cand.is_absolute() and not cand.exists():
            cand = Path(under) / p
        if cand.exists():
            resolved.append(str(cand.resolve()))
        else:
            missing.append(f"{p} (also tried {Path(under) / p})")
    return resolved, missing


def _ledger_state_check(state, substate):
    if state not in _LEDGER_STATES:
        return (f"state {state!r} is not one of {_LEDGER_STATES}: no other state, "
                "no blank rows.")
    allowed = _LEDGER_SUBSTATES[state]
    if state in ("WORKS", "DIVERGED"):
        if substate:
            return (f"{state} carries no substate (got {substate!r}); a DIVERGED row "
                    "carries the ruling it waits on instead")
        return None
    if not substate:
        return (f"{state} requires a substate, one of {allowed}. §0 codex-hardening: "
                "each top state carries a NAMED substate because the decisions they "
                "demand differ: a bare red row tells the owner nothing to decide.")
    if substate not in allowed:
        return f"substate {substate!r} is not one of {allowed} for state {state}"
    return None


def cmd_ledger(a):
    c = cfg()
    # receipts, folds and reads all resolve against the INVOKING
    # worktree. A fold that writes canon lands its rows on a branch nobody is on.
    root = doc_root()

    # ── receipt ─────────────────────────────────────────────────────────────
    if a.op == "receipt":
        declared_out = (getattr(a, "declared_out", None) or "").strip() or None
        # the ledger has a STATE for never-driven items and this is its FILING
        # PATH: demanding drive metadata (tenant, evidence) for an absence
        # forces the filer to fabricate a tenant identity
        # to make coverage read complete (the conductor nearly did, for
        # cosmetics, and the gate caught it). --declared-out files
        # UNMEASURED/not-driven WITH THE REASON and WITHOUT attribution,
        # because there is nothing to attribute.
        if declared_out:
            for req in ("issue", "item", "sha"):
                if not getattr(a, req, None):
                    die(f"ledger receipt --declared-out requires --{req}")
            if a.state and a.state.upper() != "UNMEASURED":
                out({"error": "ledger receipt: --declared-out files "
                              "UNMEASURED/not-driven by definition: a declared-out "
                              "item with any other state is a contradiction.",
                     "verdict": "declared-out-state-conflict"}, 2)
        else:
            for req in ("issue", "item", "sha", "state"):
                if not getattr(a, req, None):
                    die(f"ledger receipt requires --{req}")
        issue = a.issue.lstrip("#")
        state = "UNMEASURED" if declared_out else a.state.upper()
        sub = "not-driven" if declared_out else ((a.substate or "").strip() or None)
        bad = _ledger_state_check(state, sub)
        if bad:
            out({"error": f"ledger receipt: {bad}", "verdict": "bad-state",
                 "item": a.item}, 2)
        if state == "DIVERGED" and not (getattr(a, "ruling", None) or "").strip():
            out({"error": "ledger receipt: a DIVERGED row must carry --ruling <dk-id>, "
                          "the docket line that asks the owner to rule between the "
                          "manifest's sentence and what was built. A divergence with no "
                          "question attached is just an unexplained miss.",
                 "verdict": "diverged-without-ruling", "item": a.item}, 2)
        if state == "WORKS" and not a.evidence:
            out({"error": "ledger receipt: a WORKS row must carry at least one "
                          "--evidence path. §0: WORKS means 'driven live and "
                          "matched the manifest/artifact', and a claim with no "
                          "artifact is unciteable.",
                 "verdict": "works-without-evidence", "item": a.item}, 2)
        # A WORKS or BROKEN row states the SITUATION the verifier built before
        # driving (the fixture recipe made real: which venue state, what
        # was placed, which screen it started from); a row that cannot say what it built
        # can only be untested, because an invented route reads as a false red.
        _situation = (getattr(a, "situation", None) or "").strip()
        if state in ("WORKS", "BROKEN", "DIVERGED") and not _situation:
            out({"error": "ledger receipt: a WORKS or BROKEN row needs --situation "
                          "\"<what was built before the drive: the venue state, the rows placed, "
                          "the screen it started on>\". Without it the row is UNMEASURED/"
                          "not-driven by rule, never a verdict.",
                 "verdict": "no-situation", "item": a.item}, 2)
        # v9.1 (N): the docs call these paths EVIDENCE_DIR-relative, so resolve them
        # that way BEFORE asking whether they exist. A dry run once wrote correct
        # relative paths and every receipt died on `evidence-missing`, because the
        # check resolved them against the caller's cwd instead.
        _ev_resolved, missing = resolve_evidence(a.evidence or [], _receipts_path(c, issue).parent)
        if missing:
            out({"error": "ledger receipt: cited evidence path(s) do NOT exist on "
                          f"disk: {missing}. A cited-but-absent receipt is "
                          "UNMEASURED, never a pass: write the "
                          "artifact first, then the row.",
                 "verdict": "evidence-missing", "missing": missing}, 2)
        # Verify the item exists in the manifest AT THE DECLARED REV. A row for an
        # item@rev the manifest does not carry cannot be joined to anything.
        slug = a.slug
        rev = a.rev
        manifest_state = "absent"
        doc = None
        if slug:
            doc, merr = _manifest_read(slug, root)
            if merr and root != canon():
                # a worktree that lacks the file reads canon's copy, and the row names which answered
                _doc2, _merr2 = _manifest_read(slug, canon())
                if not _merr2:
                    doc, merr = _doc2, None
            if merr:
                # v9.1 (N): a missing or unusable manifest no longer refuses. The
                # row is filed with `manifest: "absent"` and --item is taken as the
                # caller gave it. A run with no contract still delivers things,
                # and refusing its receipts left the delivery unrecorded entirely.
                doc = None
        if doc is not None:
            manifest_state = doc["_path"]
            bookable = _manifest_ids(doc)
            hit = [bookable[a.item]] if a.item in bookable else []
            if not hit:
                out({"error": f"ledger receipt: item {a.item!r} is not in manifest "
                              f"{doc['_path']}. The ledger's rows ARE the manifest's "
                              "items (§0): a row for an unknown id joins to nothing "
                              "and would read as extra delivery.",
                     "verdict": "unknown-item",
                     "known_ids": [str(i.get("id")) for i in _manifest_items(doc)
                                   if isinstance(i, dict)][:40]}, 2)
            mrev = hit[0].get("rev")
            if rev is None:
                rev = mrev
            elif rev != mrev:
                out({"error": f"ledger receipt: --rev {rev} but manifest "
                              f"{doc['_path']} carries {a.item}@rev{mrev}. A row is "
                              "bound to item@rev; a mismatch is REFUSED rather than "
                              "coerced, because silently filing against the wrong "
                              "rev makes an amended item look delivered.",
                     "verdict": "rev-mismatch"}, 2)
        elif rev is None:
            # v9.1 (N): with no manifest there is no rev to read, and demanding one
            # would just be a number invented to satisfy a join that does not exist.
            rev = 0
        # An UNMEASURED row read no substance, so it names no tenant; requiring one there
        # refused every stack-failed row of a run and lost the record.
        # A measure item, or a row the verifier read from the tree or a unit pin
        # (--no-venue), read no venue either; a venue-driven kind always names its tenant.
        item_kind = str((hit[0].get("kind") if doc is not None else "") or "").lower()
        tenant_id = (getattr(a, "tenant_id", None) or "").strip() or None
        no_venue = (getattr(a, "no_venue", None) or "").strip() or None
        venue_free = bool(no_venue) and item_kind not in VENUE_DRIVEN_KINDS
        if not tenant_id and not declared_out and state != "UNMEASURED" and not venue_free:
            out({"error": "ledger receipt: --tenant-id is required"
                          + (f" for a `{item_kind}` item" if item_kind else "")
                          + ". §1.5 pairs every "
                          "UI drive with a SUBSTANCE read (the DB row or API "
                          "response behind it), and a substance read that does not "
                          "name which tenant it read is not attributable to anything. "
                          "This is refused rather than defaulted: a guessed tenant is "
                          "the fill-value defect (a fill value is indistinguishable "
                          "from a measured one). A row read from the tree or a unit "
                          "pin on a kind that drives no venue passes --no-venue <why>.",
                 "verdict": "no-tenant-identity", "kind": item_kind or None}, 2)
        tenant_basis = "measured" if tenant_id else ("no-venue" if venue_free else None)
        served_sha = (getattr(a, "served_sha", None) or "").strip() or SERVED_SHA_NOT_GIVEN
        receipt = {
            "schema": "drive-evidence/v1",
            "receipt_id": uuid.uuid4().hex,
            "written_by": "hb ledger receipt",     # §1.5: a MACHINE receipt, so
            "written_ts": now_iso(),               # 'evidence exists' and 'the gate
            "item": a.item, "rev": rev,            # ran' are the same fact
            "state": state, "substate": sub,
            "sha": a.sha, "issue": f"#{issue}",
            "slug": slug,
            "observed": (a.observed or None) if not declared_out else
                        f"DECLARED OUT OF THE RUN, never driven: {declared_out}",
            "situation": _situation or None,
            "ruling": (getattr(a, "ruling", None) or None),
            "plan": (getattr(a, "plan", None) or None),
            "venue": (getattr(a, "venue", None) or None),
            "evidence": _ev_resolved,
            "manifest": manifest_state,
            "widths": a.widths or _viewport_widths(c),
            "env_identity": {
                "tenant_id": tenant_id,
                "tenant_basis": tenant_basis,
                "no_venue": no_venue if venue_free and not tenant_id else None,
                "served_sha": served_sha,
                "status": "not-applicable: declared-out, no drive happened, "
                          "nothing to attribute" if declared_out else
                          "measured" if served_sha != SERVED_SHA_NOT_GIVEN else
                          "PARTIAL: the venue record gave no served_sha, so which "
                          "build was driven is UNMEASURED. The drive still happened "
                          "against the tenant named above; what is unknown is the "
                          "code identity behind it.",
            },
        }
        rp = _receipts_path(c, issue)
        rp.parent.mkdir(parents=True, exist_ok=True)
        # one line per write is atomic enough for one writer per run, and a torn line
        # shows as a parse error at append time rather than a silently missing row

        with rp.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(receipt, ensure_ascii=False) + "\n")
        out({"verdict": "receipt-written", "receipts": str(rp),
             "receipt_id": receipt["receipt_id"],
             "item": a.item, "rev": rev, "state": state, "substate": sub,
             "env_identity_status": receipt["env_identity"]["status"],
             "next": f"`hb ledger append --issues {issue}` resolves the run's receipts "
                     "and appends the live rows to the tracked ledger (single writer)."}, 0)

    # -- append ---------------------------------------------------------------
    if a.op == "append":
        # The run's own file, rewritten whole from its live rows, so a repeated landing books each item once
        # and two open PRs never write one file; the cumulative file is written only by `ledger fold`.
        # The one source of which rows to write: the receipts files of the runs named
        # with --issues (a receipts file on disk is the record).
        only = sorted({x.strip().lstrip("#") for x in str(getattr(a, "issues", None) or "").split(",") if x.strip()})
        if not only:
            out({"error": "ledger append: --issues <id,...> is required; it names whose receipts to resolve.",
                 "verdict": "append-unscoped"}, 2)
        if not (getattr(a, "run", None) or "").strip():
            out({"error": "ledger append: --run <run id> is required; it names the run's own file under runs/.",
                 "verdict": "append-no-run"}, 2)
        miss = [i for i in only if not _receipts_path(c, i).exists()]
        if miss:
            out({"error": f"ledger append: --issues names {miss} and no receipts file exists for them.",
                 "verdict": "issues-without-receipts"}, 2)
        # Read every receipt line for those runs.
        rows, unreadable = [], []
        for issue in only:
            rp = _receipts_path(c, issue)
            if not rp.exists():
                continue
            for n_, line in enumerate(rp.read_text(encoding="utf-8").splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append((issue, json.loads(line)))
                except json.JSONDecodeError as ex:
                    unreadable.append(f"{rp}:{n_}: {ex}")
        if unreadable:
            out({"error": "ledger append: receipt line(s) are UNREADABLE. NOTHING "
                          "was appended - a partial append reports a smaller ledger "
                          "with no sign anything was dropped.",
                 "verdict": "receipts-unreadable", "unreadable": unreadable[:10]}, 2)

        # -- resolve the LIVE row per item id: the latest receipt wins ---------
        live = {}
        for issue, r in rows:
            key = str(r.get("item"))
            if key not in live or str(r.get("written_ts") or "") >= str(live[key][1].get("written_ts") or ""):
                live[key] = (issue, r)

        # -- the only two refusals --------------------------------------------
        problems = []
        # every cited evidence path must be on disk
        for key, (issue, r) in sorted(live.items()):
            for evp in (r.get("evidence") or []):
                # a relative path resolved against a worktree's cwd reads 'not on disk';
                # harness evidence lives under canon, so canon is the second door
                if not Path(evp).exists() and not (canon() / evp).exists():
                    problems.append(f"#{issue} {key}: evidence {evp} is not on disk")
        # every item id must be in the manifest
        # v9.1 (N): an item id is checked against a manifest ONLY when one exists.
        # No manifest means no id list to be unknown against, so the row is filed as
        # given; the receipt already records `manifest: "absent"` so the absence is
        # on the row rather than inferred later.
        manifests, unknown, unchecked = {}, [], []
        for key, (issue, r) in sorted(live.items()):
            slug = r.get("slug")
            if not slug:
                unchecked.append(f"#{issue} {key}: no manifest slug on the receipt")
                continue
            if slug not in manifests:
                doc_, merr_ = _manifest_read(slug, root)
                if merr_ and root != canon():
                    _d2, _m2 = _manifest_read(slug, canon())
                    if not _m2:
                        doc_, merr_ = _d2, None
                manifests[slug] = (None if merr_ else doc_, merr_)
            doc_, merr_ = manifests[slug]
            if merr_:
                unchecked.append(f"#{issue} {key}: manifest {slug!r} not usable "
                                 f"({merr_['verdict']})")
                continue
            ids = set(_manifest_ids(doc_))
            if key not in ids:
                unknown.append(f"#{issue} {key}: not an item id in {doc_['_path']}")
        problems.extend(unknown)
        if problems:
            out({"error": "ledger append: the resolved rows do not satisfy the row "
                          "contract. NOTHING was appended - an append is "
                          "all-or-nothing so a half-written ledger cannot be "
                          "mistaken for a complete one.",
                 "verdict": "rows-refused", "problems": problems[:20],
                 "resolved": len(live)}, 2)

        _ledger_path(root)  # refuses when the product names no paths.ledger_file
        own = Path(a.to) if getattr(a, "to", None) else root / run_ledger_file(a.run.strip())
        events, lerr = _ledger_read(root, files=[f for f in _ledger_files(root) if f != own])
        if lerr and lerr.get("verdict") == "ledger-damaged":
            out({**lerr, "error": lerr["error"] + " The append refuses to book beside "
                                                  "a damaged ledger."}, 2)
        # a receipt the ledger already holds elsewhere (folded, or in another run's file) is not booked twice
        seen = {e.get("receipt_id") for e in events}
        new_events = []
        for key, (issue, r) in sorted(live.items()):
            if r.get("receipt_id") in seen:
                continue
            new_events.append({
                "schema": "ledger-event/v1", "event_id": uuid.uuid4().hex,
                "ts": now_iso(), "appended_by": "hb ledger append",
                "receipt_id": r.get("receipt_id"),
                "item": r.get("item"), "rev": r.get("rev"),
                "state": r.get("state"), "substate": r.get("substate"),
                "sha": r.get("sha"), "issue": r.get("issue") or f"#{issue}",
                "slug": r.get("slug"),
                "observed": r.get("observed"),
                "evidence": r.get("evidence") or [],
                "env_identity": r.get("env_identity"),
                "driven_ts": r.get("written_ts")})
        own.parent.mkdir(parents=True, exist_ok=True)
        tmp_ = Path(str(own) + ".tmp")
        tmp_.write_bytes(_ledger_compose(b"", new_events))
        os.replace(tmp_, own)
        out({"verdict": "appended", "appended": len(new_events),
             "event_ids": [e["event_id"] for e in new_events],
             "resolved_rows": len(live), "receipts_read": len(rows),
             "item_ids_unchecked": unchecked,
             "issues": only,
             "already_present": len(live) - len(new_events),
             "ledger": str(own),
             "note": "the landing publishes the run's ledger in its record; /promote folds it into paths.ledger_file."}, 0)

    if a.op == "fold":
        _fold(root, a.write, a.head or f"origin/{(c.get('branches') or {}).get('landing') or 'dev'}", a.hold or [])

    die(f"unknown ledger op {a.op}")


def _row_key(row):
    """What makes two rows one: the receipt a row was booked from, else its own event id."""
    return row.get("receipt_id") or row.get("event_id")


def _append_rows(path, rows):
    """Append `rows` to the cumulative file under its lock. Losing a row must be IMPOSSIBLE, not merely
    detectable: the next content is composed from the prior bytes verbatim, the prefix property is checked
    BEFORE anything is written, and the file is re-read afterwards and RESTORED if it does not hold on disk."""
    lock = path.with_suffix(".lock")
    for _ in range(50):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            time.sleep(0.2)
    else:
        die("delivery ledger lock held >10s - another fold is running (the "
            "ledger has ONE writer by design); remove the .lock if orphaned", 2)
    try:
        prior_bytes = path.read_bytes() if path.exists() else b""
        nxt = _ledger_compose(prior_bytes, rows)
        gerr = _ledger_append_guard(prior_bytes, nxt)
        if gerr:
            out({"error": "ledger fold: the composed content would LOSE rows "
                          "already on disk. NOTHING was written. " + gerr["why"],
                 "verdict": "append-refused-would-drop-rows",
                 "ledger": str(path), **gerr}, 2)
        tmp_ = Path(str(path) + ".tmp")
        tmp_.write_bytes(nxt)
        os.replace(tmp_, path)
        verr = _ledger_append_guard(prior_bytes, path.read_bytes())
        if verr:
            tmp_.write_bytes(prior_bytes)
            os.replace(tmp_, path)
            out({"error": "ledger fold: the ledger ON DISK after the write no "
                          "longer carries every row it carried before. The prior "
                          "bytes were RESTORED and the fold is refused. "
                          + verr["why"],
                 "verdict": "append-post-write-drop-restored",
                 "ledger": str(path), **verr}, 2)
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


RECORD_LEDGER = "ledger.jsonl"  # a run's rows, in its record on evidence/<run id>


def _held_runs(prs):
    """The run ids of the PRs the owner held back, read from each PR's head branch through gh."""
    from hb.rig.common import gh
    from hb.rig.gitops import HERE_BRANCH_PREFIX, run_id_for
    held = set()
    for pr in prs:
        rc, o, e = gh(["pr", "view", str(pr), "--json", "headRefName"])
        try:
            name = str(json.loads(o or "{}").get("headRefName") or "") if rc == 0 else ""
        except ValueError:
            name = ""
        if not name:
            die(f"ledger fold: PR {pr} cannot be read through gh: {(e or o or '').strip()[:200]}", 2)
        if name.startswith(HERE_BRANCH_PREFIX):
            held.add(run_id_for(name[len(HERE_BRANCH_PREFIX):]))
    return held


def _record_rows(root, head, held):
    """{run id: its rows}: each run's ledger in its record on `evidence/<run id>`, taken when every row was booked at
    a commit `head` carries, so only a run whose measured tip merged is folded, and none the owner held back."""
    from hb.rig import gitops
    # a checkout with no origin reads the records its own landings made
    prefix = "refs/heads/evidence/"
    if gitops.git(root, "remote", "get-url", "origin")[0] == 0:
        rc, _, e = gitops.git(root, "fetch", "-q", "origin", "+refs/heads/evidence/*:refs/remotes/origin/evidence/*",
                              timeout=600)
        if rc != 0:
            die(f"ledger fold: the evidence branches cannot be fetched: {e.strip()[:200]}", 2)
        prefix = "refs/remotes/origin/evidence/"
    rc, refs, _ = gitops.git(root, "for-each-ref", "--format=%(refname)", prefix)
    found = {}
    for ref in refs.split():
        run_id = ref[len(prefix):]
        if run_id in held:
            continue
        rc, text, _ = gitops.git(root, "show", f"{ref}:evidence/{run_id}/{RECORD_LEDGER}")
        if rc != 0:
            continue
        try:
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError as ex:
            die(f"ledger fold: the record ledger on {ref} does not parse ({ex}); nothing was folded", 2)
        shas = {str(r.get("sha") or "") for r in rows}
        if rows and all(sha and gitops.git(root, "merge-base", "--is-ancestor", sha, head)[0] == 0 for sha in shas):
            found[run_id] = rows
    return found


def _fold(root, write, head, hold):
    """/promote's fold: every merged run's rows appended to paths.ledger_file, from its record (_record_rows) and
    from any run file an older landing committed under runs/, by run and then line; the folded run files removed.
    A row whose receipt or event id the file already holds is not appended twice."""
    main = _ledger_path(root)
    runs = _ledger_files(root)[1:]
    events, err = _ledger_read(root, files=[main])
    if err and err.get("verdict") != "ledger-absent":
        out({**err, "error": err["error"] + " Nothing was folded."}, 2)
    seen = {_row_key(e) for e in events} - {None}
    fresh, already, batches = [], 0, []
    for path in runs:
        rows, rerr = _ledger_read(root, files=[path])
        if rerr:
            out({**rerr, "error": rerr["error"] + " Nothing was folded."}, 2)
        batches.append(rows)
    recorded = _record_rows(root, head, _held_runs(hold))
    batches += [recorded[r] for r in sorted(recorded)]
    for rows in batches:
        for row in rows:
            key = _row_key(row)
            if key and key in seen:
                already += 1
                continue
            seen.add(key)
            fresh.append(row)
    folded = bool(write and (fresh or runs))
    if folded:
        _append_rows(main, fresh)
        for path in runs:
            path.unlink()
    out({"verdict": "folded" if folded else "nothing to fold" if not (fresh or runs) else "dry run",
         "ledger": main.relative_to(root).as_posix(), "runs": [p.relative_to(root).as_posix() for p in runs],
         "records": sorted(recorded), "rows": len(fresh), "already": already})


# ── booking a run's rows ─────────────────────────────────────────────────────


def cited_evidence(r, evidence, fallback=None):
    """The receipt's capture and evidence files that exist on disk. The verifier writes them
    relative to the run's evidence directory, so a relative path is resolved there; the
    `fallback` file is cited when none exists."""
    cited = [str(r["capture"])] if r.get("capture") else []
    cited += [str(x) for x in (r.get("evidence") or []) if isinstance(x, str)]
    found = []
    for path in cited:
        p = Path(path)
        if not p.is_absolute() and evidence is not None and not p.exists():
            p = Path(evidence) / path
        if p.exists() and str(p) not in found:
            found.append(str(p))
    if not found and fallback and Path(fallback).exists():
        found.append(str(fallback))
    return found


def _revs_at_tip(contract, wt):
    """Each item's rev as the manifest in the run's own tree carries it at the tip. The
    contract was read at the base commit, and a branch that revised an item's words bumped
    its rev after; a row booked at the base rev reads the revised item as undelivered."""
    revs = {it["item"]: it.get("rev") or 1 for it in contract["items"]}
    if not contract.get("manifest"):
        return revs
    doc, err = _manifest_read(Path(str(contract["manifest"])).stem, Path(wt))
    if err:
        return revs
    for item_id, it in _manifest_ids(doc).items():
        if item_id in revs and it.get("rev"):
            revs[item_id] = it["rev"]
    return revs


def _ledger_rows(j, contract, receipts, wt, tip, venue, slug, evidence=None, served_sha=None):
    """One ledger row per item through `hb ledger receipt` then `hb ledger append` into the run's record;
    a refused row is journaled, never dropped. `served_sha` is the venue
    record's own, never a probe; absent, the row carries none."""
    from hb.runner import hbcall
    refused = []
    n = contract["issue"].lstrip("#")
    if not receipts:
        j.append("ledger", rows=0, refused=[], why="no receipts: the drive was skipped or the stand-in never came up")
        return refused
    revs = _revs_at_tip(contract, wt)
    for r in receipts:
        args = ["ledger", "receipt", "--issue", n, "--item", str(r.get("item")), "--rev", str(revs.get(r.get("item"), 1)),
                "--state", str(r.get("state")), "--sha", r.get("served_sha") or tip, "--slug", slug]
        if r.get("tenant_id"):
            args += ["--tenant-id", str(r["tenant_id"])]
        elif r.get("no_venue"):
            args += ["--no-venue", str(r["no_venue"])]
        if served_sha:
            args += ["--served-sha", str(served_sha)]
        if r.get("substate"):
            args += ["--substate", str(r["substate"])]
        if r.get("ruling"):
            args += ["--ruling", str(r["ruling"])]
        if venue:
            args += ["--venue", str(venue)]
        for k in ("observed", "situation", "plan"):
            if r.get(k):
                val = str(r[k])
                if k == "observed" and r.get("carried"):
                    val = "carried, not re-driven after the repair diff: " + val
                args += [f"--{k}", val]
        for path in cited_evidence(r, evidence):
            args += ["--evidence", path]
        rc, js, text = hbcall.hb(args, cwd=wt, timeout=120)
        if rc != 0:
            refused.append({"item": r.get("item"), "why": (js.get("error") if isinstance(js, dict) else None) or text[-200:]})
    # --issues scopes the append to THIS run's receipts; the rows go into the run's record, published on its evidence branch, never onto the run's code branch
    to = Path(evidence or state_dir() / "runs" / j.run_id / "evidence") / RECORD_LEDGER
    rc, js, text = hbcall.hb(["ledger", "append", "--issues", n, "--run", j.run_id, "--to", str(to)], cwd=wt, timeout=120)
    if rc != 0:
        refused.append({"item": "append", "why": (js.get("error") if isinstance(js, dict) else None) or text[-200:]})
    j.append("ledger", rows=len(receipts) - len([x for x in refused if x["item"] != "append"]), refused=refused)
    return refused
