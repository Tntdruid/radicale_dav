"""Tests for the CrowdSec part of scripts/setup_protection.sh.

Runs a copy of the script with /etc and /tmp pointed at a temporary
directory, where small shell scripts stand in for cscli, crowdsec and
systemctl.

    python3 tests/test_setup_protection.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Like the real one: the collection stays "installed" when its files are
# deleted, and installing it again then does nothing.
FAKE_CSCLI = """#!/bin/sh
parser=etc/crowdsec/parsers/s01-parse/radicale-logs.yaml
scenario=etc/crowdsec/scenarios/radicale-bf.yaml
case "$1 $2" in
    "collections install")
        [ ! -f offline ] || { echo "hub unreachable" >&2; exit 1; }
        [ ! -f installed ] || exit 0
        [ ! -e $parser ] && [ ! -e $scenario ] || { echo "local file in the way" >&2; exit 1; }
        mkdir -p etc/crowdsec/parsers/s01-parse etc/crowdsec/scenarios
        echo "name: tntdruid/radicale-logs" > $parser
        echo "name: tntdruid/radicale-bf" > $scenario
        : > installed ;;
    "collections remove")
        [ -f installed ] || exit 0
        rm -f $parser $scenario installed ;;
    "parsers list") echo "crowdsecurity/syslog-logs,enabled" ;;
    "bouncers list") echo "firewall" ;;
esac
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


class SetupCrowdSec(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        script = (ROOT / "scripts/setup_protection.sh").read_text(encoding="utf-8")
        root_check = '[ "$(id -u)" -eq 0 ] ||'
        self.assertEqual(script.count(root_check), 1)
        script = script.replace(root_check, "true ||").replace("/etc/", "etc/").replace("/tmp/", "tmp/")
        script = script.replace("set -eu\n", "set -eu\nPATH=$PWD/bin:$PATH\n", 1)
        write(self.dir / "scripts/setup_protection.sh", script)
        shutil.copytree(ROOT / "config", self.dir / "config")
        write(self.dir / "bin/cscli", FAKE_CSCLI)
        write(self.dir / "bin/crowdsec", "#!/bin/sh\n[ ! -f bad-config ]\n")
        write(self.dir / "bin/systemctl", "#!/bin/sh\necho \"$@\" >> systemctl.log\n")
        (self.dir / "etc/crowdsec").mkdir(parents=True)
        (self.dir / "tmp").mkdir()

    def run_setup(self):
        return subprocess.run(["sh", "scripts/setup_protection.sh", "crowdsec"], cwd=self.dir,
                              env=os.environ, capture_output=True, text=True)

    def names(self):
        files = ("parsers/s01-parse/radicale-logs.yaml", "scenarios/radicale-bf.yaml")
        paths = [self.dir / "etc/crowdsec" / f for f in files]
        return [next(line[6:] for line in p.read_text(encoding="utf-8").splitlines() if line.startswith("name: "))
                if p.exists() else None for p in paths]

    HUB = ["tntdruid/radicale-logs", "tntdruid/radicale-bf"]
    LOCAL = ["radicale_dav/radicale-logs", "radicale_dav/radicale-bf"]

    def install_local(self):
        for source, target in (("parser", "parsers/s01-parse/radicale-logs.yaml"),
                               ("scenario", "scenarios/radicale-bf.yaml")):
            path = self.dir / "etc/crowdsec" / target
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / f"config/crowdsec-{source}-radicale.yaml", path)

    def assert_setup(self, names):
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.names(), names, result.stdout)

    def test_new_install_and_rerun(self):
        # Once the script deleted the files the hub had just installed.
        self.assert_setup(self.HUB)
        self.assert_setup(self.HUB)

    def test_upgrade_replaces_local_copies(self):
        self.install_local()
        self.assert_setup(self.HUB)

    def test_repairs_a_tainted_collection(self):
        write(self.dir / "installed", "")
        self.assert_setup(self.HUB)

    def test_falls_back_to_local_copies_then_switches(self):
        write(self.dir / "offline", "")
        self.assert_setup(self.LOCAL)
        (self.dir / "offline").unlink()
        self.assert_setup(self.HUB)

    def test_rejected_config_is_removed_without_reload(self):
        write(self.dir / "bad-config", "")
        for offline in (False, True):
            if offline:
                write(self.dir / "offline", "")
            self.assertEqual(self.run_setup().returncode, 1)
            self.assertEqual(self.names(), [None, None])
            self.assertFalse((self.dir / "etc/crowdsec/acquis.d/radicale.yaml").exists())
        self.assertFalse((self.dir / "systemctl.log").exists())


if __name__ == "__main__":
    unittest.main()
