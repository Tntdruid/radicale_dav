#!/bin/sh
# Run manually as root after copying the plugin into
# /usr/local/directadmin/plugins/radicale_dav/
#
#   cd /usr/local/directadmin/plugins/radicale_dav
#   sh scripts/install.sh

set -e

PLUGIN_DIR=/usr/local/directadmin/plugins/radicale_dav
DA_CUSTOM=/usr/local/directadmin/scripts/custom

echo "==> Setting permissions"
chmod 755 "$PLUGIN_DIR/admin/index.html"
chmod 755 "$PLUGIN_DIR/user/index.html"
chmod 755 "$PLUGIN_DIR/lang"
chmod 644 "$PLUGIN_DIR/lang.php" "$PLUGIN_DIR/mailboxes.php" "$PLUGIN_DIR/theme.php" "$PLUGIN_DIR/lang/"*.php
chmod 755 "$PLUGIN_DIR/scripts/"*.sh
chmod 644 "$PLUGIN_DIR/hooks/"*.html
chmod 755 "$PLUGIN_DIR/hooks/"*.sh
chmod 644 "$PLUGIN_DIR/images/"*.svg
chmod 755 "$PLUGIN_DIR/da-hooks/"*.sh

# Calendars and contacts are private: only Radicale and root may read them, not
# every website and shell user on the server.
if [ -d /var/lib/radicale/collections ]; then
    chmod o-rwx /var/lib/radicale/collections
fi

echo "==> Installing the OPTIONAL email_destroy_post.sh cleanup hook"
mkdir -p "$DA_CUSTOM"
hook=email_destroy_post.sh
if [ -e "$DA_CUSTOM/$hook" ] && [ ! -L "$DA_CUSTOM/$hook" ]; then
    echo "    !! $DA_CUSTOM/$hook already exists and isn't managed by this"
    echo "       plugin -- merge $PLUGIN_DIR/da-hooks/$hook into it by hand."
else
    ln -sf "$PLUGIN_DIR/da-hooks/$hook" "$DA_CUSTOM/$hook"
    echo "    linked $hook"
fi

echo
echo "==> Remaining manual steps (see README.md):"
echo "    - Add the Apache /caldav and /carddav proxy template and run ./build rewrite_confs."
echo "    - Run sh scripts/update_radicale.sh as root to install Radicale and start its service."
echo "    - Run sh scripts/setup_protection.sh as root for fail2ban, CSF or CrowdSec rules."
echo "    - Optional: sh scripts/setup_dns.sh all adds DNS records for autodiscovery."
echo "    - Optional: sh scripts/setup_roundcube.sh adds the calendar to Roundcube webmail."
echo "Done."
