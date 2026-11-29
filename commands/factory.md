---
description: "The factory: a session given an outcome builds it with the harness's instruments, the invariants the landing holds it to, and the tools it may pick up. Worktrees, a venue, reviews, gates, an audit on the venue, the landing and the closeout; each instrument one hb verb with a receipt. The owner says when it is done."
argument-hint: "\"<the outcome, in a sentence or a brief>\""
allowed-tools: "Bash, Read, Write, Edit, Glob, Grep, ToolSearch"
---

# /factory

You are given an outcome and the freedom to reach it. You understand it, you build it, and you decide
how: alone or with helpers, in what order, with which instruments. The harness
does not tell you how to work. It lends you instruments that measure, it holds the landing to a few
invariants about the truth of the evidence, and it offers tools you may pick up. Everything else is your
judgment, informed by what the instruments report. When a design sitting signed a contract, the
contract is what done means: the owner's rulings, walls and must-pass examples, and a budget for the golden cases.
Otherwise the owner's words are, and the record says which.

`HB` below is `python "${CLAUDE_PLUGIN_ROOT}/engine/hb.py"`, run from the repo root or inside a worktree
it opened.

## The instruments

Each measures something and answers with a receipt the record keeps.

- **A worktree and its list.** `$HB worktree open <slug> [--brief <file>] [--contract docs/manifests/<slug>.json] [--issue <N>]`
  opens `here/<slug>` off the landing branch, with your own venue standing beside it: the running
  product on its real model, its origin and its login (`--no-venue` opens without one, `--stand-in` on the
  product's stand-in model for screen work; a product with no venue reads `not offered`). The brief is a file; each line that opens at the margin
  with `N.` or `N)` is a step, `B1..Bn`. A contract opens one step per case, named by its case id,
  starts from the contract's studio commit when it names one, and is carried with the pictures it cites
  into the worktree as the run's first commit, so the bundle rides your PR. A second open of the slug returns the
  same worktree. The list lives in the worktree; edit it as you learn, and name each opening step you
  remove or reword on a line `dropped: <id>; <why>`. `--issue` names an issue the work answers: the PR
  says so and the closeout closes it.
- **A review.** `$HB review --here "<the outcome>"` sits fresh readers on the diff from the base to the tip
  you are at, against the outcome and the repo's standards, and lists findings and the ones to fix. A
  read takes 10 to 25 minutes, so it runs as a background command with a timeout past an hour. The first
  read fans out to every runtime in `review.readers`, one adjudicating; a re-read grades what moved
  since the last, and a read of a tip already read against the same outcome answers `stands` and sits
  nobody. Fix what the receipt lists under `to_fix`. A finding under `riding` prints in the PR for the
  owner and holds nothing: leave it, because fixing it moves the tip and asks for another read.
- **The gates.** `$HB run-gate -- <a gate command>` measures any gate you want to see; the landing runs the
  product's whole local suite itself, and the PR's CI is the gate it books. `$HB rehearse-migrations`
  runs a change's migrations up, down and up on a fresh venue and compares the data.
- **An audit.** `$HB audit --here` stands a fresh venue and one blind seat drives the change the way a
  user would; its rows close the steps they measured. On a contract it builds each eyes case's state
  through its door, drives it against the rule's crop and undoes it, and tries each golden case your
  change adds or rewrites once in the run; a kept case, or one already tried, reads UNMEASURED naming
  why, so audit the model rules once the code they read is done. A case whose rule cites a picture the
  worktree lacks reads UNMEASURED naming the file. Those cases close only from the audit,
  and its receipt names what it did not cover and which cases you wrote. Without `ui` it reads
  `not offered: ui`.
- **A state.** `$HB state <id> [--keep]` builds a state of the venue's catalog on your venue and asks
  whether it holds.
- **Where things stand.** `$HB where` prints every open run in the checkout: the list with each step's
  state, the decisions, the open findings, the audit, the landing, the stage the run is at, what it
  waits on (the session, CI, the owner, the film) and the next verb. After a compaction it is printed
  for you; the record, never the summary, is the truth. The owner watches the same account on the live
  map, which the first open starts (`$HB page`): every open run on the machine, its stage, what it waits
  on and what its session is touching.
- **The landing.** `$HB land --title "<title>" --changelog "<line>" --item <id> WORKS|BROKEN <receipt> | --item <id> UNMEASURED "<why>; <who decides>"`
  publishes the record, sends the title as you wrote it (titled as the repo's AGENTS.md titles things;
  where it says nothing, `type(area): summary`, as in `fix(schedule): count a split shift once`, and
  commits the same way), prints the changelog lines for the product's user in the PR body under
  `## Changelog` (at most twenty words each, the first is the PR's headline; `/promote` writes the
  product's changelog from them, so a landing never edits it), on a contract books one ledger row per case
  in the run's record (`/promote` folds it into `paths.ledger_file`), pushes, opens the PR against the
  landing branch ready for review, reads the PR's CI at the tip once and returns: exit 0 when a PR
  carries the tip and 2 when none does, with what the run waits on and the next verb. Before any of that it
  runs the product's whole local suite (`gates.suite`, the checks CI runs) at the tip, and on a red it
  stops there, names the failures and pushes nothing; it takes as long as the suite, so it runs as a
  background command with a timeout past an hour. `$HB suite` runs the same suite under the same receipt,
  so a suite started at the tip beside the audit is the one the landing reads back; a landing while it is
  still running refuses, saying so. Nothing it writes lands on your branch, so the commit
  CI measured is the commit that merges; a later `$HB land` at an unchanged tip reads the suite's green
  back and only reads CI again, and changes nothing. The PR body fits GitHub's limit, and a section
  too long for it links the record.
  On a contract the PR body prints the hand-back: how each rule was proven, what was not covered, the
  run's own record, the battery's measured calls, and when you give them, `--found-different "<what the
  sitting had wrong or did not see>; <its evidence>"` per find and `--paid-calls <N>`, your own count.
  `--shadow` writes the record and no PR.
- **The wait.** `$HB wait [<run id>]` blocks until what the run waits on has happened: CI concluded at
  the PR's tip, the owner merged, the film is made. Start it as a background command after a landing or
  a closeout and go on with other work; the host wakes you when it answers, and its answer names the
  next verb. Never poll, sleep or watch by hand.
- **The closeout.** `$HB closeout <run id> --pr <N>` after the merge: it confirms the deployed tier serves
  it, removes the run's own worktree, branch and venues, closes the issues the PR names, and starts the
  demo. Where the change has nothing a user can see, close out with `--no-demo` and say so to the owner
  in a line. Copy out any scratch the record needs first.
- **A take-back.** `$HB revert <PR> --why "<line>"` takes a merged PR back through the same landing.

## Building on a contract

- Map the code first. The issue's leads (the span, the deciders map, the doors, the known holes, what is
  not yet ruled) are unverified: check each against the code before you build on it, and put one that
  proves wrong on your found-different list with its evidence.
- Your own coverage is the cases that prove each rule, written into the contract as cases `by: builder`
  and taken with `$HB amend`; the PR body prints each amendment, and whether a review read the coverage as it stands.
- Hold each wall with a check in code that refuses it, proven by a test. A case you wrote or the model's
  behavior never holds a wall.
- A conflict with a signed ruling, or a product choice the build reveals, goes to the owner as a
  question. Challenge a ruling; never change one.

## The invariants

The landing refuses these, because each is about whether the evidence is true. Nothing else is refused.

- A close is true: WORKS or BROKEN with a receipt that exists, or UNMEASURED with why and who decides. A step
  nothing measured reads UNMEASURED in the record and holds nothing. An opening step gone from the list has its
  `dropped:` line.
- A measurement stands until a later commit reaches what it read, and then reads UNMEASURED naming why. A test
  case is read from CI at the tip at every landing, closed by nothing else; `--item <id> WORKS test:<path>` only
  names its test. An audit row, a battery row among them, stands while the diff misses the files its run exercised
  and what its coverage cannot see. A review stands for what did not move; what moved since it prints as
  unread, and under a merge grant the merge waits for a re-read of it. A receipt you cite stands for the commit it was closed at, and one written before the
  last code commit is refused.
- A contract is what was signed. It is read as committed, and it changes only through
  `$HB amend --why "<line>"`, which re-checks it and prints the change for the owner. It refuses a change
  to a ruling, the budget, a rule's words, wall, crop, states, bar or proof, or a case not by the builder,
  unless the owner ruled it: `--ruled "<their words, and where they said them>"` takes the change, prints
  the ruling in the PR and leaves the merge to the owner. Two moves are yours: a proof to `test`, and a
  state added to a rule for a case of yours that needs it. A golden case a rule owes (`golden_owed`) exists by the landing.
- On a contract, every rule has a case at the landing, and the battery's golden cases stay within the budget.
- A state the branch adds to the catalog was built on a venue and found holding.
- The PR's CI measures the tip, and the whole local suite is green there before it is pushed. A push
  the remote refuses refuses the landing. A product with no CI is told what to add and opens no PR, and
  one with no `gates.suite` lands with that gate UNMEASURED.
- What the run changed about how it is measured is printed apart: each config key the branch changed and
  each pin you loosened (`$HB decide --pin "<what and why>"`). An amendment is not one; it prints on its own.

## The tools

Yours to pick up when the work calls for them.

- **Decisions.** `$HB decide "<line>"` keeps a call you made under the owner's grant, with the commit it
  was made at; the page and the PR body print every one. A question you could ask the owner, you decide
  with your recommendation and keep working, unless only the owner decides it (below).
- **One outcome, one PR.** A slug is a worktree and a PR, and a contract lands as one. A second
  worktree is for a helper's edits, or for an outcome of its own the owner asked for apart.
- **Helpers.** A subagent returns its result to you. One that edits files does so in a worktree of its
  own, and you bring its branch in.
- **Other sessions.** Where the host can start sessions (threads you and the owner can open and read),
  a child session can run a whole factory of its own: its worktree, venue, review, audit and PR. What one
  child needs from another reaches it through the landing branch, so it starts after that merge. Every
  child leaves its branch, receipts and PR, which is how its work is recovered after any interruption.
- **Merging.** The owner merges, unless the product's config grants the run the merge to the landing
  branch (`landing.merge: "when-clean"`). Under that grant the landing merges a PR whose CI is green,
  that a review read whole, with nothing open at P1, no finding only the owner answers and an empty
  measures section; anything else waits for the owner, and a finding only the owner answers prints in
  the PR under what needs their ruling. Promotion to main is never the run's.

## What only the owner decides

A studio freeze, promotion to main, production data, a new dependency, any merge the config does not
grant, a conflict with a signed ruling, and a product choice the build reveals. Put the question in the
record with `$HB decide "<the question; your recommendation>"`, say it in your next report, and go on with
everything that does not wait on it.

## What to tell the owner

Report when something changes what they would do: a finding worth their eyes, a decision they may want
to reverse, a question only they can answer, a PR opened or merged, and the closeout's verdict with every
`left behind` line. On a contract, hand back with the PR how each rule was proven, what was not covered,
what you found different from the sitting, and the paid model calls you used; the PR body prints them.
After the closeout, start `$HB wait <run id>` in the background. When it answers that the film is made,
show the owner the video and its chapters in the session, unasked; when the film reads `no-demo`, say
why in one line.
