# BEGIN radicale_dav
# Failed Radicale (CalDAV/CardDAV) logins, copied to the log below by
# /etc/rsyslog.d/radicale-dav.conf. Managed by radicale_dav/scripts/setup_protection.sh.
# Blocks after 5 failures on ports 80/443 (with LF_SELECT) for 1 hour.
if (($globlogs{CUSTOM_LOG_VAR}{$lgfile}) and ($line =~ /Failed login attempt from \S+ \(forwarded for '(?:[0-9A-Fa-f:.]+,\s*)*([0-9A-Fa-f:.]+)'\):/)) {
    return ("Failed Radicale CalDAV/CardDAV login from",$1,"radicale","5","80,443","3600","0");
}
# END radicale_dav
