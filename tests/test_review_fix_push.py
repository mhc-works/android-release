"""review-fix-push/check_review.py lets source code pass only with a review of the newest commit by someone who may write.

The real script runs with GitHub's answers in place of `gh`.
"""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
specification = importlib.util.spec_from_file_location("check_review", ROOT / "review-fix-push" / "check_review.py")
check_review = importlib.util.module_from_spec(specification)
specification.loader.exec_module(check_review)

REPOSITORY = "example/notes"
HEAD = "a" * 40
OLDER = "b" * 40
COMPARISON = f"repos/{REPOSITORY}/compare/release%2Fmain...{HEAD}"
COMMENTS = f"repos/{REPOSITORY}/issues/7/comments?per_page=100"
CODE = [{"filename": "app/Main.kt"}]


def comment(commit, login="writer"):
    return {"user": {"login": login}, "body": f"Reviewed.\n<!-- review-fix-push: {commit} -->"}


def permission_path(login):
    return f"repos/{REPOSITORY}/collaborators/{login}/permission"


def gh_error(status):
    return subprocess.CalledProcessError(1, ["gh"], stderr=f"gh: Some message\n(HTTP {status})")


class ReviewFixPushTest(unittest.TestCase):
    def check(self, files, *comment_pages, answers=()):
        """Whether the check passes, and what it prints. `answers` replaces answers of GitHub, by path."""
        github = {COMPARISON: {"files": files}, COMMENTS: list(comment_pages) or [[]],
                  permission_path("writer"): {"permission": "write"}, **dict(answers)}

        def gh(command, **options):
            self.assertIn("timeout", options)
            path = command[-1]
            self.assertEqual("--paginate" in command, path == COMMENTS)
            answer = github[path]
            if isinstance(answer, Exception):
                raise answer
            return mock.Mock(stdout=json.dumps(answer))

        environment = {"GITHUB_REPOSITORY": REPOSITORY, "PULL_REQUEST_NUMBER": "7", "HEAD_SHA": HEAD,
                       "DEFAULT_BRANCH": "release/main"}
        output = io.StringIO()
        with mock.patch("subprocess.run", side_effect=gh), mock.patch("time.sleep"), \
                mock.patch.dict("os.environ", environment), contextlib.redirect_stdout(output):
            try:
                check_review.main()
            except SystemExit as stopped:
                self.assertEqual(stopped.code, 1)
                self.assertRegex(output.getvalue(), r"\A::error::.+\n\Z")
                return False, output.getvalue()
        return True, output.getvalue()

    def assert_passes(self, *arguments, **options):
        passed, output = self.check(*arguments, **options)
        self.assertTrue(passed, output)
        return output

    def assert_fails(self, *arguments, **options):
        passed, output = self.check(*arguments, **options)
        self.assertFalse(passed, output)
        return output

    def test_only_documentation_needs_no_review(self):
        names = ["README.md", "app/notes.md", "LICENSE", "docs/a.png", "docs/deep/b.svg"]
        self.assertIn("Only documentation", self.assert_passes([{"filename": name} for name in names]))
        self.assert_passes([{"filename": "docs/new.md", "previous_filename": "old.md"}])

    def test_everything_else_needs_a_review(self):
        for name in ("app/Main.kt", ".github/workflows/ci.yml", "app/icon.png", "app/docs/icon.png", "docs/build.py",
                     "app/LICENSE", "notes.md/run.py"):
            with self.subTest(name):
                self.assert_fails([{"filename": "README.md"}, {"filename": name}])

    def test_code_renamed_to_documentation_is_code(self):
        self.assert_fails([{"filename": "docs/main.md", "previous_filename": "tools/main.py"}])

    def test_a_cut_or_empty_file_list_is_code(self):
        self.assert_passes([{"filename": "README.md"}] * 299)
        self.assert_fails([{"filename": "README.md"}] * 300)
        self.assert_fails([])

    def test_a_review_of_the_newest_commit_passes(self):
        self.assertIn(HEAD, self.assert_passes(CODE, [comment(HEAD)]))
        self.assert_passes(CODE, [comment(HEAD)], answers={permission_path("writer"): {"permission": "admin"}})

    def test_a_review_on_the_second_page_of_comments_counts(self):
        self.assert_passes(CODE, [{"user": None, "body": None}, comment(OLDER)], [comment(HEAD)])

    def test_without_a_review_the_error_says_what_to_do(self):
        output = self.assert_fails(CODE)
        self.assertIn(f"no review found, newest is {HEAD}", output)
        self.assertIn("Run /review-fix-push on pull request 7 again.", output)

    def test_a_review_of_an_older_commit_is_only_a_hint(self):
        self.assertIn(f"reviewed {OLDER}, newest is {HEAD}", self.assert_fails(CODE, [comment(OLDER)]))

    def test_a_marker_by_someone_who_may_not_write_does_not_count(self):
        answers = {"read": {"permission": "read"}, "none": {"permission": "none"}, "404": gh_error(404)}
        for name, answer in answers.items():
            with self.subTest(name):
                stranger = {permission_path("stranger"): answer}
                self.assertIn("no review found", self.assert_fails(CODE, [comment(HEAD, "stranger")], answers=stranger))
                self.assert_passes(CODE, [comment(HEAD, "stranger"), comment(HEAD)], answers=stranger)

    def test_the_brackets_of_a_bot_are_escaped(self):
        self.assert_fails(CODE, [comment(HEAD, "helper[bot]")],
                          answers={permission_path("helper%5Bbot%5D"): gh_error(404)})

    def test_only_a_marker_on_its_own_line_counts(self):
        for body, passes in ((f"<!-- review-fix-push: {HEAD} -->\r\nReviewed.", True),
                             (f"> <!-- review-fix-push: {HEAD} -->\nWhat is this?", False),
                             (f"Write <!-- review-fix-push: {HEAD} --> here.", False)):
            with self.subTest(body):
                self.assertEqual(self.check(CODE, [{"user": {"login": "writer"}, "body": body}])[0], passes)

    def test_a_failure_of_github_fails_the_check(self):
        failures = {"error": gh_error(500), "forbidden": gh_error(403), "timeout": subprocess.TimeoutExpired("gh", 60)}
        for path in (COMPARISON, COMMENTS, permission_path("writer")):
            for name, failure in failures.items():
                with self.subTest(path=path, failure=name):
                    self.assertIn("could not read", self.assert_fails(CODE, [comment(HEAD)], answers={path: failure}))


if __name__ == "__main__":
    unittest.main()
