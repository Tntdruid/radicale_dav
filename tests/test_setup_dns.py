"""Tests for scripts/setup_dns.sh and hooks/dns_create_post.sh.

Runs copies of the scripts with their fixed paths pointed at a temporary
directory, where a small shell script stands in for DirectAdmin's taskq.

    python3 tests/test_setup_dns.py
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ZONE = """$TTL 14400
@\tIN\tSOA\tns1.example.net. hostmaster.{d}. ( 2026121300 14400 3600 1209600 86400 )
{d}.\t14400\tIN\tNS\tns1.example.net.
{d}.\t14400\tIN\tA\t192.0.2.1
{d}.\t14400\tIN\tTXT\t"v=spf1 a mx ~all"
"""

RECORDS = [
    '_caldavs._tcp\t14400\tIN\tSRV\t0 1 443 {d}.',
    '_caldavs._tcp\t14400\tIN\tTXT\t"path=/caldav/"',
    '_carddavs._tcp\t14400\tIN\tSRV\t0 1 443 {d}.',
    '_carddavs._tcp\t14400\tIN\tTXT\t"path=/carddav/"',
]

# Applies "taskq --run action=dns&do=..." to the zone files, and logs it.
FAKE_DA = r"""#!/bin/sh
echo "$3" >> da/calls
[ ! -f da/broken ] || exit 0
if [ "$3" = "action=named&value=reload" ]; then
    [ -f da/no-reload ] || for z in named/*.db; do cp "$z" "$z.loaded"; done
    exit 0
fi
get() { printf '%s' "$task" | tr '&' '\n' | sed -n "s/^$1=//p"; }
task=$3
zone=named/$(get domain).db
if [ "$(get do)" = add ]; then
    printf '%s\t14400\tIN\t%s\t%s\n' "$(get name)" "$(get type)" "$(get value)" >> "$zone"
else
    line=$(printf '%s\t14400\tIN\t%s\t%s' "$(get name)" "$(get type)" "$(get value)")
    grep -vxF -- "$line" "$zone" > "$zone.new"
    mv "$zone.new" "$zone"
fi
"""

# Reports the line count of the zone as last loaded as its serial.
FAKE_RNDC = r"""#!/bin/sh
echo "name: $2"
echo "serial: $(($(wc -l < "named/$2.db.loaded")))"
"""


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(mode)


class SetupDns(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        script = (ROOT / "scripts/setup_dns.sh").read_text(encoding="utf-8")
        for old, new in {
            "DA_DIR=/usr/local/directadmin\n": "DA_DIR=da\n",
            "STATE_FILE=/etc/radicale/dns-autodiscovery\n": "STATE_FILE=etc/dns-autodiscovery\n",
            'ZONE_DIRS="/var/named /etc/bind"\n': 'ZONE_DIRS="named bind"\n',
            '[ "$(id -u)" -eq 0 ] ||': "true ||",
            "PATH=/usr/local/sbin:": "PATH=$PWD/bin:/usr/local/sbin:",
            "RELOAD_WAIT=30 ": "RELOAD_WAIT=1 ",
        }.items():
            self.assertEqual(script.count(old), 1, old)
            script = script.replace(old, new)
        write(self.dir / "scripts/setup_dns.sh", script)
        hook = (ROOT / "hooks/dns_create_post.sh").read_text(encoding="utf-8")
        write(self.dir / "hooks/dns_create_post.sh", hook, 0o755)
        write(self.dir / "da/directadmin", FAKE_DA, 0o755)
        write(self.dir / "bin/rndc", FAKE_RNDC, 0o755)
        # No newline at the end of the first list: the names must not merge.
        write(self.dir / "da/data/users/alice/domains.list", "example.com")
        write(self.dir / "da/data/users/bob/domains.list", "example.org\nexternal.example\n")
        for domain in ("example.com", "example.org"):
            write(self.zone(domain), ZONE.format(d=domain))
            write(self.loaded(domain), ZONE.format(d=domain))

    def zone(self, domain):
        return self.dir / f"named/{domain}.db"

    def loaded(self, domain):
        """The zone as named serves it, which only a reload changes."""
        return self.dir / f"named/{domain}.db.loaded"

    def run_sh(self, *args, **env):
        return subprocess.run(["sh", *args], cwd=self.dir, env={**os.environ, **env},
                              capture_output=True, text=True)

    def setup_dns(self, *args):
        return self.run_sh("scripts/setup_dns.sh", *args)

    def hook(self, **env):
        self.assertEqual(self.run_sh("hooks/dns_create_post.sh", **env).returncode, 0)
        queue = self.dir / "da/data/task.queue"
        return queue.read_text().splitlines() if queue.exists() else []

    def added(self, domain):
        return self.zone(domain).read_text()[len(ZONE.format(d=domain)):].splitlines()

    def expected(self, domain):
        return [r.format(d=domain) for r in RECORDS]

    def enabled(self):
        return (self.dir / "etc/dns-autodiscovery").exists()

    def test_all_adds_records_once(self):
        for _ in range(2):
            result = self.setup_dns("all")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("external.example: no DNS zone", result.stdout)
            for domain in ("example.com", "example.org"):
                self.assertEqual(self.added(domain), self.expected(domain))
        self.assertTrue(self.enabled())

    def test_single_domain_leaves_the_rest_alone(self):
        self.assertEqual(self.setup_dns("example.com").returncode, 0)
        self.assertEqual(self.added("example.com"), self.expected("example.com"))
        self.assertEqual(self.added("example.org"), [])
        self.assertFalse(self.enabled())

    def test_dry_run_changes_nothing(self):
        result = self.setup_dns("--dry-run", "all")
        self.assertEqual(result.stdout.count("would add"), 8)
        self.assertFalse((self.dir / "da/calls").exists())
        self.assertFalse(self.enabled())

    def test_own_records_are_kept(self):
        own = "_caldavs._tcp.example.com. 300 IN SRV 0 0 8443 dav.example.net."
        with self.zone("example.com").open("a", newline="\n") as f:
            f.write(own + "\n")
        result = self.setup_dns("example.com")
        self.assertIn("has its own _caldavs._tcp SRV 0 0 8443 dav.example.net.", result.stdout)
        # Our TXT path must not be added to another server's SRV record.
        self.assertEqual(self.added("example.com"), [own] + self.expected("example.com")[2:])
        self.assertEqual(self.setup_dns("--remove", "example.com").returncode, 0)
        self.assertEqual(self.added("example.com"), [own])

    def test_remove_all_restores_zones(self):
        self.setup_dns("all")
        result = self.setup_dns("--remove", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.added("example.com") + self.added("example.org"), [])
        self.assertFalse(self.enabled())

    def test_reports_when_directadmin_ignores_the_change(self):
        write(self.dir / "da/broken", "")
        result = self.setup_dns("example.com")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED to add", result.stderr)

    def test_named_serves_the_new_records(self):
        # Once the zone file was written but named kept serving the old zone.
        self.assertEqual(self.setup_dns("all").returncode, 0)
        for domain in ("example.com", "example.org"):
            self.assertEqual(self.loaded(domain).read_text(), self.zone(domain).read_text())
        calls = (self.dir / "da/calls").read_text().splitlines()
        self.assertEqual(calls.count("action=named&value=reload"), 1, "one reload, not one per record")

    def test_missed_reload_is_reported_and_fixed_by_a_rerun(self):
        write(self.dir / "da/no-reload", "")
        result = self.setup_dns("example.com")
        self.assertEqual(result.returncode, 1)
        self.assertIn("named still serves the old zone", result.stderr)
        (self.dir / "da/no-reload").unlink()
        self.assertEqual(self.setup_dns("example.com").returncode, 0)
        self.assertEqual(self.loaded("example.com").read_text(), self.zone("example.com").read_text())

    def test_invalid_domains_are_rejected(self):
        for domain in ("example.com&do=delete", "../example.com", "localhost", "a b.com"):
            self.assertNotEqual(self.setup_dns(domain).returncode, 0, domain)
        self.assertFalse((self.dir / "da/calls").exists())

    def test_hook_queues_records_for_new_domains_only(self):
        new = {"caller": "create:domain", "domain": "new.example", "skip_template": "0", "signed_zone": "0"}
        self.assertEqual(self.hook(**new), [], "must be off until 'all' has run")
        write(self.dir / "etc/dns-autodiscovery", "")
        for change in ({"caller": "create:pointer"}, {"skip_template": "1"}, {"signed_zone": "1"},
                       {"domain": "x.example&do=delete"}, {"domain": ""}):
            self.assertEqual(self.hook(**{**new, **change}), [], change)
        queue = self.hook(**new)
        self.assertEqual(len(queue), 5)
        self.assertEqual(queue[4], "action=named&value=reload")
        self.assertEqual(queue[0], "action=dns&do=add&domain=new.example&type=SRV&name=_caldavs._tcp&value=0 1 443 new.example.")
        self.assertEqual(queue[1], 'action=dns&do=add&domain=new.example&type=TXT&name=_caldavs._tcp&value="path=/caldav/"')


if __name__ == "__main__":
    unittest.main()
