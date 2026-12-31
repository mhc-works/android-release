"""The shared workflow (.github/workflows/release.yml) gives each job only the secrets and rights it needs, refuses
everything but a merged and labelled PR of the same repository, and publishes only a verified bundle.

The files are read as text: the standard library has no YAML parser, and the checks are about words in the file.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = {path.name: path.read_text() for path in (ROOT / ".github" / "workflows").glob("*.yml")}
RELEASE = WORKFLOWS["release.yml"]
HEADER, JOBS_TEXT = RELEASE.split("\njobs:\n")
_, *names_and_texts = re.split(r"(?m)^  (\w+):\n", JOBS_TEXT)
JOBS = dict(zip(names_and_texts[::2], names_and_texts[1::2]))


def secrets_in(text):
    return set(re.findall(r"secrets\.(\w+)", text))


def permissions_of(job_text):
    return re.search(r"(?m)^    permissions:\n((?:      .+\n)+)", job_text)[1].split("\n")[:-1]


def steps_of(job_text):
    return re.split(r"(?m)^      - ", job_text)[1:]


def step_with(job_text, words):
    [step] = [step for step in steps_of(job_text) if words in step]
    return step


def shell_texts(workflow_text):
    """The text of every `run:`, on one line or as a block."""
    return re.findall(r"(?m)^ *(?:- )?run: (?!\|)(.+)$", workflow_text) + [
        block for _, block in re.findall(r"(?m)^( *)(?:- )?run: \|\n((?:\1  .*\n|\n)+)", workflow_text)]


class ReleaseWorkflowTest(unittest.TestCase):
    def test_the_jobs_run_one_after_the_other(self):
        self.assertEqual(list(JOBS), ["lookup", "check", "build", "publish"])
        self.assertNotIn("needs:", JOBS["lookup"])
        self.assertIn("    needs: lookup\n", JOBS["check"])
        self.assertIn("    needs: check\n", JOBS["build"])
        self.assertIn("    needs: [lookup, build]\n", JOBS["publish"])
        for forced_run in ("always()", "cancelled()", "failure()", "continue-on-error"):
            self.assertNotIn(forced_run, RELEASE)

    def test_only_a_push_to_main_whose_pr_releases_gets_past_the_first_job(self):
        # tests/test_release_merge_time.py checks which PR releases.
        self.assertIn("\n    if: github.event_name == 'push' && github.ref == 'refs/heads/main'\n", JOBS["lookup"])
        self.assertIn("release.py release-merge-time", JOBS["lookup"])
        self.assertIn("\n    if: needs.lookup.outputs.merged_at != ''\n", JOBS["check"])
        for job in ("build", "publish"):
            self.assertNotRegex(JOBS[job], r"(?m)^    if:")

    def test_exactly_the_jobs_with_secrets_use_the_protected_environment(self):
        for job, text in JOBS.items():
            environments = re.findall(r"(?m)^    environment: (\S+)", text)
            self.assertEqual(environments, ["release"] if secrets_in(text) else [], job)

    def test_the_jobs_before_the_build_see_no_secret(self):
        for job in ("lookup", "check"):
            self.assertNotIn("secrets", JOBS[job])

    def test_the_build_job_sees_only_the_upload_key_and_only_while_signing(self):
        upload_key_secrets = {"upload_keystore_base64", "upload_keystore_password"}
        self.assertEqual(secrets_in(JOBS["build"]), upload_key_secrets)
        self.assertEqual(secrets_in(step_with(JOBS["build"], "bundleRelease")), upload_key_secrets)
        self.assertEqual(JOBS["build"].count("secrets."), len(upload_key_secrets))

    def test_the_publish_job_sees_only_the_service_account(self):
        self.assertEqual(secrets_in(JOBS["publish"]), {"play_service_account_json"})
        upload_step = step_with(JOBS["publish"], "r0adkll/upload-google-play")
        self.assertIn("serviceAccountJsonPlainText: ${{ secrets.play_service_account_json }}", upload_step)
        # The only other mention tells whether the secret exists.
        self.assertIn("HAS_PLAY_SERVICE_ACCOUNT: ${{ secrets.play_service_account_json != '' }}", JOBS["publish"])
        self.assertEqual(JOBS["publish"].count("secrets."), 2)

    def test_no_secret_is_used_outside_the_jobs_or_passed_on_as_a_whole(self):
        self.assertNotIn("secrets.", HEADER)
        self.assertNotRegex(RELEASE, r"toJSON\(\s*secrets|secrets\[|secrets: inherit")

    def test_only_the_publish_job_may_write(self):
        self.assertIn("\npermissions: {}\n", HEADER)
        self.assertEqual([line.split(" #")[0] for line in permissions_of(JOBS["lookup"])],
                         ["      contents: read", "      pull-requests: read"])
        self.assertEqual(permissions_of(JOBS["check"]), ["      contents: read"])
        self.assertEqual(permissions_of(JOBS["build"]), ["      contents: read"])
        self.assertEqual([line.split(" #")[0] for line in permissions_of(JOBS["publish"])],
                         ["      contents: write", "      pull-requests: read"])

    def test_the_publish_job_runs_no_code_of_the_app(self):
        for words in ("gradle", "check_command"):
            self.assertNotIn(words, JOBS["publish"])

    def test_no_checkout_leaves_the_token_on_disk(self):
        for job in JOBS:
            checkouts = [step for step in steps_of(JOBS[job]) if "actions/checkout@" in step]
            self.assertTrue(checkouts)
            for checkout in checkouts:
                self.assertIn("persist-credentials: false", checkout)

    def test_the_signing_build_restores_no_cache(self):
        self.assertIn("cache-disabled: true", step_with(JOBS["build"], "gradle/actions/setup-gradle"))

    def test_the_keystore_file_exists_only_while_signing(self):
        signing_step = step_with(JOBS["build"], "bundleRelease")
        self.assertIn('ANDROID_KEYSTORE_FILE="$RUNNER_TEMP/', signing_step)
        self.assertLess(signing_step.index("trap 'rm -f"), signing_step.index("base64 -d"))

    def test_the_artifact_path_holds_no_input(self):
        # gradle_directory "." would put "/./" into it, which upload-artifact refuses.
        self.assertNotIn("inputs.", step_with(JOBS["build"], "actions/upload-artifact"))

    def test_the_bundle_is_verified_where_no_code_of_the_app_can_change_the_tools(self):
        self.assertNotIn("check_bundle.py", JOBS["build"])
        self.assertIn("check_bundle.py", JOBS["publish"])

    def test_publishing_verifies_the_bundle_then_tags_then_uploads(self):
        order = ["actions/download-artifact@", "check_bundle.py", "release.py\" next-version",
                 "notes --until", "push origin", "r0adkll/upload-google-play@"]
        positions = [JOBS["publish"].index(words) for words in order]
        self.assertEqual(positions, sorted(positions))

    def test_the_tag_is_set_also_without_a_service_account(self):
        self.assertNotRegex(step_with(JOBS["publish"], "push origin"), r"(?m)^        if:")

    def test_the_upload_goes_to_the_internal_track(self):
        self.assertIn("          tracks: internal\n", step_with(JOBS["publish"], "r0adkll/upload-google-play"))

    def test_the_tools_come_from_the_commit_of_the_workflow(self):
        for job in ("lookup", "build", "publish"):
            checkout = step_with(JOBS[job], "job.workflow_repository")
            self.assertIn("repository: ${{ job.workflow_repository }}", checkout)
            self.assertIn("ref: ${{ job.workflow_sha }}", checkout)


class EveryWorkflowTest(unittest.TestCase):
    def test_every_action_is_pinned_to_a_commit(self):
        for name, text in WORKFLOWS.items():
            uses = re.findall(r"(?m)^\s*(?:- )?uses: (\S+)(.*)$", text)
            self.assertTrue(uses, name)
            for action, comment in uses:
                self.assertRegex(action, r"@[0-9a-f]{40}$", name)
                self.assertRegex(comment, r"^ # v\d+\.\d+\.\d+$", f"{name}: {action} needs its version in a comment")

    def test_no_expression_reaches_the_shell_text(self):
        action = (ROOT / "review-fix-push" / "action.yml").read_text()
        for name, text in {**WORKFLOWS, "action.yml": action}.items():
            shell = shell_texts(text)
            self.assertTrue(shell, name)
            self.assertEqual(len(shell), len(re.findall(r"(?m)^ *(?:- )?run: ", text)), name)
            for command in shell:
                self.assertNotIn("${{", command, name)


if __name__ == "__main__":
    unittest.main()
