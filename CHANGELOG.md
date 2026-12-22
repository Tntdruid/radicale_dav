# Changelog

## 2.9 — 2026-12-22

- Security: other local users on the server (websites, shell accounts) could
  read the calendar and contact files, because the folder was created with
  default permissions. `install.sh` now closes
  `/var/lib/radicale/collections` to everybody but Radicale and root, also
  when the plugin is updated.
- Roundcube calendar: fix wrong times. New events were suggested in UTC (one
  or two hours early in Denmark), a click on a day in the month view opened
  the day before, changing the start could put the end before it, and editing
  an event that another app had stored in UTC moved it. Times are now saved
  in the browser's time zone instead of always Europe/Berlin.
  **Existing installs:** run `sh scripts/setup_roundcube.sh --update`.
- The systemd unit is hardened like Radicale's own: a read-only filesystem
  except for the calendars, no access to home directories, and limited
  system calls. **Existing installs:** copy `config/radicale.service` to
  `/etc/systemd/system/`, then run `systemctl daemon-reload` and
  `systemctl restart radicale`. If your calendars are stored elsewhere,
  change `ReadWritePaths` first.

## 2.8 — 2026-12-13

- Add `scripts/setup_roundcube.sh`: calendar, tasks and contacts in
  Roundcube, connected to each mailbox's own Radicale account without any
  setup. Works for one mailbox, a domain or all, with exceptions, and is put
  back after `da build roundcube`. Uses the `caldav_suite` plugin, with a
  Danish translation. Optional; see README step 13.
- README: eM Client needs the full address, `https://example.com/caldav`.

## 2.7 — 2026-12-13

- Add `scripts/setup_dns.sh`: RFC 6764 DNS records (`_caldavs._tcp` and
  `_carddavs._tcp`, SRV and TXT), so apps can find the server from the mail
  address. Works for one domain or all, has `--dry-run` and `--remove`, and
  leaves a domain's own CalDAV/CardDAV records alone. After `setup_dns.sh all`, new domains get the
  records automatically. Optional; see README step 12.
- CrowdSec: the parser and scenario are now in the official CrowdSec Hub as
  the collection `tntdruid/radicale`. `setup_protection.sh` installs it with
  `cscli collections install`, so `cscli hub upgrade` keeps it current, and
  removes the local copies from older versions so logins are not counted
  twice. Without hub access it uses the files in `config/` as before.
  **Existing installs with CrowdSec:** run
  `sh scripts/setup_protection.sh crowdsec` again to switch.

## 2.6 — 2026-12-04

- Security: the fail2ban, CSF and CrowdSec rules could be tricked into
  banning any IP. Radicale logs `X-Forwarded-For` verbatim, also on its
  `[INFO]` access lines, and the patterns were not anchored, so a client
  could put a fake failed-login line in that header. The patterns are now
  anchored on the log prefix and the end of the line. They also accept
  any text before the last `X-Forwarded-For` entry and both `'...'` and
  `"..."` quoting, so a junk header no longer hides failed logins.
  **Existing installs:** run `sh scripts/setup_protection.sh` again.
- `contrib/crowdsec-hub` follows the reviewed hub version (anchored
  pattern, scenario confidence 2, reverse-proxy notes, Docker example).

## 2.5 — 2026-11-30

- Security: block system-account (PAM) logins through `/caldav`. On
  DirectAdmin, Dovecot's `unix_user` PAM passdb also answered Radicale for
  usernames without `@`. README step 3 now disables it for
  `protocol radicale` (Dovecot 2.4). Thanks to @cburkhard (#1).
  **Existing installs:** add the `protocol radicale { passdb unix_user { ... } }`
  block to `/etc/dovecot/conf.d/99-radicale.conf` by hand and restart Dovecot.
  A plugin update does not change the Dovecot config.
- The user page lists the mailboxes of the logged-in user, so the address no
  longer has to be typed in. Copy buttons for server, username and URLs, and a
  link to create a mailbox if there is none.
- Translations moved to `lang/<code>.php`; German added. Panel languages
  without a translation get English.
- User and admin page share one design (`theme.php`) that takes colors and font
  from the panel.
- The menu entries follow the panel language instead of showing two languages at
  once. English wording changed to "Contacts & Calendar".
  Thanks to @cburkhard (#2).

## 2.4 — 2026-11-30

- Fix: the CrowdSec parser used invalid YAML escapes, so CrowdSec failed to
  start after `setup_protection.sh crowdsec`. The pattern is now a
  single-quoted YAML string.
- `setup_protection.sh` now tests the CrowdSec (`crowdsec -t`) and fail2ban
  (`fail2ban-client -t`) config before reloading. If the test fails, it
  removes its files again, so the service keeps running.
- Tests load the CrowdSec files as real YAML (PyYAML).

## 2.3 — 2026-11-30

- Brute-force protection for CSF/LFD and CrowdSec as well as fail2ban.
  `scripts/setup_protection.sh` detects which tools are installed (or takes
  `fail2ban`, `csf`, `crowdsec`) and installs matching rules. It is safe to
  run again.
- Security: the Apache proxy templates now drop client-sent
  `X-Forwarded-For` on `/caldav` and `/carddav`. Before this, a forged
  header could stop the fail2ban filter from matching. Copy the template
  again and run `./build rewrite_confs`.
- The rules only accept IP characters from `X-Forwarded-For`.
- Admin page: the fail2ban check is now a brute-force protection check
  covering all three tools.
- Add regression tests for the rules (`tests/test_ban_rules.py`).

## 2.2 — 2026-11-29

- License the plugin under MIT (`LICENSE`).

## 2.1 — 2026-11-13

- Add a plugin logo and menu icons (`images/`).
- Update the plugin from DirectAdmin's Plugin Manager: `plugin.conf` now
  has `version_url`/`update_url`, and a GitHub Action publishes a release
  tarball for each `v*` tag.
- Rename the Radicale installer to `scripts/update_radicale.sh`;
  `scripts/update.sh` is now DirectAdmin's post-update hook and only
  re-applies permissions.
- Always check out files with LF line endings (`.gitattributes`); a CRLF
  shebang made the user page render blank.

## 2026-11-12

- Add a fail2ban filter and jail that ban IPs after repeated failed
  CalDAV/CardDAV logins (uses the client IP Apache appends to
  `X-Forwarded-For`).
- Admin page: add setup checks for the Dovecot socket, virtualenv, systemd
  drop-in, storage, Apache proxy template and fail2ban jail, each with a
  fix hint.
- `scripts/update.sh` no longer reinstalls or restarts Radicale when the
  latest release is already running; `--force` reinstalls anyway.
- User page: add setup steps for iPhone/iPad/Mac, Thunderbird and Android
  (DAVx5), and a downloadable Apple configuration profile.
- README: document fail2ban and backups.

## 2026-10-19

- Rewrite the README install guide: requirements, clone-first order,
  copy-paste commands, and a new Updating section.
- Remove the stale `$BASE_URL` step from `scripts/install.sh`.
- Mark the plugin scripts and pages executable in git.

## 2026-09-26

- Refresh the DirectAdmin admin and user pages with responsive, panel-style UI.
- Show Radicale's local TCP availability on the admin page.
- Use a stable per-mailbox collection-list URL instead of assuming the default
  calendar exists, and clarify the URL behavior in Danish and English.
- Keep the user page rendering if its translation file lacks the collection
  heading key.
- Add a Radicale update check to the admin page, reading request data from
  DirectAdmin's CLI environment so the button works.
- Add `scripts/update.sh` to install/update Radicale in a service-owned
  virtualenv.

## 2026-09-09

- Restart Radicale automatically when `dovecot.service` is restarted, so the
  Dovecot authentication socket connection is recreated and clients do not
  remain stuck with HTTP 401 responses.
- Document the one-time `systemctl daemon-reload` and Radicale restart needed
  after installing the updated service unit.
- Fix persistent 401s caused by DirectAdmin's default `auth-client` socket
  being `mode 0600, group root` (unreadable by any group). Document and
  configure a dedicated `auth-client-radicale` Dovecot listener instead of
  joining Radicale to Dovecot's group, which never granted access.