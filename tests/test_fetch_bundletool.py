"""tools/fetch-bundletool.sh installs nothing that lacks the pinned checksum. A fake `curl` stands in for the network."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FAKE_CURL = """#!/usr/bin/env bash
while [ "$1" != -o ]; do shift; done
echo "not bundletool" > "$2"
"""


class FetchBundletoolTest(unittest.TestCase):
    def test_a_download_with_another_checksum_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            fake_curl = Path(folder, "commands", "curl")
            fake_curl.parent.mkdir()
            fake_curl.write_text(FAKE_CURL)
            fake_curl.chmod(0o755)
            target = Path(folder, "download", "bundletool.jar")
            result = subprocess.run([str(ROOT / "tools" / "fetch-bundletool.sh"), str(target)], capture_output=True,
                                    text=True, timeout=60,
                                    env={**os.environ, "PATH": f"{fake_curl.parent}{os.pathsep}{os.environ['PATH']}"})
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("SHA-256", result.stderr)
            self.assertEqual(list(target.parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
