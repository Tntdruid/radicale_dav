#!/bin/sh
# Prints GitHub release notes for a version: its CHANGELOG.md section plus
# install/update instructions.
#
#   sh .github/release-notes.sh 2.2 > notes.md
set -eu

version=$1
repo=https://github.com/Tntdruid/radicale_dav

# The "## <version> — <date>" section, up to the next "## " heading.
changes=$(awk -v v="$version" '
    /^## / { if (found) exit; if ($2 == v) { found = 1; next } }
    found { print }
' CHANGELOG.md | sed -e '/./,$!d')

if [ -z "$changes" ]; then
    echo "No CHANGELOG.md section for $version" >&2
    exit 1
fi

cat <<NOTES
## What's new

$changes

## Install or update

- **Existing installs:** DirectAdmin → Plugin Manager → **Update**. This only
  replaces the plugin files; Radicale and your calendars are untouched.
- **New installs:** follow the [install guide]($repo#install).
- **Radicale itself** is updated separately, as root:
  \`sh scripts/update_radicale.sh\` in the plugin directory.

**Full changelog:** [CHANGELOG.md]($repo/blob/v$version/CHANGELOG.md)
NOTES
