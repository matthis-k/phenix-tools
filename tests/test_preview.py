"""Offline tests with real Git history and a local stand-in for GitHub."""

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import preview


class PreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        git = preview.git
        git("init", "-q", "-b", "dev")
        git("config", "user.email", "test@example.org")
        git("config", "user.name", "Preview test")
        git("init", "--bare", "-q", "remote.git")
        git("remote", "add", "origin", "remote.git")
        self.base = self.commit("README", "initial")
        git("switch", "-qc", "crash")
        self.crash = self.commit("popup", "stable")
        git("switch", "-qc", "height", self.base)
        self.height = self.commit("height", "available")
        git("switch", "-q", "dev")
        self.dev = self.commit("later", "keep")
        git("push", "-q", "origin", "dev", "crash:refs/pull/161/head", "height:refs/pull/163/head")
        self.plan = {
            "repo": "matthis-k/phenix-de", "app": "phenix-shell",
            "prs": [
                {"pr": 163, "head": self.height, "requires": [161], "check": "Check height"},
                {"pr": 161, "head": self.crash, "requires": [], "check": "Open tray"},
            ],
        }
        mocking = patch.object(preview, "repository", return_value=self.plan["repo"])
        mocking.start()
        self.addCleanup(mocking.stop)

    def commit(self, path, text):
        Path(path).write_text(text + "\n")
        preview.git("add", path)
        preview.git("commit", "-qm", text)
        return preview.git("rev-parse", "HEAD")

    def render(self, publish=None):
        output = StringIO()
        with redirect_stdout(output):
            preview.preview(self.plan, publish)
        return output.getvalue()

    def test_batch(self):
        git = preview.git
        Path("README").write_text("local edits")
        git("add", "README")
        Path("README").write_text("other edits")
        index = git("write-tree")
        local = self.render()
        self.assertNotIn("nix run", local)
        self.assertEqual(git("ls-remote", "origin", "refs/heads/preview/*"), "")
        tree = local.splitlines()[2].split()[1]
        output = self.render(tree)
        tip = output.splitlines()[1].split()[1]
        self.assertIn(f"/{tip}#phenix-shell", output)
        self.assertLess(output.index("Open tray"), output.index("Check height"))
        self.assertEqual(git("ls-tree", "--name-only", tip).splitlines(),
                         ["README", "height", "later", "popup"])
        self.assertEqual(git("rev-parse", "HEAD"), self.dev)
        self.assertEqual(git("write-tree"), index)
        self.assertEqual(Path("README").read_text(), "other edits")
        self.assertEqual(git("ls-remote", "origin", "refs/heads/dev").split()[0], self.dev)

    def test_missing_and_cyclic_prerequisites(self):
        self.plan["prs"][1]["requires"] = [163]
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.render()
        self.plan["prs"].pop()
        with self.assertRaisesRegex(ValueError, "missing PR #161"):
            self.render()

    def test_landed_prerequisite_and_fast_forward(self):
        self.plan["prs"].pop()
        self.plan["prs"][0]["requires"] = [self.crash]
        with self.assertRaisesRegex(ValueError, "on dev"):
            self.render()
        preview.git("switch", "-q", "height")
        preview.git("merge", "-q", "--no-edit", "dev", "crash")
        head = preview.git("rev-parse", "HEAD")
        preview.git("push", "-q", "origin", "HEAD:refs/pull/163/head")
        self.plan["prs"][0].update(head=head, requires=[self.dev])
        self.assertIn(f"/{head}#phenix-shell", self.render())

    def test_reviewed_input_required(self):
        self.plan["prs"][0]["head"] = "dev"
        with self.assertRaisesRegex(ValueError, "full commit SHA"):
            self.render()
        self.plan["prs"][0]["head"] = self.height
        self.plan["prs"].append(self.plan["prs"][0])
        with self.assertRaisesRegex(ValueError, "repeated PR"):
            self.render()

    def test_repository_mismatch(self):
        self.plan["repo"] = "matthis-k/phenix"
        with self.assertRaisesRegex(ValueError, "different repository"):
            self.render()

    def test_moved_pr(self):
        self.plan["prs"][0]["head"] = self.base
        with self.assertRaisesRegex(ValueError, "refs/pull/163/head"):
            self.render()

    def test_dev_moves_during_composition(self):
        compose = preview.compose

        def advance(*args):
            self.commit("new", "new dev")
            preview.git("push", "-q", "origin", "dev")
            return compose(*args)

        with patch.object(preview, "compose", advance):
            with self.assertRaisesRegex(ValueError, "refs/heads/dev"):
                self.render()

    def test_conflict(self):
        self.commit("height", "conflict")
        preview.git("push", "-q", "origin", "dev")
        with self.assertRaisesRegex(ValueError, "cannot integrate #163"):
            self.render()

    def test_wrong_tree_never_publishes(self):
        with self.assertRaisesRegex(ValueError, "tree changed"):
            self.render("1" * 40)
        self.assertEqual(preview.git("ls-remote", "origin", "refs/heads/preview/*"), "")


if __name__ == "__main__":
    unittest.main()
