"""hb.contract.manifest - a contract file as the items the ledger books against."""

from hb.rig.common import doc_root


# How an item is proven, ruled at the sitting: `eyes` a verifier drives it in a browser,
# `model` fresh conversations on the real model graded from their transcripts, `test` the
# builder's own test and no verifier. An item nobody can prove is not filed.
_PROOFS = ("eyes", "model", "test")


def proof_of(item):
    """The item's proof: the one it declares, else the one its shape implies. A model-held item
    is proven on the model; an api item and one filed not drivable are proven by a test; anything
    else by eyes."""
    declared = str((item or {}).get("proof") or "").strip()
    if declared in _PROOFS:
        return declared
    if str((item or {}).get("held_by") or "").strip() == "model":
        return "model"
    if (item or {}).get("kind") == "api" or (item or {}).get("drivable") is False:
        return "test"
    return "eyes"


def _manifest_read(slug, root=None):
    """(doc, err): the contract file `docs/manifests/<slug>.json` with one item per rule, or
    `err`, a dict ready to `out(..., 2)`. Absent and unparseable are different facts and the
    verdict names which."""
    from hb.contract import rules
    root = root or doc_root()
    ruled, why = rules.read(slug, root)
    if why:
        return None, {"error": why, "verdict": "manifest-unparseable", "path": str(rules.path_for(slug, root))}
    if ruled is None:
        return None, {"error": f"no contract at {rules.path_for(slug, root)}; absent is not empty, nothing here "
                               "says the run has no items, only that no file declares them",
                      "verdict": "manifest-absent", "path": str(rules.path_for(slug, root)), "slug": slug}
    return {"items": rules.as_items(ruled), "_path": ruled["_path"], "_sha256": ruled["_sha256"]}, None


def _manifest_items(doc):
    items = doc.get("items")
    return items if isinstance(items, list) else []


def _manifest_ids(doc):
    """{id: what a ledger row under that id joins to}: every item, and each case a rule-shaped item carries
    at its rule's rev and kind, so a run on a whole contract books one row per case
    (factory-takes-a-contract plan, piece 4). An item's own id wins over a case of the same id."""
    ids = {}
    for it in _manifest_items(doc):
        if isinstance(it, dict):
            ids.setdefault(str(it.get("id")), it)
    for it in _manifest_items(doc):
        for case in (it.get("cases") or []) if isinstance(it, dict) else []:
            if isinstance(case, dict) and case.get("id") and str(case["id"]) not in ids:
                ids[str(case["id"])] = dict(case, rev=it.get("rev"), kind=it.get("kind"))
    return ids
