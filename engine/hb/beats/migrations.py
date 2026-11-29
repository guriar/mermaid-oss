"""hb.beats.migrations - what a change's migrations owe before it lands, and the rehearsal that measures it.

The product names its migrations folder and how a down step and an irreversible migration are
recognised (config `migrations`: `dir`, `down_marker`, `irreversible_marker`, each marker a regex
read against the migration file's text); the venue runs them (capability `migrations`).

    hb rehearse-migrations [--keep-venue]   inside a factory worktree: a fresh venue, its migration head read,
                                            up, a data snapshot, down to that head, up, the snapshot again;
                                            TRUE_EXIT=0 only when both snapshots match and every step exited 0
"""
import json
import re

from hb.rig import gitops
from hb.rig.common import cfg, out
from hb.venue import adapter, standin

RECEIPT = "rehearse-migrations.json"


def settings(c):
    return c.get("migrations") or {}


def added(cwd, base, head, c):
    """[(path, text)] of every migration file `base..head` adds, or None when the product names no migrations.dir."""
    folder = settings(c).get("dir")
    if not folder:
        return None
    rc, names, e = gitops.git(cwd, "diff", "--name-only", "--diff-filter=A", f"{base}..{head}", "--", folder)
    if rc != 0:
        out({"verdict": "refused", "why": f"the range {base[:9]}..{head[:9]} cannot be read: {e.strip()[:200]}"}, 2)
    files = []
    for path in (p.strip() for p in names.splitlines() if p.strip()):
        rc, text, e = gitops.git(cwd, "show", f"{head}:{path}")
        if rc != 0:
            out({"verdict": "refused", "why": f"the migration {path} cannot be read at {head[:9]}: {e.strip()[:200]}"}, 2)
        files.append((path, text))
    return files


def matching(files, marker):
    """The paths whose text the marker regex finds."""
    return [path for path, text in files if re.search(marker, text, re.M)]


def obligations(receipt):
    """The lines a landing owes the owner for each migration the rehearsal could not take back."""
    return [f"Obligation: deploy the backend first, then the rest; the migration {m['path']} cannot be taken back "
            f"({m['why']})" for m in (receipt or {}).get("irreversible") or []]


def cmd_rehearse_migrations(a):
    from hb.beats import here
    wt, slug, j = here._here()
    evidence = here._evidence(j)
    receipt_path = evidence / RECEIPT
    tip = gitops.head_of(wt)
    if not adapter.offers("migrations"):
        receipt = {"verdict": "not-offered", "why": adapter.not_offered("migrations"), "true_exit": None, "tip": tip}
        receipt_path.write_text(json.dumps(receipt, indent=1), encoding="utf-8")
        j.append("rehearse-migrations", verdict="not-offered")
        out(dict(receipt, run_id=j.run_id, receipt=str(receipt_path)), 0)
    c = cfg()
    files = added(wt, j.fact("base_sha") or "", "HEAD", c) or []
    marker = settings(c).get("irreversible_marker")
    irreversible = [{"path": p, "why": f"marked irreversible: its text matches migrations.irreversible_marker {marker!r}"}
                    for p in (matching(files, marker) if marker else [])]
    v = standin.venue_up(j, f"{slug}-rehearse", wt, key=f"venue-up-rehearse-{tip[:9]}")
    receipt = {"tip": tip, "base_sha": j.fact("base_sha"), "migrations": [p for p, _ in files], "irreversible": irreversible,
               "venue": v.get("venue"), "steps": []}
    if v.get("venue"):
        _walk(receipt, standin.venue_facts(v).get("name"), wt, rehearse_down=not irreversible)
        if not a.keep_venue:
            standin.venue_down(j, v["venue"], wt, key=f"venue-down-rehearse-{tip[:9]}")
    else:
        receipt["failed"] = {"step": "venue", "why": v.get("error") or "the venue did not stand"}
    receipt["true_exit"] = 1 if receipt.get("failed") else 0
    receipt["verdict"] = "red" if receipt.get("failed") else "green"
    receipt_path.write_text(json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8")
    j.append("rehearse-migrations", verdict=receipt["verdict"], true_exit=receipt["true_exit"], failed=receipt.get("failed"),
             irreversible=[m["path"] for m in irreversible])
    print(f"TRUE_EXIT={receipt['true_exit']}")
    out(dict(receipt, run_id=j.run_id, receipt=str(receipt_path)), receipt["true_exit"])


def _walk(receipt, name, wt, rehearse_down):
    """status, up, snapshot, then (unless a migration is irreversible) down to the first head, up, snapshot;
    the first step that exits nonzero or answers wrong ends the walk, named in `failed`."""
    def step(label, rc, text):
        receipt["steps"].append({"step": label, "rc": rc})
        if rc != 0:
            receipt["failed"] = {"step": label, "why": f"exited {rc}: {str(text)[-300:]}"}
        return rc == 0

    rc, status, text = adapter.migrate("status", name, wt)
    head = (status or {}).get("head") if isinstance(status, dict) else None
    if not step("status", rc, text):
        return
    if not head:
        receipt["failed"] = {"step": "status", "why": "migrate_status printed no {\"head\": ...} as its last line"}
        return
    receipt["head_before"] = head
    if not step("up", *_rc_text(adapter.migrate("up", name, wt))):
        return
    rc, first = adapter.data_snapshot(name, wt)
    if not step("snapshot", rc, first) or not rehearse_down:
        return
    if not step("down", *_rc_text(adapter.migrate("down", name, wt, target=head))):
        return
    if not step("up again", *_rc_text(adapter.migrate("up", name, wt))):
        return
    rc, second = adapter.data_snapshot(name, wt)
    if not step("snapshot again", rc, second):
        return
    if second != first:
        gone = [line for line in first if line not in second]
        new = [line for line in second if line not in first]
        differs = (f"{gone[0]!r} is gone" if gone else f"{new[0]!r} is new" if new
                   else f"{len(first)} lines became {len(second)}")
        receipt["failed"] = {"step": "snapshot again", "why": f"the data after up, down and up differs: first difference {differs}"}


def _rc_text(result):
    rc, _js, text = result
    return rc, text


def register(sub):
    s = sub.add_parser("rehearse-migrations", help="a fresh venue: migrations up, down to the base's head and up, "
                                                  "the data snapshot equal both times; writes the receipt a step closes with")
    s.add_argument("--keep-venue", dest="keep_venue", action="store_true", help="leave the rehearsal's venue standing")
