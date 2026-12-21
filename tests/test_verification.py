"""PR metadata, dependency selection and handoff behavior."""

from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from scripts import preview, verification


def pull(number, *, repo="matthis-k/phenix-de", **changes):
    entry = dict(app="phenix-shell", head="a" * 40, requires=[], state="ready",
                 check=f"Try action {number} and check the menu stays open.")
    entry.update(changes)
    return dict(number=number, repo=repo, source=repo, head="a" * 40, draft=False,
                body="## Test\r\n```phenix-check\r\n" + json.dumps(entry) + "\r\n```\r\n")


class QueueTests(unittest.TestCase):
    def plans(self, *pulls):
        self.log = []
        return list(dict(verification.batches(pulls, self.log.append)).values())

    def test_isolate_bad_stacks(self):
        plans = self.plans(pull(163, requires=[161]), pull(161, state="blocked", reason="device"),
                           pull(1, requires=[2]), pull(2, requires=[1]), pull(3))
        self.assertEqual([pr["pr"] for pr in plans[0]["prs"]], [3])
        self.assertIn("needs #161", str(self.log))
        self.assertIn("cycle", str(self.log))

    def test_stale_draft_external_or_untracked(self):
        draft, external, other = pull(1), pull(2), pull(3)
        draft["draft"] = True
        external["source"] = "someone/phenix-de"
        other["body"] = None
        self.assertFalse(self.plans(draft, external, other, pull(4, head="b" * 40)))
        self.assertIn("head changed", str(self.log))
        self.assertIn("untracked", str(self.log))

    def test_awaiting_and_failed_are_not_reissued(self):
        self.assertFalse(self.plans(pull(1, state="awaiting", preview="c" * 40),
                                    pull(2, state="failed", preview="c" * 40, reason="jumps"),
                                    pull(3, state="confirmed", preview="c" * 40)))
        self.assertIn("jumps", str(self.log))

    def test_evidence_and_unambiguous_metadata(self):
        duplicate = pull(2)
        duplicate["body"] *= 2
        self.assertFalse(self.plans(pull(1, state="confirmed"), duplicate, pull(3, check="")))
        self.assertEqual(len([s for s in self.log if "held" in s]), 3)

    def test_groups_by_repo_and_app(self):
        plans = self.plans(pull(1), pull(2, app="another"), pull(1, repo="matthis-k/phenix"),
                           pull(3, app="another", requires=[1]))
        self.assertEqual(len(plans), 3)
        self.assertIn("needs #1", str(self.log))

    def test_confirmed_dependency_is_in_build_only(self):
        plan, = self.plans(pull(163, requires=[161]), pull(161, state="confirmed", preview="c" * 40))
        self.assertEqual([item["pr"] for item in plan["prs"]], [161, 163])
        output = StringIO()
        with patch.object(preview, "repository", return_value=plan["repo"]), \
             patch.object(preview, "remote_refs", side_effect=lambda refs: refs), \
             patch.object(preview, "git"), \
             patch.object(preview, "compose", return_value="a" * 40), redirect_stdout(output):
            preview.preview(plan, None)
        self.assertIn("1. [ ] #163", output.getvalue())
        self.assertNotIn("Try action 161", output.getvalue())

    def test_paginated_github_cli(self):
        rows = [pull(1), pull(2)]
        with patch.object(verification.subprocess, "run") as run:
            run.return_value.stdout = "\n".join(map(json.dumps, rows))
            self.assertEqual(verification.pull_requests("matthis-k/phenix-de"), rows)
            self.assertIn("--paginate", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
