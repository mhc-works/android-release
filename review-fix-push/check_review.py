#!/usr/bin/env python3
"""Passes when a pull request changes only documentation, or when /review-fix-push has reviewed its newest commit.

action.yml runs it with GITHUB_REPOSITORY, PULL_REQUEST_NUMBER, HEAD_SHA, DEFAULT_BRANCH and GH_TOKEN in the environment.
The proof of a review is a comment with the line `<!-- review-fix-push: <head SHA> -->` by an author who may write to
the repository. Exits 1 without the proof, and also when GitHub does not answer.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from release import read_from_gh  # noqa: E402

# A whole line: a writer who quotes a stranger's comment does not prove a review.
REVIEW_MARKER = re.compile(r"^<!-- review-fix-push: ([0-9a-f]{40}) -->[ \t]*\r?$", re.MULTILINE)
COMPARE_FILE_LIMIT = 300  # GitHub lists no more files of a comparison
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")


def is_documentation(path):
    return path.endswith(".md") or path == "LICENSE" or (path.startswith("docs/") and path.endswith(IMAGE_SUFFIXES))


def changes_only_documentation(repository, default_branch, head):
    """GitHub keeps the result at the commit, for every pull request with it. So the commit counts, compared with the
    default branch, and not the file list of one pull request: that depends on its target and on later pushes."""
    files = read_from_gh("api", f"repos/{repository}/compare/{quote(default_branch, safe='')}...{head}")["files"]
    if not files or len(files) >= COMPARE_FILE_LIMIT:  # an empty or cut list proves nothing
        return False
    # The old name counts too: code renamed to .md is a change of code.
    return all(is_documentation(name) for file in files for name in (file["filename"], file.get("previous_filename"))
               if name)


def may_write(repository, login):
    try:
        answer = read_from_gh("api", f"repos/{repository}/collaborators/{quote(login)}/permission")
    except subprocess.CalledProcessError as error:
        if "HTTP 404" in error.stderr:  # some bots and deleted accounts
            return False
        raise
    return answer["permission"] in ("admin", "write")  # `maintain` arrives as `write`


def reviewed_commits(repository, number):
    """The commits in the markers of authors who may write, oldest comment first. Anyone can comment on a public repo."""
    pages = read_from_gh("api", "--paginate", "--slurp", f"repos/{repository}/issues/{number}/comments?per_page=100")
    markers = [(commit, comment["user"]["login"]) for page in pages for comment in page if comment["user"]
               for commit in REVIEW_MARKER.findall(comment["body"] or "")]
    writers = {login for login in {login for _, login in markers} if may_write(repository, login)}
    return [commit for commit, login in markers if login in writers]


def fail(message):
    print("::error::" + " ".join(message.split()))  # one line: GitHub cuts the message at a line end
    sys.exit(1)


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    number = os.environ["PULL_REQUEST_NUMBER"]
    head = os.environ["HEAD_SHA"]
    try:
        if changes_only_documentation(repository, os.environ["DEFAULT_BRANCH"], head):
            print("Only documentation changes: no review by /review-fix-push needed.")
            return
        reviewed = reviewed_commits(repository, number)
    except (subprocess.SubprocessError, ValueError) as error:
        fail(f"The check could not read the pull request, run it again: {error} {getattr(error, 'stderr', None) or ''}")
    if head in reviewed:
        print(f"/review-fix-push has reviewed the newest commit {head}.")
        return
    state = f"reviewed {reviewed[-1]}, newest is {head}" if reviewed else f"no review found, newest is {head}"
    fail(f"This pull request changes source code and /review-fix-push has not reviewed its newest commit ({state}). "
         f"Run /review-fix-push on pull request {number} again.")


if __name__ == "__main__":
    main()
