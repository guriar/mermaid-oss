# The battery contract

How the harness reads the product's battery. The product builds the runner to
this shape; the harness (`engine/hb/contract/battery.py`) runs it, grades it and writes the row.
Nothing else about the battery is the harness's business: where the golden file lives, how a
case is graded, what k costs, are the product's.

## The item

A contract item `held_by: model` names `battery: <case set id>`. Optional: `pass_rate:
"N/M"` is its bar (the share of the cases run that must pass; default 4/5). A model item
without `battery:` reads UNMEASURED "no battery" by name; no seat grades it.

## The command

`harness-config.json` names the runner under `battery.command`, a string split like a shell
line, forward slashes only (`python tools/battery.py run`). A golden case is one try, on the
owner's start: the audit hands the runner, as `--ids` at `--k 1`, only the cases a model item cites
by id under `golden` and `golden_owed` that the change adds or rewrites, each case of the golden
file `battery.golden` and its territories compared with the same file at the run's base (every
cited case when the product names no golden file), leaving out the keys the product names under
`battery.labels`, which describe a case and change nothing it checks. A case the run already tried is never tried
again: its row reads UNMEASURED naming the one try, and a rule whose earlier try failed never reads
WORKS. A kept case runs only on the owner's own start, outside the factory, and its rule reads
UNMEASURED saying so. A product that keeps its cases beside their code names those files under
`battery.cases`, a glob from the repo root (`apps/*/golden.json`), read as territories are. A cited
id must exist in the golden file, a territory file beside it under `territories/` or a file
`battery.cases` names; the contract check refuses one that does not, except an id under `golden_owed`,
which the run that builds the rule writes: absent at the open, and refused at the landing if it
is still absent. The dollar ceiling `battery.ceiling_usd` bounds the run (Q4). `battery.k` is the
tries per case for an item that names no `k` of its own.
No `battery.command` means the product has no battery runner: every model item reads
UNMEASURED "no battery".

The harness appends: `--set <case set id> --out <dir> --ids <a,b> --k 1` always;
`--backend-url <url>`,
`--env-file <path>` (the stand-in's credentials) and `--tenant-id <id>` when the venue knows
them. It runs from the worktree, under the seat's time ceiling, once per item per audit; past the ceiling
its whole process tree is killed.

## Output

Standard output, one JSON object per line; any other line is ignored (progress is fine).

One line per case try:

    {"case": "add-03", "say": "add two of the blue ones", "try": 1,
     "call_ok": true, "card_ok": true, "state_ok": true, "reply_judge": "ok", "ms": 1830}

`case` is the golden id, stable across runs. `say` (optional) is the user's sentence. `call_ok`, `card_ok`, `state_ok` are the
code grader's three booleans: the tool call, the card, the venue state after OK. `reply_judge`
is the judge on the reply's words only: `"ok"`, `"off"`, or `null` when nothing was judged.

One summary line, last:

    {"cases": 15, "k": 1, "pass_k": 0.93, "ask_rate": 0.07, "extra_calls": 0}

`ask_rate` is the share of tries that asked instead of acting; `extra_calls` the tool calls
beyond the expected one. Both ride the record; neither grades the item. Optional `usd` is what
the set's run spent on the model, in dollars: the harness sums it over a run and, once the sum
passes `battery.ceiling_usd`, every set left reads UNMEASURED "not run: ceiling". A runner that
prints no `usd` is journaled `battery-spend` unmeasured and never stopped by the ceiling.

The harness checks the output against this shape before it grades: at least one case,
`cases` equal to the number of cases printed, exactly k tries for every case (the k it asked
for, else the summary's), no try marked `"rate_limited": true`, and every case it was handed.
Anything else is "output malformed", named, and read the same as `3`. A runner that drops an
errored case would otherwise raise pass^k.

## How the harness grades

A try passes when `call_ok`, `card_ok` and `state_ok` are all true and `reply_judge` is not
`"off"`. A case passes when its try did. pass^k is the share of cases that passed. The
harness counts this from the case lines; the summary's `pass_k` is kept beside as the
runner's own word. WORKS when pass^k is at or over the bar, BROKEN/failed naming the failing
cases otherwise. An audit seat's find on a WORKS row makes it BROKEN naming the find, until the
golden set holds the case. A seat never erases the battery's row: a seat that crashes or leaves
the item out keeps it.

## Exit codes

- `0` the set ran; grade from the lines.
- `4` the runner does not know the case set, with a last JSON line `{"unknown_set": "<id>"}`:
  UNMEASURED "no battery", and the PR names it. Never a silent pass.
  (`2` is argparse's usage error: a flag the runner refused, read as a crash.)
- `3` the environment: a rate-limit storm, the venue unreachable, no model. UNMEASURED with the
  signature `battery-runner`; nothing was measured, so no case counts as tried.
- Anything else, a timeout, or output with no summary line: a crash, read the same as `3`.

A try the runner itself retried after a 429 is one try. A try it could not measure for a
429 is printed with `"rate_limited": true`, never as a failed try.

## Where things land

Under the run's evidence: `battery/<item>/runner.out` and `runner.err`, cited by the row.
`battery-scores.json` in the record: per case set, pass^k, k, the case count and ids, the
failing ids, the bar, the code tip, the base and the run id. The next run compares only with
the newest record of the same set, the same k and the same case ids whose tip is an ancestor
of its base (this branch's lineage, never a sibling's), and prints pass^k against it. The journal holds one
`battery-run` event per run.
