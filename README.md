# android-release

The shared release workflow of the Android apps of mhc-works. A merged pull request with the label `release` brings the app, checked and signed, to the internal test of Google Play. The repository also holds the check [review-fix-push](#the-check-review-fix-push) for every repository of mhc-works.

New app? Start with [the first release](docs/first-release.md).

## What it does

| Job | Task | Secrets | Rights of the token |
| --- | --- | --- | --- |
| Look up the pull request | Finds the pull request of the commit and its label | none | read the code and pull requests |
| Check | Runs the check command of the app on the merge commit | none | read the code |
| Build and sign | Sets the version, builds and signs the bundle | upload key and its password | read the code |
| Verify, tag and publish | Verifies the bundle, sets the tag, uploads the bundle; never runs code of the app | service account | write the tag, read pull requests |

If a job fails, the next one does not start.

- **Trigger.** The workflow releases only a pull request that is merged into `main`, has the label `release` and comes from the same repository. Otherwise it skips the other jobs. A commit pushed to `main` without a pull request fails in the first job and never releases. The workflow runs on the push to `main` that the merge causes.
- **Secrets.** They belong in the environment `release` of the app repository, which admits only the branch `main`. A workflow on another branch or in an open pull request cannot read them. A pull request cannot read them after its merge either, so the trigger is the push. The environment is only as strong as `main`: whoever may merge there can release, and the merged code sees the upload key.
- **Version.** `versionName` is `YYYY.MM.DD.N` and `versionCode` is `YYMMDDNN`, with the date in Berlin. `N` counts the releases of the day by their tags `vYYYY.MM.DD.N`; it ignores other tags.
- **Verification.** The package name, the version and the signature of the bundle must match, or the workflow sets no tag and uploads nothing. The last job verifies, because code of the app could manipulate the tools in the build job.
- **Release notes.** The titles of the pull requests since the last tag, at most 500 characters.
- **Without a service account.** The workflow sets the tag, keeps the signed bundle as the artifact `signed-release-bundle` and says so in the summary of the run. You upload the bundle by hand, but only from a green run: the artifact of a failed run is not verified.

## Use it in an app

### 1. Read the version and the key in Gradle

The build of the app reads these values. The module is `app`, the task is `bundleRelease`, and the JDK is 17.

| Kind | Name | Holds |
| --- | --- | --- |
| Gradle property | `releaseVersionName` | for example `2026.12.28.1` |
| Gradle property | `releaseVersionCode` | for example `26122801` |
| Environment variable | `ANDROID_KEYSTORE_FILE` | path of the keystore; the file exists only while Gradle runs |
| Environment variable | `ANDROID_KEYSTORE_PASSWORD` | password of the keystore and the key |

### 2. Call the workflow

Add `.github/workflows/release.yml` to the repository of the app:

```yaml
name: Release

on:
  push:
    branches: [main]
    # Optional: release only when the pull request changes the app.
    paths: ['android/**', '!**/*.md']

permissions: {}

jobs:
  release:
    # One release at a time. The others wait in the order of their merges, and none is cancelled.
    concurrency:
      group: release
      queue: max
    # The most that a job of the shared workflow may get. Each job takes only its part.
    permissions:
      contents: write
      pull-requests: read
    uses: mhc-works/android-release/.github/workflows/release.yml@<full commit SHA> # main, YYYY-MM-DD
    with:
      package_name: com.example.notes
      gradle_directory: android
      check_command: scripts/check.sh
      upload_key_sha256: <SHA-256 fingerprint of the upload key>
      release_notes_language: en-US
    # From the environment `release`: GitHub reads them in the job that uses the environment.
    secrets:
      upload_keystore_base64: ${{ secrets.ANDROID_KEYSTORE_BASE64 }}
      upload_keystore_password: ${{ secrets.ANDROID_KEYSTORE_PASSWORD }}
      play_service_account_json: ${{ secrets.PLAY_SERVICE_ACCOUNT_JSON }}
```

Create the environment `release` before the first call, as [the first release](docs/first-release.md#2-store-the-upload-key-as-secrets) shows. If it is missing, GitHub creates it without protection. Store the secrets only there, not as secrets of the repository.

Name the three secrets one by one. Never use `secrets: inherit`.

| Input | Holds |
| --- | --- |
| `package_name` | Application ID of the app |
| `gradle_directory` | Folder with `gradlew`, relative to the root of the repository; `.` for the root |
| `check_command` | Check command of the app; it runs in the Gradle folder |
| `upload_key_sha256` | Public fingerprint of the upload key, with or without colons |
| `release_notes_language` | A language of the store listing, for example `de-DE` |

## When a release fails

| What failed | What to do |
| --- | --- |
| No run exists | A commit message of the pull request contains `[skip ci]` or a similar marker, or the path filter of the app left the change out. Merge again with the label `release` and without the marker |
| The other jobs were skipped, the label was missing | Set the label `release` on the merged pull request and choose "Re-run all jobs" |
| Look up the pull request | GitHub did not know the pull request of the commit yet. Choose "Re-run all jobs". After a direct push there is no pull request: ignore the failure |
| Check, Build and sign, or the verification | Nothing is published and no tag exists. For a passing problem, choose "Re-run failed jobs". Otherwise merge a fix with the label `release` |
| The upload | The tag exists, so its number is used up. Choose "Re-run all jobs": the release gets a new number |
| "a newer release is already tagged" | An old run cannot repeat after a newer release. Merge again with the label `release` |

Keep `queue: max`. Without it GitHub keeps only one waiting run, so a third release in a row cancels the second one.

If you merge a new release after a failed upload instead of repeating the run, its notes leave out the titles of the failed release.

## The check review-fix-push

It fails while a pull request changes source code and the skill `/review-fix-push` has not reviewed its newest commit. Make `review-fix-push` a required check of `main`, so that nobody can merge before the review.

- **Marker.** After the review the skill writes a comment on the pull request with the line `<!-- review-fix-push: <full SHA of the newest commit> -->`. It counts only if its author may write to the repository. A new commit needs a new review.
- **Documentation.** A pull request passes without a review if its newest commit, compared with the default branch, changes only `*.md` files, images (`png`, `jpg`, `jpeg`, `gif`, `svg`, `webp`) under `docs/` in the root, and `LICENSE` in the root. Everything else is source code, also workflows and configuration. For a renamed file the old name counts too. From 300 changed files on, a review is always needed.
- **Failures.** If GitHub does not answer, the check fails. Run it again.

Add `.github/workflows/review-fix-push.yml` to the repository:

```yaml
name: review-fix-push

# A comment does not start the check. After the comment, set the label `review-fix-push`: it starts the check again. If
# the label is already there, remove it first. `edited` covers a changed target branch.
on:
  pull_request:
    types: [opened, synchronize, reopened, edited, labeled]

permissions:
  contents: read # the changed files
  pull-requests: read # the comments

jobs:
  review-fix-push:
    name: review-fix-push
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: mhc-works/android-release/review-fix-push@<full commit SHA> # main, YYYY-MM-DD
```

The check protects against forgetting the review, not against intent:

- Whoever may write to the repository can write the comment without a review.
- Any pull request, also from a fork, can change this workflow, or add another one with a job of the same name, and so switch the check off. Review every change under `.github/workflows/` yourself.

## Work on this repository

`tools/check.sh` runs every check and test. It needs JDK 17, Python 3 and the Android SDK (`ANDROID_HOME`, default `~/Android/Sdk`). See [CONTRIBUTING.md](CONTRIBUTING.md).

Licence: [AGPL-3.0-or-later](LICENSE).
