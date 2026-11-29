"""hb.record.sittings - a sitting's studio, and the end of its life on a machine.

    hb sittings close <slug> [--dry-run]
    hb sittings studio-up <slug> --worktree <path> [--name <venue>]
    hb sittings studio-down <slug> [--dry-run]

A sitting hands a factory one thing: the contract and the pictures it cites, files in the product's
repository that the run carries into its worktree and its PR (hb.beats.here). What a sitting keeps for
itself (its notes, the venues it declared, which of its contracts landed) lives in the product's state
under `sittings/<slug>/`, on this machine, and is nobody's input.

`close` is the end of a sitting's life on a machine: it removes the worktrees whose branch the sitting made
(`studio/<slug>*`, `sitting/<slug>*`), each pushed first and unlinked of every junction before git touches
it, takes down the venues the sitting declared in `studio.json` (`{"venues": [...]}`) through the venue
door, and names whatever it could not remove. The closeout calls it once every contract naming the
sitting's studio has landed (`landed.json`, one row per landed contract); a sitting that ends with nothing
to build calls it itself.

`studio-up` is the one way a sitting stands a studio: it brings the venue up and writes its name to
`studio.json` in the same call, so no venue a sitting started is unknown to its close. `studio-down`
takes those venues down and keeps the worktrees, at the signed contract: the studio stays the factory's
reference and a re-freeze brings it back up.
"""
import json
import subprocess
from pathlib import Path

from hb.rig.common import _unlink_reparse_points, canon, now_iso, out, run, state_dir
from hb.venue import adapter

SITTING_BRANCH_PREFIXES = ("studio/", "sitting/")


def _git(cwd, *args, timeout=600):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def sitting_dir(slug):
    return state_dir() / "sittings" / slug


def _studio_slug(branch):
    """`studio/<slug>` names the sitting `<slug>`; the branch is a manifest's `studio.branch`."""
    return (branch or "").removeprefix("studio/") or None


def mark_landed(studio_branch, manifest, run_id, pr, sha):
    """One row in the sitting's landed.json for the manifest a merged run built."""
    slug = _studio_slug(studio_branch)
    if not slug:
        return None
    p = sitting_dir(slug) / "landed.json"
    rows = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    if not any(r.get("manifest") == manifest for r in rows):
        rows.append({"manifest": manifest, "run": run_id, "pr": pr, "sha": sha, "at": now_iso()})
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return slug


def manifests_naming(studio_branch, root, default_branch, manifest_dir):
    """The manifest paths on origin/<default> whose `studio.branch` is this studio."""
    rc, o, _ = run(["git", "-C", str(root), "ls-tree", "--name-only", f"origin/{default_branch}", manifest_dir.rstrip("/") + "/"], timeout=30)
    named = []
    for path in (o or "").splitlines():
        if not path.endswith(".json"):
            continue
        rc, text, _ = run(["git", "-C", str(root), "show", f"origin/{default_branch}:{path}"], timeout=30)
        try:
            if ((json.loads(text) or {}).get("studio") or {}).get("branch") == studio_branch:
                named.append(path)
        except (ValueError, AttributeError):
            continue
    return named


def closable(studio_branch, root, default_branch, manifest_dir):
    """(closable, waiting): every manifest naming the studio has a landed row, or the ones that do not."""
    slug = _studio_slug(studio_branch)
    p = sitting_dir(slug) / "landed.json"
    landed = {r.get("manifest") for r in (json.loads(p.read_text(encoding="utf-8")) if p.exists() else [])}
    waiting = [m for m in manifests_naming(studio_branch, root, default_branch, manifest_dir) if m not in landed]
    return not waiting, waiting


def _sitting_worktrees(root, slug):
    rc, o, _ = _git(root, "worktree", "list", "--porcelain")
    found, cur = [], {}
    for ln in o.splitlines() + [""]:
        if ln.startswith("worktree "):
            cur = {"path": ln[9:].strip()}
        elif ln.startswith("branch "):
            cur["branch"] = ln[7:].strip().removeprefix("refs/heads/")
        elif not ln.strip() and cur:
            br = cur.get("branch") or ""
            if any(br.startswith(f"{p}{slug}") for p in SITTING_BRANCH_PREFIXES):
                found.append(cur)
            cur = {}
    return found


def close(slug, dry_run=False):
    root = canon()
    report = {"slug": slug, "worktrees": [], "venues": [], "left": []}
    for w in _sitting_worktrees(root, slug):
        br = w.get("branch")
        pushed = bool(_git(root, "ls-remote", "--heads", "origin", br, timeout=120)[1].strip())
        if not pushed:
            report["left"].append(f"{w['path']}: {br} is not on the remote, push it first")
            continue
        if dry_run:
            report["worktrees"].append({"path": w["path"], "branch": br, "would": "remove"})
            continue
        unlinked = _unlink_reparse_points(Path(w["path"]))
        rc, _, e = _git(root, "worktree", "remove", "--force", w["path"], timeout=300)
        if rc != 0:
            report["left"].append(f"{w['path']}: {e[:200]}")
            continue
        _git(root, "branch", "-D", br)
        report["worktrees"].append({"path": w["path"], "branch": br, "unlinked": len(unlinked), "removed": True})
    _git(root, "worktree", "prune")
    _venues_down(slug, dry_run, report)
    report["verdict"] = "dry-run" if dry_run else ("closed" if not report["left"] else "left-behind")
    return report


def _studio(slug):
    declared = sitting_dir(slug) / "studio.json"
    return json.loads(declared.read_text(encoding="utf-8")) if declared.exists() else {}


def declared_venues(slug):
    """The venue names the sitting's studio.json declares."""
    return _studio(slug).get("venues") or []


def _venues_down(slug, dry_run, report):
    for name in declared_venues(slug):
        if dry_run:
            report["venues"].append({"name": name, "would": "down"})
            continue
        # studio.json names the product's own venue, so the product's down command takes it, never hb's run venue
        ok, tail = adapter.down(name, timeout=900, tree=(_studio(slug).get("trees") or {}).get(name))
        report["venues"].append({"name": name, "down": ok})
        if not ok:
            report["left"].append(f"venue {name}: {tail[-200:]}")


def declare_venue(slug, name, worktree):
    """The venue joins studio.json with the tree it stands in, before it is up, so a crash mid-up still
    leaves it closable and its down runs where its up ran."""
    doc = _studio(slug)
    venues, trees = doc.get("venues") or [], doc.get("trees") or {}
    if name not in venues or trees.get(name) != str(worktree):
        path = sitting_dir(slug) / "studio.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"venues": venues + [name] * (name not in venues), "trees": {**trees, name: str(worktree)}},
                                   indent=2) + "\n", encoding="utf-8")


def studio_up(slug, worktree, name=None):
    name = name or f"studio-{slug}"
    declare_venue(slug, name, worktree)
    receipt, why = adapter.up(name, worktree)
    if not receipt:
        return {"verdict": "not-up", "slug": slug, "venue": name, "why": why}
    return {"verdict": "up", "slug": slug, "venue": name, "receipt": receipt}


def studio_down(slug, dry_run=False):
    report = {"slug": slug, "venues": [], "left": []}
    _venues_down(slug, dry_run, report)
    report["verdict"] = "dry-run" if dry_run else ("down" if not report["left"] else "left-behind")
    return report


def cmd_sittings(a):
    if not a.slug:
        out({"verdict": "no-slug", "why": f"hb sittings {a.op} <slug>"}, 2)
    if a.op == "studio-up":
        if not a.worktree:
            out({"verdict": "no-worktree", "why": "hb sittings studio-up <slug> --worktree <the studio's worktree>"}, 2)
        r = studio_up(a.slug, a.worktree, a.name)
        out(r, 0 if r["verdict"] == "up" else 1)
    if a.op == "studio-down":
        r = studio_down(a.slug, getattr(a, "dry_run", False))
        out(r, 0 if r["verdict"] in ("down", "dry-run") else 1)
    r = close(a.slug, getattr(a, "dry_run", False))
    out(r, 0 if r["verdict"] in ("closed", "dry-run") else 1)


def register(sub):
    s = sub.add_parser("sittings", help="a sitting's studio: studio-up stands it and declares it, studio-down takes it down, "
                                        "close sweeps a finished sitting's worktrees and venues")
    s.add_argument("op", choices=("close", "studio-up", "studio-down"))
    s.add_argument("slug", nargs="?")
    s.add_argument("--worktree", help="studio-up: the studio's worktree")
    s.add_argument("--name", help="studio-up: the venue's name (default studio-<slug>)")
    s.add_argument("--dry-run", dest="dry_run", action="store_true")
