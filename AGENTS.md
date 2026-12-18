# Agent guidance

This repository currently owns workspace lifecycle commands. Trace dependency graph and execution behavior to phenix-stitch. Verify root workspace consumers before moving an entry point.

## Issues and pull requests

- Answer questions directly. Before filing, search open and closed issues and PRs in the owning and affected repositories. Reuse the matching thread.
- Report bugs and feature requests in issues with the expected outcome. For bugs, comment there with reproduction evidence and the cause or remaining uncertainty.
- Branch from verified `dev`. Open a PR to `dev` for a concrete diff. Link issues with `Refs owner/repo#N`. Keep review fixes on that PR. Report checks and gaps.
- Local work can proceed offline. Follow the [shared guide](https://github.com/matthis-k/phenix/blob/dev/CONTRIBUTING.md#from-report-to-acceptance) when publishing. Merge only with delegated authority. Keep issues open until acceptance on `main`.
- Before promotion, [reconcile documentation](https://github.com/matthis-k/phenix/blob/dev/CONTRIBUTING.md#reconcile-documentation). Squash topics into `dev` and releases into `main`. Merge `main` back into `dev` normally.
