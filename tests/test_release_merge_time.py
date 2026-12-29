"""tools/release.py release-merge-time prints the merge time of the PR of a commit only when that PR releases.

The real tool runs with GitHub's answers in place of `gh`, and without its waiting times.
"""
import contextlib
import importlib.util
import io
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
specification = importlib.util.spec_from_file_location("release", ROOT / "tools" / "release.py")
release = importlib.util.module_from_spec(specification)
specification.loader.exec_module(release)

REPOSITORY = "example/notes"
COMMIT = "a" * 40
MERGED_AT = "2026-11-21T10:00:00Z"


def pull_request(**changes):
    return {"merged_at": MERGED_AT, "merge_commit_sha": COMMIT, "base": {"ref": "main"},
            "head": {"repo": {"full_name": REPOSITORY}}, "labels": [{"name": "bug"}, {"name": "release"}], **changes}


class ReleaseMergeTimeTest(unittest.TestCase):
    def merge_time(self, *answers):
        """What the command prints when GitHub gives these answers one after the other."""
        output = io.StringIO()
        arguments = ["release.py", "release-merge-time", "--repository", REPOSITORY, "--commit", COMMIT]
        with mock.patch.object(release, "read_from_gh", side_effect=answers) as self.read_from_gh, \
                mock.patch.object(release.time, "sleep"), mock.patch("sys.argv", arguments), \
                contextlib.redirect_stdout(output):
            release.main()
        return output.getvalue().strip()

    def test_a_merged_labelled_pr_of_the_same_repository_releases(self):
        self.assertEqual(self.merge_time([pull_request()]), MERGED_AT)
        self.read_from_gh.assert_called_once_with("api", f"repos/{REPOSITORY}/commits/{COMMIT}/pulls")

    def test_every_other_pr_does_not_release(self):
        others = {
            "no label": {"labels": []},
            "a similar label": {"labels": [{"name": "release-notes"}]},
            "another base": {"base": {"ref": "develop"}},
            "a fork": {"head": {"repo": {"full_name": "someone/notes"}}},
            "a deleted fork": {"head": {"repo": None}},
        }
        for name, changes in others.items():
            with self.subTest(name):
                self.assertEqual(self.merge_time([pull_request(**changes)]), "")

    def test_another_labelled_pr_that_holds_the_commit_does_not_count(self):
        other = pull_request(merge_commit_sha="b" * 40)
        still_open = pull_request(merged_at=None)
        self.assertEqual(self.merge_time([other, still_open, pull_request(labels=[])]), "")

    def test_github_may_need_a_moment_to_link_the_commit(self):
        self.assertEqual(self.merge_time([], [], [pull_request()]), MERGED_AT)

    def test_a_commit_without_a_merged_pr_fails(self):
        with self.assertRaisesRegex(SystemExit, "no merged PR"):
            self.merge_time([], [], [])


if __name__ == "__main__":
    unittest.main()
