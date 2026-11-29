"""hb.beats.revert - a merged change taken back through the same door it came in.

    hb revert <PR> --why "<one line>" [--squash] [--shadow]

Reads the PR through gh, finds its merge commit on the landing branch, refuses a PR that is not
merged or not merged as a merge commit (a squash only with --squash), and refuses a range that
adds a migration with no down step, because git cannot undo data. Then a worktree on
`revert/<PR>` off the landing branch, `git revert -m 1 <merge sha>` (the plain revert for a
squash) committed there, and the one lander (landing.land) with the changelog line
"Takes back <the PR's headline>", the record and the PR against the landing branch. Nothing is
pushed to the landing branch. Journaled as its own run, `revert-<PR>`, beat `revert`.
"""
import json
from types import SimpleNamespace

from hb.beats import migrations
from hb.record.journal import Journal
from hb.rig import gitops
from hb.rig.common import branch_setting, canon, cfg, gh, out, state_dir
from hb.venue import adapter

BEAT = "revert"
BRANCH_PREFIX = "revert/"
NO_MIGRATIONS_CHECK = "not offered: migrations check (migrations.dir and migrations.down_marker are not set)"


def refuse(why, **extra):
    out({"verdict": "refused", "why": why, **extra}, 2)


def merged_pr(pr, landing):
    """{title, sha} of a PR merged into the landing branch, or a refusal naming why it cannot be taken back."""
    rc, o, e = gh(["pr", "view", str(pr), "--json", "state,title,mergeCommit,baseRefName"])
    try:
        view = json.loads(o or "{}") if rc == 0 else None
    except ValueError:
        view = None
    if not isinstance(view, dict):
        refuse(f"PR {pr} cannot be read through gh: {(e or o or '').strip()[:200]}")
    if view.get("state") != "MERGED":
        refuse(f"PR {pr} is not merged (state {view.get('state')}); only a merged change is taken back")
    if view.get("baseRefName") != landing:
        refuse(f"PR {pr} merged into {view.get('baseRefName')}, not the landing branch {landing}")
    sha = (view.get("mergeCommit") or {}).get("oid")
    if not sha:
        refuse(f"PR {pr} names no merge commit")
    return {"title": str(view.get("title") or f"PR {pr}").strip(), "sha": sha}


def parents(root, sha, landing):
    """The merge commit's parents, after confirming it is on the landing branch as origin holds it."""
    ref = landing
    if "origin" in gitops.git(root, "remote")[1].split():
        gitops.git(root, "fetch", "origin", "--prune", timeout=300)
        ref = f"origin/{landing}"
    if gitops.git(root, "merge-base", "--is-ancestor", sha, ref)[0] != 0:
        refuse(f"the merge commit {sha[:9]} is not on {ref}")
    rc, line, e = gitops.git(root, "rev-list", "--parents", "-n", "1", sha)
    if rc != 0:
        refuse(f"the merge commit {sha[:9]} cannot be read: {e.strip()[:200]}")
    return line.split()[1:]


def migrations_check(root, sha, c):
    """A line saying what the check found, or a refusal naming each migration the range adds with no down step."""
    marker = migrations.settings(c).get("down_marker")
    files = migrations.added(root, f"{sha}^1", sha, c) if marker else None
    if files is None:
        return NO_MIGRATIONS_CHECK
    with_down = set(migrations.matching(files, marker))
    missing = [p for p, _ in files if p not in with_down]
    if missing:
        refuse("the merged range adds a migration with no down step, and git cannot undo data: " + ", ".join(missing),
               migrations=missing, down_marker=marker)
    return f"migrations check: {len(files)} added, each with a down step" if files else "migrations check: the range adds none"


def cmd_revert(a):
    from hb.beats import landing
    why = " ".join(str(a.why or "").split())
    if not why:
        refuse("a revert says why in one line: --why \"<one line>\"")
    pr = str(a.pr).lstrip("#")
    if not pr.isdigit():
        refuse(f"{a.pr!r} is not a PR number")
    c, root = cfg(), canon()
    default = branch_setting(c, "landing")
    merged = merged_pr(pr, default)
    sha, title = merged["sha"], merged["title"]
    count = len(parents(root, sha, default))
    if count == 1 and not a.squash:
        refuse(f"PR {pr} was not merged as a merge commit (its commit {sha[:9]} has one parent); "
               "pass --squash to take it back as that one commit")
    if count not in (1, 2):
        refuse(f"the merge commit {sha[:9]} has {count} parents; only a two-parent merge or one commit is taken back")
    check_line = migrations_check(root, sha, c)
    j = Journal(f"{BEAT}-{pr}")
    if not j.fact("harness"):
        j.open_run(BEAT, slug=f"{BEAT}-{pr}", pr=pr)
    tree = gitops.worktree(j, pr, root, c, shadow=False, branch_prefix=BRANCH_PREFIX, dir_prefix=f"{BEAT}-",
                           key=j.fresh_key("worktree", lambda r: isinstance(r, dict) and not r.get("error")),
                           prepare=adapter.prepare_worktree)
    if tree.get("error"):
        refuse(tree["error"], run_id=j.run_id)
    wt, branch, base_sha = tree["worktree"], tree["branch"], tree["base_sha"]
    ask = f"take back PR {pr}: {why}"
    j.phase("worktree", worktree=wt, branch=branch, base_sha=base_sha, ask=ask)
    reverted = j.op(f"revert@{sha[:9]}", lambda: _revert(wt, sha, count))
    if reverted.get("error"):
        refuse(reverted["error"], run_id=j.run_id, conflict=reverted.get("conflict"))
    evidence = state_dir() / "runs" / j.run_id / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    fact = {"pr": pr, "title": title, "merge_sha": sha, "parents": count, "why": why, "revert_sha": reverted["sha"],
            "migrations": check_line}
    (evidence / "revert.json").write_text(json.dumps(fact, indent=1, ensure_ascii=False), encoding="utf-8")
    row = {"item": "ASK", "state": "WORKS", "substate": None, "situation": "the revert verb's own git revert",
           "observed": f"git revert of {sha[:9]} applied cleanly as {reverted['sha'][:9]}", "receipt": "revert.json",
           "evidence": [str(evidence / "revert.json")], "no_venue": "a revert reads no venue"}
    j.record(closes={ask: row})
    line = f"Takes back {title}"
    contract = {"issue": f"{BEAT}-{pr}", "goal": ask, "body": ask, "headline": line, "title": f"revert: {title}",
                "items": [{"item": "ASK", "kind": "code", "text": ask, "then": ask}]}
    j.record(landed={"items": contract["items"], "dropped": {}, "receipts": [row]}, changelog=[line])
    note = {"changelog": line, "changelog_lines": [line], "decisions": [],
            "takes_back": [f"PR #{pr}, {title}, merged as {sha[:9]}" + ("" if count == 2 else " (one squashed commit)"),
                           f"Why: {why}", check_line]}
    verdict = landing.land(j, SimpleNamespace(shadow=a.shadow, keep_venue=False), c, contract, wt, branch, base_sha,
                           f"{BEAT}-{pr}", evidence, {"gates": [], "preexisting": [], "review_report": {}, "receipts": [row],
                                                       "venue": None},
                           BEAT, note, [])
    out(dict(verdict, takes_back=fact), 0 if verdict.get("landed") else 2)


def _revert(wt, sha, count):
    """The revert committed on the worktree's branch, or the conflict that stopped it, aborted."""
    mainline = ["-m", "1"] if count == 2 else []
    rc, o, e = gitops.git(wt, "-c", "user.name=hb", "-c", "user.email=hb@local", "revert", "--no-edit", *mainline, sha)
    if rc != 0:
        _, files, _ = gitops.git(wt, "diff", "--name-only", "--diff-filter=U")
        gitops.git(wt, "revert", "--abort")
        return {"error": f"git revert of {sha[:9]} does not apply on the landing branch: {(e or o).strip()[:200]}",
                "conflict": [f for f in files.splitlines() if f.strip()]}
    return {"sha": gitops.head_of(wt)}


def register(sub):
    s = sub.add_parser(BEAT, help="take back a merged PR through the one lander: hb revert <PR> --why \"<one line>\"")
    s.add_argument("pr", help="the merged PR's number")
    s.add_argument("--why", required=True, help="why it is taken back, in one line; the PR body and the record print it")
    s.add_argument("--squash", action="store_true", help="take back a squash-merged PR as its one commit")
    s.add_argument("--shadow", action="store_true", help="the record and the PR body, no push and no PR")
