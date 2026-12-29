# Security

The workflow in this repository handles the upload keys and the Google Play service accounts of the Android apps of mhc-works. A security bug here can give someone else a way to publish an app. Report it privately, not in a public issue.

## How to report

Use the private vulnerability reporting of GitHub: open the Security tab of [mhc-works/android-release](https://github.com/mhc-works/android-release) and choose **Report a vulnerability**. Only the maintainers see the report.

Describe what is affected, the steps to reproduce it, and what an attacker could do with it.

## What counts

- A way to start a release without a merged and labelled pull request of the same repository.
- A way for a job, a log or an artifact to expose a secret.
- A way to upload another bundle than the one that the workflow verified.
- Private data or a secret in this repository or its history.

## What happens next

You get a reply within 7 days. The fix goes into `main` with credit to you, unless you prefer to stay anonymous. Give the fix time to reach the app repositories before you publish details: each of them pins a commit of this workflow.
