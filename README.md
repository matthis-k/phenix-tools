# Phenix tools

This flake aggregates Phenix command-line tools without duplicating their implementations. `phenix-stitch` remains the sole source of repository graph and ordered-execution behavior.

`phenix-workspace` consumes Stitch's read-only workspace inventory and performs the local lifecycle operations that do not belong in Stitch:

```sh
phenix-workspace init
phenix-workspace clean
phenix-workspace clean --apply
phenix-workspace nix flake check
phenix-workspace nix develop
```

The wrapper clones missing repositories into the root-owned workspace, fast-forwards clean repositories, and removes only obsolete clones carrying its private marker.

The `nix` command changes to the workspace root and forwards the requested Nix subcommand with `git+file:` overrides for every local Phenix flake. Dirty tracked changes are evaluated immediately without changing the production lock file. Newly created source files must be added to Git's index, but do not need to be committed.

`dev` and `check` remain convenience aliases for `nix develop` and `nix flake check`.

## Read the shared verification queue

Agents add a single `phenix-check` block to each PR needing manual checks.
The [shared guide](https://github.com/matthis-k/phenix/blob/dev/CONTRIBUTING.md#shared-verification-queue)
defines states, evidence and ownership. Each agent updates the PR description
when its head or verification status changes. GitHub tracks CI independently.

Run the read-only scanner with Python 3.9+ and an authenticated GitHub CLI.
For example, from a phenix-de checkout, review the queue and prepare the
Shell batch in a private temporary directory.

```sh
tools="$HOME/phenix/repos/phenix-tools/scripts"
python3 -B "$tools/verification.py" matthis-k/phenix-de matthis-k/phenix-canvas
batch="$(mktemp -d)"
python3 -B "$tools/verification.py" --plan matthis-k/phenix-de#phenix-shell > "$batch/plan.json" &&
  python3 -B "$tools/preview.py" "$batch/plan.json"
```

The scanner groups open dev PRs by repository and app. Diagnostics go to
stderr. Only ready checks and their ready or confirmed prerequisites enter
the plan. An invalid stack is held separately. The preview helper checks
landed SHAs against dev, tests for conflicts and prints only outstanding
checks. If composition fails, isolate the stack and prepare independent
checks separately. Review the selected changes, device requirements,
confirmation evidence and provider pins before sharing. Refresh the queue
before publication. The helpers never edit PR descriptions or authorize a
merge.

Without GitHub CLI credentials use `--snapshot PATH` instead of repository
arguments. Supply a JSON array from a fresh read of open dev PRs. Each
object contains `repo` and `source` (base and head owner/name), `number`,
`head` (full SHA), `draft` (boolean) and `body` (PR description). A snapshot
is local input. Recheck live PR state before handoff.

## Prepare a manual preview

The coordinating agent runs [preview.py](scripts/preview.py) inside the
product checkout with Python 3.9+, Git 2.38+ and a Git identity. The tester
gets a pinned Nix command and a checklist. No checkout or Git commands are
needed on the test device.

Review the selected PRs and their runtime dependencies. Save a local plan
outside the checkout. This illustrative plan uses the historical tray
example. Replace the numbers and placeholders with open PRs and reviewed
40-character head SHAs.

```json
{
  "repo": "matthis-k/phenix-de",
  "app": "phenix-shell",
  "prs": [
    {"pr": 163, "head": "<height SHA>", "requires": [161],
     "check": "Open a tall submenu. It should use the screen before scrolling."},
    {"pr": 161, "head": "<popup SHA>", "requires": [],
     "check": "Open and close the tray menu three times. The shell should stay up."}
  ]
}
```

Each `requires` entry is a PR number in this batch or a full commit SHA
that must already be on dev. When a prerequisite lands, remove its PR and
use its squash SHA. The agent checks PR status and actual behavior. Git
ancestry alone cannot detect reverts, squash equivalence or implicit
dependencies.

```sh
tool="$HOME/phenix/repos/phenix-tools/scripts/preview.py"
python3 "$tool" /tmp/plan.json
```

The helper reads current dev and PR heads from origin, combines them using
Git objects without checking anything out and checks the diff. It stops on
missing dependencies, changed heads or conflicts. If the result already
exists at a remote tip, it prints the handoff immediately. Otherwise inspect
the printed revisions with `git diff DEV_SHA PREVIEW_SHA` and run affected
checks in a separate worktree. When authorized, rerun with the printed
`--publish TREE` argument. Only the reviewed tree can be published, under a
new `preview/<commit>` branch. The final command pins the published commit.
If refs move during publication, refresh the plan before sharing anything.

If only a GitHub integration can write, use its Git data API to create the
same tree from the base and the reviewed diff, preserving deletions, binary
blobs and file modes. Compare the returned tree SHA to the local one before
creating a preview commit with dev and the selected heads as parents. Create
a fresh preview ref, verify the published commit and recheck all remote tips.
Give the tester the **published** SHA, which can differ from the local one.

Use one plan per repository. The helper does not infer dependencies, run
Nix, monitor PRs, refresh topic branches or merge into dev. The coordinator
checks effective provider pins and adds any cross-repository overrides and
service restart instructions before handoff. Keep the printed input SHAs
with the results. Follow the [shared workflow](https://github.com/matthis-k/phenix/blob/dev/CONTRIBUTING.md#work-in-parallel).

Run the offline Git tests with `python3 -B -m unittest discover -s tests -v`.
