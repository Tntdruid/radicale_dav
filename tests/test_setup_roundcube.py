"""Tests for scripts/setup_roundcube.sh and the Roundcube plugin it installs.

Runs a copy of the script against a small fake Roundcube, with stand-ins for
curl, and the plugin against stand-ins for Roundcube's classes. Needs PHP.

    python3 tests/test_setup_roundcube.py
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "roundcube/radicale_dav/radicale_dav.php"
PATCH = ROOT / "roundcube/caldav_suite-timezone.patch"
PHP = shutil.which("php")
NODE = shutil.which("node")
CONFIG = "<?php\n$config = [];\n$config['plugins'] = ['archive'];\n"

# The last part of each download URL is the file in downloads/.
FAKE_CURL = """#!/bin/sh
[ ! -f offline ] || { echo "no network" >&2; exit 6; }
cp "downloads/${2##*/}" "$4"
"""

# Loads the plugin the way Roundcube does, and prints what it did as JSON.
HARNESS = r"""<?php
class rcube { static function raise_error($m, $l = false, $t = false) { $GLOBALS['out']['errors'][] = $m; } }
class rcube_plugin {
    function load_config() {}
    function add_hook($name, $callback) { $GLOBALS['hooks'][$name] = $callback; }
    function require_plugin($name) {
        if ($GLOBALS['in']['broken']) { throw new Error('boom'); }
        $GLOBALS['out']['loaded'][] = $name;
    }
}
class user {
    public $ID = 7;
    function get_prefs() { return $GLOBALS['in']['prefs']; }
    function save_prefs($p) { $GLOBALS['out']['saved'] = $p; }
}
class config { function get($k, $d = null) { return $GLOBALS['in']['config'][$k] ?? $d; } }
class output { function send() { $GLOBALS['out']['sent'] = true; } }
class rcmail extends rcube {
    public $user, $config, $output;
    static function get_instance() {
        static $i;
        if (!$i) { $i = new rcmail; $i->user = new user; $i->config = new config; $i->output = new output; }
        return $i;
    }
}
$in = json_decode(file_get_contents('php://stdin'), true);
$out = ['loaded' => [], 'saved' => null, 'errors' => [], 'sent' => false];
$hooks = [];
$_SESSION = $in['session'];
register_shutdown_function(function () { echo json_encode($GLOBALS['out']); });
include $argv[1];
(new radicale_dav)->init();
$out['hooks'] = array_keys($hooks);
foreach ($in['run'] as $name => $args) {
    $out['result'][$name] = isset($hooks[$name]) ? $hooks[$name]($args) : $args;
}
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def patched_files():
    """The files the patch is for, as they are before it: its own lines, at the right place."""
    files = {}
    for part in re.split(r"^--- a/", PATCH.read_text(encoding="utf-8"), flags=re.M)[1:]:
        name, _, *body = part.splitlines()
        lines = files[name] = []
        for line in body:
            hunk = re.match(r"@@ -(\d+)", line)
            if hunk:
                lines += ["// filler"] * (int(hunk[1]) - 1 - len(lines))
            elif line[:1] in (" ", "-"):
                lines.append(line[1:])
    return {name: "\n".join(lines) + "\n" for name, lines in files.items()}


def tarball(path, files):
    with tarfile.open(path, "w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo("suite-abc/" + name)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))


@unittest.skipUnless(PHP, "PHP is not installed")
class SetupRoundcube(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        script = (ROOT / "scripts/setup_roundcube.sh").read_text(encoding="utf-8")

        common = {name: "x\n" for name in ("js/a.js", "skins/a.css", "LICENSE", "README.md")}
        common.update(patched_files())
        common["localization/en_US.inc"] = "<?php\n$labels['calendar'] = 'Calendar';\n"
        (self.dir / "downloads").mkdir()
        tarball(self.dir / "downloads" / (self.value(script, "LOGIN") + ".tar.gz"), {
            **common, "caldav_suite.php": "<?php // resolve_credentials\n",
            "lib/CalDAVClient.php": "<?php // leaks the password\n"})
        tarball(self.dir / "downloads" / (self.value(script, "FIXED") + ".tar.gz"), {
            "lib/CalDAVClient.php": "<?php // assertInsideBase\n", "lib/CalDAVClient.php.bak": "old\n"})
        release = self.dir / "downloads" / self.value(script, "RELEASE").rsplit("/", 1)[1]
        with zipfile.ZipFile(release, "w") as z:
            z.writestr("caldav_suite/vendor/autoload.php", "<?php\n")
        write(self.dir / "bin/curl", FAKE_CURL)

        for old, new in (
                (r'^\[ "\$\(id -u\)" -eq 0 \].*$', ""),
                (r"^PATH=.*$", "PATH=$PWD/bin:$PATH"),
                (r"^PHP=.*$", "PHP=php"),
                (r"^WEB_PATH=.*$", "WEB_PATH=web"),
                (r"^CUSTOMBUILD=.*$", "CUSTOMBUILD=custombuild"),
                (r"^STORE=\S*", "STORE=share/roundcube"),
                (r"^RELEASE_SHA256=.*$", "RELEASE_SHA256=" + hashlib.sha256(release.read_bytes()).hexdigest()),
                (r"^ +chown .*$", ""),
                (r"python3 -I", f"'{Path(sys.executable).as_posix()}' -I")):
            script, count = re.subn(old, lambda _: new, script, flags=re.M)
            self.assertEqual(count, 1, old)
        write(self.dir / "plugin/scripts/setup_roundcube.sh", script)
        shutil.copytree(ROOT / "roundcube", self.dir / "plugin/roundcube")
        (self.dir / "custombuild").mkdir()
        self.hook = self.dir / "custombuild/custom/hooks/roundcube/post/radicale_dav.sh"
        self.build_roundcube()

    def value(self, script, name):
        return re.search(rf"^{name}=(.*)$", script, re.M)[1]

    def build_roundcube(self, version="1.7.7", config=CONFIG):
        """Like "da build roundcube": a new Roundcube without any of our changes."""
        shutil.rmtree(self.dir / "web", ignore_errors=True)
        write(self.dir / "web/program/include/iniset.php", f"<?php\ndefine('RCMAIL_VERSION', '{version}');\n")
        write(self.dir / "web/config/config.inc.php", config)
        (self.dir / "web/plugins/archive").mkdir(parents=True)

    def run_setup(self, *args, code=0):
        result = subprocess.run(["sh", "plugin/scripts/setup_roundcube.sh", *args], cwd=self.dir,
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def run_hook(self):
        result = subprocess.run(["sh", self.hook.relative_to(self.dir).as_posix()], cwd=self.dir,
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout + result.stderr

    def read(self, path):
        return (self.dir / path).read_text(encoding="utf-8")

    def plugins(self):
        return sorted(p.name for p in (self.dir / "web/plugins").iterdir())

    def lists(self):
        text = self.read("web/plugins/radicale_dav/config.inc.php")
        return [re.findall("'([^']*)'", re.search(rf"\['{name}'\] = array\((.*)\);", text)[1])
                for name in ("radicale_dav_enabled", "radicale_dav_except")]

    def assert_enabled(self):
        self.assertEqual(self.plugins(), ["archive", "caldav_suite", "radicale_dav"])
        self.assertEqual(self.read("web/config/config.inc.php").count("$config['plugins'][] = 'radicale_dav';"), 1)

    def assert_untouched(self, config=CONFIG):
        self.assertEqual(self.plugins(), ["archive"])
        self.assertEqual(self.read("web/config/config.inc.php"), config)

    def test_install_rerun_and_remove(self):
        self.run_setup("alice@example.com")
        self.assert_enabled()
        self.assertEqual(self.lists(), [["alice@example.com"], []])
        self.run_setup("all", "--except", "Example.ORG", "bob@example.com")
        self.assert_enabled()
        self.assertEqual(self.lists(), [["*"], ["example.org", "bob@example.com"]])
        self.run_setup("--remove")
        self.assert_untouched()
        self.assertFalse(self.hook.exists())
        self.assertFalse((self.dir / "share/roundcube").exists())

    def test_installs_the_fixed_client_and_danish(self):
        self.run_setup("all")
        suite = "web/plugins/caldav_suite/"
        self.assertIn("assertInsideBase", self.read(suite + "lib/CalDAVClient.php"))
        self.assertFalse((self.dir / suite / "lib/CalDAVClient.php.bak").exists())
        self.assertIn("'Kalender'", self.read(suite + "localization/da_DK.inc"))

    def test_time_zone_fix_is_applied(self):
        # New events were suggested in UTC, and a click on a day opened the day before.
        self.run_setup("all")
        for name in ("calendar_view", "event_dialog", "task_dialog"):
            text = self.read(f"web/plugins/caldav_suite/js/{name}.js")
            self.assertIn("caldav_suite.localDateTime(", text)
            self.assertNotRegex(text, r"(now|current|3600000\))\.toISOString\(\)\.substr")
        self.assertEqual(list((self.dir / "web/plugins/caldav_suite/js").glob("*.orig")), [])

    def test_stops_if_the_fix_does_not_fit(self):
        patch = self.dir / "plugin/roundcube/caldav_suite-timezone.patch"
        write(patch, patch.read_text(encoding="utf-8").replace("var byDate = {};", "var other = {};"))
        self.assertIn("does not fit", self.run_setup("all", code=1))
        self.assert_untouched()

    def test_survives_a_roundcube_build_without_network(self):
        self.run_setup("all", "--except", "example.org")
        write(self.dir / "offline", "")
        self.build_roundcube(config=CONFIG.rstrip("\n") + " // no newline at the end")
        self.run_hook()
        self.assert_enabled()
        self.assertEqual(self.lists(), [["*"], ["example.org"]])

    def test_not_enabled_in_an_unknown_roundcube(self):
        self.run_setup("all")
        for version in ("1.8.0", "2.0.0", "1.5.9", "1.70.0"):
            self.build_roundcube(version)
            self.assertIn("only for Roundcube", self.run_hook())
            self.assert_untouched()

    def test_update_keeps_the_mailboxes(self):
        self.run_setup("--update", code=1)
        self.run_setup("example.com")
        self.run_setup("--update")
        self.assert_enabled()
        self.assertEqual(self.lists(), [["example.com"], []])

    def test_roundcube_17_layout(self):
        # Since 1.7 the web path is only public_html/ in Roundcube's folder.
        (self.dir / "web/public_html").mkdir()
        script = self.dir / "plugin/scripts/setup_roundcube.sh"
        write(script, script.read_text(encoding="utf-8").replace("WEB_PATH=web\n", "WEB_PATH=web/public_html\n"))
        self.run_setup("all")
        self.assert_enabled()

    def test_bad_arguments_change_nothing(self):
        for args in (["alice"], ["a b.example.com"], ["x;y.example.com"], ["@example.com"], ["a@b@c.dk"], ["--foo"],
                     ["all", "--except", "all"], ["--remove", "all"], ["--except", "example.com"], []):
            self.run_setup(*args, code=1)
            self.assert_untouched()

    def test_failed_download_keeps_the_installed_version(self):
        write(self.dir / "offline", "")
        self.run_setup("all", code=6)
        self.assert_untouched()
        (self.dir / "offline").unlink()
        self.run_setup("all")
        write(self.dir / "offline", "")
        self.run_setup("example.com", code=6)
        self.assert_enabled()
        self.assertEqual(self.lists(), [["*"], []])

    def test_does_not_replace_somebody_elses_caldav_suite(self):
        write(self.dir / "web/plugins/caldav_suite/mine", "")
        self.assertIn("already installed", self.run_setup("all", code=1))
        self.assertTrue((self.dir / "web/plugins/caldav_suite/mine").exists())


@unittest.skipUnless(NODE, "Node.js is not installed")
class LocalDateTime(unittest.TestCase):
    def test_gives_local_time(self):
        added = "\n".join(re.findall(r"^\+(?!\+\+)(.*)$", PATCH.read_text(encoding="utf-8").split("--- a/js/calendar_view.js")[0], re.M))
        script = "var s = {" + added + """};
            console.log([s.localDateTime('2026-12-22T07:04:00Z'), s.localDateTime('2026-07-22T07:04:00Z'),
                s.localDateTime(new Date(2026, 11, 22)), s.localDateTime('2026-12-22T09:00:00+01:00'), s.timezone()].join());"""
        for zone, expected in (
                ("Europe/Copenhagen", "2026-12-22T08:04,2026-07-22T09:04,2026-12-22T00:00,2026-12-22T09:00"),
                ("America/New_York", "2026-12-22T02:04,2026-07-22T03:04,2026-12-22T00:00,2026-12-22T03:00")):
            result = subprocess.run([NODE, "-e", script], env={**os.environ, "TZ": zone}, capture_output=True, text=True)
            self.assertEqual(result.stdout.strip(), f"{expected},{zone}", result.stderr)


@unittest.skipUnless(PHP, "PHP is not installed")
class RoundcubePlugin(unittest.TestCase):
    ME = "alice@example.com"
    FORCED = {"caldav_suite_url": "http://127.0.0.1:5232/alice%40example.com/", "caldav_suite_username": "",
              "caldav_suite_password": "", "caldav_suite_extra_urls": ""}

    def run_plugin(self, login=ME, enabled=("*",), excluded=(), prefs=None, broken=False, **hooks):
        data = {"session": {"username": login}, "prefs": prefs or {"x": 1}, "broken": broken, "run": hooks,
                "config": {"radicale_dav_enabled": list(enabled), "radicale_dav_except": list(excluded)}}
        with tempfile.TemporaryDirectory() as tmp:
            harness = Path(tmp) / "harness.php"
            harness.write_text(HARNESS, encoding="utf-8")
            result = subprocess.run([PHP, str(harness), str(PLUGIN)], input=json.dumps(data),
                                    capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_who_gets_the_calendar(self):
        for login, enabled, excluded, expected in (
                (self.ME, ["*"], [], True),
                ("Alice@Example.COM", ["alice@example.com"], [], True),
                (self.ME, ["example.com"], [], True),
                (self.ME, ["bob@example.com", "example.org"], [], False),
                (self.ME, [], [], False),
                (self.ME, ["*"], ["example.com"], False),
                (self.ME, ["*"], ["alice@example.com"], False),
                ("alice@sub.example.com", ["example.com"], [], False),
                ("sysuser", ["*"], [], False),
                ("", ["*"], [], False)):
            with self.subTest(login=login, enabled=enabled, excluded=excluded):
                out = self.run_plugin(login, enabled, excluded)
                self.assertEqual(out["loaded"], ["caldav_suite"] if expected else [])
                self.assertEqual(out["saved"] is not None, expected)

    def test_connection_is_forced(self):
        evil = {"caldav_suite_url": "http://10.0.0.1/", "caldav_suite_extra_urls": "http://10.0.0.2/"}
        self.assertEqual(self.run_plugin(prefs=evil)["saved"], self.FORCED)
        self.assertEqual(self.run_plugin(prefs={**self.FORCED, "caldav_suite_username": "bob"})["saved"], self.FORCED)
        self.assertIsNone(self.run_plugin(prefs=self.FORCED)["saved"])

        out = self.run_plugin(
            preferences_save={"section": "caldav_suite", "prefs": {**evil, "caldav_suite_first_day": "1"}},
            preferences_list={"section": "caldav_suite", "blocks": {"connection": 1, "display": 1, "geocoding": 1}})
        self.assertEqual(out["result"]["preferences_save"]["prefs"], {**self.FORCED, "caldav_suite_first_day": "1"})
        self.assertEqual(list(out["result"]["preferences_list"]["blocks"]), ["display"])

    def test_other_settings_are_left_alone(self):
        save = {"section": "general", "prefs": {"timezone": "auto"}}
        self.assertEqual(self.run_plugin(preferences_save=save)["result"]["preferences_save"], save)

    def test_actions_that_contact_other_servers_are_blocked(self):
        for action in ("plugin.caldav-test-connection", "plugin.caldav-geocode"):
            out = self.run_plugin(ready={"task": "mail", "action": action})
            self.assertTrue(out["sent"])
            self.assertNotIn("result", out)  # the request ended there
        self.assertFalse(self.run_plugin(ready={"task": "mail", "action": "plugin.caldav-events"})["sent"])

    def test_webmail_survives_a_broken_calendar(self):
        out = self.run_plugin(broken=True)
        self.assertIn("boom", out["errors"][0])
        self.assertEqual(out["hooks"], [])


if __name__ == "__main__":
    unittest.main()
