#!/bin/sh
DA_CUSTOM=/usr/local/directadmin/scripts/custom
PLUGIN_DIR=/usr/local/directadmin/plugins/radicale_dav
hook=email_destroy_post.sh

if [ -L "$DA_CUSTOM/$hook" ] && [ "$(readlink "$DA_CUSTOM/$hook")" = "$PLUGIN_DIR/da-hooks/$hook" ]; then
    rm -f "$DA_CUSTOM/$hook"
    echo "removed $hook"
fi

if [ -f /usr/local/directadmin/custombuild/custom/hooks/roundcube/post/radicale_dav.sh ]; then
    sh "$PLUGIN_DIR/scripts/setup_roundcube.sh" --remove || echo "Could not remove the calendar from Roundcube."
fi
echo "Plugin hook removed. Calendar/contact data left in place."
