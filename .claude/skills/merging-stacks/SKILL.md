---
name: merging-stacks
description: Use before merging ANY pull request in this repo, because most PRs here arrive as stacks (W1-W4 lanes, L-stacks, gh-stack linked chains). Triggers on "merge the PR", "merge the stack", "C-14/C-27/C-59 merge list", or whenever a PR's base is another PR's branch. Stops you from merging PR-by-PR and waiting for restacks.
type: skill
---

# Merging stacks

**Never merge stacked PRs one by one.** The stack is one unit and GitHub
merges it as one:

```bash
gh stack merge <top-pr-number> --merge --yes   # everything up to and including it
gh stack merge --yes                           # the whole stack of the current branch
```

`gh stack` is installed (`github/gh-stack` v0.3.0). Choose the method with
`--merge`, `--squash`, `--rebase` or `--merge-method`; use `--merge` for stacks
here (ancestry keeps the chain intact).

## Why

- It is **one atomic operation**: all PRs merge together or none does.
- No manual restacking between merges: the stack tool rebases the upper PRs
  after each merge, so merging PR-by-PR means re-verifying new heads and
  waiting for their CI again, per layer.
- `gh pr merge` **refuses** stacked PRs ("must be merged using the asynchronous
  merge REST API"), and the REST `merge-async` endpoint merges downstack PRs
  implicitly - a half-known behaviour. Use the extension.

## What it checks

Only basic state (open, not a draft) is checked first; GitHub evaluates branch
protection and repository rules during the merge and reports a failure back.
A still-pending CI run therefore fails the merge - retry when it is green.
With a merge queue, the stack is queued and may land in several groups.

## After a stack merge

```bash
gh stack sync --prune           # update the local stack, drop merged branches
gh issue comment <issue> --body "C-<n> done: <merge shas in order>"
```

The merge shas are on each PR (`gh pr view <n> --json mergeCommit`).

## What NOT to do

- `for n in …; do gh pr merge $n; done` - the reason this skill exists.
- `gh api -X PUT …/pulls/<n>/merge` - refused for stacks.
- Merging a PR whose head changed since you reviewed it without
  `git range-diff <old base>..<old head> origin/master..<new head>` (every
  commit must show `=`).
