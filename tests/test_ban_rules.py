"""Regression tests for the brute-force rules in config/.

Checks that fail2ban, CSF and CrowdSec extract the right client IP from
Radicale's failed-login line, and that forged X-Forwarded-For values or
usernames cannot make them ban someone else.

    python3 tests/test_ban_rules.py
"""
import re
import sys
from pathlib import Path

import yaml  # PyYAML (python3-pyyaml / pip install pyyaml)

CONFIG = Path(__file__).resolve().parent.parent / "config"
IP = r"(?P<ip>[0-9A-Fa-f:.]+)"


def fail2ban_regex():
    text = (CONFIG / "fail2ban-filter-radicale.conf").read_text()
    rx = re.search(r"^failregex = (.+)$", text, re.M).group(1)
    return rx.replace("<HOST>", IP)


def csf_regex():
    text = (CONFIG / "csf-regex-radicale.pm").read_text()
    rx = re.search(r"\$line =~ /(.+)/\)\) \{", text).group(1)
    # The one capture group is the IP.
    return rx.replace("([0-9A-Fa-f:.]+)'", IP + "'")


def crowdsec_regex():
    # Parse the real YAML: a bad escape here once stopped CrowdSec from starting.
    parser = yaml.safe_load((CONFIG / "crowdsec-parser-radicale.yaml").read_text())
    pattern = parser["nodes"][0]["grok"]["pattern"]
    pattern = pattern.replace("%{NOTSPACE}", r"\S+").replace("%{IP:source_ip}", IP)
    return pattern.replace("%{GREEDYDATA:login}", ".*")


def check_crowdsec_files():
    """Every CrowdSec file must load as YAML and have the keys CrowdSec needs."""
    required = {
        "crowdsec-acquis-radicale.yaml": ("source", "journalctl_filter", "labels"),
        "crowdsec-parser-radicale.yaml": ("name", "filter", "nodes", "statics"),
        "crowdsec-scenario-radicale.yaml": ("type", "name", "filter", "groupby", "capacity", "leakspeed"),
    }
    problems = []
    for name, keys in required.items():
        data = yaml.safe_load((CONFIG / name).read_text())
        missing = [k for k in keys if k not in (data or {})]
        if missing:
            problems.append(f"{name}: missing {missing}")
    return problems


RULES = {"fail2ban": fail2ban_regex(), "csf": csf_regex(), "crowdsec": crowdsec_regex()}

PREFIX = "radicale[812]: [812/Thread-3] [WARNING] "
CASES = [
    # (description, log line, expected IP or None)
    ("IPv4 behind proxy",
     PREFIX + "Failed login attempt from 127.0.0.1 (forwarded for '203.0.113.7'): 'alice@example.com' (Invalid credentials)",
     "203.0.113.7"),
    ("IPv6 behind proxy",
     PREFIX + "Failed login attempt from 127.0.0.1 (forwarded for '2001:db8::1'): 'alice@example.com'",
     "2001:db8::1"),
    ("old template: forged entry first, real client last",
     PREFIX + "Failed login attempt from 127.0.0.1 (forwarded for '6.6.6.6, 203.0.113.8'): 'alice@example.com'",
     "203.0.113.8"),
    ("username that imitates the log format",
     PREFIX + "Failed login attempt from 127.0.0.1 (forwarded for '203.0.113.9'): \"x (forwarded for '6.6.6.6'):\"",
     "203.0.113.9"),
    ("forged header with junk is not trusted",
     PREFIX + "Failed login attempt from 127.0.0.1 (forwarded for 'evil text, 203.0.113.10'): 'a'",
     None),
    ("direct local login without proxy is ignored",
     PREFIX + "Failed login attempt from 127.0.0.1: 'alice@example.com'",
     None),
    ("successful login is ignored",
     PREFIX + "Successful login: 'alice@example.com'",
     None),
]


def main():
    failures = 0
    for problem in check_crowdsec_files():
        failures += 1
        print(f"FAIL crowdsec: {problem}")
    for name, rx in RULES.items():
        compiled = re.compile(rx)
        for description, line, expected in CASES:
            match = compiled.search(line)
            got = match.group("ip") if match else None
            if got != expected:
                failures += 1
                print(f"FAIL {name}: {description}: expected {expected}, got {got}")
    total = len(RULES) * len(CASES) + 3
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
