# android-release

The shared release workflow of the Android apps of mhc-works, and the shared check `review-fix-push`. The contract with a caller is in `README.md`.

## This repository is public

Files, commit messages, issues and pull requests hold no real host name, address, account, key or private person's name. Use `example.com` and `com.example.notes`.

## Check

Run `tools/check.sh` before every push. Enable the hooks once per clone: `git config core.hooksPath .githooks`. Never skip one with `--no-verify`.

## Rules for the release workflow

- Each job gets only the secrets and rights of its row in the table in `README.md`. `tests/test_release_workflow.py` enforces it.
- A job with a secret uses the environment `release`. The trigger stays the push to `main`: GitHub refuses the environment to every run of a PR, also after its merge.
- Values of a caller or a PR reach a shell only through `env`, never as `${{ }}` in the shell text.
- Pin every action to a full commit SHA with its version in a comment. The organisation allows only the actions of GitHub and a fixed list. This workflow uses `gradle/actions/*` and `r0adkll/upload-google-play` from it.
- An input, a secret or a Gradle property is a public interface: the app repositories depend on its name.
