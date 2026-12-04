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
IP = r"[0-9A-Fa-f:.]+"


def fail2ban_regex():
    text = (CONFIG / "fail2ban-filter-radicale.conf").read_text()
    rx = re.search(r"^failregex = (.+)$", text, re.M).group(1)
    return rx.replace("<HOST>", f"(?P<ip>{IP})")


def csf_regex():
    text = (CONFIG / "csf-regex-radicale.pm").read_text()
    rx = re.search(r"\$line =~ /(.+)/\)\) \{", text).group(1)
    # The rule returns $2, the second capture group: name it "ip".
    ret = re.search(r'return \("[^"]*",\$(\d)', text).group(1)
    assert ret == "2", f"CSF rule returns ${ret}, expected $2"
    return rx.replace(f"({IP})\\1", f"(?P<ip>{IP})\\1")


def crowdsec_regex():
    # Parse the real YAML: a bad escape here once stopped CrowdSec from starting.
    parser = yaml.safe_load((CONFIG / "crowdsec-parser-radicale.yaml").read_text())
    pattern = parser["nodes"][0]["grok"]["pattern"]
    return grok_to_re(pattern)


def grok_to_re(pattern):
    """Turn the grok macros used here into Python regex groups."""
    def repl(m):
        kind, name = m.group(1), m.group(2)
        rx = {"IP": IP, "NOTSPACE": r"\S+", "GREEDYDATA": ".*"}[kind]
        return f"(?P<{name}>{rx})" if name else rx
    return re.sub(r"%\{(\w+)(?::(\w+))?\}", repl, pattern)


def crowdsec_ip(match):
    """source_ip as the parser's statics compute it."""
    groups = match.groupdict()
    for name in ("radicale_xff_sq", "radicale_xff_dq", "radicale_peer"):
        if groups.get(name):
            return groups[name]
    return None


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


# Each tool sees the line differently: CrowdSec gets Radicale's message,
# fail2ban the journal line without the date, CSF the rsyslog file line.
RULES = {
    "fail2ban": (fail2ban_regex(), lambda msg: "dav radicale[812]: " + msg, lambda m: m.group("ip")),
    "csf": (csf_regex(), lambda msg: "Dec  4 10:00:00 dav radicale[812]: " + msg, lambda m: m.group("ip")),
    "crowdsec": (crowdsec_regex(), lambda msg: msg, crowdsec_ip),
}

W = "[812/Thread-3] [WARNING] "
I = "[812/Thread-4] [INFO] "
# A client-sent X-Forwarded-For that imitates a failed-login line. Python's %r
# puts it in "..." because it contains a '.
FORGED = "x Failed login attempt from a (forwarded for '6.6.6.6'): x"
CASES = [
    # (description, Radicale log message, expected IP or None)
    ("IPv4 behind proxy",
     W + "Failed login attempt from 127.0.0.1 (forwarded for '203.0.113.7'): 'alice@example.com' (Invalid credentials)",
     "203.0.113.7"),
    ("IPv6 behind proxy",
     W + "Failed login attempt from 127.0.0.1 (forwarded for '2001:db8::1'): 'alice@example.com'",
     "2001:db8::1"),
    ("old template: forged entry first, real client last",
     W + "Failed login attempt from 127.0.0.1 (forwarded for '6.6.6.6, 203.0.113.8'): 'alice@example.com'",
     "203.0.113.8"),
    ("username that imitates the log format",
     W + "Failed login attempt from 127.0.0.1 (forwarded for '203.0.113.9'): \"x (forwarded for '6.6.6.6'):\"",
     "203.0.113.9"),
    ("old template: junk before the real client does not hide it",
     W + "Failed login attempt from 127.0.0.1 (forwarded for 'evil text, 203.0.113.10'): 'a'",
     "203.0.113.10"),
    ("\"...\"-quoted header (contains a ')",
     W + "Failed login attempt from 127.0.0.1 (forwarded for \"it's, 203.0.113.11\"): 'a'",
     "203.0.113.11"),
    ("'...'-quoted header with escaped quote",
     W + r"""Failed login attempt from 127.0.0.1 (forwarded for 'a\'b"c, 203.0.113.12'): 'a'""",
     "203.0.113.12"),
    ("Radicale timestamp prefix",
     "[2026-12-04 10:00:00 +0000] " + W + "Failed login attempt from 127.0.0.1 (forwarded for '203.0.113.14'): 'a'",
     "203.0.113.14"),
    ("forged failed-login text in the header of a failed login",
     W + f"Failed login attempt from 127.0.0.1 (forwarded for \"{FORGED}\"): 'u' (dovecot)",
     None),
    ("forged failed-login text in the header of an access line",
     I + f"GET request for '/' received from 127.0.0.1 (forwarded for \"{FORGED}\") using 'curl/8.5.0'",
     None),
    ("forged journal and Radicale prefix in the request path",
     I + "GET request for \"/a radicale[1]: [1/T] [WARNING] Failed login attempt from a (forwarded for '6.6.6.6'): x\""
         " received from 127.0.0.1 (forwarded for '203.0.113.13') using 'curl/8.5.0'",
     None),
    ("direct local login without proxy is ignored",
     W + "Failed login attempt from 127.0.0.1: 'alice@example.com'",
     None),
    ("successful login is ignored",
     I + "Successful login: 'alice@example.com' (dovecot)",
     None),
]


HUB = CONFIG.parent / "contrib" / "crowdsec-hub"
# Expected source IP per line of .tests/radicale-logs/radicale-logs.log.
HUB_EXPECTED = ["203.0.113.7", "203.0.113.8", "2001:db8::7", "203.0.113.9", "203.0.113.10",
                "198.51.100.20", None, None]


def check_hub_parser():
    """The CrowdSec Hub parser (contrib/) finds the right IP in its own test log."""
    parser = yaml.safe_load((HUB / "parsers/s01-parse/tntdruid/radicale-logs.yaml").read_text())
    pattern = re.compile(grok_to_re(parser["grok"]["pattern"]))
    lines = (HUB / ".tests/radicale-logs/radicale-logs.log").read_text().splitlines()
    problems = []
    for line, expected in zip(lines, HUB_EXPECTED, strict=True):
        message = line.split("]: ", 1)[1]  # what crowdsecurity/syslog-logs leaves
        match = pattern.search(message)
        got = crowdsec_ip(match) if match else None
        if got != expected:
            problems.append(f"expected {expected}, got {got}: {line}")
    for name in ("scenarios/tntdruid/radicale-bf.yaml", "collections/tntdruid/radicale.yaml"):
        yaml.safe_load((HUB / name).read_text())
    return problems


def main():
    failures = 0
    for problem in check_crowdsec_files():
        failures += 1
        print(f"FAIL crowdsec: {problem}")
    for problem in check_hub_parser():
        failures += 1
        print(f"FAIL crowdsec hub: {problem}")
    for name, (rx, line_for, ip_of) in RULES.items():
        compiled = re.compile(rx)
        for description, message, expected in CASES:
            match = compiled.search(line_for(message))
            got = ip_of(match) if match else None
            if got != expected:
                failures += 1
                print(f"FAIL {name}: {description}: expected {expected}, got {got}")
    total = len(RULES) * len(CASES) + 3 + len(HUB_EXPECTED)
    print(f"{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
