#!/bin/sh
# Adds calendar, tasks and contacts to Roundcube, connected to each mailbox's
# own Radicale account. Users set up nothing. Run as root:
#
#   cd /usr/local/directadmin/plugins/radicale_dav
#   sh scripts/setup_roundcube.sh alice@example.com       # try it on one mailbox
#   sh scripts/setup_roundcube.sh example.com             # or a whole domain
#   sh scripts/setup_roundcube.sh all                     # every mailbox
#   sh scripts/setup_roundcube.sh all --except example.org bob@example.com
#   sh scripts/setup_roundcube.sh --update                # reinstall, same mailboxes
#   sh scripts/setup_roundcube.sh --remove
#
# Each run replaces the list of mailboxes. "da build roundcube" installs a new
# Roundcube; a CustomBuild hook then runs this script with --after-build.
#
# The calendar is https://github.com/slohmaier/roundcube_caldav_suite (AGPL-3.0).

set -eu
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH

PLUGIN_DIR=$(cd "$(dirname "$0")/.." && pwd)
WEB_PATH=/var/www/html/roundcube
PHP=/usr/local/bin/php
CUSTOMBUILD=/usr/local/directadmin/custombuild
STORE=/usr/local/share/radicale_dav/roundcube # what --after-build installs from
HOOK=$CUSTOMBUILD/custom/hooks/roundcube/post/radicale_dav.sh

# Release 1.1.0 can leak the password to another server. That is fixed in
# FIXED, but not released. LOGIN (pull request 6) is the same code plus login
# with the webmail password, but from before the fix. So: LOGIN with the lib/
# of FIXED, and only the bundled libraries (vendor/) from the release.
GITHUB=https://github.com/slohmaier/roundcube_caldav_suite
FIXED=2d90308c73c66b722cee3c4567a9e26af3af73b0
LOGIN=db3e134893561d821effb9079421bc7f82832e4d
RELEASE=releases/download/v1.1.0/roundcube_caldav_suite-1.1.0.zip
RELEASE_SHA256=89c1c4e1d8bbbe3613729ee532feec9f372acc809ba745e3048f97b17a1f523c

fail() {
    echo "Error: $*" >&2
    exit 1
}

usage() {
    sed -n '2,/^$/s/^# \{0,1\}//p' "$0" >&2
    exit 1
}

# Sets ROUNDCUBE and CONFIG, and puts the config without our block in $tmp/config.
find_roundcube() {
    # WEB_PATH is a link to Roundcube itself, or since 1.7 to its public_html/.
    ROUNDCUBE=$(cd "$WEB_PATH" 2>/dev/null && pwd -P) || fail "No Roundcube in $WEB_PATH."
    [ -f "$ROUNDCUBE/program/include/iniset.php" ] || ROUNDCUBE=$(dirname "$ROUNDCUBE")
    CONFIG=$ROUNDCUBE/config/config.inc.php
    for path in program/include/iniset.php config/config.inc.php plugins; do
        [ -e "$ROUNDCUBE/$path" ] || fail "No Roundcube in $WEB_PATH ($ROUNDCUBE/$path is missing)."
    done
    sed '/^\/\/ BEGIN radicale_dav/,/^\/\/ END radicale_dav/d' "$CONFIG" > "$tmp/config"
}

# Takes both plugins out of Roundcube again.
disable() {
    cmp -s "$tmp/config" "$CONFIG" || cat "$tmp/config" > "$CONFIG" # cat keeps owner and mode
    if [ -e "$ROUNDCUBE/plugins/radicale_dav" ]; then
        rm -rf "$ROUNDCUBE/plugins/radicale_dav" "$ROUNDCUBE/plugins/caldav_suite"
    fi
}

check_requirements() {
    "$PHP" -r 'exit(PHP_VERSION_ID >= 80100 && extension_loaded("curl") ? 0 : 1);' \
        || fail "PHP 8.1 or newer with curl is required."
    command -v patch >/dev/null || fail "'patch' is required; install it with dnf or apt."
    # Only versions the calendar is known to work with: a plugin that breaks
    # in a newer Roundcube could take webmail down for everybody.
    if ! grep -q "RCMAIL_VERSION', '1\.[67][.-]" "$ROUNDCUBE/program/include/iniset.php"; then
        disable
        fail "The calendar is only for Roundcube 1.6 and 1.7, so it is not enabled. Webmail itself is fine."
    fi
    ! grep -q '^?>' "$tmp/config" || fail "$CONFIG ends with '?>'; remove that line and retry."
    if [ -e "$ROUNDCUBE/plugins/caldav_suite" ] && [ ! -e "$ROUNDCUBE/plugins/radicale_dav" ]; then
        fail "caldav_suite is already installed in Roundcube, and not by this script."
    fi
}

# Prints a mail address or domain as a PHP string. "all" becomes '*'.
php_string() {
    case "$1" in
        all) printf "'*', " ;;
        -*|.*|*.|@*|*@|*@*@*|*[!A-Za-z0-9@._+-]*) fail "'$1' is not a mail address or domain." ;;
        *.*) printf "'%s', " "$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')" ;;
        *) fail "'$1' is not a mail address or domain." ;;
    esac
}

# Writes config.inc.php for our plugin from the command line.
write_settings() {
    enabled=""
    except=""
    target=enabled
    for arg in "$@"; do
        if [ "$arg" = --except ]; then
            target=except
            continue
        fi
        item=$(php_string "$arg")
        if [ $target = enabled ]; then enabled="$enabled$item"; else except="$except$item"; fi
    done
    case "$except" in *"'*'"*) fail "--except needs addresses or domains, not 'all'." ;; esac
    echo "<?php
// Written by scripts/setup_roundcube.sh; run it again to change the mailboxes.
// An entry is a mail address, a domain, or '*' for all.
\$config['radicale_dav_enabled'] = array(${enabled%, });
\$config['radicale_dav_except'] = array(${except%, });" > "$tmp/settings.php"
}

# Downloads caldav_suite and puts it in the store, with our plugin.
fill_store() {
    echo "==> Downloading caldav_suite"
    mkdir "$tmp/login" "$tmp/fixed" "$tmp/release" "$tmp/store"
    curl -fsSL "$GITHUB/archive/$LOGIN.tar.gz" -o "$tmp/login.tar.gz"
    curl -fsSL "$GITHUB/archive/$FIXED.tar.gz" -o "$tmp/fixed.tar.gz"
    curl -fsSL "$GITHUB/$RELEASE" -o "$tmp/release.zip"
    echo "$RELEASE_SHA256  $tmp/release.zip" | sha256sum -c - >/dev/null || fail "Checksum of the release does not match."
    tar -xzf "$tmp/login.tar.gz" -C "$tmp/login" --strip-components=1
    tar -xzf "$tmp/fixed.tar.gz" -C "$tmp/fixed" --strip-components=1
    python3 -I -m zipfile -e "$tmp/release.zip" "$tmp/release"

    new=$tmp/store/caldav_suite
    mkdir "$new"
    for item in caldav_suite.php js skins localization LICENSE README.md; do
        cp -r "$tmp/login/$item" "$new/"
    done
    cp -r "$tmp/fixed/lib" "$new/"
    rm -f "$new"/lib/*.bak*
    cp -r "$tmp/release/caldav_suite/vendor" "$new/"
    cp "$PLUGIN_DIR"/roundcube/localization/*.inc "$new/localization/"
    grep -q resolve_credentials "$new/caldav_suite.php" && grep -q assertInsideBase "$new/lib/CalDAVClient.php" \
        && [ -f "$new/vendor/autoload.php" ] || fail "The download does not look as expected."
    patch -s -d "$new" -p1 --fuzz=0 < "$PLUGIN_DIR/roundcube/caldav_suite-timezone.patch" \
        || fail "The time zone fix does not fit the downloaded version."

    mkdir "$tmp/store/radicale_dav"
    cp "$PLUGIN_DIR/roundcube/radicale_dav/radicale_dav.php" "$tmp/store/radicale_dav/"
    cp "$tmp/settings.php" "$tmp/store/radicale_dav/config.inc.php"
    for file in "$new/caldav_suite.php" "$new"/lib/*.php "$new"/localization/*.inc "$tmp"/store/radicale_dav/*.php; do
        "$PHP" -l "$file" >/dev/null || fail "PHP cannot read $(basename "$file")."
    done

    rm -rf "$STORE"
    mkdir -p "$(dirname "$STORE")"
    cp -r "$tmp/store" "$STORE"
    chmod -R u=rwX,go=rX "$STORE"
}

# Installs the store in Roundcube.
deploy() {
    echo "==> Installing in $ROUNDCUBE"
    for name in caldav_suite radicale_dav; do
        rm -rf "$ROUNDCUBE/plugins/$name"
        cp -r "$STORE/$name" "$ROUNDCUBE/plugins/"
        chmod -R u=rwX,go=rX "$ROUNDCUBE/plugins/$name"
        chown -R --reference="$ROUNDCUBE/plugins" "$ROUNDCUBE/plugins/$name"
    done

    # Try the new config in a copy first, so webmail never gets a broken one.
    {
        cat "$tmp/config"
        [ -z "$(tail -c 1 "$tmp/config")" ] || echo
        echo "// BEGIN radicale_dav (scripts/setup_roundcube.sh)"
        echo "\$config['plugins'][] = 'radicale_dav';"
        echo "// END radicale_dav"
    } > "$tmp/new-config.php"
    "$PHP" -r 'include $argv[1]; exit(in_array("radicale_dav", $config["plugins"], true) ? 0 : 1);' "$tmp/new-config.php" \
        || fail "Could not enable the plugin in $CONFIG; it was not changed."
    cat "$tmp/new-config.php" > "$CONFIG"
}

# CustomBuild may run hooks inside its own shell, so the hook never exits.
install_hook() {
    if [ ! -d "$CUSTOMBUILD" ]; then
        echo "No CustomBuild here: run this script with --update after each Roundcube update."
        return
    fi
    mkdir -p "$(dirname "$HOOK")"
    echo "#!/bin/sh
# Written by radicale_dav's scripts/setup_roundcube.sh
if [ -f '$PLUGIN_DIR/scripts/setup_roundcube.sh' ]; then
    sh '$PLUGIN_DIR/scripts/setup_roundcube.sh' --after-build || echo 'radicale_dav: no calendar in Roundcube, see above.'
fi" > "$HOOK"
    chmod 755 "$HOOK"
}

[ $# -gt 0 ] || usage
[ "$(id -u)" -eq 0 ] || fail "Run this script as root."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

case "$1" in
    --remove)
        [ $# -eq 1 ] || usage
        rm -rf "$STORE"
        rm -f "$HOOK"
        find_roundcube
        disable
        echo "Removed. Calendars and contacts in Radicale are untouched."
        exit 0
        ;;
    --after-build)
        [ -d "$STORE/caldav_suite" ] && [ -f "$STORE/radicale_dav/config.inc.php" ] \
            || fail "$STORE is incomplete; run setup_roundcube.sh again."
        find_roundcube
        check_requirements
        deploy
        exit 0
        ;;
    --update)
        [ $# -eq 1 ] || usage
        [ -f "$STORE/radicale_dav/config.inc.php" ] || fail "Not installed yet: name the mailboxes, or use 'all'."
        cp "$STORE/radicale_dav/config.inc.php" "$tmp/settings.php"
        ;;
    -*) usage ;;
    *) write_settings "$@" ;;
esac

find_roundcube
check_requirements
fill_store
deploy
install_hook

echo "Done. Users see the calendar the next time they log in to webmail."
grep '^\$config' "$STORE/radicale_dav/config.inc.php"
echo "Undo with: sh scripts/setup_roundcube.sh --remove"
