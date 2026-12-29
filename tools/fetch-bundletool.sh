#!/usr/bin/env bash
# Puts the pinned bundletool of Google at the given path: tools/fetch-bundletool.sh <target.jar>
# A file that is already there with the right checksum is kept.
set -euo pipefail

BUNDLETOOL_VERSION=1.18.3
BUNDLETOOL_SHA256=a099cfa1543f55593bc2ed16a70a7c67fe54b1747bb7301f37fdfd6d91028e29

bundletool_jar=${1:?usage: fetch-bundletool.sh <target.jar>}

has_pinned_checksum() { echo "$BUNDLETOOL_SHA256  $1" | sha256sum --check > /dev/null 2>&1; }

if has_pinned_checksum "$bundletool_jar"; then exit 0; fi

mkdir -p "$(dirname "$bundletool_jar")"
downloaded_jar=$(mktemp "$bundletool_jar.XXXXXX")
trap 'rm -f "$downloaded_jar"' EXIT
curl -sSfL --retry 3 --retry-all-errors --connect-timeout 15 --max-time 120 -o "$downloaded_jar" \
  "https://github.com/google/bundletool/releases/download/$BUNDLETOOL_VERSION/bundletool-all-$BUNDLETOOL_VERSION.jar"
if ! has_pinned_checksum "$downloaded_jar"; then
  echo "fetch-bundletool: the download does not have the pinned SHA-256; nothing installed" >&2
  exit 1
fi
mv "$downloaded_jar" "$bundletool_jar"
