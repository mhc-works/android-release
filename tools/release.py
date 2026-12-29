#!/usr/bin/env python3
"""Computes what a release of an Android app needs, from git and the date.

    release.py next-version [--date YYYY-MM-DD]
    release.py notes [--until ISO_TIME]

Run it inside the git repository of the app.

next-version prints "<version name> <version code>", for example "2026.11.28.1 26112801": the name is
YYYY.MM.DD.N (Europe/Berlin date, N the day's running number from the existing release tags, vYYYY.MM.DD.N), the code
YYMMDDNN.
Exits 1 when N would pass 99, and when the newest release tag is not in HEAD's history: a rerun of an older release
after a newer one would ship older code under a higher version code. A rerun on the commit that was already tagged is
allowed.

notes prints the "what's new" text: the titles of the PRs merged into main since the last release tag before
HEAD (read through `gh`, so it needs GH_TOKEN or a login), oldest first, one per line, cut at a line end to 500
characters (Play's limit). With --until it lists only those merged at or before that time. No PR since the tag: one default line.
"""
import argparse
import datetime
import json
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

# Only vYYYY.MM.DD.N: an app repository may have other tags, such as v1.2.3 for a server.
RELEASE_TAG_GLOB = "v[0-9][0-9][0-9][0-9].[0-9][0-9].[0-9][0-9].[0-9]*"


def git(*arguments):
    return subprocess.run(["git", *arguments], capture_output=True, text=True, check=True,
                          timeout=GIT_TIMEOUT_SECONDS).stdout.strip()


def release_tags(*selection):
    """The release tags that `git tag` selects, newest first."""
    return git("tag", "--list", RELEASE_TAG_GLOB, "--sort=-v:refname", *selection).split()


def next_version(day):
    day_prefix = f"v{day:%Y.%m.%d}."
    taken = [int(tag.removeprefix(day_prefix)) for tag in release_tags()
             if tag.startswith(day_prefix) and tag.removeprefix(day_prefix).isdigit()]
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


def merged_pull_requests(gh_search_arguments):
    """The merged PRs into main as gh lists them; a failed read is tried again, after 1 s and then 2 s."""
    command = ["gh", "pr", "list", "--state", "merged", "--base", "main", "--limit", str(MAX_PULL_REQUESTS),
               "--json", "title,mergedAt,mergeCommit", *gh_search_arguments]
    for attempt in range(GH_READ_ATTEMPTS):
        try:
            return json.loads(subprocess.run(command, capture_output=True, text=True, check=True,
                                             timeout=GH_TIMEOUT_SECONDS).stdout)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == GH_READ_ATTEMPTS - 1:
                raise
            time.sleep(2 ** attempt)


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
    notes_command.add_argument("--until", help="ISO time: leave out PRs merged after it (the release's merge commit time)")
    arguments = parser.parse_args()
    if arguments.command == "next-version":
        if not newest_release_tag_is_in_head():
            sys.exit("release.py: a newer release is already tagged after this commit; merge again instead of rerunning")
        print(*next_version(arguments.date or datetime.datetime.now(ZoneInfo(RELEASE_TIME_ZONE)).date()))
    elif arguments.command == "notes":
        print(notes(arguments.until), end="")


if __name__ == "__main__":
    main()
