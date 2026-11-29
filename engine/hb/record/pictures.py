"""hb.run.pictures - which pictures a run shows, and the markdown that shows them.

A path on the runner's disk renders as nothing on GitHub. The pictures ride the run's record
commit (hb.run.record) under `evidence/<run_id>/red/<item>.png`, and record.md links each
by its path relative to itself, which GitHub resolves inside the blob view at that commit.

Which pictures: for every red row, what the verifier saw.
"""
from pathlib import Path

RED = ("BROKEN", "UNMEASURED", "DIVERGED")


def _evidence_of(row, evidence):
    """The evidence folder a row's picture sits in: a carried row cites the folder it was captured in."""
    cap = Path(str(row.get("capture") or ""))
    if row.get("capture") and cap.is_absolute() and len(cap.parents) >= 2 and cap.parent.name == "red":
        return cap.parents[1]
    return Path(evidence)


def collect(evidence, receipts, items):
    """{item: {"red": path}} for the pictures on disk, in contract order; an item with none is left out."""
    rows = {r.get("item"): r for r in receipts or []}
    out = {}
    for it in items or []:
        i, row = it["item"], rows.get(it["item"]) or {}
        red = _evidence_of(row, evidence) / "red" / f"{i}.png"
        if row.get("state") in RED and red.is_file():
            out[i] = {"red": red}
    return out


def names(pics):
    """{path in the record: local path}: `red/<item>.png`, the same layout the evidence folder
    keeps, so a carried picture lands under its own name."""
    return {f"red/{item}.png": p["red"] for item, p in pics.items()}


def relative(pics):
    """The same shape as `collect`, each path replaced by its address relative to record.md."""
    return {item: {"red": f"red/{item}.png"} for item in pics}


def markdown(addr, items, receipts, plain, collapse_over=8):
    """The pictures section: per item its verdict line and what the verifier saw on a red row.
    Past `collapse_over` items each folds under its own details."""
    if not addr:
        return []
    rows = {r.get("item"): r for r in receipts or []}
    fold = len(addr) > collapse_over
    lines = ["## Pictures", ""]
    for it in items or []:
        i = it["item"]
        if i not in addr:
            continue
        head = f"{i} {(rows.get(i) or {}).get('state') or 'not driven'}: {plain(i)}"
        block = ["What the verifier saw:", "", f'<img src="{addr[i]["red"]}" alt="{i} red" width="360">', ""]
        if fold:
            lines += ["<details>", f"<summary>{head}</summary>", ""] + block + ["</details>", ""]
        else:
            lines += [f"**{head}**", ""] + block
    return lines
