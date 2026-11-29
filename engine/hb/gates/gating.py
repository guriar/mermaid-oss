"""hb.gates.gating - the gate rows a landing reads.

Where the product's CI keeps its check passes (`ci.checks`), CI's results at the PR tip are the
gates (hb.gates.ci.book), beside the rows of the landing's own whole local suite (`gates.suite`);
anywhere else the gates read UNMEASURED by name. These read the rows: which the PR must name red, which are
UNMEASURED, and whether CI is green at the tip for a merge.
"""

from hb.gates import verdict


def gates_red(results, preexisting=()):
    """Every gate the PR must name: not WORKS by its verdict, not proven red at base, and
    not one only CI's runner can run or one with nothing selected to measure."""
    names = {p.get("gate") for p in preexisting}
    return [r for r in results if r.get("name") not in names and verdict.is_red(r)]


def unmeasured_gate_names(gates):
    """Gates whose verdict is UNMEASURED and make a landing red; a CI step only CI's runner
    can run is listed in the PR, never counted here."""
    return [g["name"] for g in gates or [] if verdict.is_red(g) and verdict.classify(g)["outcome"] == verdict.UNMEASURED]


def ci_green(gates, preexisting=()):
    """(green, why not): the merge's one gate fact. Green when the product's gate check (`ci.gate_check`)
    passed at the tip and no gate is red (with no gate check named, every gate green). A job CI cancelled or skipped measured nothing and is no red; CI
    still running, a gate skipped, or no CI at all is not green yet, and says why."""
    from hb.rig.common import cfg_or_empty
    gate = ((cfg_or_empty().get("ci") or {}).get("gate_check"))
    red = [g["name"] for g in gates_red(gates, preexisting) if g.get("true_exit") == 1]
    if red:
        return False, f"red: {', '.join(red)}"
    if gate and any(g.get("name") == gate and g.get("true_exit") == 0 for g in gates or []):
        return True, None
    # a product that names no gate check is green when its gates measured green and none measured nothing
    if not gate and gates and all(g.get("true_exit") == 0 for g in gates):
        return True, None
    said = [g["unmeasured"] for g in gates or [] if g.get("unmeasured") and g.get("name") in (gate, "ci")]
    return False, said[0] if said else f"CI's {gate or 'gate check'} did not pass at the tip"
