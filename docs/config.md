# The project config

Everything mermaid knows about a product it reads from the product's `.claude/harness-config.json`.
The engine carries no product fact and no default for one: a key it needs and does not find is a
refusal naming the key. The only defaults are the engine's own (ports, poll seconds, timeouts),
listed at the end.

```json
"repo": "<github-owner>/<repo>",
"state_dir": ".context/harness",
"commands_dir": ".claude/commands"
```

`repo` is the GitHub repository every `gh` call names. `state_dir` is the folder under the canon
checkout that holds the harness's own state: runs, venues, the docket. `commands_dir` is where the
demo seat's brief is read from when the engine has no `commands/` folder beside it.

## The venue

A venue is the product running somewhere the harness can reach: a sandbox, a dev stack, a local
server. The engine never knows how it is built. It runs the command strings the product writes
here, fills the placeholders, and reads one JSON receipt. Every key is a shell line.

```json
"venue": {
  "capabilities": "python tools/venue.py capabilities",
  "up":           "python tools/venue.py up --name {name} --worktree {worktree}",
  "down":         "python tools/venue.py down --name {name}",
  "state_build":  "python tools/venue.py state build {state} --name {name}",
  "state_check":  "python tools/venue.py state check {state} --name {name}",
  "state_undo":   "python tools/venue.py state undo {state} --name {name}",
  "states":       "tools/venue-states.json",
  "sign_in":      "python tools/venue.py sign-in --name {name}",
  "ui": {"driver": {"command": "npx", "args": ["@playwright/mcp@0.0.82", "--storage-state", "{session}"]}}
}
```

| key | capability | placeholders | what the engine reads back |
|---|---|---|---|
| `capabilities` | always | | one JSON line: a list drawn from `accounts`, `ui`, `model`, `states`, `deploy`, `database`, `coverage`, `migrations` |
| `up` | always | `{name}` `{worktree}` `{attempt}` `{options}` | the receipt (below) as the last JSON line of stdout |
| `down` | always | `{name}` `{keep}` | exit code |
| `state_build`, `state_check`, `state_undo` | states | `{state}` `{name}` | exit code; `state_check` 0 means the state holds |
| `states` | states | | not a command: the path of the states catalog, one entry per state with `id`, `says`, `steps`, `undo`, `check` |
| `sign_in` | accounts | `{name}` | one JSON line: `{session: path or token, user: label}` |
| `set_model` | model | `{name}` `{real}` | exit code; `{real}` is `true` or `false` |
| `say` | model | `{name}` `{text}` | one JSON line: the model's reply and the cards it drew |
| `demo_provision` | accounts | `{slug}` | the receipt |
| `purge` | any | `{name}` | exit code |
| `prepare_worktree` | any | `{worktree}` | exit code |
| `coverage_reset` | coverage | `{name}` | exit code; the venue's measured files start empty |
| `coverage_read` | coverage | `{name}` | one JSON line: `{files, sees}`, the repo paths the venue ran or served since the reset, and the globs whose every effect on the venue that measurement captures (a test or doc folder the venue never reads belongs in `sees`) |
| `migrate_status` | migrations | `{name}` | one JSON line: `{head}`, the migration the venue's database stands at |
| `migrate_up` | migrations | `{name}` | exit code |
| `migrate_down` | migrations | `{name}` `{target}` | exit code; `{target}` is the head `migrate_status` read before the first up |
| `data_snapshot` | migrations | `{name}` | the venue's data as text; the engine sorts the lines and compares them as text |
| `ui.driver` | ui | `{session}` `{origin}` in `args` | not a command: the tool spec a tester seat gets; nothing else browser-shaped is handed to a seat |

The engine runs `down` in the tree it ran `up` in, so a tool that keeps a venue's state beside the tree finds it.

Every placeholder is filled by the stage that calls, and a stage with no value for one refuses;
only `{options}` and `{keep}` may be empty. A key a declared capability needs and the config
lacks is a refusal before any seat starts. A
key for a capability the venue does not declare is ignored and named in the record.

### The receipt

What `up` prints as its last line:

```json
{"origin": "http://127.0.0.1:5173", "served_sha": "e39accb7", "tenant_id": "acme", "facts": {"port": 5173}}
```

`origin` is required. `served_sha` is the code the venue serves, when the venue knows it; the
ledger records it and never guesses it. `tenant_id` is required under `accounts` and the
`no-tenant-identity` refusal fires without it. `facts` is passed to every brief unchanged.

### Not offered

A stage whose capability the venue does not declare writes `not offered: <capability>` in the
record and the ledger row, and runs nothing: the drive and pictures without `ui`, the battery
without `model`, state building without `states`, deploy-watch without `deploy`, the audit's
carry-over without `coverage` (every group walks every audit), the migration rehearsal without
`migrations`. A factory run needs no venue at
all: the worktree, the review, the gates and the landing.

## Migrations

```json
"migrations": {"dir": "db/migrations", "down_marker": "^def downgrade", "irreversible_marker": "no-downgrade"}
```

`dir` is the folder whose added files are the change's migrations. Each marker is a regex the
engine reads against an added migration file's text. `down_marker` says the file has a down step:
`hb revert` refuses a merged range that adds a migration without one, and without `dir` and
`down_marker` its record reads `not offered: migrations check`. `irreversible_marker` says the
product will never take the migration back: `hb rehearse-migrations` runs it up and not down, its
receipt names it with that reason, and the landing prints an `Obligation` line on the PR body.

`hb rehearse-migrations`, inside a factory worktree, stands a fresh venue and runs
`migrate_status`, `migrate_up`, `data_snapshot`, `migrate_down` to the head the status read,
`migrate_up` and `data_snapshot` again. It prints `TRUE_EXIT=0` only when every step exited 0 and
the two snapshots match, else `TRUE_EXIT=1` naming the step and the first line that differs, and
writes `rehearse-migrations.json` in the run's evidence for the landing to close a step with.
The venue goes down at the end unless `--keep-venue`.

## The gates

```json
"gates": {
  "silent_ok_tools": ["tsc", "eslint"],
  "preflight":  "python tools/gate_preflight.py",
  "signatures": [{"pattern": "database system is starting up", "cause": "database-not-ready"}],
  "suite": [{"name": "backend", "argv": ["python", "-m", "pytest", "tests", "-q", "-n", "auto"]}]
}
```

`suite` is the product's whole local suite: the checks its CI runs, each a name and an argv run
through `hb run-gate` from the worktree root. `hb land` runs every one at the tree it is about to
push and, on any that is not `TRUE_EXIT=0`, refuses before it books or pushes anything, naming each
failure, its red test ids and its artifact. A green suite at an unchanged tree is read back from its
receipt, never run twice; a red one runs again at the next landing. `hb suite` runs the same suite under the
same receipt, so a suite started beside the audit is the one the landing reads back, and a landing while it
still runs at that tree refuses, saying so. A product without `suite` lands
with one gate row reading UNMEASURED by name.

These shape `hb run-gate`, the one way a session runs a gate by hand. `preflight` is given the
gate's argv and environment on stdin as JSON and prints adjusted argv and environment, or
`{"refuse": "<why>"}`; it may answer `notes`, lines written into the gate's artifact, and the
gate's name reaches it as `HB_GATE`. `signatures` classify a red line by cause; a signature may
carry `recovery`, `room` or a free word. `silent_ok_tools` are the tools whose empty output on
exit 0 is a pass and not an unmeasured gate.

```json
"review_gate": {"size_hold": {"file_lines": 400, "function_lines": 80, "grow_ratio": 1.1, "exclude_globs": []}},
"dep_parity":  {"venv_python": ".venv/bin/python"}
```

`review_gate.size_hold` is the size tripwire the PR prints: `file_lines` (600) and `function_lines`
(120) are the limits, `grow_ratio` (1.1) is how far a file or function already past its limit may grow,
and `exclude_globs` lists the paths it ignores. `dep_parity.venv_python`, relative to the canon
checkout, is the interpreter a gate's `python` runs as; without it a gate runs under the engine's own.

### Who merges

```json
"landing": {"merge": "when-clean"}
```

The owner merges every PR unless `landing.merge` is `when-clean`. Under that grant the landing merges
the PR to the landing branch as a merge commit when the record calls it mergeable (CI's gate check green
at the tip with no job red, no measured step BROKEN, no finding open at P0 or P1, nothing waiting on the
owner), nothing is printed under how the run changed its own measures, and no file changed since the last
review read the branch (`hb review --here` reads what moved, and the next landing merges). A step nothing
measured, a step waiting on CI and a P2 print for the owner and hold nothing. A
landing branch that is `branches.promotion_base` is never merged to, and promotion is never granted.

### CI measures the tip

A check result is a fact about its inputs, so nothing measures the same fact twice. A product
whose CI keeps its check passes names their reader in `ci.checks`:

```json
"ci": {"gate_check": "CI Gate", "checks": "python tools/ci/checks.py",
       "outage_probe": "https://api.github.com/rate_limit", "status_page": "https://www.githubstatus.com/api/v2/status.json"}
```

`ci.outage_probe` and `ci.status_page` are the two addresses `hb ci-watch` and `hb deploy-watch` ask
when a check fails, to tell the provider being down from the product's own red.

The product owns the registry the reader reads, the fingerprint, and the store; only its CI
writes a pass, and only after the check passed. With `ci.checks` the landing opens the PR ready for
review, so CI runs every job once at the tip, and reads the PR's CI there once, never waiting: until
`ci.gate_check` concludes the gate reads UNMEASURED and a later `hb land` reads it again; once it
concludes, every job of that run that ran is booked as the gates, and a test case closes from them. Of
its own it runs only `gates.suite`, and writes nothing to the run's branch. Without it, and on a shadow
landing, the gates read UNMEASURED by name and no PR opens on a tip nothing measured, and the
refusal says what to add.

The config is canon's file, with the keys a run's own branch changed laid over it, one level
deep: a run that adds its CI or a venue key on its branch is measured by it, a key the branch
only deleted keeps canon's value, and an uncommitted key in canon stands for every tree.

A seat's tool spec (`venue.ui.driver`) may name `{scratch}` in its arguments or environment: the
engine fills it with the seat's own folder under the run, so a browser's screenshots land beside the
seat's report and never in the worktree. A Playwright MCP driver given no `--output-dir` gets that
folder.

## The review's readers

```json
"review":   {"readers": ["claude", "codex", "local"], "adjudicator": "claude", "rereads": ["claude"]},
"runtimes": {"local": {"kind": "openai-compatible", "base_url": "http://127.0.0.1:8000/v1", "model": "<model id>",
                       "key_env": "LOCAL_LLM_KEY", "context_tokens": 128000}}
```

| key | shape | default |
|---|---|---|
| `review.readers` | list of runtime names | `[seats.review.runtime]`, else `["claude"]` |
| `review.adjudicator` | one name from `readers` | the first reader |
| `review.rereads` | list of runtime names | `[adjudicator]` |

The first read of a run's diff seats every reader side by side, blind to each other; with more
than one, the adjudicator reads their claims folded by evidence and adopts or refutes each. Every
later read uses `rereads`. A reader that cannot run is named `not run` in the receipt and the
record. `--runtime` on `hb review --here` names the one reader of every read.

A runtime is a CLI (`cmd`, as `claude`, `codex` and `fake` are) that runs in the worktree, or
`kind: openai-compatible`: any chat endpoint at `base_url` serving `model`, its key read from the
environment variable `key_env` and written nowhere. It cannot read files, so the harness sends
the brief, the diff, the product's `AGENTS.md` and every touched file whole, leaving out whole
files, by name, past three quarters of `context_tokens`; its findings carry `bundle_only`.

```json
"seats": {"review": {"runtime": "claude", "model": "opus", "effort": "xhigh"}, "context_ceiling": 600000}
```

`seats.<role>` names the runtime, the model and the effort of the `review`, `verify` and `demo` seats;
each falls back to `claude`, the runtime's own model and the engine's effort for the role.
`seats.context_ceiling` is the running context, in tokens, at which a driving seat is relaunched on
its progress file.

## Stops, branches, paths

```json
"stops":    {"extra": ["wages", "tenant"]},
"branches": {"landing": "dev", "promotion_base": "main"},
"paths":    {"manifest_dir": "docs/manifests", "ledger_file": "docs/ledger/delivery.jsonl", "decisions_dir": "docs/decisions",
             "release_doc": "docs/release.md", "studio_doc": "docs/studio.md", "worktrees_dir": ".claude/worktrees",
             "changelog_file": "CHANGELOG.md"},
"pictures": {"viewports": [{"name": "desktop", "width": 1280, "height": 800}, {"name": "phone", "width": 375, "height": 812}]},
"page":     {"port": 4950, "autostart": "false opens runs with no live map; absent, the first open starts it"},
"deploy":   {"version_url": "https://api.example.com/version", "workflow": "Deploy"},
"rig":      {"source_branch": "main", "source_dir": "../mermaid"}
```

The five stop kinds every review knows are `money`, `migration`, `dependency`, `contradiction`,
`auth`; `stops.extra` adds a product's own. `paths.changelog_file` is the product's changelog,
which `hb changelog --write` assembles at `/promote` from the merged PRs' `## Changelog` blocks;
a landing prints its lines in the PR body and never writes the file. `paths.ledger_file` is the
product's delivery ledger; a landing writes its run's rows whole to `ledger.jsonl` in the run's record
on `evidence/<run id>`, never to the run's branch, and `hb ledger fold --write` appends to it at `/promote`
the rows of every record booked at a commit the release carries, and any `runs/<run id>.jsonl` an older
landing committed beside it. `paths.decisions_dir`, `paths.release_doc` and `paths.studio_doc` are read
by the commands (`/design-sitting`, `/promote`), never by the engine. No `paths` key has a default, and neither has
`rig.source_branch`, the branch `rig drill` drills when run without `--here`. A key the engine
does not read, one an older release read among them, is ignored, never refused.

## The engine's own defaults

`page.port` 4950 · seat stall windows per role (minutes) in `hb.runner.adapters.STALL_MIN` ·
gate timeout 90 min · `audit.lanes` 3, the venues an audit walks its groups on side by side.
Everything else is the product's.
