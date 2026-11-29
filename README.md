# Mermaid

Mermaid is a Claude Code plugin for building a change with the session that understands it. The
session works in a worktree, and the engine lends it one instrument at a time: a second Claude seat
that reviews the diff against the ask, your tests, an audit seat that drives the change on a running
copy of your app when you give it one, and a pull request that says what works, what is broken and
what was never measured, in those words. Your project describes itself in one config file,
`.claude/harness-config.json`: its test commands, its branches, and the optional script that starts
your app. The engine carries no fact about any product.

This public cut ships `/factory` (an ask of any size), `/demo` (what shipped, on film) and `/docket`
(what agents raised). The rest of the method (the design sitting and the promotion ceremony) is
described below so the shape is clear, and is not in this repository.

## What a factory run does

```
/factory "the heading reads Hello twice"
   │
   ├─ worktree   hb worktree open: a branch off the landing branch in its own folder, and the product
   │             brought up through its own commands (optional: a venue is declared, never assumed)
   ├─ the work   the session reads, changes and commits, walking what it touches on the venue
   ├─ review     hb review --here: a reviewer seat reads the diff against the ask; the session fixes
   ├─ gates      hb run-gate: any of the product's checks, each quoted as its TRUE_EXIT line
   ├─ audit      hb audit --here: a seat drives the change the way a user would, when the venue offers a screen
   ├─ PR         hb land: the record, what works, what is broken, what was never measured
   ├─ wait       hb wait: blocks until CI concludes, the owner merges or the film is made, then names the next verb
   └─ closeout   hb closeout: after the merge, the run's own worktree, branch and venues go
```

Every reader of a run takes it from one account: the landing, the PR body, `hb where` and the live map
(`hb page`, started by a run's first open) show the same stage, the same open findings and the same
next verb. The map shows every open run on the machine and what its session is touching.

Four rules hold the whole thing up:

- **A green is a measurement, never a claim.** A gate's result is the artifact's `TRUE_EXIT=`
  line. A stage whose capability the product does not offer reads `not offered`. Nothing is
  defaulted to pass.
- **The engine knows nothing about the product.** Everything product-shaped is a command string
  or a value in `.claude/harness-config.json` (`docs/config.md`). A missing key is a refusal
  naming the key.
- **CI measures the tip.** Where the product's CI keeps its check passes (`ci.checks`), the landing
  opens the PR and books CI's results at its tip, after running the product's whole local suite at
  that tip and refusing to push on a red. Without either, those gates read UNMEASURED by name.
- **Merge readiness is facts, not a reviewer running out of words.** Five facts computed from
  receipts: the goal met with nothing P1 open, every gate green at the tip, every measured row
  green, nothing waiting on the owner, the record published. A finding only the owner can answer
  prints in the PR and holds any merge the config grants.
- **A run owns what it made.** The closeout removes its own worktree, branch and venues and nothing
  another run made.

## The method, in one paragraph each

**The design sitting** gets the owner's rulings before a build, in four steps: the problem and
what the code does today, every ruling recommended and ruled on in one batch, screens designed on the
live product and frozen as pictures when a screen changes, and a card the owner says yes to. It hands
the factory one bundle: a contract file of rules with cases, states and proofs (eyes, model, test)
and the pictures it cites. **The factory** takes that bundle when there is one: the open carries it
into the worktree so it rides the run's own PR, the list opens with one line per case, the audit
walks each eyes case through its door and the battery grades each model case, and the landing books
one ledger row per case. **Promotion** is
owner-only and every automated lane to production is hook-walled. **The docket** is where agents
file what they found as causes, with a desired state and a lane, and the owner rules.

## Runtimes

A seat is a row in the product's config: which runtime, which model, which effort. A runtime is
four facts under `runtimes.<name>`: the command template (`{model}`, `{brief}`, `{effort}` and
`{run_dir}` are filled at launch), how the brief is handed over (`stdin` or a path), how a
browser is attached (`mcp` for a CLI that takes an MCP server list, else `none`), and how its
usage line is read (`claude-json`, `codex-text`, or `none`, which records no usage rather than
estimating one). The engine ships `claude`, `codex` and `fake`; a fourth is one JSON block, no
engine edit. A seat that drives the product (the audit) needs a runtime with a browser door.

The slash commands are one door into the engine, for Claude Code. `python engine/hb.py` from any
shell is the other, and takes the same verbs.

## Requirements

Python 3.11 or newer as `python` on your PATH, git, the GitHub CLI `gh` signed in, and Claude Code.
The engine is the standard library only; there is nothing to pip install. Driving the app in a
browser (the audit and the demo) needs Node with `npx` so Playwright can run. The seats run Claude
Opus by default and cost tokens; the seat table in the config picks the model per role. A run's
first open starts the live map; keeping it up across logins (`hb page --install`) is Windows-only.

## Install

```bash
claude plugin marketplace add guriar/mermaid-oss
claude plugin install mermaid@mermaid-oss
```

Then, in a product with a `.claude/harness-config.json` (start from
`templates/harness-config.template.json`), type `/factory "<the ask>"`; `hb land --shadow` writes
the record and pushes nothing. The example under `examples/hello-web` is a product you can run it
on in five minutes: one page, one API, the standard library, a venue script that declares `ui` and
`states`.

## Layout

```
commands/     the doors as slash commands (factory, docket, demo)
engine/hb/    the engine, seven foundations: beats, runner, contract, venue, gates, record, rig
roles/        one page per seat: reviewer, audit
templates/    what a product starts from: AGENTS.md, harness-config.json, the sitting topic
drills/       the engine's own tests, one folder per foundation; python engine/hb.py rig drill --here
docs/         config.md (every key), VENUE.md, the battery contract
examples/     hello-web
```

`python engine/hb.py rig structure` checks the seven folders and the one-way imports.
`python engine/hb.py rig words` refuses a product's word in the engine, read from the product's
`product/words.json`. Both run in CI on every push, with every drill.

## License

MIT.
