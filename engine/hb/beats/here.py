"""hb.beats.here - the instruments as verbs a session composes without a contract (ruling 17).

A plain session asked to reverse engineer something and fix it keeps its understanding; it does
not hand a sentence to a fresh builder. It opens a worktree, works there, asks for a review of
its diff against its own ask, runs the gates, and lands. Each verb is one instrument with one
receipt, journaled under one run per worktree so a second call after a crash is idempotent, and
each calls one function (review.review_once, gitops.worktree, landing.land), so there is one
decider per instrument.

    hb worktree open <slug> [--brief <file>]   a worktree off branches.landing, branch here/<slug>;
                                               the list copied into it, its opening lines recorded
    hb worktree open <slug> --contract <file>  the same, its list one line per case of the manifest,
                                               each line's case, rule and kind kept in the journal
    hb review --here "<ask>"           the review readers on this worktree's diff against the ask, one adjudicating
    hb audit --here [--full]           the venue up and one audit seat driving the change (ui); on a
                                       contract, groups walk on parallel venues and an unchanged one is carried
    hb decide "<one line>"             the session's decision under the owner's grant, with the tip it was
                                       made at; the page and the PR body print it
    hb land [--item ID STATE PROOF]    the record and the PR from the receipts collected; with a
         [--changelog LINE]            list, each line's state as measured and every opening line gone dropped;
         [--title TITLE]               what changed for the product's user, under the PR body's Changelog heading;
                                       the PR's title as the session wrote it, sent whole;
         [--found-different LINE]      on a contract, printed in the hand-back when given: what the build found
         [--paid-calls N]              that the sitting had wrong or had not seen, and the run's own call count
    hb amend --why "<line>"            the contract changed by name: the builder's own cases (`by: builder`), never
                                       what the owner signed unless the landing branch already carries it
"""
import hashlib
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

from hb.beats import review as review_seat
from hb.contract import policy
from hb.record.journal import Journal
from hb.record import prbody
from hb.record import steps as run_list
from hb.record.steps import AUDITED_KINDS, list_path
from hb.rig import gitops
from hb.venue import adapter, standin
from hb.rig.common import branch_setting, canon, cfg, invoking_root, out, state_dir

BRANCH_PREFIX = gitops.HERE_BRANCH_PREFIX
run_id_for = gitops.run_id_for
_slug_of = gitops.here_slug
DIR_PREFIX = "here-"
NO_CONTRACT = "no contract supplied; completeness not measured"
LIST_SUPPLIED = "the run's list was supplied; completeness is each step's state at the landing"
CONTRACT_SUPPLIED = "the contract {} was supplied; completeness is each case's state at the landing"
# a ledger row names the tenant it read or why none; a session's receipt reads no venue
NO_TENANT = "the session's receipt read no venue"
CONTRACT_AT_OPEN = "contract-at-open.json"
CLOSING_STATES = ("WORKS", "BROKEN", "UNMEASURED")
DEFAULT_SEAT_TIMEOUT_MIN = policy.SEAT_FUSE_MIN  # the fuse, never the cut


def _here():
    """(worktree, slug, journal) for the worktree the caller stands in, or a refusal."""
    root = invoking_root()
    if not root:
        out({"verdict": "refused", "why": "not inside a git worktree"}, 2)
    slug = _slug_of(root)
    if not slug:
        out({"verdict": "refused", "why": f"{root} is not a worktree hb opened (its branch does not start with {BRANCH_PREFIX}); "
                                          f"run `hb worktree open <slug>` first"}, 2)
    return Path(root), slug, Journal(run_id_for(slug))


def _evidence(j):
    d = state_dir() / "runs" / j.run_id / "evidence"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_steps(path):
    """(the list's steps in order, {each dropped step: why}), or a refusal naming why."""
    p = Path(path)
    if not p.is_file():
        out({"verdict": "refused", "why": f"the list {path} is not a file"}, 2)
    steps, dropped = run_list.parse(p.read_text(encoding="utf-8"))
    if not steps:
        out({"verdict": "refused", "why": f"the list {path} has no step: a step is a line that opens at the margin "
                                          "with its number, `1. <the step>`"}, 2)
    return steps, dropped


def cmd_worktree_open(a):
    slug = re.sub(r"[^a-z0-9-]+", "-", a.slug.lower()).strip("-")
    if not slug:
        out({"verdict": "refused", "why": "the slug is empty after slugifying"}, 2)
    steps = list_steps(a.brief)[0] if a.brief else None
    j = Journal(run_id_for(slug))
    # a run that already took this contract holds it in its worktree; it is not read from the checkout again
    took = (j.fact("contract") or {}).get("slug")
    # the manifest is checked before any tree is made, so a file that cannot run costs nothing
    intake = _intake(a.contract, steps) if a.contract and took != Path(a.contract).stem else None
    c = cfg()
    if not j.fact("harness"):
        j.open_run("here", slug=slug)
    reused = bool(j.fact("worktree"))  # the op is journaled complete: a second open returns the same tree
    if intake and j.fact("opening") is not None and (j.fact("contract") or {}).get("manifest") != intake["manifest"]:
        out({"verdict": "refused", "run_id": j.run_id, "why": "this worktree's list was set at its first open, "
             f"from {(j.fact('contract') or {}).get('manifest') or 'no contract'}; a contract is taken at the first open only"}, 2)
    # a refused open is a failed effect: the next open tries again instead of handing back the refusal
    key = j.fresh_key("worktree", lambda r: isinstance(r, dict) and not r.get("error"))
    tree = gitops.worktree(j, slug, canon(), c, shadow=False, branch_prefix=BRANCH_PREFIX, dir_prefix=DIR_PREFIX,
                           base_ref=getattr(a, "base", None), key=key, prepare=adapter.prepare_worktree)
    if tree.get("error"):
        out({"verdict": "refused", "why": tree["error"], "run_id": j.run_id}, 2)
    reused = reused or bool(tree.get("reused"))
    base_sha = tree["base_sha"]
    if intake and intake.get("studio"):
        base_sha = _studio_start(j, Path(tree["worktree"]), intake["studio"], c, base_sha, getattr(a, "base", None))
    elif took:
        # the start the first open made, the studio's when the contract named one
        base_sha = j.fact("base_sha") or base_sha
    j.phase("worktree", worktree=tree["worktree"], branch=tree["branch"], base_sha=base_sha)
    _note_driver(j, a)
    page = _map_up(c)
    if (steps or intake) and j.fact("opening") is None:
        # written once: after this the worktree's list is the one the session edits
        path = list_path(tree["worktree"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if intake:
            bundle = _carry_bundle(j, canon(), Path(tree["worktree"]), intake)
            path.write_bytes(intake["list"].encode("utf-8"))
            j.record(opening=list_steps(path)[0], cases=intake["cases"], rules=intake["items"], states=intake["states"],
                     rulings=intake["manifest_rulings"],
                     contract={"manifest": intake["manifest"], "slug": intake["slug"],
                               "sha256": intake["manifest_sha256"], "norm_sha256": intake["norm_sha256"],
                               "studio": intake.get("studio"), **bundle})
            # the contract as the run took it, which an amendment is read against and the record keeps
            (_evidence(j) / CONTRACT_AT_OPEN).write_text(intake["opened_text"], encoding="utf-8")
        else:
            shutil.copyfile(a.brief, path)
            j.record(opening=steps)
    venue = None if getattr(a, "no_venue", False) else build_venue(j, slug, Path(tree["worktree"]), getattr(a, "stand_in", False))
    case_of = {c_["words"]: c_["case"] for c_ in j.fact("cases") or []}
    out({"verdict": "open", "run_id": j.run_id, "worktree": tree["worktree"], "branch": tree["branch"],
         "base_sha": base_sha, "reused": reused, "venue": venue,
         "list": str(list_path(tree["worktree"])) if j.fact("opening") is not None else None,
         "contract": (j.fact("contract") or {}).get("manifest"),
         "carried": (j.fact("contract") or {}).get("carried") or [],
         # a case whose rule cites one of these reads UNMEASURED at the audit until the picture is committed
         "pictures_missing": (j.fact("contract") or {}).get("pictures_missing") or [],
         "page": page,
         "steps": [f"{case_of.get(s_) or f'B{n}'}: {s_}" for n, s_ in enumerate(j.fact("opening") or [], 1)],
         "next": f"work in {tree['worktree']}; then `hb review --here \"<your ask>\"`, `hb run-gate`, `hb land`"}, 0)


# the variables a host sets in a session's shell that name the thread and the session driving it
THREAD_ENV = ("HB_THREAD_ID", "T3CODE_THREAD_ID")
SESSION_ENV = ("HB_SESSION_ID", "CLAUDE_CODE_SESSION_ID")


def _map_up(c):
    """The product on the machine's map and the map answering, so a run is watched from its first minute with
    nobody starting anything. `page.autostart: false` in the product's config opens runs with no page."""
    from hb.record import pagehost
    if (c.get("page") or {}).get("autostart") is False:
        return None
    pagehost.note_product(canon())
    try:
        return pagehost.ensure_running().get("page")
    except OSError:
        return None


def _note_driver(j, a):
    """The host thread and session driving the run, and the issues it was opened for, kept so the page
    leads the owner to the thread and the closeout closes the issues. The last verb's thread is the one
    kept; an issue is added, never taken off."""
    import os
    facts = {}
    for key, names in (("thread", THREAD_ENV), ("session", SESSION_ENV)):
        now = next((os.environ[n] for n in names if os.environ.get(n)), None)
        if now and now != j.fact(key):
            facts[key] = now
    # every engine the run's verbs ran on, in order: one engine is the rule, and a second is said, never hidden
    from hb.rig import versions
    engines = list(j.fact("engines") or [j.fact("harness")])
    if versions.harness_version() != engines[-1]:
        facts["engines"] = engines + [versions.harness_version()]
    kept = list(j.fact("issues") or [])
    issues = list(dict.fromkeys(kept + [str(n).lstrip("#") for n in getattr(a, "issue", None) or [] if str(n).lstrip("#").isdigit()]))
    if issues != kept:
        facts["issues"] = issues
    if facts:
        j.record(**facts)


def _intake(manifest, brief_steps):
    """The manifest a run takes as its contract, checked by the contract checker, with its list text and
    one structured record per case; or a refusal. The list's text never carries an id: a line is matched
    to its case by its words, so reordering the list moves no case (factory-takes-a-contract plan, piece 1)."""
    from hb.contract import contract as resolver, rules
    slug = Path(manifest).stem
    where = rules.path_for(slug, canon())
    if Path(manifest).resolve() != where.resolve():
        out({"verdict": "refused", "why": f"a contract is read at {where}, where the ledger joins its rows; "
                                          f"{manifest} is not that file"}, 2)
    from hb.contract import battery
    golden = battery.golden_path(canon(), cfg())
    watched = [str(where)] + ([str(golden.parent)] if golden else [])
    _, dirty, _ = gitops.git(canon(), "status", "--porcelain", "--", *watched)
    # a committed file edited in place is what a contract must never be read from; a draft never committed is the
    # sitting's own, and the run carries it as the file it read
    edited = [line for line in (dirty or "").splitlines() if line.strip() and not line.startswith("??")]
    if edited:
        out({"verdict": "refused", "why": "a contract is read as it is committed; the checkout carries uncommitted "
                                          "edits to it or to the golden cases it cites: " + "; ".join(edited[:6]),
             "next": "a manifest that does not sign is the sitting's to fix and sign; open with no contract meanwhile, "
                     "or take it as committed and change it in the worktree through `hb amend --why`"}, 2)
    found = resolver.whole(slug, canon())
    if found["problems"]:
        out({"verdict": "refused", "why": f"{manifest} cannot run; the sitting fixes the file",
             "problems": found["problems"]}, 2)
    cases = _cases_of(found["items"])
    lines = [f"# The contract {slug}: one line per case. The journal keeps which case each line is; close a case "
             "by its id at the landing, and drop one with `dropped: <case id>; <why>`.", ""]
    lines += [f"{n}. {c_['words']}" for n, c_ in enumerate(cases, 1)]
    lines += [f"{n}. {s_}" for n, s_ in enumerate(brief_steps or [], len(cases) + 1)]
    text = where.read_text(encoding="utf-8").replace("\r\n", "\n")
    return dict(found, slug=slug, cases=cases, list="\n".join(lines) + "\n", opened_text=text,
                norm_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())


def _carry_bundle(j, root, wt, intake):
    """The contract and the pictures its rules cite, taken from the checkout the sitting wrote them in into the
    run's worktree and committed there, so the bundle rides the run's own PR and no second PR carries it. A file
    the worktree already holds stays as it is. A draft the checkout never committed leaves it once the worktree's
    commit holds it, so the landing branch's copy later meets no file in its way. Returns {carried,
    pictures_missing}: the paths committed, and the pictures cited that are in neither tree."""
    rels = [Path(intake["manifest"]).resolve().relative_to(Path(root).resolve()).as_posix()] + list(intake.get("mocks") or [])
    carried, missing = [], []
    for rel in dict.fromkeys(rels):
        src, dst = Path(root) / rel, Path(wt) / rel
        if dst.is_file():
            continue
        if not src.is_file():
            missing.append(rel)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        carried.append(rel)
    if carried:
        gitops.git(wt, "add", "--", *carried)
        rc, _, e = gitops.git(wt, "-c", "user.name=hb", "-c", "user.email=hb@local", "commit", "-q", "-m",
                              f"docs(contract): the signed contract {intake['slug']} and its pictures", "--", *carried)
        if rc != 0:
            out({"verdict": "refused", "run_id": j.run_id, "why": f"the contract could not be committed in {wt}: {(e or '').strip()[:300]}"}, 2)
        for rel in carried:
            if gitops.git(root, "status", "--porcelain", "--", rel)[1].startswith("??"):
                (Path(root) / rel).unlink()
    return {"carried": carried, "pictures_missing": missing}


def _cases_of(rules_):
    """One record per case of the rules: its id, rule, kind, who wrote it and its words on the list; or a
    refusal when two cases read the same words, since the list could not tell them apart."""
    cases = [{"case": case["id"], "rule": rule["item"], "kind": case.get("kind") or rule["proof"], "by": case.get("by"),
              "words": " ".join(f"when {case['when']}, then {case['then']}".replace("**", "").split())}
             for rule in rules_ for case in rule["cases"]]
    twins = sorted({c_["case"] for c_ in cases if sum(1 for o in cases if o["words"] == c_["words"]) > 1})
    if twins:
        out({"verdict": "refused", "why": f"cases {', '.join(twins)} read the same words, so the list cannot tell "
                                          "them apart; word them apart"}, 2)
    return cases


def _studio_start(j, wt, studio, c, base_sha, base_ref):
    """The tree moved onto the manifest's frozen studio commit by the one studio start, which refuses a tree
    whose commits moved past its base; a tree with uncommitted work is refused too, never reset
    (factory-takes-a-contract plan, piece 2)."""
    _, dirty, _ = gitops.git(wt, "status", "--porcelain", "--untracked-files=no")
    if (dirty or "").strip():
        out({"verdict": "refused", "run_id": j.run_id, "why": f"{wt} carries uncommitted work, and starting it "
                                                               "from the studio would reset it; commit or set it aside first"}, 2)
    default = branch_setting(c, "landing")
    key = j.fresh_key("studio-base", lambda r: isinstance(r, dict) and not r.get("error"))
    moved = gitops.start_from_studio(j, wt, studio, base_ref or f"origin/{default}", default, base_sha, key=key)
    if moved.get("error"):
        out({"verdict": "refused", "run_id": j.run_id, "why": moved["error"], "conflict": moved.get("conflict")}, 2)
    return moved["base_sha"]


def untracked(wt):
    """The untracked files git does not ignore, so a receipt can name what a seat wrote into the tree."""
    _, text, _ = gitops.git(wt, "status", "--porcelain", "--untracked-files=all")
    return {line[3:].strip() for line in (text or "").splitlines() if line.startswith("?? ")}


def _left_behind(receipt, wt, before):
    left = sorted(untracked(wt) - before)
    if left:
        receipt["left_in_worktree"] = left[:40]
        receipt["left_why"] = ("files that appeared in the worktree while the seat ran and git does not ignore: a seat's "
                               "scratch, or yours; leave a seat's out of every commit (delete it, or ignore its folder)")
    return receipt


def cmd_review_here(a):
    wt, slug, j = _here()
    before = untracked(wt)
    base_sha = j.fact("base_sha") or ""
    if not base_sha:
        out({"verdict": "refused", "why": "this worktree's run records no base_sha; open it with `hb worktree open`"}, 2)
    tip = gitops.head_of(wt)
    rc, dirty, _ = gitops.git(wt, "status", "--porcelain")
    # the reviewer reads the ask as the goal and the list's steps (or the ask) as the items
    contract = _contract(j, slug, a.ask, wt)
    evidence = _evidence(j)
    _note_driver(j, a)
    last = next((e for e in reversed(j.events()) if e.get("kind") == "read"), None)
    kept = evidence / "review-here.json"
    if last and last.get("tip") == tip and not (dirty or "").strip() and kept.exists():
        stands = json.loads(kept.read_text(encoding="utf-8"))
        if stands.get("tip") == tip and stands.get("verdict") == "ok" and stands.get("ask") == a.ask:
            # a second read of the same tree against the same ask measures nothing new
            out(dict(stands, verdict="stands", why=f"the review read this tip ({tip[:9]}) against this ask and nothing "
                                                   "moved since; its receipt stands"), 0)
    # a re-read grades what moved since the last read: a finding below P1 quoted outside it rides the record
    moved = moved_since(wt, last.get("tip")) if last else None
    scope = None
    if moved is not None:
        scope = set(moved) | {ln[3:].strip().strip('"') for ln in (dirty or "").splitlines() if ln[3:].strip()}
    seat_kw = dict(runtime=a.runtime, timeout_min=a.seat_timeout_min, shadow=True, evidence=evidence,
                   rate_limit_wait_min=a.rate_limit_wait_min)
    extra = {"What you are reviewing": f"the diff {base_sha[:9]}..{tip[:9]} in your working directory"
                                       + (", plus uncommitted changes" if (dirty or "").strip() else ""),
             "No contract": NO_CONTRACT + "; grade the ask and the standards floor only"}
    if contract.get("listed"):
        del extra["No contract"]
        extra["The list"] = LIST_SUPPLIED + "; grade the ask, every listed step and the standards floor"
        extra["The run's list"] = ("each contract item is a step of the run's list; a step with no evidence in "
                                   "the diff is a finding that names its id")
    if contract.get("manifest"):
        extra.update(_review_contract_facts(j, contract))
    stops = []
    try:
        review, fix = review_seat.review_once(j, contract, {}, wt, base_sha, seat_kw, extra, stops, scope=scope or None)
    except ValueError as ex:
        out({"verdict": "refused", "run_id": j.run_id, "why": str(ex), "next": "fix the `review` block of the product config"}, 2)
    report = (review.get("report") or {}) if review.get("result") == "ok" else {}
    # the ask becomes a fact of the run, so audit and land default to it
    j.phase("review-here", ask=a.ask, tip=tip)
    riding = review_seat.riding(j)
    receipt = {"verdict": review.get("result"), "run_id": j.run_id, "ask": a.ask, "base_sha": base_sha, "tip": tip,
               "uncommitted": bool((dirty or "").strip()), "contract": _contract_line(contract),
               "findings": report.get("findings") or [], "to_fix": [f.get("id") for f in fix],
               # these print in the PR for the owner and hold nothing: fixing one moves the tip and asks for another read
               "riding": [f.get("id") for f in report.get("findings") or [] if str(f.get("id")) in riding],
               "goal_verdict": report.get("goal_verdict"), "stops": stops, "seat": review.get("seat"),
               "readers": review.get("readers")}
    if contract.get("manifest"):
        receipt["named"] = _findings_named(contract, receipt["findings"])
        # the contract as the reader saw it, uncommitted edits included, so the landing knows the cases it read
        receipt["contract_sha256"] = _contract_sha(j, wt)
    receipt = _left_behind(receipt, wt, before)
    (evidence / "review-here.json").write_text(json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8")
    out(receipt, 0 if review.get("result") == "ok" else 2)


def _contract(j, slug, ask, wt):
    """The contract a session's ask stands for: the ask is the goal; the items are the list's steps as
    the file reads now, or the ask itself when the run was opened with no list. A run opened on a
    manifest names each line that reads as one of its cases by the case's id, and carries the rules."""
    if j.fact("opening") is not None:
        steps, dropped = list_steps(list_path(wt))
        listed = {"issue": slug, "goal": ask, "body": ask, "listed": True, "dropped": dropped,
                  "items": run_list.items(steps, j.fact("cases"))}
        held = j.fact("contract")
        if held:
            listed.update(manifest=held["manifest"], contract_slug=held["slug"], rules=j.fact("rules") or [],
                          states=j.fact("states") or [], rulings=j.fact("rulings") or [], studio=held.get("studio"))
        return listed
    return {"issue": slug, "goal": ask, "body": ask, "items": [{"item": "ASK", "kind": "code", "text": ask, "then": ask}]}


def _review_contract_facts(j, contract):
    """The manifest as the reviewer's contract beside the ask: its rules as signed, and the list's edits in
    view, so a dropped or reworded case is graded too (factory-takes-a-contract plan, piece 5)."""
    opening = set(j.fact("opening") or [])
    return {"The contract": CONTRACT_SUPPLIED.format(contract["manifest"]) + "; the ask is the goal, and each rule below "
                            "is what the owner signed: grade the diff against each rule's words and every case under it",
            "Rules, as signed": [{k: r.get(k) for k in ("item", "then", "wall", "proof", "states", "cases", "crop", "doors",
                                                        "golden", "pass_rate")} for r in contract["rules"]],
            "The rulings": contract.get("rulings") or [],
            "The coverage": ("each case's `by` says who wrote it: `owner` a must-pass example the owner signed, `builder` "
                             "the builder's own coverage, none a case signed before the field; a `wall` is a rule held by a "
                             "check in code"),
            "The run's list": ("a line that reads as a case carries the case's id as its item and its rule's id as `rule`; "
                               "a line the session added is B<n>. A case or rule with no evidence in the diff, or a change "
                               "that alters what a rule says, is a finding whose title names the rule id and the case id"),
            "The list's edits": {"added": [it["text"] for it in contract["items"] if it["text"] not in opening],
                                 "gone from the opening list": sorted(_opening_gone(j, contract)),
                                 "dropped, with why": contract["dropped"]}}


def _findings_named(contract, findings):
    """{finding id: the rule and case ids its words name}, and the findings that name none, so a finding the
    contract cannot hold is seen rather than assumed tied to it."""
    ids = {r["item"] for r in contract["rules"]} | {c_["id"] for r in contract["rules"] for c_ in r.get("cases") or []}
    named = {}
    for f in findings:
        text = " ".join(str(f.get(k) or "") for k in ("title", "summary", "rule"))
        named[str(f.get("id"))] = sorted(i for i in ids if re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", text))
    return {"by_finding": named, "none": sorted(k for k, v in named.items() if not v)}


def _contract_line(contract):
    """What the run was measured against, in the words the receipts and the record carry."""
    if contract.get("manifest"):
        return CONTRACT_SUPPLIED.format(contract["manifest"])
    return LIST_SUPPLIED if contract.get("listed") else NO_CONTRACT


def _opening_gone(j, contract):
    """{opening line: the names a `dropped:` line may give it} for every opening line no longer on the list:
    its opening id, its words, and the case id it stands for."""
    on_list = {it["text"] for it in contract["items"]}
    case_of = {c_["words"]: c_["case"] for c_ in j.fact("cases") or []}
    return {s_: {f"B{n}", s_} | ({case_of[s_]} if s_ in case_of else set())
            for n, s_ in enumerate(j.fact("opening") or [], 1) if s_ not in on_list}


def _audit_close(item, row, evidence):
    """The audit's row for a case as its close: the audit's receipt copied into the record like a session's,
    and the audit's substate and what it saw kept for the ledger. (row, None) or (None, why it cannot close)."""
    from hb.record.ledger import _ledger_state_check
    closed, why = _closed_row(item, str(row.get("state")), str(row.get("receipt_path") or ""), evidence)
    if why:
        return None, f"{item}: the audit's row cannot close it: {why}"
    kept = {k: row[k] for k in ("observed", "situation", "tenant_id", "no_venue", "battery", "walked_at", "carried_from")
            if row.get(k)}
    if not kept.get("tenant_id"):
        kept.setdefault("no_venue", "the audit's venue named no tenant")
    if not _ledger_state_check(closed["state"], row.get("substate")):
        kept["substate"] = row.get("substate")
    return dict(closed, **kept), None


def _receipt_before_tip(item, proof, wt):
    """Why a receipt written before the branch's last code commit cannot close a step at the tip, or None: a close
    is stamped with the tip, so its receipt must be newer than the code it vouches for."""
    rc, when, _ = gitops.git(wt, "log", "-1", "--format=%ct")
    if rc != 0 or not when.strip():
        return None
    written = Path(proof).stat().st_mtime if Path(proof).exists() else None
    if written is not None and written < int(when.strip()):
        return (f"{item}: the receipt {Path(proof).name} was written before the branch's last code commit, so it "
                "measured older code; measure again at the tip and close with the new receipt")
    return None


def _closed_row(item, state, proof, evidence):
    """One `--item ID STATE PROOF` as a receipt row, or the reason it cannot close the item. WORKS and
    BROKEN cite a receipt that exists and is not empty; UNMEASURED cites one, or a disposition
    `<why>; <who decides>` with both halves written."""
    from hb.record.ledger import _ledger_state_check, resolve_evidence
    state = state.upper()
    if state not in CLOSING_STATES:
        return None, f"{item}: state {state!r} is not one of {CLOSING_STATES}"
    substate = {"BROKEN": "failed", "UNMEASURED": "not-driven"}.get(state)
    bad = _ledger_state_check(state, substate)
    if bad:
        return None, f"{item}: {bad}"
    closed = {"item": item, "state": state, "substate": substate, "situation": "closed by the session at the landing"}
    resolved, missing = resolve_evidence([proof], evidence)
    if resolved and not (Path(resolved[0]).is_file() and Path(resolved[0]).stat().st_size):
        return None, f"{item}: the receipt {proof} is empty or not a file; a receipt carries what was measured"
    if resolved:
        # the record publishes the evidence folder, so a copy there is a receipt a reader of the PR can open
        rel = f"receipts/{item}-{Path(resolved[0]).name}"
        copy = Path(evidence) / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(resolved[0], copy)
        return dict(closed, observed=f"receipt {rel}", receipt=rel, evidence=[str(copy)]), None
    why, _, who = proof.partition(";")
    if state == "UNMEASURED" and why.strip() and who.strip():
        return dict(closed, observed=f"disposition: {proof.strip()}", evidence=[]), None
    if state == "UNMEASURED":
        return None, (f"{item}: a bare UNMEASURED does not close a listed step; cite a receipt that exists or a "
                      f"disposition `<why>; <who decides>` (no file at {missing[0]})")
    return None, f"{item}: a {state} row cites a receipt that exists; none at {missing[0]}"


def _seat_kw(a, evidence):
    return dict(runtime=a.runtime, timeout_min=a.seat_timeout_min, shadow=True, evidence=evidence,
                rate_limit_wait_min=a.rate_limit_wait_min)


def cmd_audit_here(a):
    """The venue up through the venue block and one audit seat driving the change; rows in the receipt."""
    wt, slug, j = _here()
    base_sha = j.fact("base_sha") or ""
    evidence = _evidence(j)
    ask = a.ask or j.fact("ask") or "the change in this worktree"
    contract = _contract(j, slug, ask, wt)
    # the tip the audit walks, stamped before the walk, so a commit made while it ran is never read as audited
    walked, before = gitops.head_of(wt), untracked(wt)
    if contract.get("manifest"):
        from hb.beats import case_audit
        receipt = dict(case_audit.run(j, a, wt, slug, base_sha, ask, contract, evidence, _seat_kw(a, evidence)),
                       run_id=j.run_id, ask=ask, tip=walked, contract=_contract_line(contract))
        by_builder = {c_["case"] for c_ in j.fact("cases") or [] if c_.get("by") == "builder"}
        receipt["builder_cases"] = [r["item"] for r in receipt["rows"] if r["item"] in by_builder]
        left = sum(1 for it in contract["items"] if it.get("rule") and it["kind"] not in AUDITED_KINDS)
        receipt["not_covered"] = [f"{r['item']}: {r.get('observed')}" for r in receipt["rows"] if r.get("state") == "UNMEASURED"] + (
            [f"{left} test or measure cases: the audit drives eyes and model cases, and the session's receipts close these"]
            if left else [])
        receipt = _left_behind(receipt, wt, before)
        (evidence / "audit-here.json").write_text(json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8")
        out(receipt, 0 if receipt["verdict"] in ("ok", "nothing-to-audit") else 2)
    if not adapter.offers("ui"):
        receipt = {"verdict": "not-offered", "run_id": j.run_id, "why": adapter.not_offered("ui"), "rows": []}
        (evidence / "audit-here.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
        out(receipt, 0)
    from hb.beats import case_audit
    receipt = dict(case_audit.run_plain(j, a, wt, slug, ask, contract, evidence, _seat_kw(a, evidence), base_sha),
                   run_id=j.run_id, ask=ask, tip=walked, contract=_contract_line(contract))
    receipt = _left_behind(receipt, wt, before)
    (evidence / "audit-here.json").write_text(json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8")
    out(receipt, 0 if receipt["verdict"] == "ok" else 2)


def _catalog_ids(text):
    try:
        doc = json.loads(text)
    except ValueError:
        return {}
    return {s["id"]: s for s in (doc.get("states") if isinstance(doc, dict) else None) or []
            if isinstance(s, dict) and s.get("id")}


def _catalog_rel(wt):
    """The states catalog's path inside the tree, or None when the venue offers no states."""
    p = adapter.block().get("states")
    if not p or not adapter.offers("states"):
        return None
    path = Path(p)
    if path.is_absolute():
        try:
            path = path.relative_to(canon())
        except ValueError:
            return None
    return path.as_posix()


def cmd_state(a):
    """A state of the catalog built on the build's own venue and asked whether it holds, then undone unless kept:
    the receipt a step that adds a state closes with, because a state no venue ever built is a door nobody walked."""
    wt, slug, j = _here()
    if not adapter.offers("states"):
        out({"verdict": "not-offered", "run_id": j.run_id, "why": adapter.not_offered("states")}, 0)
    if not j.fact("build_venue"):
        out({"verdict": "refused", "run_id": j.run_id, "why": "this run has no venue of its own; it was opened with "
                                                             "--no-venue or its venue did not stand"}, 2)
    rel = _catalog_rel(wt)
    entry = _catalog_ids((Path(wt) / rel).read_text(encoding="utf-8")).get(a.state) if rel and (Path(wt) / rel).exists() else None
    if entry is None:
        out({"verdict": "refused", "run_id": j.run_id, "why": f"state {a.state} is not in this worktree's states catalog"}, 2)
    name = str(standin.venue_facts(standin.venue_up(j, slug, wt, stand_in=bool(j.fact("build_stand_in")),
                                                    key="venue-up-build")).get("name") or "")
    built, tail = adapter.state("build", a.state, name, tree=wt)
    held, why = False, (None if built else tail)
    if built and entry.get("check"):
        held, check_tail = adapter.state("check", a.state, name, tree=wt)
        why = None if held else check_tail
    elif built:
        # a build that exited 0 says it ran, never that the state holds (no-predicate)
        why = "no-predicate: the catalog gives this state no `check`, so nothing asks whether it holds; add its check"
    undone = None if a.keep else adapter.state("undo", a.state, name, tree=wt)[0]
    row = {"state": a.state, "built": built, "held": held, "why": why, "undone": undone, "at": gitops.head_of(wt),
           "predicate": bool(entry.get("check"))}
    j.record(state_walks=list(j.fact("state_walks") or []) + [row])
    receipt = _evidence(j) / f"state-{re.sub(r'[^A-Za-z0-9_.-]+', '-', a.state)}.json"
    receipt.write_text(json.dumps(row, indent=1), encoding="utf-8")
    out(dict(row, verdict="holds" if held else "does-not-hold", run_id=j.run_id, receipt=str(receipt)), 0 if held else 2)


def _unbuilt_states(j, wt, base_sha):
    """A gap for every state this branch added to the catalog that no `hb state` built and found holding."""
    rel = _catalog_rel(wt)
    if not rel or not (Path(wt) / rel).exists():
        return []
    rc, before, _ = gitops.git(wt, "show", f"{base_sha}:{rel}")
    old = _catalog_ids(before) if rc == 0 else {}
    # A state the landing branch already holds came in by a merge of it, so it is not this branch's to build.
    rc, landed, _ = gitops.git(wt, "show", f"{_landing_ref()}:{rel}")
    old = {**old, **(_catalog_ids(landed) if rc == 0 else {})}
    held = {w["state"] for w in j.fact("state_walks") or [] if w.get("held")}
    return [f"state {sid} is new in {rel} and no venue built it and found it holding; `hb state {sid}` does"
            for sid, entry in _catalog_ids((Path(wt) / rel).read_text(encoding="utf-8")).items()
            if sid not in old and sid not in held and entry.get("external") is not True]


WHERE_HOURS = 48  # a run untouched for longer is not the one a compacted session was working on


def _unread(v, review):
    """How much of the branch no reviewer has read, as a fact for the session to weigh: the diff from the last
    read (or the base) to the tip, and how long ago that read was."""
    import datetime as dt
    wt, since = v.get("worktree"), review.get("tip") or v.get("base_sha")
    if not wt or not Path(wt).is_dir() or not since:
        return "unknown (no worktree or base to diff)"
    rc, stat, _ = gitops.git(Path(wt), "diff", "--shortstat", f"{since}..HEAD")
    shown = (stat or "").strip() if rc == 0 else "unknown"
    ago = ""
    receipt = state_dir() / "runs" / v["id"] / "evidence" / "review-here.json"
    if review.get("tip") and receipt.exists():
        hours = (dt.datetime.now().timestamp() - receipt.stat().st_mtime) / 3600
        ago = f", the last read {hours:.1f} hours ago"
    return (shown or "nothing") + (ago if review.get("tip") else ", and no review has read this branch")


def where_lines(hours=WHERE_HOURS):
    """Every factory run not closed out and touched within `hours`, as the lines a session reads to pick up where
    it was: the list with each step's state, the decisions, the review's open findings, the audit, the landing,
    and the next verb. The page and the PR body read the same record."""
    import datetime as dt
    from hb.record import view
    now = dt.datetime.now(dt.timezone.utc)
    lines = []
    for row in view.home()["live"]:
        try:
            age = now - dt.datetime.fromisoformat(str(row["last"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if age.total_seconds() > hours * 3600:
            continue
        v = view.run(row["id"])
        steps = v.get("steps") or []
        lines += [f"## {v['id']}: {v.get('slug')}", f"- worktree {v.get('worktree')}, branch {v.get('branch')}, "
                  f"tip {str(v.get('tip') or '')[:9]}; {v.get('closed')} of {v.get('total')} steps closed"]
        open_steps = [s_ for s_ in steps if not s_.get("state") or s_.get("open")]
        lines += [f"- open: {s_['item']} {s_['text'][:110]}" for s_ in open_steps[:8]]
        if len(open_steps) > 8:
            lines.append(f"- and {len(open_steps) - 8} more open steps in the list")
        lines += [f"- decided: {d}" for d in (v.get("decisions") or [])[-6:]]
        lines += [f"- measures: {m}" for m in v.get("measures") or []]
        review = v.get("review") or {}
        unfixed = [f for f in review.get("findings") or [] if f.get("status") not in view.CLOSED_FINDING]
        lines.append(f"- unread by any reviewer: {_unread(v, review)}")
        if review:
            lines.append(f"- review: last read at {str(review.get('tip') or '')[:9]}, goal {review.get('goal_verdict')}, "
                         f"{len(unfixed)} findings not fixed")
            lines += [f"  - {f['id']} ({f.get('severity')}): {f['line'][:120]}" for f in unfixed[:6]]
        audit = v.get("audit") or {}
        if audit:
            lines.append(f"- audit: {audit.get('verdict')} at {str(audit.get('tip') or '')[:9]}")
        landing = v.get("landing") or {}
        if landing.get("pr") or (landing.get("finish") or {}).get("state"):
            lines.append(f"- landing: {(landing.get('finish') or {}).get('state')}, PR {landing.get('pr') or 'none'}")
            gates = v.get("gates") or {}
            lines += [f"- CI at {str(gates.get('tip') or '')[:9]}: {g}" for g in gates.get("lines") or []]
        lines += [f"- needs the owner's ruling: {s_}" for s_ in v.get("stops") or []]
        if len(v.get("engines") or []) > 1:
            lines.append("- engine: the run's verbs ran on more than one engine, in this order: " + ", ".join(map(str, v["engines"])))
        lines += [f"- running since {r_.get('since')}: {r_.get('what')}" for r_ in v.get("running") or []]
        lines += [f"- stage: {v.get('stage')}; waiting on: {v.get('waiting') or 'nothing'}",
                  f"- next: {v.get('next') or 'nothing: the run is finished'}", ""]
    if lines:
        lines = ["# Factory runs open in this checkout", "",
                 "The record below is the run's truth; a summary written at a compaction is not. Read the list in "
                 "the worktree before you go on.", ""] + lines
    return lines


def cmd_where(a):
    """The open factory runs as text. With --hook it prints nothing at all where there is no product or no run,
    because a session start in any folder runs it."""
    import contextlib
    import io
    try:
        # a refusal printed on the way (no repo, no product) is held back, and a hook says nothing at all
        with contextlib.redirect_stdout(io.StringIO()) if a.hook else contextlib.nullcontext():
            lines = where_lines()
    except BaseException:  # a hook in a folder with no product, or a run folder it cannot read: say nothing
        if a.hook:
            raise SystemExit(0)
        raise
    if lines:
        print("\n".join(lines))
    elif not a.hook:
        print("No factory run is open in this checkout.")
    raise SystemExit(0)


def cmd_decide(a):
    """A question the session could have asked the owner, decided and kept: one line with the tip it was made
    at, journaled as the run's `decisions` fact, which the page, the record and the PR body print."""
    wt, _slug, j = _here()
    line = " ".join(str(a.line or "").split())
    if not line:
        out({"verdict": "refused", "why": "a decision is one line of words; this one is empty"}, 2)
    decisions = list(j.fact("decisions") or [])
    # a call repeated after a crash keeps the line once
    if line not in [d.get("text") for d in decisions]:
        decisions.append(dict({"text": line, "tip": gitops.head_of(wt)}, **({"kind": "pin"} if getattr(a, "pin", False) else {})))
        j.record(decisions=decisions)
    out({"verdict": "decided", "run_id": j.run_id, "decisions": decisions}, 0)


def _norm_sha(path):
    return hashlib.sha256(Path(path).read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _brief(value):
    text = json.dumps(value, ensure_ascii=False)
    if isinstance(value, list) and len(text) > 60:
        return f"{len(value)} entries"
    return text if len(text) <= 60 else text[:57] + "..."


def _contract_changes(before, after):
    """(one line per change from the contract as the run took it, the case ids that are new): a field changed, a
    rule or a case gone, a case reworded. A new case is the sitting's to sign, so the caller refuses it."""
    def by_id(doc):
        return {r.get("id"): r for r in doc.get("rules") or [] if isinstance(r, dict)}
    old_rules, new_rules = by_id(before), by_id(after)
    changes = [f"{rid}: removed" for rid in old_rules if rid not in new_rules]
    added = [str(c_.get("id")) for rid, r in new_rules.items() if rid not in old_rules for c_ in r.get("cases") or []]
    for rid, old in old_rules.items():
        new = new_rules.get(rid)
        if new is None:
            continue
        for key in sorted(set(old) | set(new)):
            if key != "cases" and old.get(key) != new.get(key):
                changes.append(f"{rid}: {key} {_brief(old.get(key))} to {_brief(new.get(key))}")
        was = {c_.get("id"): c_ for c_ in old.get("cases") or []}
        now = {c_.get("id"): c_ for c_ in new.get("cases") or []}
        added += [str(cid) for cid in now if cid not in was]
        changes += [f"{rid}: case {cid} removed" for cid in was if cid not in now]
        changes += [f"{rid}: case {cid} reworded" for cid in was if cid in now and was[cid] != now[cid]]
    changes += [f"{key} changed" for key in sorted(set(before) | set(after))
                if key != "rules" and not key.startswith("_") and before.get(key) != after.get(key)]
    return changes, added


def cmd_amend(a):
    """A change to the contract the run took, named and kept: re-checked as signable on the worktree, read against
    the contract as it was taken, and printed in the PR body, because a contract the session edits silently is no
    longer the one the owner signed. The builder's coverage moves freely; what a sitting signed (rules.signed) moves
    only to match the landing branch, where a sitting's amendment lands."""
    from hb.contract import contract as resolver, rules
    wt, _slug, j = _here()
    took = j.fact("contract") or {}
    if not took.get("slug"):
        out({"verdict": "refused", "run_id": j.run_id, "why": "this run took no contract; there is nothing to amend"}, 2)
    why = " ".join(str(a.why or "").split())
    if not why:
        out({"verdict": "refused", "run_id": j.run_id, "why": "an amendment says why in one line (`--why`)"}, 2)
    opened = _evidence(j) / CONTRACT_AT_OPEN
    if not opened.exists():
        out({"verdict": "refused", "run_id": j.run_id, "why": "this run kept no copy of the contract as it took it, "
                                                             "so a change cannot be read against it"}, 2)
    found = resolver.whole(took["slug"], wt)
    if found["problems"]:
        out({"verdict": "refused", "run_id": j.run_id, "why": "the amended contract does not sign",
             "problems": found["problems"]}, 2)
    path = rules.path_for(took["slug"], wt)
    before, after = json.loads(opened.read_text(encoding="utf-8")), json.loads(path.read_text(encoding="utf-8"))
    moved = _signed_moves(before, after)
    ruled = " ".join(str(getattr(a, "ruled", None) or "").split())
    if moved and not ruled and _signed_moves(_on_landing(wt, path) or before, after):
        out({"verdict": "refused", "run_id": j.run_id, "why": f"the change moves what the owner signed ({', '.join(moved)}): "
             "the rulings, the paid-call budget, a rule's words or wall, or a case not by the builder",
             "next": "put the question to the owner with `hb decide`. Once the owner has ruled it, `hb amend --why \"<line>\" "
                     "--ruled \"<the owner's words, and where they said them>\"` takes the change with the ruling; the PR "
                     "prints both and the merge is theirs. Your own coverage is a case `by: builder`"}, 2)
    changes, added = _contract_changes(before, after)
    changes += [f"case {cid} added by the builder" for cid in added]
    # the rules, states and cases the run walks are the file's as it signs now, so the audit, the review and the list
    # read the words an amendment wrote, an amendment recorded before this refresh existed included
    cases = _cases_of(found["items"])
    _sync_list(wt, j, cases)
    j.record(rules=found["items"], states=found["states"], cases=cases)
    amended = list(j.fact("amendments") or [])
    sha = _norm_sha(path)
    if not changes or (amended and amended[-1]["sha256"] == sha):
        out({"verdict": "unchanged", "run_id": j.run_id, "amendments": amended}, 0)
    amended.append({"why": why, "at": gitops.head_of(wt), "sha256": sha, "changes": changes,
                    **({"ruled": ruled, "signed": moved} if ruled and moved else {})})
    j.record(amendments=amended)
    out({"verdict": "amended", "run_id": j.run_id, "changes": changes,
         "next": "the PR body prints this amendment for the owner; commit the file with the work"}, 0)


def _signed_moves(before, after):
    """The names of what a sitting signed that differ between two readings of the file. A rule's proof moved to
    `test` is no move: a test is the strongest proof, so tightening one is the builder's to do. A state added to a
    rule is no move either: it is setup a case of the builder's needs, and every state signed is still held."""
    from hb.contract.rules import signed
    b, a = signed(before), signed(after)

    def moved(rid):
        old, new = b["rules"].get(rid), a["rules"].get(rid)
        if old and new and new["proof"] == "test":
            old, new = dict(old, proof=None), dict(new, proof=None)
        if old and new and set(old["states"]) <= set(new["states"]):
            old, new = dict(old, states=None), dict(new, states=None)
        return old != new
    return [k for k in ("rulings", "paid_calls") if b[k] != a[k]] + sorted(
        str(rid) for rid in set(b["rules"]) | set(a["rules"]) if moved(rid))


def _contract_sha(j, wt):
    """The contract file as it reads in the worktree now, or None on a run that took none."""
    from hb.contract import rules
    slug = (j.fact("contract") or {}).get("slug")
    path = rules.path_for(slug, wt) if slug else None
    return _norm_sha(path) if path and path.exists() else None


def _on_landing(wt, path):
    """The contract as the landing branch carries it, where a sitting's amendment lands; None when it cannot be read."""
    rc, text, _ = gitops.git(wt, "show", f"{_landing_ref()}:{Path(path).relative_to(wt).as_posix()}")
    try:
        return json.loads(text) if rc == 0 else None
    except ValueError:
        return None


def _sync_list(wt, j, cases):
    """The list carries one line per case of the amended file: a new or reworded case's line is added, and the old
    line of a case reworded or removed is taken off unless it opened the list, where a `dropped:` line names it."""
    path = list_path(wt)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    now = {c_["words"] for c_ in cases}
    stale = {c_["words"] for c_ in j.fact("cases") or []} - now - set(j.fact("opening") or [])
    kept = [ln for ln in text.splitlines()
            if not run_list.LIST_STEP.match(ln) or run_list.LIST_STEP.match(ln).group(1).replace("**", "").strip() not in stale]
    steps = run_list.parse("\n".join(kept))[0]
    kept += [f"{n}. {w}" for n, w in enumerate([c_["words"] for c_ in cases if c_["words"] not in steps], len(steps) + 1)]
    path.write_bytes(("\n".join(kept) + "\n").encode("utf-8"))


def _handback_gaps(j, wt):
    """On a contract: every rule proven by a case."""
    from hb.contract import contract as resolver
    took = j.fact("contract") or {}
    if not took.get("slug"):
        return []
    return [f"rule {r['item']} has no case; the builder names how it is proven with a case `by: builder` and `hb amend`"
            for r in resolver.whole(took["slug"], wt).get("items") or [] if not r["cases"]]


def amendment_lines(j, wt, read):
    """What the PR body prints for the owner to read when they like: each amendment of the contract, and whether a
    reviewer read the coverage as it stands (the contract file the reader saw, `contract_sha256` on its receipt).
    The builder's own coverage is the run's to change, so none of this refuses the landing or holds the merge."""
    lines = []
    for m in j.fact("amendments") or []:
        shown = m["changes"][:12]
        more = f"; and {len(m['changes']) - len(shown)} more" if len(m["changes"]) > len(shown) else ""
        lines.append(f"Contract amended at {m['at'][:9]}: {m['why']}. " + "; ".join(shown) + more
                     + (f". This moves what the owner signed ({', '.join(m.get('signed') or [])}), on their ruling: {m['ruled']}"
                        if m.get("ruled") else ""))
    seen = json.loads(read.read_text(encoding="utf-8")).get("contract_sha256") if read.exists() else None
    if lines and seen != _contract_sha(j, wt):
        lines.append("The coverage as it stands was read by no reviewer" + (f"; the last read saw the contract at {str(seen)[:9]}"
                     if seen else ""))
    return lines


def _on_record(j):
    """What the run's own record says the build met beside its plan: each contract amendment, each decision, and
    each review finding not fixed. The hand-back prints these whatever the builder writes."""
    from hb.record import view
    found, _ = view.overlaid_findings(j.dir)
    return ([f"contract amended at {str(m.get('at'))[:9]}: {m.get('why')}" for m in j.fact("amendments") or []]
            + [f"decided at {str(d.get('tip') or '')[:9]}: {d.get('text')}" for d in j.fact("decisions") or []]
            + [f"review finding {f.get('id')} ({f.get('severity')}) not fixed: {f.get('title')}"
               for f in found if f.get("status") != "fixed"])


def _handback(a, j, wt, contract, receipts):
    """(the hand-back the owner reads beside the PR, why it cannot be written): how each rule was proven, what was not
    covered, what the build found different from the sitting, and the paid real-model calls against the budget."""
    from hb.contract import rules
    found = [str(x).strip() for x in a.found_different or [] if str(x).strip() and str(x).strip() != "nothing"]
    found = list(dict.fromkeys(found)) if found else list(j.fact("found_different") or [])
    total = a.paid_calls if a.paid_calls is not None else j.fact("paid_calls")
    record = _on_record(j)
    doc, _ = rules.read((j.fact("contract") or {}).get("slug"), wt)
    budget = (doc or {}).get("paid_calls")
    battery = len(j.fact("golden_tried") or {})
    # the budget is the owner's rule; what the builder says it found or spent is printed, never required
    if budget is not None and battery > budget:
        return None, (f"the battery ran {battery} golden cases, past the {budget} the contract signs; the owner raises "
                      "the budget in a sitting")
    j.record(found_different=found, paid_calls=total)
    by_item = {r.get("item"): r for r in receipts}
    by_case = {c_["case"]: c_ for c_ in j.fact("cases") or []}
    proven = []
    for r in contract.get("rules") or []:
        mine = [c_ for c_ in by_case.values() if c_["rule"] == r["item"]]
        states = [str((by_item.get(c_["case"]) or {}).get("state") or "open") for c_ in mine]
        proven.append(f"{r['item']}{' (wall)' if r.get('wall') else ''}, proof {r.get('proof')}: {len(mine)} cases, "
                      f"{sum(1 for c_ in mine if c_.get('by') != 'builder')} the owner's and "
                      f"{sum(1 for c_ in mine if c_.get('by') == 'builder')} the builder's; "
                      + (", ".join(f"{n} {s}" for s in dict.fromkeys(states) for n in [states.count(s)]) or "no case"))
    # the budget bounds the golden cases alone; the real model tried while building is counted, never capped
    paid = [f"run by the battery: {battery} (measured)",
            "tried while building: not reported" if total is None else f"tried while building: {total - battery} "
            "(self-reported, unmeasured)" if total >= battery else f"the run's own count: {total}, below the battery's",
            f"the golden-case budget signed: {budget}" if budget is not None else "the golden-case budget signed: none"]
    return {"proven": proven, "found_different": found + [f"from the run's record: {x}" for x in record],
            "paid_calls": paid,
            "not_covered": [f"{r['item']}: {r.get('observed')}" for r in receipts
                            if r.get("state") == "UNMEASURED" and r.get("item") in by_case]}, None


def _provenance_gaps(j, wt):
    """The contract file as the run took it or as last amended, and every golden case it owes written."""
    from hb.contract import battery, contract as resolver, rules
    took = j.fact("contract") or {}
    if not took.get("slug"):
        return []
    path = rules.path_for(took["slug"], wt)
    if not path.exists():
        return [f"the contract {path.name} is gone from the worktree"]
    gaps = []
    amended = j.fact("amendments") or []
    accepted = amended[-1]["sha256"] if amended else took.get("norm_sha256")
    if accepted and _norm_sha(path) != accepted:
        gaps.append(f"the contract {path.name} changed since the run took it, and no amendment names the change; "
                    "`hb amend --why \"<why>\"` names it, or put the file back")
    items = resolver.whole(took["slug"], wt).get("items") or []
    gaps += [f"contract: {line}" for line in battery.unknown_golden_ids(wt, cfg(), items, owed_ok=False)]
    return gaps


def _changed_keys(before, after, prefix="", depth=0):
    keys = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if depth < 1 and isinstance(old, dict) and isinstance(new, dict):
            keys += _changed_keys(old, new, f"{prefix}{key}.", depth + 1)
        else:
            keys.append(f"{prefix}{key}")
    return keys


def measures_changed(j, wt, base_sha):
    """The lines the PR body prints under how the run changed its own measures: every pin it loosened by its
    own word (`hb decide --pin`) and the harness config it changed. An amendment is not one: `hb amend` moves
    only what a factory may change, and the PR body prints it apart (amendment_lines)."""
    lines = [f"Pin loosened: {d.get('text')} (at {str(d.get('tip') or '')[:9]})"
             for d in j.fact("decisions") or [] if d.get("kind") == "pin"]
    # a signed part moved on the session's account of a ruling is the owner's to read before any merge
    lines += [f"The contract's signed part moved ({', '.join(m.get('signed') or [])}) on the owner's ruling as the session "
              f"records it: {m['ruled']} (at {str(m.get('at'))[:9]})" for m in j.fact("amendments") or [] if m.get("ruled")]
    rel = ".claude/harness-config.json"
    now = Path(wt) / rel
    if now.exists():
        # read against where the branch last met the landing branch, so a change a merge of it brought is not the run's
        rc, met, _ = gitops.git(wt, "merge-base", "HEAD", _landing_ref())
        rc, old, _ = gitops.git(wt, "show", f"{met.strip() if rc == 0 and met.strip() else base_sha}:{rel}")
        try:
            keys = _changed_keys(json.loads(old), json.loads(now.read_text(encoding="utf-8"))) if rc == 0 else None
        except ValueError:
            keys = ["(a file that does not parse)"]
        if keys is None:
            lines.append("The harness config is new on this branch")
        elif keys:
            lines.append("The harness config changed on this branch: " + ", ".join(keys[:10]))
    return lines


def cmd_land(a):
    """The record and the PR from the receipts the verbs collected, through the one lander the beats use."""
    from hb.beats import landing
    wt, slug, j = _here()
    base_sha = j.fact("base_sha") or ""
    branch = BRANCH_PREFIX + slug
    evidence = _evidence(j)
    ask = a.ask or j.fact("ask") or "the change in this worktree"
    from hb.record import view
    contract = _contract(j, slug, ask, wt)
    _note_driver(j, a)
    if a.title:
        j.record(title=re.sub(r"\s+", " ", a.title).strip())
    contract["title"], contract["closes"] = j.fact("title"), j.fact("issues") or []
    # every read's findings with their latest status, so a narrow re-read never drops one an earlier read left open
    review_report = view.review_now(j.dir)
    if review_report:
        review_report = dict(review_report, reads=prbody.reads(j.events()))
    audit = {}
    if (evidence / "audit-here.json").exists():
        audit = json.loads((evidence / "audit-here.json").read_text(encoding="utf-8"))
    ci_read = _ci_at_tip(j, wt, evidence, a.shadow)
    receipts, gaps = _item_receipts(a, j, contract, audit, evidence, wt, ci_read)
    read = evidence / "review-here.json"
    # a change no review read is unread whole: the PR says so, and a granted merge waits for a read
    unread = (_unread_since_review(j, wt, json.loads(read.read_text(encoding="utf-8"))) if read.exists()
              else ["no review read the change; `hb review --here` reads it"])
    gaps += _provenance_gaps(j, wt) + _unbuilt_states(j, wt, base_sha) + _handback_gaps(j, wt)
    handback, missing = _handback(a, j, wt, contract, receipts) if contract.get("manifest") else ({}, None)
    if missing and not a.shadow:
        out({"verdict": "refused", "run_id": j.run_id, "why": missing}, 2)
    measures = measures_changed(j, wt, base_sha)
    j.record(measures=measures)
    lines = _changelog_lines(a, j)
    contract["headline"] = slug.replace("-", " ").strip().capitalize()

    def book():
        if not contract.get("manifest"):
            return {"extra_why": gaps}
        if gaps:
            return {"extra_why": gaps + ["no ledger rows were booked: a line of the list is still open"]}
        return {"refused": _book_cases(j, contract, receipts, wt, evidence), "extra_why": gaps}
    if gaps and not a.shadow:
        out({"verdict": "refused", "run_id": j.run_id, "why": "the list or the contract says something the landing cannot book",
             "gaps": gaps, "next": "an opening step gone from the list gets a line `dropped: B<n>; <why>` naming its opening "
                                   "id or words; a contract change gets `hb amend --why`; `--shadow` writes the record with the gaps named"}, 2)
    st = {"gates": [], "preexisting": [], "review_report": review_report, "receipts": receipts,
          "venue": j.fact("build_venue"), "down_key": "venue-down-build", "ci": ci_read[0]}
    run_args = SimpleNamespace(shadow=a.shadow, keep_venue=getattr(a, "keep_venue", False))
    # the list as this landing closed it, for the page once the worktree and its list are swept
    j.record(landed={"items": contract["items"], "dropped": contract.get("dropped") or {}, "receipts": receipts})
    # what only the owner answers holds the merge and prints in the PR; the landing still opens it
    stops = view.open_stops(j.dir)
    from hb.beats.migrations import RECEIPT, obligations
    rehearsal = json.loads((evidence / RECEIPT).read_text(encoding="utf-8")) if (evidence / RECEIPT).exists() else {}
    verdict = landing.land(j, run_args, cfg(), contract, wt, branch, base_sha, slug, evidence, st, "here",
                           {"contract": _contract_line(contract), "changelog": lines[0] if lines else "",
                            "changelog_lines": lines, "decisions": j.fact("decisions") or [], "measures": measures,
                            "amendments": amendment_lines(j, wt, read), "unread": unread,
                            "obligations": obligations(rehearsal), **(handback or {})},
                           stops, book=book)
    verdict["contract"] = _contract_line(contract)
    verdict["gaps"] = gaps
    now = view.run(j.run_id) or {}
    verdict["waiting"], verdict["next"] = now.get("waiting"), now.get("next")
    # the exit says whether a PR carries the tip (or the shadow record was written); what holds the merge is `holds`
    out(verdict, 0 if verdict.get("landed") else 2)


def cmd_suite(a):
    """The product's whole local suite at this worktree's tree, through the landing's own runner and receipt, so a
    suite started beside the audit is the one the landing reads back instead of running it again."""
    from hb.beats import landing
    wt, _slug, j = _here()
    rows = landing.local_suite(j, cfg(), wt)
    green = all(r.get("true_exit") == 0 for r in rows)
    out({"verdict": "green" if green else "not green", "run_id": j.run_id, "tip": gitops.head_of(wt), "suite": rows},
        0 if green else 2)


def _landing_ref():
    return f"origin/{branch_setting(cfg(), 'landing')}"


def _branch_delta(wt):
    """The files whose tip differs from the landing branch as this clone last fetched it, which is what the
    branch itself changes; a file a merge of the landing branch brought reads the same on both. None when
    the landing ref cannot be read, so every file counts."""
    rc, names, _ = gitops.git(wt, "diff", "--name-only", _landing_ref(), "HEAD")
    return {n.strip() for n in names.splitlines() if n.strip()} if rc == 0 else None


def moved_since(wt, sha):
    """The files a commit after `sha` changed on this branch, leaving out what a merge of the landing branch
    brought unchanged; None when `sha` cannot be read, which is never read as nothing moved."""
    if not sha:
        return None
    rc, names, _ = gitops.git(wt, "diff", "--name-only", f"{sha}..HEAD")
    if rc != 0:
        return None
    delta = _branch_delta(wt)
    return [n for n in names.splitlines() if n.strip() and (delta is None or n.strip() in delta)]


def stale_why(wt, sha, what, again, reached=None):
    """Why a measurement taken at `sha` no longer stands for the tip, or None while it does. With `reached`, only a
    moved file the measurement read (`reached(path)`) voids it; without, any moved file does."""
    moved = moved_since(wt, sha)
    if moved and reached:
        moved = [p for p in moved if reached(p)]
    if moved == []:
        return None
    if moved is None:
        return f"{what} names no commit this branch can read ({str(sha)[:9] or 'none'}); {again}"
    shown = ", ".join(moved[:6]) + (f" and {len(moved) - 6} more" if len(moved) > 6 else "")
    return f"{what} was measured at {str(sha)[:9]}, and commits since change {shown}; {again}"


def _unread_since_review(j, wt, review):
    """The files changed since the last review read the branch, for the owner to read in the PR body. A commit leaves
    the review standing for what did not move; it holds no landing, and under a merge grant it holds the merge
    until a re-read, which covers only what moved. The contract file is the builder's coverage, which the PR body prints apart (amendment_lines)."""
    from hb.contract import rules
    slug = (j.fact("contract") or {}).get("slug")
    coverage = rules.path_for(slug, wt).relative_to(wt).as_posix() if slug else None
    moved = moved_since(wt, review.get("tip"))
    if moved is None:
        return [f"the last review names no commit this branch can read ({str(review.get('tip'))[:9]}); "
                "`hb review --here` reads it again"]
    moved = [p_ for p_ in moved if p_ != coverage]
    return ([f"changed since the last review read the branch at {str(review.get('tip'))[:9]}: {', '.join(moved[:12])}"
             + (f" and {len(moved) - 12} more" if len(moved) > 12 else "")] if moved else [])


def _audit_late(j, wt, audit, item=None):
    """Why the audit's rows (for `item`, or all) no longer stand for the tip, or None. A row walked by a group whose
    coverage the venue measured, the battery's included, stands while the diff since touches no file the walk
    exercised and nothing its coverage cannot see (hb.beats.carry), so a doc the venue never reads voids nothing;
    any other row stands only while nothing moved."""
    from hb.beats import carry
    logged = carry.last_walks(j)
    walks = [logged.get(w.get("sig")) or {} for w in audit.get("walks") or [] if item is None or item in (w.get("cases") or [])]
    walks += [b for b in [audit.get("battery")] if b and (item is None or item in b.get("cases") or [])]
    measured = bool(walks) and all(isinstance(w.get("exercised"), list) and w.get("sees") for w in walks)
    reached = (lambda p: any(p in w["exercised"] or not carry.seen_by(p, w["sees"]) for w in walks)) if measured else None
    return stale_why(wt, audit.get("tip"), "the audit", "run `hb audit --here` again", reached=reached)


def _test_close(item, path, wt):
    """A step closed by naming the test that proves it, `test:<path>` (policy.proven_by_test): no receipt file, since
    CI's result at the PR tip is the measurement (_settled_by_ci). (row, None), or (None, why it cannot close)."""
    rows = policy.proven_by_test([{"item": item, "proof": "test"}], {"tests": [{"path": path, "pins": item}]}, tree=wt)
    if not rows:
        return None, f"{item}: the test {path} is not a file in the worktree; name the test file (`test:<path>[::<test>]`)"
    return dict(rows[0], test=path), None


def _ci_at_tip(j, wt, evidence, shadow):
    """The landing's one read of CI at the tip: (CI's rows or None, the receipt file they are kept in or why none).
    Read once, so the test steps and the merge read the same CI; reading writes nothing to the branch."""
    from hb.gates import ci, store
    c = cfg()
    if shadow or not store.configured(c):
        return None, "a shadow landing reads no CI" if shadow else "no CI measures the tip (ci.checks is not set)"
    tip = gitops.head_of(wt)
    rows = ci.book(j, c, tip)
    if any(r.get("ci") == ci.PENDING for r in rows):
        return rows, f"CI has not concluded at {tip[:9]}; a later `hb land` reads it"
    kept = Path(evidence) / "ci" / f"{tip[:12]}.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(json.dumps({"tip": tip, "rows": rows}, indent=1).encode("utf-8"))
    return rows, kept


def _settled_by_ci(item, close, ci_read, tip):
    """A test step as CI at the tip says: WORKS when the gate check passed with nothing red, citing CI's rows kept
    in the record and the test the session named, if it named one (`close`); else UNMEASURED naming why. Never a
    gap: a step waiting on CI holds nothing, and a later `hb land` reads CI again."""
    from hb.gates import gating
    rows, kept = ci_read
    test = (close or {}).get("test")
    proof = f"the test {test}" if test else "the tests CI runs"
    green, why = gating.ci_green(rows) if isinstance(kept, Path) else (False, kept)
    if green:
        return {"item": item, "state": "WORKS", "substate": None, "by": "test", "test": test, "at": tip,
                "observed": f"{proof}: CI's {(cfg().get('ci') or {}).get('gate_check')} passed at {tip[:9]}",
                "situation": "no venue: CI ran the tests at this tip", "no_venue": "proven by the tests CI ran at the tip",
                "evidence": [str(kept)] + list((close or {}).get("evidence") or [])}
    return {"item": item, "state": "UNMEASURED", "substate": "not-driven", "by": "test", "test": test,
            "observed": f"{proof}: {why}", "evidence": []}


def _changelog_lines(a, j):
    """The lines the landing prints for the product's user. The lines given at this landing are the
    lines, so a reworded line replaces the old one instead of standing beside it; a landing that gives
    none keeps the last landing's."""
    given = [str(line).strip() for line in a.changelog or []]
    given = [line for line in given if line]
    kept = list(dict.fromkeys(given)) if given else list(j.fact("changelog") or [])
    j.record(changelog=kept)
    return kept


def _item_receipts(a, j, contract, audit, evidence, wt, ci_read):
    """(the receipts the landing books, what the list says that cannot be booked). Closes are journaled by the
    step's words, so a later landing keeps them while the line stands and a reworded line closes again. Every close
    keeps the sha it was taken at, and one the code moved past since, where the measurement read, reads UNMEASURED
    naming why, never a WORKS the tip did not earn. A test step, closed or not, is read from CI at the tip
    (`ci_read`) at every landing; any other step nothing measured reads UNMEASURED and holds nothing."""
    audit_rows = audit.get("rows") or []
    if not contract.get("listed"):
        audit_late = _audit_late(j, wt, audit) if audit_rows else None
        if a.item:
            out({"verdict": "refused", "run_id": j.run_id, "why": "--item closes a step of the run's list, and this "
                                                                  "run was opened with none (`worktree open <slug> --brief <file>`)"}, 2)
        return audit_rows or [{"item": "ASK", "state": "UNMEASURED", "substate": "not-driven",
                               "why": "no audit ran; `hb audit --here` drives the change where the venue offers ui"}], (
            [audit_late] if audit_late else [])
    words = {it["item"]: it["text"] for it in contract["items"]}
    kinds = {it["item"]: it["kind"] for it in contract["items"]}
    closes, refused = dict(j.fact("closes") or {}), []
    for item, state, proof in a.item or []:
        if item not in words:
            refused.append(f"{item}: not a step of the list; the steps are {', '.join(words)}")
            continue
        if proof.startswith("test:") and kinds[item] not in AUDITED_KINDS:
            row, why = _test_close(item, proof[len("test:"):].strip(), wt) if state.upper() == "WORKS" else (
                None, f"{item}: a test closes its step WORKS, and CI at the tip says whether it holds")
            if why:
                refused.append(why)
            else:
                closes[words[item]] = dict(row, at=gitops.head_of(wt))
            continue
        if kinds[item] in AUDITED_KINDS and state.upper() != "UNMEASURED":
            by = "its doors" if kinds[item] == "eyes" else "the battery"
            refused.append(f"{item}: a {kinds[item]} case is measured by `hb audit --here` through {by}, never by the "
                           "session's receipt; the session may close it UNMEASURED with a disposition")
            continue
        row, why = _closed_row(item, state, proof, evidence)
        if not why and row.get("receipt") and row.get("state") != "UNMEASURED":
            why = _receipt_before_tip(item, proof, wt)
        if why:
            refused.append(why)
        else:
            closes[words[item]] = dict(row, at=gitops.head_of(wt))
    if refused:
        out({"verdict": "refused", "run_id": j.run_id, "why": "an --item cannot close its step", "refused": refused}, 2)
    j.record(closes=closes)
    # an eyes or model case closes only from the audit; any other step from an audit row that measured it,
    # read on the step's words as they stand, unless the session closed it itself
    audited = run_list.audited(contract["items"], audit_rows)
    receipts, gaps, tip = [], [], gitops.head_of(wt)
    for item, step in words.items():
        row, why = closes.get(step), None
        if row and row.get("state") != "UNMEASURED" and not row.get("test"):
            late = stale_why(wt, row.get("at"), f"step {item}'s close", f"close it again with a receipt taken at "
                                                                         f"the tip (`hb land --item {item} ...`)")
            if late:
                row, why = None, late
        if not row and item in audited:
            row, why = _audit_close(item, audited[item], evidence)
            late = _audit_late(j, wt, audit, item) if row else None
            if late:
                row, why = None, late
        if (row or {}).get("test") or (not row and kinds[item] == "test"):
            # a test step is measured by CI at the tip at every landing, so no later commit leaves it stale
            receipts.append(_settled_by_ci(item, row, ci_read, tip))
            continue
        if not row:
            # nothing measured the step: it reads so in the record and holds nothing
            row = dict(run_list.OPEN_ROW, observed=f"{run_list.OPEN_ROW['observed']}" + (f"; {why}" if why else ""))
        receipts.append(dict(row, item=item))
    gone = _opening_gone(j, contract)
    case_of = {c_["words"]: c_["case"] for c_ in j.fact("cases") or []}
    for n, s_ in enumerate(j.fact("opening") or [], 1):
        if s_ in gone and not gone[s_] & set(contract["dropped"]):
            what = f"case {case_of[s_]}" if s_ in case_of else f"step B{n}"
            gaps.append(f"opening {what} gone with no `dropped:` line naming it: {s_}")
    return receipts, gaps


def _book_cases(j, contract, receipts, wt, evidence):
    """One delivery ledger row per case of the manifest through the one booking (a receipt per row,
    then the single writer's append): a case on the list books its close, a dropped case UNMEASURED with its
    why. Keyed by the rows, so a second landing on the same closes books nothing; one that closes again
    rewrites the run's own ledger file whole, still one row per case."""
    from hb.record.ledger import _ledger_rows
    by_item = {r["item"]: r for r in receipts}
    rev_of = {r["item"]: r.get("rev") or 1 for r in contract["rules"]}
    gone = _opening_gone(j, contract)
    rows, items = [], []
    for case in j.fact("cases") or []:
        items.append({"item": case["case"], "rev": rev_of[case["rule"]]})
        if case["case"] in by_item:
            r = by_item[case["case"]]
            rows.append(dict(r, no_venue=None if r.get("tenant_id") else (r.get("no_venue") or NO_TENANT)))
            continue
        why = next((w for name, w in contract["dropped"].items() if name in gone.get(case["words"], set())), "")
        rows.append({"item": case["case"], "state": "UNMEASURED", "substate": "not-driven",
                     "observed": f"dropped from the run's list: {why}"})
    key = "ledger-cases-" + hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]
    ledger = {"issue": contract["contract_slug"], "items": items, "manifest": contract["manifest"]}
    return j.op(key, lambda: _ledger_rows(j, ledger, rows, wt, gitops.head_of(wt), None, contract["contract_slug"],
                                          evidence=evidence))


def register(sub):
    s = sub.add_parser("worktree", help="a worktree a session works in, off the landing branch: hb worktree open <slug>")
    s.add_argument("op", choices=["open"])
    s.add_argument("slug", help="a short name; the branch is here/<slug>")
    s.add_argument("--base", help="the ref to branch from (default origin/<branches.landing>)")
    s.add_argument("--brief", help="the owner's brief or your own list, copied into the worktree at the first open: "
                                   "each line that opens at the margin with its number is a step the landing closes")
    s.add_argument("--contract", help="a sitting's manifest, docs/manifests/<slug>.json, checked by `hb contract check`: the list "
                                      "opens with one line per case, the brief's steps after; starts from its studio when it names one")
    s.add_argument("--issue", action="append", metavar="N",
                   help="an issue the work answers: the PR names it and the closeout closes it after the merge (repeatable)")
    s.add_argument("--no-venue", dest="no_venue", action="store_true",
                   help="open without the build's own venue (default: the venue stands at the open and until the landing)")
    s.add_argument("--stand-in", dest="stand_in", action="store_true",
                   help="the venue on the product's stand-in model, for screen work that needs no model (default: the real model)")
    for name, help_ in (("review", "the review readers (config review.readers) on this worktree's diff against your ask: hb review --here \"<ask>\""),
                        ("audit", "the venue up and one audit seat driving this worktree's change: hb audit --here")):
        r = sub.add_parser(name, help=help_)
        r.add_argument("ask", nargs="?" if name == "audit" else None, help="what the change is meant to do, in a sentence")
        r.add_argument("--here", action="store_true", required=True, help="on the worktree you stand in")
        r.add_argument("--runtime", help="claude|codex|fake (default: config seats.<role>)")
        r.add_argument("--seat-timeout-min", dest="seat_timeout_min", type=int, default=DEFAULT_SEAT_TIMEOUT_MIN)
        r.add_argument("--rate-limit-wait-min", dest="rate_limit_wait_min", type=int, default=15)
        r.add_argument("--keep-venue", dest="keep_venue", action="store_true", help="audit: leave the venue standing")
        if name == "audit":
            r.add_argument("--full", action="store_true", help="walk every group, carrying none from an earlier audit")
            r.add_argument("--stand-in", dest="stand_in", action="store_true",
                           help="the venues on the stand-in model, for an audit of screens alone; a run with a model case "
                                "audits on the real model whatever this says (default: the real model)")
    d = sub.add_parser("decide", help="a decision the session made under the owner's grant, kept in the record: "
                                      "hb decide \"<one line>\"")
    d.add_argument("line", help="the decision and the recommendation it follows, in one line")
    d.add_argument("--pin", action="store_true", help="the decision loosens a pin: a threshold lowered, a scan exempted, "
                                                      "a test retired or repinned; the PR body prints it apart")
    w = sub.add_parser("where", help="the open factory runs as text, for a session picking up after a compaction: hb where")
    w.add_argument("--hook", action="store_true", help="as a session-start hook: print nothing where there is no run")
    st = sub.add_parser("state", help="a catalog state built on this run's venue and asked whether it holds: hb state <id>")
    st.add_argument("state", help="the state's id in the venue's states catalog")
    st.add_argument("--keep", action="store_true", help="leave the state built on the venue instead of undoing it")
    m = sub.add_parser("amend", help="a change to the contract the run took, named and printed for the owner: "
                                     "hb amend --why \"<one line>\"")
    m.add_argument("--why", required=True, help="why the contract changed, in one line")
    m.add_argument("--ruled", metavar="WORDS",
                   help="the owner's ruling that moves a signed part (a ruling, the budget, a rule's words), in their words and "
                        "where they said them; printed in the PR, and the merge is then the owner's")
    sub.add_parser("suite", help="the product's whole local suite at this worktree's tree, under the receipt the "
                                 "landing reads: hb suite")
    l = sub.add_parser("land", help="the record and the PR from this worktree's receipts, against the landing branch: hb land")
    l.add_argument("ask", nargs="?", help="what the change is meant to do, in a sentence (default: the last review's)")
    l.add_argument("--shadow", action="store_true", help="the record and the PR body, no push and no PR; "
                                                          "a step still open is named, not refused")
    l.add_argument("--keep-venue", dest="keep_venue", action="store_true", help="leave the build's venue standing after the landing")
    l.add_argument("--item", action="append", nargs=3, metavar=("ID", "STATE", "PROOF"),
                   help="close step B<n> of the list: WORKS or BROKEN with a receipt that exists and is not empty; WORKS with "
                        "`test:<path>`, the test that proves it, which CI at the tip settles; UNMEASURED with a receipt, "
                        "or a disposition \"<why>; <who decides>\" (repeatable; kept for the next landing)")
    l.add_argument("--found-different", dest="found_different", action="append", metavar="LINE",
                   help="on a contract: what the build found that the sitting had wrong or had not seen, \"<what>; <evidence>\", "
                        "printed in the hand-back when given (repeatable; kept for the next landing)")
    l.add_argument("--paid-calls", dest="paid_calls", type=int, metavar="N",
                   help="on a contract, optional: the real-model calls the run counted, printed beside the battery's "
                        "measured count; the contract's paid_calls bounds the battery's golden cases alone")
    l.add_argument("--changelog", action="append", metavar="LINE",
                   help="one line the product's user reads about what changed, at most twenty words (repeatable; kept for the "
                        "next landing; the first is the PR's headline; the PR body prints them under ## Changelog)")
    l.add_argument("--title", metavar="TITLE",
                   help="the PR's title, sent as written (kept for the next landing); the repo's AGENTS.md says what a good "
                        "one is; with none, the first changelog line is the title")
    l.add_argument("--issue", action="append", metavar="N",
                   help="an issue the work answers: the PR names it and the closeout closes it after the merge (repeatable)")


def build_venue(j, slug, wt, stand_in=False):
    """The session's own venue for the whole build, stood at the open and kept until the landing, so
    the one who changes the code sees the running product (the builder with a venue). A product with
    no venue block reads `not offered`; a venue that will not stand reads its error and the work goes
    on without it. A second open finds the standing one by its number."""
    if not adapter.block():
        return {"offered": False, "why": "the product declares no venue"}
    v = standin.venue_up(j, slug, wt, stand_in=stand_in, key="venue-up-build")
    if not (v or {}).get("venue"):
        j.append("venue", state="failed", stage="build", why=(v or {}).get("error"))
        return {"offered": True, "venue": None, "why": (v or {}).get("error") or "the venue did not stand"}
    j.record(build_venue=v["venue"], build_stand_in=stand_in)
    facts = standin.venue_facts(v)
    return {"offered": True, "venue": v["venue"], **{k: facts[k] for k in ("origin", "served_sha", "tenant_id") if facts.get(k)},
            "facts": facts.get("facts") or {}, "say": facts.get("say"),
            "next": "walk what you touch on it as you build; the audit stands a fresh one; the landing takes this one down"}


def cmd_worktree(a):
    {"open": cmd_worktree_open}[a.op](a)


def cmd_review(a):
    cmd_review_here(a)


def cmd_audit(a):
    cmd_audit_here(a)
