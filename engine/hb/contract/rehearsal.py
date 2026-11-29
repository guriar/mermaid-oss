"""hb.contract.rehearsal - the product's states catalog.

`catalog()` is the product's catalog (`venue.states`, read through `adapter.states_catalog()`),
keyed by state id.
"""
from hb.venue import adapter


def catalog(tree=None):
    """{state id: entry} from the product's catalog, the one inside `tree` when given."""
    doc = adapter.states_catalog(tree=tree)
    return {s["id"]: s for s in (doc.get("states") if isinstance(doc, dict) else None) or []
            if isinstance(s, dict) and s.get("id")}
