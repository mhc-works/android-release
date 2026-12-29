#!/usr/bin/env python3
"""Refuses a release bundle that is not the expected app, version and signature.

    check_bundle.py --bundletool JAR --package-name NAME --version-name NAME --version-code CODE
                    --upload-key-sha256 FINGERPRINT BUNDLE

The fingerprint is the public SHA-256 of the upload key's certificate, with or without colons. Needs a JDK on the PATH.
Exits 0 when everything matches, 1 with one line per difference, 2 for a wrong argument.
"""
import argparse
import re
import subprocess
import sys
import xml.etree.ElementTree as ElementTree

ANDROID_NAMESPACE = "{http://schemas.android.com/apk/res/android}"
COMMAND_TIMEOUT_SECONDS = 120

# `jarsigner -verify -strict` adds up one bit per problem. An upload key is self-signed, so Java always reports the
# certificate chain. Every other bit (changed file, unsigned file) is a real problem.
JARSIGNER_UNTRUSTED_CHAIN = 4


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS)


def normalized_fingerprint(text):
    fingerprint = text.replace(":", "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{64}", fingerprint):
        raise argparse.ArgumentTypeError("a SHA-256 fingerprint has 64 hexadecimal digits")
    return fingerprint


def manifest_differences(arguments):
    dumped = run("java", "-jar", arguments.bundletool, "dump", "manifest", "--bundle", arguments.bundle)
    if dumped.returncode != 0:
        return [f"bundletool cannot read the bundle: {dumped.stderr.strip()}"]
    manifest = ElementTree.fromstring(dumped.stdout)
    compared = (("package name", manifest.get("package"), arguments.package_name),
                ("version name", manifest.get(ANDROID_NAMESPACE + "versionName"), arguments.version_name),
                ("version code", manifest.get(ANDROID_NAMESPACE + "versionCode"), arguments.version_code))
    return [f"wrong {what}: the bundle has {found}, expected {expected}"
            for what, found, expected in compared if found != expected]


def signature_differences(arguments):
    verified = run("jarsigner", "-verify", "-strict", arguments.bundle)
    if verified.returncode & ~JARSIGNER_UNTRUSTED_CHAIN:
        return [f"the signature does not cover the whole bundle (jarsigner exit code {verified.returncode})"]
    certificates = run("keytool", "-printcert", "-jarfile", arguments.bundle).stdout
    fingerprints = [normalized_fingerprint(found) for found in re.findall(r"SHA256: ([0-9A-F:]+)", certificates)]
    if not fingerprints:
        return ["the bundle has no signature"]
    if fingerprints != [arguments.upload_key_sha256]:
        return [f"not signed with the upload key alone: the bundle has {', '.join(fingerprints)}, "
                f"expected {arguments.upload_key_sha256}"]
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for option in ("--bundletool", "--package-name", "--version-name", "--version-code"):
        parser.add_argument(option, required=True)
    parser.add_argument("--upload-key-sha256", required=True, type=normalized_fingerprint)
    parser.add_argument("bundle")
    arguments = parser.parse_args()
    differences = manifest_differences(arguments) + signature_differences(arguments)
    if differences:
        sys.exit("\n".join(f"check_bundle.py: {difference}" for difference in differences))
    print(f"{arguments.package_name} {arguments.version_name} ({arguments.version_code}), signed with the upload key")


if __name__ == "__main__":
    main()
