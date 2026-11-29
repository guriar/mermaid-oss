"""The one table of hb verbs.

cli.py builds its dispatch from this table, and `hb` refuses to start when the subparsers
it registered and this table disagree. A verb exists here or it does not exist.

Kinds: a DOOR is a verb an agent or the owner types; INTERNAL is reached only from
another verb.
"""

DOORS = {
    "ci-watch": "watch PR checks with backoff and outage classification",
    "deploy-watch": "watch the deploy run to conclusion",
    "gh": "mutex-guarded gh passthrough: serializes credential access across worktrees",
    "docket": "the owner's queue: add, list, verdict, retype",
    "run-gate": "sanctioned gate runner: direct exec, evidence capture, TRUE_EXIT line",
    "ledger": "the delivery ledger: receipt, append (the run's own file), fold (/promote): ledger fold [--write]",
    "venue": "a stand-in stack for a run: up, down, list, sweep",
    "venues": "the dev venues the harness made: sweep --expired purges the ones past expiry, --dry-run names them",
    "rig": "the harness itself: drill a commit, check its structure, refuse a product's word",
    "worktree": "a worktree a session works in, off the landing branch: open <slug>",
    "review": "one reviewer seat on the worktree you stand in, against your ask: --here <ask>",
    "audit": "the venue up and one audit seat driving the worktree you stand in: --here",
    "decide": "the session's decision under the owner's grant, one line, kept in the record: decide <line>",
    "amend": "a change to the contract the run took, named and printed for the owner: amend --why <line>",
    "state": "a catalog state built on the run's venue and asked whether it holds: state <id> [--keep]",
    "where": "the open factory runs as text, for a session after a compaction: where [--hook]",
    "suite": "the product's whole local suite at the worktree's tree, under the receipt the landing reads back",
    "land": "the record and the PR from the worktree's receipts, against the landing branch",
    "wait": "block until the run needs the session again (CI concluded, the owner merged, the film is made): wait [<run id>]",
    "rehearse-migrations": "a fresh venue: migrations up, down to the base's head and up, the data snapshot equal both times",
    "revert": "take back a merged PR on revert/<PR> through the one lander: revert <PR> --why <line>",
    "changelog": "the release section of the product's changelog from the merged PRs' Changelog blocks; /promote runs it: changelog [--write]",
}

INTERNAL = {
    "branch-gc": "sweep landed branches; tidy calls it",
    "worktree-gc": "sweep merged worktrees; tidy calls it",
    "tidy": "sweep stray stand-ins, landed worktrees and landed branches in one call",
    "page": "the record page: every factory run and its record while it is live, on this machine",
    "sittings": "a sitting's studio: studio-up, studio-down, and close, which sweeps a finished sitting's worktrees and venues",
    "contract": "a rules-with-states contract: check it is signable, or print its filing card",
    "closeout": "after the merge: sweep what a run left, check it is gone and live, name the red rows it carried, start the demo",
    "demo-launch": "after a merge: wait for its deploy, then film it with the demo seat; the closeout starts it",
}


def live():
    return sorted(set(DOORS) | set(INTERNAL))


def check_registered(subparsers):
    """Refuse to start when the parser and the table disagree."""
    registered = set(subparsers.choices)
    missing = registered - set(live())
    unregistered = set(live()) - registered
    if missing or unregistered:
        raise RuntimeError(f"hb verb table and parser disagree: not in verbs.py {sorted(missing)}, "
                           f"no subparser {sorted(unregistered)}")


