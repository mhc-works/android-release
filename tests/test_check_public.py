"""tools/check_public.py finds private values in text and never repeats a private term.

The values that must be found are put together at run time, so this file passes the check itself.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_public  # noqa: E402


class ScanTextTest(unittest.TestCase):
    def scan(self, text, terms=()):
        allowlist = check_public.Allowlist("host example.com\nip 192.0.2.")
        return [(line, kind) for line, kind, _ in check_public.scan_text(text, allowlist, terms)]

    def test_private_values_are_found_with_their_line(self):
        for kind, private_value in (("host name", ".".join(["nas", "somewhere", "de"])),
                                    ("email address", "@".join(["person", ".".join(["somewhere", "de"])])),
                                    ("IP address", ".".join(["10", "1", "2", "3"])),
                                    ("MAC address", ":".join(["a4"] * 6)),
                                    ("phone number", "+49" + "1" * 9),
                                    ("IPv6 address", "2003" + ":e1:789a::"),
                                    ("home path", "/home" + "/someone")):
            with self.subTest(kind):
                self.assertEqual(self.scan(f"clean\nvalue {private_value} here"), [(2, kind)])

    def test_allowed_values_pass(self):
        self.assertEqual(self.scan("docs.example.com, someone@example.com, 192.0.2.10"), [])

    def test_a_private_term_is_found_but_not_repeated(self):
        [(line, kind, what)] = check_public.scan_text("In Atlantis", check_public.Allowlist(""), ["atlantis"])
        self.assertEqual((line, kind), (1, "private term"))
        self.assertNotIn("atlantis", what.lower())

    def test_the_output_names_place_and_kind_but_not_the_value(self):
        # The logs of the CI are public.
        private_host = ".".join(["nas", "somewhere", "de"])
        with tempfile.NamedTemporaryFile("w", suffix=".md") as leaking_file:
            leaking_file.write(f"see {private_host}\n")
            leaking_file.flush()
            checked = subprocess.run([ROOT / "tools" / "check_public.py", leaking_file.name], capture_output=True,
                                     text=True, timeout=60)
        self.assertEqual(checked.returncode, 1, checked.stderr)
        self.assertIn(":1: host name", checked.stdout)
        self.assertNotIn(private_host, checked.stdout + checked.stderr)


if __name__ == "__main__":
    unittest.main()
