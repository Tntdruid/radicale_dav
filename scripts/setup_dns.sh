#!/bin/sh
# Adds the RFC 6764 DNS records that let calendar and contact apps find the
# server from a mail address alone. Run as root:
#
#   cd /usr/local/directadmin/plugins/radicale_dav
#   sh scripts/setup_dns.sh --dry-run all      # show what would change
#   sh scripts/setup_dns.sh example.com        # one or more domains
#   sh scripts/setup_dns.sh all                # every domain, and new ones
#   sh scripts/setup_dns.sh --remove all       # take the records out again
#
# Records per domain:
#   _caldavs._tcp   SRV 0 1 443 <domain>.    TXT "path=/caldav/"
#   _carddavs._tcp  SRV 0 1 443 <domain>.    TXT "path=/carddav/"
#
# Safe to run again. If a domain already has its own _caldavs._tcp (or
# _carddavs._tcp) records, for example for another DAV server, that service
# is left alone: nothing is added to them, changed or removed.

set -eu
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH

# Fixed paths on purpose: hooks/dns_create_post.sh runs this as root, and
# DirectAdmin puts request data in a hook's environment.
DA_DIR=/usr/local/directadmin
STATE_FILE=/etc/radicale/dns-autodiscovery
ZONE_DIRS="/var/named /etc/bind"
RELOAD="action=named&value=reload"
RELOAD_WAIT=30 # seconds

fail() {
    echo "Error: $*" >&2
    exit 1
}

usage() {
    sed -n '2,/^$/s/^# \{0,1\}//p' "$0"
    exit "${1:-1}"
}

valid_domain() {
    case "$1" in
        ''|.*|*.|-*|*..*|*[!A-Za-z0-9.-]*) return 1 ;;
        *.*) return 0 ;;
        *) return 1 ;;
    esac
}

zone_file() {
    for dir in $ZONE_DIRS; do
        if [ -f "$dir/$1.db" ]; then
            echo "$dir/$1.db"
            return 0
        fi
    done
    return 1
}

# find_record <zone file> <domain> <name> <type>: prints the record's values.
find_record() {
    awk -v name="$3" -v full="$3.$2." -v type="$4" '
        $1 == name || tolower($1) == tolower(full) {
            for (i = 2; i <= 4 && i <= NF; i++) if ($i == type) {
                value = ""
                for (j = i + 1; j <= NF; j++) value = value (j > i + 1 ? " " : "") $j
                print value
                next
            }
        }
    ' "$1"
}

# records <domain>: one "name|type|value" per line.
records() {
    for service in caldav carddav; do
        echo "_${service}s._tcp|SRV|0 1 443 $1."
        echo "_${service}s._tcp|TXT|\"path=/$service/\""
    done
}

task() { # task <add|delete> <domain> <name> <type> <value>
    echo "action=dns&do=$1&domain=$2&type=$4&name=$3&value=$5"
}

has_value() { # has_value <zone> <domain> <name> <type> <value>
    find_record "$1" "$2" "$3" "$4" | grep -qxF -- "$5"
}

# Serial of the zone named is serving now; empty if rndc cannot tell.
loaded_serial() {
    rndc zonestatus "$1" 2>/dev/null | sed -n 's/^serial: //p' || true
}

# "taskq action=dns" writes (and signs) the zone file but does not make named
# load it, so the new records would stay invisible until the next reload.
reload_named() {
    "$DA_DIR/directadmin" taskq --run "$RELOAD" </dev/null >/dev/null 2>&1 || true
    waited=0
    for entry in $pending; do
        domain=${entry%=*}
        while [ "$(loaded_serial "$domain")" = "${entry#*=}" ]; do
            if [ "$waited" -ge "$RELOAD_WAIT" ]; then
                echo "$domain: FAILED, named still serves the old zone; try: rndc reload $domain" >&2
                status=1
                break
            fi
            sleep 1
            waited=$((waited + 1))
        done
    done
}

# own_record <zone> <domain> <name>: prints an SRV or TXT record for the name
# that is not one of ours.
own_record() {
    records "$2" | while IFS='|' read -r name type value; do
        [ "$name" = "$3" ] || continue
        find_record "$1" "$2" "$name" "$type" | grep -vxF -- "$value" | sed "s/^/$type /"
    done | head -n 1
}

# Changes one domain; returns 1 if DirectAdmin did not apply a change.
change_domain() {
    domain=$1
    if ! zone=$(zone_file "$domain"); then
        echo "$domain: no DNS zone on this server, skipped"
        return 0
    fi
    result=0
    changed=0
    kept=""
    serial=$(loaded_serial "$domain")
    # A here-document, not a pipe, so the variables above survive the loop.
    while IFS='|' read -r name type value; do
        if [ "$mode" = add ]; then
            [ "$kept" != "$name" ] || continue
            # SRV and TXT belong together: our path on someone else's server
            # would break it, so one foreign record means hands off both.
            own=$(own_record "$zone" "$domain" "$name")
            if [ -n "$own" ]; then
                echo "$domain: has its own $name $own, left alone"
                kept=$name
                continue
            fi
            ! has_value "$zone" "$domain" "$name" "$type" "$value" || continue
        else
            has_value "$zone" "$domain" "$name" "$type" "$value" || continue
        fi
        changed=1
        if [ "$dry_run" = 1 ]; then
            echo "$domain: would $mode $name $type $value"
            continue
        fi
        "$DA_DIR/directadmin" taskq --run "$(task "$mode" "$domain" "$name" "$type" "$value")" </dev/null >/dev/null 2>&1 || true
        # taskq does not report errors, so look in the zone itself.
        if has_value "$zone" "$domain" "$name" "$type" "$value"; then applied=add; else applied=delete; fi
        if [ "$applied" = "$mode" ]; then
            echo "$domain: $mode $name $type $value"
        else
            echo "$domain: FAILED to $mode $name $type $value" >&2
            result=1
        fi
    done <<RECORDS
$(records "$domain")
RECORDS
    if [ "$changed" = 0 ]; then
        echo "$domain: nothing to do"
    elif [ "$result" = 0 ] && [ -n "$serial" ]; then
        pending="$pending $domain=$serial"
    fi
    return $result
}

mode=add
dry_run=0
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) dry_run=1 ;;
        --remove) mode=delete ;;
        --queue)
            # Used by the hook: DirectAdmin is still creating the zone, so
            # leave the work to its task queue instead of doing it now.
            [ $# -eq 2 ] && valid_domain "$2" || exit 0
            [ -f "$STATE_FILE" ] || exit 0
            records "$2" | while IFS='|' read -r name type value; do
                task add "$2" "$name" "$type" "$value"
            done >> "$DA_DIR/data/task.queue"
            echo "$RELOAD" >> "$DA_DIR/data/task.queue"
            exit 0
            ;;
        -h|--help) usage 0 ;;
        -*) fail "Unknown option '$1'." ;;
        *) break ;;
    esac
    shift
done
[ $# -gt 0 ] || usage

[ "$(id -u)" -eq 0 ] || fail "Run this script as root."
[ -x "$DA_DIR/directadmin" ] || fail "$DA_DIR/directadmin not found."

if [ "$*" = all ]; then
    all=1
    domains=$(awk 1 "$DA_DIR"/data/users/*/domains.list 2>/dev/null | sort -u)
else
    all=0
    domains=$*
fi
for domain in $domains; do
    valid_domain "$domain" || fail "'$domain' is not a valid domain name."
done

status=0
pending="" # "domain=old serial" for each changed zone
for domain in $domains; do
    change_domain "$domain" || status=1
done
# Also when nothing changed: an earlier run may have missed the reload.
[ "$dry_run" = 1 ] || reload_named

if [ "$all" = 1 ] && [ "$dry_run" = 0 ]; then
    # The hook only acts while this file exists.
    if [ "$mode" = add ]; then
        install -d -m 0755 "$(dirname "$STATE_FILE")"
        : > "$STATE_FILE"
        echo "New domains get the records automatically."
    else
        rm -f "$STATE_FILE"
        echo "New domains no longer get the records."
    fi
fi
[ "$status" = 0 ] || fail "Not every change took effect; see above."
