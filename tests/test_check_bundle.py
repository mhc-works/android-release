"""tools/check_bundle.py accepts the bundle that was asked for and refuses every other one.

The test makes a real small bundle (aapt2, bundletool) and signs it with throwaway keys (keytool, jarsigner).
It needs JDK 17 and the Android SDK (ANDROID_HOME, default ~/Android/Sdk).
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUNDLETOOL = ROOT / ".cache" / "bundletool.jar"
ANDROID_HOME = Path(os.environ.get("ANDROID_HOME") or os.path.expanduser("~/Android/Sdk"))
THROWAWAY_PASSWORD = "throwaway"

PACKAGE = "com.example.notes"
VERSION_NAME = "2026.12.28.1"
VERSION_CODE = "26122801"
MANIFEST = f"""<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{PACKAGE}"
    android:versionCode="{VERSION_CODE}" android:versionName="{VERSION_NAME}">
  <uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/>
  <application android:hasCode="false"/>
</manifest>"""


def run(*command):
    return subprocess.run([str(part) for part in command], check=True, capture_output=True, text=True, timeout=120).stdout


def newest_in_sdk(pattern):
    """The match with the highest version number in its path."""
    return max(ANDROID_HOME.glob(pattern), key=lambda path: [int(number) for number in re.findall(r"\d+", str(path))])


class CheckBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.folder, ignore_errors=True)
        run(ROOT / "tools" / "fetch-bundletool.sh", BUNDLETOOL)
        cls.unsigned_bundle = cls.make_unsigned_bundle()
        cls.upload_key_fingerprint = cls.make_key("upload")
        cls.other_key_fingerprint = cls.make_key("other")
        cls.signed_bundle = cls.sign(cls.unsigned_bundle, "upload")

    @classmethod
    def make_unsigned_bundle(cls):
        manifest_file = cls.folder / "AndroidManifest.xml"
        manifest_file.write_text(MANIFEST)
        linked_file = cls.folder / "linked.zip"
        run(newest_in_sdk("build-tools/*/aapt2"), "link", "--proto-format", "-o", linked_file,
            "-I", newest_in_sdk("platforms/android-*/android.jar"), "--manifest", manifest_file)
        module_file = cls.folder / "base.zip"
        with zipfile.ZipFile(linked_file) as linked, zipfile.ZipFile(module_file, "w") as module:
            module.writestr("manifest/AndroidManifest.xml", linked.read("AndroidManifest.xml"))
        bundle_file = cls.folder / "unsigned.aab"
        run("java", "-jar", BUNDLETOOL, "build-bundle", f"--modules={module_file}", f"--output={bundle_file}")
        return bundle_file

    @classmethod
    def make_key(cls, name):
        """Makes a throwaway key and returns its SHA-256 fingerprint as keytool prints it."""
        keystore_options = ("-keystore", cls.folder / f"{name}.jks", "-storepass", THROWAWAY_PASSWORD, "-alias", name)
        run("keytool", "-genkeypair", *keystore_options, "-keyalg", "RSA", "-keysize", "2048", "-dname", f"CN={name}")
        return re.search(r"SHA256: (\S+)", run("keytool", "-list", "-v", *keystore_options))[1]

    @classmethod
    def sign(cls, bundle_file, key_name):
        signed_file = cls.folder / f"{bundle_file.stem}-{key_name}.aab"
        run("jarsigner", "-keystore", cls.folder / f"{key_name}.jks", "-storepass", THROWAWAY_PASSWORD,
            "-signedjar", signed_file, bundle_file, key_name)
        return signed_file

    def check(self, bundle_file=None, **changed):
        expected = {"package_name": PACKAGE, "version_name": VERSION_NAME, "version_code": VERSION_CODE,
                    "upload_key_sha256": self.upload_key_fingerprint, **changed}
        options = [f"--{name.replace('_', '-')}={value}" for name, value in expected.items()]
        return subprocess.run([sys.executable, str(ROOT / "tools" / "check_bundle.py"), f"--bundletool={BUNDLETOOL}",
                               *options, str(bundle_file or self.signed_bundle)],
                              capture_output=True, text=True, timeout=120)

    def assert_refused(self, result, reason):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(reason, result.stderr)

    def test_the_expected_bundle_is_accepted(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_fingerprint_without_colons_in_lower_case_is_accepted(self):
        result = self.check(upload_key_sha256=self.upload_key_fingerprint.replace(":", "").lower())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_wrong_package_name_is_refused(self):
        self.assert_refused(self.check(package_name="com.example.other"), "package name")

    def test_a_wrong_version_name_is_refused(self):
        self.assert_refused(self.check(version_name="2026.12.28.2"), "version name")

    def test_a_wrong_version_code_is_refused(self):
        self.assert_refused(self.check(version_code="26122802"), "version code")

    def test_a_wrong_signing_key_is_refused(self):
        self.assert_refused(self.check(self.sign(self.unsigned_bundle, "other")), "upload key")

    def test_a_second_signature_beside_the_upload_key_is_refused(self):
        self.assert_refused(self.check(self.sign(self.signed_bundle, "other")), "upload key")

    def test_an_unsigned_bundle_is_refused(self):
        self.assert_refused(self.check(self.unsigned_bundle), "signature")

    def test_a_file_added_after_signing_is_refused(self):
        changed_bundle = self.folder / "added.aab"
        shutil.copy(self.signed_bundle, changed_bundle)
        with zipfile.ZipFile(changed_bundle, "a") as bundle:
            bundle.writestr("base/assets/added.txt", "added")
        self.assert_refused(self.check(changed_bundle), "signature")

    def test_a_file_changed_after_signing_is_refused(self):
        changed_bundle = self.folder / "changed.aab"
        with zipfile.ZipFile(self.signed_bundle) as signed, zipfile.ZipFile(changed_bundle, "w") as changed:
            for name in signed.namelist():
                content = signed.read(name)
                changed.writestr(name, content + b"\0" if name == "BundleConfig.pb" else content)
        self.assert_refused(self.check(changed_bundle), "signature")

    def test_an_expected_fingerprint_that_is_no_sha256_is_refused(self):
        result = self.check(upload_key_sha256="AB:CD")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("64 hexadecimal digits", result.stderr)


if __name__ == "__main__":
    unittest.main()
