<img src="images/logo.svg" alt="" width="96" height="96">

# radicale_dav — DirectAdmin ⇄ Radicale integration plugin (Dovecot auth)

Every DirectAdmin **mailbox** (`user@domain.tld`) gets a CalDAV/CardDAV
account that reuses its existing mail password, via Radicale's built-in
`dovecot` auth backend, reachable at **`https://<their-domain>/caldav`** —
no dedicated subdomain, no per-domain setup. There is no separate
password to manage and no account-provisioning step: Radicale creates a
mailbox's calendar/address book automatically the first time a client
connects with valid Dovecot credentials.

## How it works

- Radicale runs locally (`127.0.0.1:5232`), config'd with
  `[auth] type = dovecot`, pointed at Dovecot's auth-client socket.
  Every login attempt is relayed straight to Dovecot for a real
  username/password check — DirectAdmin/Dovecot stays the single
  source of truth for mail credentials.
- **Every domain's own Apache vhost** proxies `/caldav` to that local
  Radicale instance. This is done by editing DirectAdmin's shared SSL
  vhost *template* (not per-domain config), so it applies to every
  existing domain and every domain created afterwards, automatically.
  `/.well-known/caldav` and `/.well-known/carddav` are also redirected
  to `/caldav/`, so clients that only need "domain.tld" find it themselves.
- The plugin's user-level GUI page lists the mailboxes of the logged-in
  DirectAdmin user. Pick one and get its CalDAV/CardDAV URLs (derived from
  the domain part of the address, nothing to configure), plus setup steps
  for iPhone/iPad/Mac, Thunderbird and Android (DAVx5). For Apple devices it
  generates an unsigned `.mobileconfig` profile in the browser; the
  profile holds no password, the device asks for it on install. No
  passwords touch this plugin at all.
- The admin page shows whether Radicale is reachable, runs setup checks
  (Dovecot socket owner/mode, virtualenv, systemd drop-in, storage, Apache
  proxy template, brute-force protection) with a fix hint for each problem, and can
  check GitHub for a newer Radicale release.
- The page also links to Radicale's built-in calendar manager. With Radicale
  3.7 or newer, users can create read-only map shares for other authenticated
  mailboxes without giving their password to this plugin; the recipient must
  accept the share before it becomes visible.
- One optional DA hook, `email_destroy_post.sh`, deletes the leftover
  calendar/contacts files when a mailbox is deleted (not required for
  security — Dovecot no longer authenticating the mailbox is what
  actually locks it out — this just tidies up disk space).

## Requirements

- DirectAdmin with Dovecot and Apache (`mod_proxy`, `mod_proxy_http` and
  `mod_headers` enabled; check with `httpd -M | grep -E 'proxy|headers'`).
- systemd, `runuser`, and `python3` with the `venv` module (on
  Debian/Ubuntu install `python3-venv`).
- Outbound HTTPS from the server to `api.github.com` and `github.com`.
- For the admin page's update check: DirectAdmin's PHP must allow
  `shell_exec` and `allow_url_fopen`. The check is optional; updates
  themselves always run over SSH.

## Install

All steps run as root.

1. **Put the plugin in place**:
   ```
   git clone https://github.com/Tntdruid/radicale_dav.git /usr/local/directadmin/plugins/radicale_dav
   cd /usr/local/directadmin/plugins/radicale_dav
   ```
   (Or copy this directory to `/usr/local/directadmin/plugins/radicale_dav/`.)
   All later paths are relative to this directory.
2. **Create the Radicale service user and storage**:
   ```
   useradd --system --user-group --home-dir / --shell /sbin/nologin radicale
   mkdir -p /var/lib/radicale/collections
   chown -R radicale:radicale /var/lib/radicale/collections
   chmod 750 /var/lib/radicale/collections
   ```
3. **Give Radicale its own Dovecot auth socket.** Check the existing
   auth-client socket:
   ```
   doveconf -a | grep -A3 'service auth '
   ls -l /var/run/dovecot/auth-client
   ```
   On DirectAdmin boxes this socket is commonly `mode 0600, user
   dovecot, group root` -- not readable by any group, so adding
   `radicale` to a group does nothing. Do not loosen that socket; it is
   normally reserved for the mail stack (Postfix/Exim SMTP AUTH).
   Instead add a second, dedicated listener. Dovecot merges `service {
   }` blocks across all included config files, so put this in its own
   new file, e.g. `/etc/dovecot/conf.d/99-radicale.conf` -- do **not**
   add it to a DirectAdmin-managed file such as
   `/etc/dovecot/service.conf` or `conf.d/10-master.conf`, since
   `da build dovecot`/`./build dovecot`/panel updates can silently
   overwrite those and drop your change (this is the same pattern
   DirectAdmin's own docs use for custom Dovecot config, e.g.
   `conf.d/99-trusted-ips.conf`):
   ```
   service auth {
     unix_listener auth-client-radicale {
       mode = 0660
       user = dovecot
       group = radicale
     }
   }
   ```
   DirectAdmin also has a PAM passdb (`unix_user`) for usernames without
   `@`. Disable it for Radicale, otherwise system accounts could log in
   through `/caldav`. With Dovecot 2.4, add this to the same file:
   ```
   protocol radicale {
     passdb unix_user {
       username_filter = !*
     }
   }
   ```
   Check the passdb name with `doveconf -n | grep -A2 'passdb unix_user'`;
   if it differs, use that name, or the block has no effect. To verify,
   create a throwaway system account and compare
   `doveadm auth test -x service=imap <user> <password>` (still succeeds)
   with `-x service=radicale` (must fail), then delete the account.
   The block uses Dovecot 2.4 syntax and is untested on 2.3; there, at
   least set up the brute-force protection from step 10.
   Confirm `dovecot.conf` includes `conf.d/*.conf` (look for
   `!include_try conf.d/*.conf`), then:
   ```
   systemctl restart dovecot
   doveconf -a | grep -A3 auth-client-radicale
   ls -l /var/run/dovecot/auth-client-radicale
   ```
   The `radicale` user is already in the `radicale` group from step 2,
   so no `usermod` is needed. `config/radicale-config` already points
   `dovecot_socket` at `/var/run/dovecot/auth-client-radicale`.
4. **Install the Radicale config and service unit**:
   ```
   mkdir -p /etc/radicale
   cp config/radicale-config /etc/radicale/config
   cp config/radicale.service /etc/systemd/system/radicale.service
   systemctl daemon-reload
   ```
   Do not start the service yet; step 7 does that. The service is tied
   to `dovecot.service`, so restarting Dovecot also restarts Radicale
   and reconnects its authentication socket. The unit makes the whole
   filesystem read-only for Radicale except `/var/lib/radicale/collections`;
   if you store calendars elsewhere, change `ReadWritePaths` too.
5. **Add `/caldav` and `/carddav` to every domain's vhost** — copy the
   proxy fragment into DirectAdmin's custom template directory:
   ```
   mkdir -p /usr/local/directadmin/data/templates/custom
   cp config/virtual_host2_secure.conf.CUSTOM.post /usr/local/directadmin/data/templates/custom/
   ```
   Only use `virtual_host2.conf.CUSTOM.post` (the HTTP vhost) when HTTP
   redirects to HTTPS before authentication. Do not expose Basic Auth
   over plain HTTP. Then rebuild and reload Apache:
   ```
   (cd /usr/local/directadmin/custombuild && ./build rewrite_confs)
   ```
6. **Run the plugin installer** — sets permissions and links the
   optional cleanup hook:
   ```
   sh scripts/install.sh
   ```
7. **Install Radicale and start it**:
   ```
   sh scripts/update_radicale.sh
   ```
   It fetches the latest official Radicale GitHub release, installs it
   into `/opt/radicale-dav/venv` as the `radicale` user, adds a systemd
   drop-in (`radicale.service.d/90-radicale-dav-venv.conf`) so the
   service uses that virtualenv, and enables/restarts the service.
   Radicale itself runs as the unprivileged `radicale` user. Radicale
   3.7 or newer is required for the built-in sharing manager.
8. **Test Dovecot auth directly**, hitting Radicale locally:
   ```
   curl -u alice@example.com:mailpassword http://127.0.0.1:5232/alice@example.com/
   ```
   Confirm it returns something other than 401.
9. **Test through Apache.** Confirm the "Contacts & Calendar" tab
   appears for a test DA user, and that picking a mailbox there shows a URL
   a CalDAV client (or `curl -u`) can authenticate against:
   ```
   curl -u alice@example.com:mailpassword https://example.com/caldav/alice@example.com/
   ```
10. **Block password guessing (recommended).** CalDAV logins use the mail
    password, so repeated failures should be blocked. The setup script
    detects which tool the server runs and installs matching rules:
    ```
    sh scripts/setup_protection.sh             # every tool it finds
    sh scripts/setup_protection.sh crowdsec    # or name fail2ban, csf, crowdsec
    ```
    | Tool | What it installs |
    |---|---|
    | fail2ban | `filter.d/radicale.conf` + `jail.d/radicale.conf`, reading the journal |
    | CSF/LFD | an rsyslog rule copying failed logins to `/var/log/radicale-auth.log` (LFD only reads files), a free `CUSTOMx_LOG` slot in `csf.conf`, and a marked block in `regex.custom.pm` (backups: `*.radicale-dav.bak`) |
    | CrowdSec | journal acquisition and the hub collection [`tntdruid/radicale`](https://app.crowdsec.net/hub/author/tntdruid/collections/radicale) (parser + `tntdruid/radicale-bf` scenario, updated by `cscli hub upgrade`); without hub access it falls back to the copies in `config/`. A bouncer must be installed to actually block |

    All three block after 5 failures within about 10 minutes, for 1 hour
    (CSF: on ports 80/443 when `LF_SELECT` is on). The client IP comes from
    `X-Forwarded-For`, which the proxy templates from step 5 now reset so
    clients cannot forge it. Installs from before 2.3 must copy the template
    again and run `./build rewrite_confs`. The script is safe to run again.
11. **Backups.** Make sure `/var/lib/radicale/collections` is included in
    the server's backups (for example a JetBackup job). It holds every
    mailbox's calendars and contacts as plain files.
12. **DNS records for autodiscovery (optional).** With the RFC 6764
    records, apps that support them find the server from the mail address
    alone. Look first, try one domain, then do the rest:
    ```
    sh scripts/setup_dns.sh --dry-run all
    sh scripts/setup_dns.sh example.com
    dig +short SRV _caldavs._tcp.example.com
    sh scripts/setup_dns.sh all
    ```
    Each domain gets:
    ```
    _caldavs._tcp   SRV  0 1 443 example.com.
    _caldavs._tcp   TXT  "path=/caldav/"
    _carddavs._tcp  SRV  0 1 443 example.com.
    _carddavs._tcp  TXT  "path=/carddav/"
    ```
    `all` also turns the records on for domains created later (through the
    plugin's `dns_create_post.sh` hook, within about a minute). If a
    domain already has its own `_caldavs._tcp` or `_carddavs._tcp` records,
    for example for another CalDAV server, the script leaves that service
    alone; add such records before running `all`. Undo with
    `sh scripts/setup_dns.sh --remove all`; do that before uninstalling the
    plugin. Only zones hosted by DirectAdmin are changed: for domains with
    external DNS, add the four records there by hand. The domain must point
    at this server and have a valid certificate.

    eM Client (tested with 11.0) uses neither these records nor
    `/.well-known/caldav` when you enter only the domain. Give it the full
    address, `https://example.com/caldav`.
13. **Calendar in Roundcube (optional).** Adds calendar, tasks and contacts
    to webmail, already connected to each mailbox's own Radicale account.
    Users set up nothing. Needs Roundcube 1.6 or 1.7 from CustomBuild and
    PHP 8.1 or newer with curl. Try one mailbox first:
    ```
    sh scripts/setup_roundcube.sh alice@example.com
    sh scripts/setup_roundcube.sh all
    sh scripts/setup_roundcube.sh all --except example.org bob@example.com
    ```
    Each run replaces the list of mailboxes; an entry is an address, a
    domain or `all`. Users see it the next time they log in. The calendar is
    [caldav_suite](https://github.com/slohmaier/roundcube_caldav_suite)
    (AGPL-3.0), downloaded in a fixed, tested version; this plugin adds a
    Danish translation and a fix for its time zone errors.

    - **Passwords:** it uses the password of the webmail session and stores
      none. DirectAdmin's one-click webmail login works too.
    - **Locked down:** users cannot change the server address or use the
      location search, because the web server would then contact other
      servers for them.
    - **Roundcube updates:** a CustomBuild hook
      (`custom/hooks/roundcube/post/radicale_dav.sh`) puts it back after
      `da build roundcube`, without network. In a Roundcube newer than 1.7 it
      stays off until this plugin supports that version; webmail is fine.
      Right after a build, webmail may answer "No input file specified" for
      a few minutes, probably because PHP still remembers the old folder. It
      goes away by itself, or when you restart PHP-FPM.
    - After updating this plugin, run `sh scripts/setup_roundcube.sh --update`
      to get a new version of the calendar for the same mailboxes.
    - Undo with `sh scripts/setup_roundcube.sh --remove`. Uninstalling the
      plugin does the same. Calendars in Radicale are kept.

## Updating

- **Radicale**: the admin page's "Check for updates" button shows the
  installed and latest version. To update, run as root:
  ```
  cd /usr/local/directadmin/plugins/radicale_dav
  sh scripts/update_radicale.sh
  ```
  If the latest release is already installed and the service is running,
  the script exits without restarting anything. Use
  `sh scripts/update_radicale.sh --force` to reinstall anyway.
- **The plugin**: DirectAdmin's Plugin Manager checks
  `version_url` from `plugin.conf` and shows when a new release is
  available. Click **Update** there; DirectAdmin downloads the release
  tarball and runs `scripts/update.sh`, which only re-applies permissions
  (it never touches Radicale). Alternatively `git pull` in the plugin
  directory (or copy the new files over), then run
  `sh scripts/install.sh` again. If
  `config/radicale.service` changed, copy it to `/etc/systemd/system/`,
  run `systemctl daemon-reload` and `systemctl restart radicale`. After
  changing `/etc/radicale/config`, run `systemctl restart radicale`.

### Publishing a plugin release

1. Bump `version=` in `plugin.conf` and add a CHANGELOG entry.
2. Commit, then tag and push the same version:
   ```
   git tag v2.1
   git push origin master v2.1
   ```
3. The `Release` GitHub Action checks that the tag matches `plugin.conf`,
   builds `radicale_dav.tar.gz` with `git archive` (`plugin.conf` at the
   root, `.github` left out) and publishes it with `version.txt` as a
   GitHub release. `plugin.conf` points DirectAdmin at the latest
   release's files.

## Files

```
plugin.conf                    DA plugin manifest
hooks/user_txt.html            Menu link shown to end users
hooks/admin_txt.html           Menu link shown to admin
images/user_icon.svg            Menu icon (user level); admin_icon.svg for admin
images/logo.svg                 Plugin logo
admin/index.html                Admin-level info/reference page
user/index.html                 GUI page: pick a mailbox -> CalDAV/CardDAV URLs
mailboxes.php                   Reads the user's own mailboxes through the DA API
theme.php                       Shared look of the user and admin page
da-hooks/email_destroy_post.sh  Optional: purge a mailbox's calendar data on deletion
scripts/install.sh              Sets permissions and links the cleanup hook
scripts/update.sh               Run by DA's Plugin Manager after a plugin update (calls install.sh)
scripts/update_radicale.sh      Install/update Radicale in a service-owned virtualenv (by hand)
scripts/uninstall.sh            Removes the hook symlink (keeps calendar data)
config/radicale-config                       /etc/radicale/config using dovecot auth
config/radicale.service                      Systemd unit (ExecStart overridden by update_radicale.sh drop-in)
config/virtual_host2_secure.conf.CUSTOM.post HTTPS CalDAV/CardDAV proxy fragment
config/virtual_host2.conf.CUSTOM.post        HTTP proxy fragment; use only with HTTPS redirect
config/fail2ban-filter-radicale.conf         fail2ban filter for failed Radicale logins
config/fail2ban-jail-radicale.conf           fail2ban jail (bans on http/https)
config/csf-regex-radicale.pm                 CSF/LFD rule block for regex.custom.pm
config/rsyslog-radicale.conf                 rsyslog rule feeding /var/log/radicale-auth.log (CSF)
config/logrotate-radicale                    logrotate for /var/log/radicale-auth.log
config/crowdsec-*.yaml                       CrowdSec acquisition; parser and scenario as offline fallback
scripts/setup_protection.sh     Installs fail2ban, CSF and/or CrowdSec rules (auto-detects)
scripts/setup_dns.sh            Adds/removes RFC 6764 DNS records for autodiscovery
scripts/setup_roundcube.sh      Adds calendar, tasks and contacts to Roundcube
roundcube/radicale_dav/         Roundcube plugin: who gets the calendar, login and limits
roundcube/caldav_suite-timezone.patch  Time zone fix for the Roundcube calendar
roundcube/localization/         Danish texts for the Roundcube calendar
hooks/dns_create_post.sh        Adds those records to new domains, once enabled
tests/test_ban_rules.py         Regression tests for the brute-force rules
tests/test_setup_dns.py         Tests for the DNS script and hook
tests/test_setup_protection.py  Tests for the CrowdSec part of setup_protection.sh
tests/test_setup_roundcube.py   Tests for setup_roundcube.sh and the Roundcube plugin
lang.php                                      Picks the language and loads the translation
lang/*.php                                    One translation per language (en, da, de)
```

## Languages

The plugin pages follow the language of the DirectAdmin panel. English, Danish
and German are included; any other panel language gets English. The browser
language is only used if the panel sends none. To add a language, copy
`lang/en.php` to `lang/<code>.php` and translate the values; missing keys fall
back to English. The user menu label follows the panel language too: it uses
DirectAdmin template conditions in `hooks/user_txt.html`, so a new language
needs one more line there. The admin menu label in `hooks/admin_txt.html`
works the same way.

## Things worth double-checking on your system

- **Socket path/permissions are the main auth failure point.** If
  Radicale can't read Dovecot's auth-client socket, every login fails
  with no useful client-side error — check `journalctl -u radicale`
  first.
- **Use HTTPS for authentication.** CalDAV/CardDAV send Basic Auth
  credentials. The secure custom template is the recommended deployment;
  if the HTTP fragment is installed, HTTP must redirect to HTTPS before a
  client can authenticate.
- **mod_proxy/mod_headers must be built into Apache** — check with
  `httpd -M | grep -E 'proxy|headers'` before assuming the vhost
  template edit alone is enough.
- **Template edits only apply after a rebuild.** `./build
  rewrite_confs` regenerates every *existing* domain's config from the
  template; new domains pick it up automatically going forward, but
  already-existing ones need that one rebuild step.
- **Only accounts real mailboxes**, not the DirectAdmin panel login —
  by design. A DA user with no mailboxes has nothing to log into here
  yet.
- **DA plugin lifecycle**: when the plugin is installed or updated
  through DA's Plugin Manager, DA runs `scripts/install.sh`,
  `scripts/update.sh` and `scripts/uninstall.sh` itself. When the
  plugin is copied into place by hand, run `sh scripts/install.sh`
  yourself. `scripts/update_radicale.sh` is never run by DA; it installs
  or updates Radicale and is always run by hand.
- If `email_destroy_post.sh` already exists on your box for something
  else, `install.sh` won't overwrite it — merge the logic in by hand.
  Same goes for `virtual_host2_secure.conf` if you've already
  customized it — merge the `/caldav` block into your existing custom
  copy rather than starting from a fresh default.

## License

MIT, see [LICENSE](LICENSE).
