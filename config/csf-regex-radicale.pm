# BEGIN radicale_dav
# Failed Radicale (CalDAV/CardDAV) logins, copied to the log below by
# /etc/rsyslog.d/radicale-dav.conf. Managed by radicale_dav/scripts/setup_protection.sh.
# Blocks after 5 failures on ports 80/443 (with LF_SELECT) for 1 hour.
# Anchored on the syslog and Radicale prefixes and the end of the line, so
# text in a client-sent X-Forwarded-For header can never be matched; $1 is
# the quote ('...' or "..."), $2 the last X-Forwarded-For entry.
if (($globlogs{CUSTOM_LOG_VAR}{$lgfile}) and ($line =~ /^(?:\S+\s+){0,4}?\S+\[\d+\]:\s+(?:\[[^\]]+\] )?\[[^\]]+\] \[WARNING\] Failed login attempt from \S+ \(forwarded for (['"])(?:(?:(?!\1)[^\\]|\\.)*,\s*)?([0-9A-Fa-f:.]+)\1\): .*$/)) {
    return ("Failed Radicale CalDAV/CardDAV login from",$2,"radicale","5","80,443","3600","0");
}
# END radicale_dav
