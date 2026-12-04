#!/bin/sh
# Runs CrowdSec's own hubtests for the Radicale parser and scenario, on a
# server with CrowdSec installed (cscli + crowdsec). Run as root:
#
#   sh contrib/crowdsec-hub/run-hubtests.sh [work-dir]
#
# Clones crowdsecurity/hub into work-dir (default /root/crowdsec-hub-clone), copies
# the files from this folder into it and runs the tests. The first run fills
# the empty *.assert files with what CrowdSec saw; review them, they go into
# the pull request together with the rest.
set -eu

SRC=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-/root/crowdsec-hub-clone}

command -v cscli >/dev/null 2>&1 || { echo "cscli not found" >&2; exit 1; }
[ "$(cd "$WORK" 2>/dev/null && pwd)" != "$SRC" ] || { echo "work-dir must not be this folder" >&2; exit 1; }
[ -d "$WORK/.git" ] || git clone --depth 1 https://github.com/crowdsecurity/hub.git "$WORK"

for dir in parsers scenarios collections .tests; do
    cp -r "$SRC/$dir" "$WORK/"
done

cd "$WORK"
status=0
for test in radicale-logs radicale-bf; do
    echo "==> cscli hubtest run $test"
    # A failed earlier run can leave runtime/ behind, which makes the next one fail.
    rm -rf ".tests/$test/runtime"
    cscli hubtest run --clean "$test" || status=1
done

echo
echo "Generated assertions (copy back into contrib/crowdsec-hub/.tests/):"
for f in .tests/radicale-logs/parser.assert .tests/radicale-bf/scenario.assert; do
    echo "--- $f"
    cat "$f"
done
exit $status
