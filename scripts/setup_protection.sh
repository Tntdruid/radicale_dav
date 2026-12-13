#!/bin/sh
# Installs brute-force protection for Radicale logins (they use the mail
# password, so repeated failures should be blocked). Run as root:
#
#   cd /usr/local/directadmin/plugins/radicale_dav
#   sh scripts/setup_protection.sh            # every supported tool found
#   sh scripts/setup_protection.sh csf        # or name one or more:
#                                             # fail2ban, csf, crowdsec
#
# Safe to run again; it replaces its own files and config blocks.

set -eu

PLUGIN_DIR=$(cd "$(dirname "$0")/.." && pwd)
CONFIG=$PLUGIN_DIR/config
STATE_FILE=/etc/radicale/protection
CSF_CONF=/etc/csf/csf.conf
CSF_REGEX=/usr/local/csf/bin/regex.custom.pm
AUTH_LOG=/var/log/radicale-auth.log

fail() {
    echo "Error: $*" >&2
    exit 1
}

[ "$(id -u)" -eq 0 ] || fail "Run this script as root."

has_fail2ban() { command -v fail2ban-client >/dev/null 2>&1; }
has_csf() { [ -f "$CSF_CONF" ] && [ -f "$CSF_REGEX" ]; }
has_crowdsec() { command -v cscli >/dev/null 2>&1 && [ -d /etc/crowdsec ]; }

install_fail2ban() {
    echo "==> fail2ban"
    install -m 0644 "$CONFIG/fail2ban-filter-radicale.conf" /etc/fail2ban/filter.d/radicale.conf
    install -m 0644 "$CONFIG/fail2ban-jail-radicale.conf" /etc/fail2ban/jail.d/radicale.conf
    # Test the config before reloading, so a bad file can never stop fail2ban.
    if ! fail2ban-client -t >/tmp/radicale-dav-fail2ban-test.log 2>&1; then
        rm -f /etc/fail2ban/filter.d/radicale.conf /etc/fail2ban/jail.d/radicale.conf
        cat /tmp/radicale-dav-fail2ban-test.log >&2
        fail "fail2ban rejected the radicale_dav files; removed them again. fail2ban was not reloaded."
    fi
    systemctl reload fail2ban || systemctl restart fail2ban
    echo "    jail 'radicale' active; check with: fail2ban-client status radicale"
}

install_csf() {
    echo "==> CSF/LFD"
    # LFD reads files, not the journal: copy failed logins to $AUTH_LOG.
    install -m 0644 "$CONFIG/rsyslog-radicale.conf" /etc/rsyslog.d/radicale-dav.conf
    install -m 0644 "$CONFIG/logrotate-radicale" /etc/logrotate.d/radicale-dav
    [ -e "$AUTH_LOG" ] || install -m 0600 /dev/null "$AUTH_LOG"
    systemctl restart rsyslog

    # Reuse our CUSTOMx_LOG slot, else take the first unused one.
    slot=$(sed -n "s#^CUSTOM\([1-9]\)_LOG = \"$AUTH_LOG\".*#\1#p" "$CSF_CONF" | head -n 1)
    if [ -z "$slot" ]; then
        slot=$(sed -n 's#^CUSTOM\([1-9]\)_LOG = "\(/var/log/customlog\)\{0,1\}".*#\1#p' "$CSF_CONF" | head -n 1)
        [ -n "$slot" ] || fail "All CUSTOM1_LOG..CUSTOM9_LOG slots in $CSF_CONF are in use; free one and retry."
        cp -p "$CSF_CONF" "$CSF_CONF.radicale-dav.bak"
        sed -i "s#^CUSTOM${slot}_LOG = .*#CUSTOM${slot}_LOG = \"$AUTH_LOG\"#" "$CSF_CONF"
    fi
    echo "    using CUSTOM${slot}_LOG = $AUTH_LOG"

    # Replace our marked block in regex.custom.pm (insert it the first time).
    grep -q '^# Do not edit beyond this point' "$CSF_REGEX" || fail "$CSF_REGEX has no '# Do not edit beyond this point' marker; add the block from $CONFIG/csf-regex-radicale.pm by hand."
    cp -p "$CSF_REGEX" "$CSF_REGEX.radicale-dav.bak"
    block=$(mktemp)
    new_regex=$(mktemp)
    sed "s#CUSTOM_LOG_VAR#CUSTOM${slot}_LOG#" "$CONFIG/csf-regex-radicale.pm" > "$block"
    awk -v block="$block" '
        /^# BEGIN radicale_dav/ { skip = 1 }
        skip { if (/^# END radicale_dav/) { skip = 0; blank = 1 } next }
        blank { blank = 0; if ($0 == "") next }
        /^# Do not edit beyond this point/ && !done {
            while ((getline l < block) > 0) print l
            print ""
            done = 1
        }
        { print }
    ' "$CSF_REGEX" > "$new_regex"
    cat "$new_regex" > "$CSF_REGEX"
    rm -f "$block" "$new_regex"
    if ! perl -c "$CSF_REGEX" >/dev/null 2>&1; then
        cp -p "$CSF_REGEX.radicale-dav.bak" "$CSF_REGEX"
        fail "$CSF_REGEX did not compile after the change; restored the backup."
    fi

    systemctl restart lfd
    echo "    LFD restarted; blocks show up in: csf -t (temporary) and /var/log/lfd.log"
}

# The hub collection installs its parser and scenario under the same file names
# as our own copies, so tell them apart by the name inside the file.
CROWDSEC_FILES="/etc/crowdsec/parsers/s01-parse/radicale-logs.yaml /etc/crowdsec/scenarios/radicale-bf.yaml"

remove_local_crowdsec_files() {
    for file in $CROWDSEC_FILES; do
        if grep -q '^name: radicale_dav/' "$file" 2>/dev/null; then rm -f "$file"; fi
    done
}

# Installs the hub collection; fails unless both of its files are in place.
install_crowdsec_collection() {
    cscli collections install tntdruid/radicale || return 1
    for file in $CROWDSEC_FILES; do
        [ -e "$file" ] || return 1
    done
}

install_crowdsec() {
    echo "==> CrowdSec"
    install -d -m 0755 /etc/crowdsec/acquis.d
    install -m 0644 "$CONFIG/crowdsec-acquis-radicale.yaml" /etc/crowdsec/acquis.d/radicale.yaml

    # Parser and scenario come from the CrowdSec Hub (collection tntdruid/radicale),
    # so they update with "cscli hub upgrade". Offline or on an old cscli, fall
    # back to the copies in config/.
    cscli hub update >/dev/null 2>&1 || true
    # Before the install: the local copies would be in the way of the hub files.
    remove_local_crowdsec_files
    source=hub
    if ! install_crowdsec_collection >/tmp/radicale-dav-cscli.log 2>&1; then
        # Installed but incomplete ("tainted"): take it out and start over.
        cscli collections remove --force tntdruid/radicale >/dev/null 2>&1 || true
        install_crowdsec_collection >/tmp/radicale-dav-cscli.log 2>&1 || source=local
    fi
    if [ "$source" = local ]; then
        cscli collections remove --force tntdruid/radicale >/dev/null 2>&1 || true
        echo "    !! Could not install the hub collection tntdruid/radicale; using the files from config/:"
        sed 's/^/       /' /tmp/radicale-dav-cscli.log
        install -d -m 0755 /etc/crowdsec/parsers/s01-parse /etc/crowdsec/scenarios
        install -m 0644 "$CONFIG/crowdsec-parser-radicale.yaml" /etc/crowdsec/parsers/s01-parse/radicale-logs.yaml
        install -m 0644 "$CONFIG/crowdsec-scenario-radicale.yaml" /etc/crowdsec/scenarios/radicale-bf.yaml
    fi

    # Test the config before reloading, so a bad file can never stop CrowdSec.
    if ! crowdsec -t >/tmp/radicale-dav-crowdsec-test.log 2>&1; then
        rm -f /etc/crowdsec/acquis.d/radicale.yaml
        remove_local_crowdsec_files
        [ "$source" = local ] || cscli collections remove --force tntdruid/radicale >/dev/null 2>&1 || true
        cat /tmp/radicale-dav-crowdsec-test.log >&2
        fail "CrowdSec rejected the radicale_dav config; removed it again. CrowdSec was not reloaded."
    fi
    systemctl reload crowdsec || systemctl restart crowdsec
    if [ "$source" = hub ]; then
        echo "    collection tntdruid/radicale installed; check with: cscli collections inspect tntdruid/radicale"
        # The hub parser needs syslog-logs (part of crowdsecurity/linux) for journal lines.
        cscli parsers list -o raw 2>/dev/null | grep -q 'crowdsecurity/syslog-logs' \
            || echo "    !! crowdsecurity/syslog-logs is missing: cscli collections install crowdsecurity/linux"
    else
        echo "    scenario radicale_dav/radicale-bf loaded; check with: cscli scenarios list | grep radicale"
    fi
    if ! cscli bouncers list -o raw 2>/dev/null | grep -q '[a-z]'; then
        echo "    !! No CrowdSec bouncer is registered, so decisions are not enforced."
        echo "       Install one, e.g. crowdsec-firewall-bouncer-iptables."
    fi
}

tools=$*
if [ -z "$tools" ] || [ "$tools" = auto ]; then
    tools=""
    has_fail2ban && tools="$tools fail2ban"
    has_csf && tools="$tools csf"
    has_crowdsec && tools="$tools crowdsec"
    [ -n "$tools" ] || fail "Found none of fail2ban, CSF or CrowdSec. Install one, then run this script again."
    echo "Detected:$tools"
fi

for tool in $tools; do
    case "$tool" in
        fail2ban) has_fail2ban || fail "fail2ban is not installed."; install_fail2ban ;;
        csf) has_csf || fail "CSF is not installed ($CSF_CONF / $CSF_REGEX missing)."; install_csf ;;
        crowdsec) has_crowdsec || fail "CrowdSec is not installed (cscli / /etc/crowdsec missing)."; install_crowdsec ;;
        *) fail "Unknown tool '$tool'. Use fail2ban, csf or crowdsec." ;;
    esac
    # Remember what is installed, for the admin page's setup check.
    install -d -m 0755 /etc/radicale
    touch "$STATE_FILE"
    grep -qx "$tool" "$STATE_FILE" || echo "$tool" >> "$STATE_FILE"
    chmod 0644 "$STATE_FILE"
done

echo "Done. Make sure the Apache proxy template from config/ is current (it"
echo "drops client-sent X-Forwarded-For) and run ./build rewrite_confs once."
