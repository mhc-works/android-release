#!/usr/bin/env python3
"""Computes what a release of an Android app needs, from git and the date.

    release.py next-version [--date YYYY-MM-DD]
    release.py notes [--until ISO_TIME]
    release.py release-merge-time --repository OWNER/NAME --commit SHA

Run next-version and notes inside the git repository of the app; release-merge-time runs anywhere.

next-version prints "<version name> <version code>", for example "2026.11.28.1 26112801": the name is
YYYY.MM.DD.N (Europe/Berlin date, N the day's running number from the existing release tags, vYYYY.MM.DD.N), the code
YYMMDDNN.
Exits 1 when N would pass 99, and when the newest release tag is not in HEAD's history: a rerun of an older release
after a newer one would ship older code under a higher version code. A rerun on the commit that was already tagged is
allowed.

notes prints the "what's new" text: the titles of the PRs merged into main since the last release tag before
HEAD (read through `gh`, so it needs GH_TOKEN or a login), oldest first, one per line, cut at a line end to 500
characters (Play's limit). With --until it lists only those merged at or before that time. No PR since the tag: one default line.

release-merge-time prints when the PR with this merge commit was merged, if that PR releases: into main, from a branch
of the same repository, with the label `release`. Otherwise it prints nothing. It exits 1 when GitHub knows no merged PR
for the commit.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

RELEASE_TIME_ZONE = "Europe/Berlin"

MAX_RELEASES_PER_DAY = 99
MAX_NOTES_CHARACTERS = 500
DEFAULT_NOTE = "Improvements and fixes."
GH_READ_ATTEMPTS = 3
GH_TIMEOUT_SECONDS = 60
GIT_TIMEOUT_SECONDS = 30
MAX_PULL_REQUESTS = 100
RELEASE_BRANCH = "main"
RELEASE_LABEL = "release"
# GitHub can need a moment after the merge until it links the commit to its PR.
PULL_REQUEST_LOOKUP_DELAYS_SECONDS = (5, 15)

# Only vYYYY.MM.DD.N: an app repository may have other tags, such as v1.2.3 for a server.
RELEASE_TAG = re.compile(r"v\d{4}\.\d{2}\.\d{2}\.\d+")


def git(*arguments):
    return subprocess.run(["git", *arguments], capture_output=True, text=True, check=True,
                          timeout=GIT_TIMEOUT_SECONDS).stdout.strip()


def release_tags(*selection):
    """The release tags that `git tag` selects, newest first."""
    tags = git("tag", "--list", "--sort=-v:refname", *selection).split()
    return [tag for tag in tags if RELEASE_TAG.fullmatch(tag)]


def next_version(day):
    day_prefix = f"v{day:%Y.%m.%d}."
    taken = [int(tag.removeprefix(day_prefix)) for tag in release_tags()
             if tag.startswith(day_prefix)]
    number = max(taken, default=0) + 1
    if number > MAX_RELEASES_PER_DAY:
        sys.exit(f"release.py: {day:%Y-%m-%d} already has {MAX_RELEASES_PER_DAY} releases; wait for tomorrow")
    return f"{day:%Y.%m.%d}.{number}", f"{day:%y%m%d}{number:02d}"


def newest_release_tag_is_in_head():
    """True when there is no release tag yet, or the newest one (by version) is HEAD or one of its ancestors."""
    return release_tags()[:1] == release_tags("--merged", "HEAD")[:1]


def utc_text(iso_time):
    """An ISO time as UTC in the one format GitHub prints, so two of them compare as text."""
    return datetime.datetime.fromisoformat(iso_time).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_from_gh(*arguments):
    """The JSON answer of a reading gh command; a failed read is tried again, after 1 s and then 2 s."""
    command = ["gh", *arguments]
    for attempt in range(GH_READ_ATTEMPTS):
        try:
            return json.loads(subprocess.run(command, capture_output=True, text=True, check=True,
                                             timeout=GH_TIMEOUT_SECONDS).stdout)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == GH_READ_ATTEMPTS - 1:
                raise
            time.sleep(2 ** attempt)


def merged_pull_requests(gh_search_arguments):
    """The merged PRs into main as gh lists them."""
    return read_from_gh("pr", "list", "--state", "merged", "--base", RELEASE_BRANCH, "--limit", str(MAX_PULL_REQUESTS),
                        "--json", "title,mergedAt,mergeCommit", *gh_search_arguments)


def pull_request_merged_as(repository, commit):
    for delay_seconds in (*PULL_REQUEST_LOOKUP_DELAYS_SECONDS, None):
        for pull_request in read_from_gh("api", f"repos/{repository}/commits/{commit}/pulls"):
            if pull_request["merged_at"] and pull_request["merge_commit_sha"] == commit:
                return pull_request
        if delay_seconds is not None:
            time.sleep(delay_seconds)
    sys.exit(f"release.py: GitHub knows no merged PR for the commit {commit}; run it again if there is one")


def release_merge_time(repository, commit):
    pull_request = pull_request_merged_as(repository, commit)
    head_repository = pull_request["head"]["repo"] or {}  # null when the fork is deleted
    releases = (pull_request["base"]["ref"] == RELEASE_BRANCH and head_repository.get("full_name") == repository
                and RELEASE_LABEL in [label["name"] for label in pull_request["labels"]])
    return pull_request["merged_at"] if releases else ""


def notes(until=None):
    # Without the tags on HEAD itself: a failed upload leaves one there, and its rerun needs the same notes again.
    earlier_release_tags = release_tags("--merged", "HEAD", "--no-contains", "HEAD")
    gh_search_arguments = []
    since = ""
    tag_commit = ""
    if earlier_release_tags:
        tag_commit = git("rev-list", "-n", "1", earlier_release_tags[0])
        since = utc_text(git("log", "-1", "--format=%cI", tag_commit))
        gh_search_arguments = ["--search", f"merged:>={since}"]
    # shortcut: the limit drops the oldest PRs when more were merged since the last tag; the cut at
    # MAX_NOTES_CHARACTERS keeps far fewer anyway. Upgrade to paging if a release ever spans more PRs.
    pull_requests = merged_pull_requests(gh_search_arguments)
    # ISO timestamps in one format compare as text. The tag sits on its release PR's merge commit, but GitHub records
    # that PR as merged a second or two after the commit's time, so it is dropped by its merge commit, not by time.
    # `until` (the release PR's merge time) keeps out a PR merged after it: a later PR belongs to the next release.
    until_utc = until and utc_text(until)
    titles = [pr["title"] for pr in sorted(pull_requests, key=lambda pr: pr["mergedAt"])
              if pr["mergedAt"] > since and (not until_utc or pr["mergedAt"] <= until_utc)
              and (pr.get("mergeCommit") or {}).get("oid") != tag_commit]
    text = ""
    for title in titles or [DEFAULT_NOTE]:
        if len(text) + len(title) + 1 > MAX_NOTES_CHARACTERS:
            break
        text += title + "\n"
    return text or (titles[0][:MAX_NOTES_CHARACTERS - 1] + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    version_command = commands.add_parser("next-version", help="print the next version name and code")
    version_command.add_argument("--date", type=datetime.date.fromisoformat,
                                 help="the day to number (default: today in Europe/Berlin)")
    notes_command = commands.add_parser("notes", help="print the what's new text from the PRs merged since the last tag")
    notes_command.add_argument("--until", help="ISO time: leave out PRs merged after it (the merge time of the release PR)")
    merge_time_command = commands.add_parser("release-merge-time",
                                             help="print the merge time of the PR of a commit, if that PR releases")
    merge_time_command.add_argument("--repository", required=True, help="OWNER/NAME of the app repository")
    merge_time_command.add_argument("--commit", required=True, help="full SHA of the merge commit")
    arguments = parser.parse_args()
    if arguments.command == "next-version":
        if not newest_release_tag_is_in_head():
            sys.exit("release.py: a newer release is already tagged after this commit; merge again instead of rerunning")
        print(*next_version(arguments.date or datetime.datetime.now(ZoneInfo(RELEASE_TIME_ZONE)).date()))
    elif arguments.command == "notes":
        print(notes(arguments.until), end="")
    elif arguments.command == "release-merge-time":
        print(release_merge_time(arguments.repository, arguments.commit))


if __name__ == "__main__":
    main()
