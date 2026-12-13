#!/bin/sh
# Run by DirectAdmin after it creates a DNS zone. Gives new domains the
# autodiscovery records, if "setup_dns.sh all" has turned that on.
# Restored zones (skip_template=1) keep the records from the backup.

[ "${caller:-}" = create:domain ] || exit 0
[ "${skip_template:-0}" != 1 ] || exit 0
[ "${signed_zone:-0}" != 1 ] || exit 0

# Never let a problem here show up as an error when creating a domain.
sh "$(dirname "$0")/../scripts/setup_dns.sh" --queue "${domain:-}" >/dev/null 2>&1
exit 0
