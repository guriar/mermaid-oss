"""hb.gates.store - whether the product's CI keeps a store of check passes.

The product names its check registry's reader in `ci.checks`. Only CI writes the store, and only
after a check passed on a clean checkout, so a product that sets it is measured by its CI alone:
the landing books CI's results at the PR tip (hb.gates.ci.book), and runs only its whole local suite.
"""


def configured(c):
    return bool(((c or {}).get("ci") or {}).get("checks"))
