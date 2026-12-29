#!/usr/bin/env python3
"""
check-agent-reach.py: everything a domain may act on, read from a policy.

Usage:
    check-agent-reach.py POLICY [--domain DOMAIN] [--expect FILE]

POLICY is a compiled kernel policy, normally the one taken from a running
board (/sys/fs/selinux/policy). DOMAIN is tactiq_refagent_t by default.

The assertions in tactiq_fixes say what an AI agent must not reach. This says
what is left: it goes through every allow rule whose source is the domain, by
name or by attribute, conditional rules in either branch included, and prints
each one that lets the domain change or contact something other than itself.
Reading is left out, apart from opening a device. Classes this script does not
know are printed, not skipped, so the list is complete for the policy given.

  port      connect or bind to a port type, with the ports it covers
  socket    a class of socket the domain may create
  peer      connect or send to another domain's Unix socket
  device    open a device node
  write     change a file, directory or other object
  process   act on another process, enter another domain, or have memory that
            is both writable and executable; signull alone only asks whether a
            process exists
  inherited use a descriptor another domain opened and handed over; the domain
            cannot open or connect one by these rules
  right     a capability or a right over the kernel, systemd or the bus
  other     anything else

--expect FILE compares the list with FILE, as printed by an earlier run. Lines
that are new or gone are shown, and the exit status is 1.

Exit status:
    0  listed (and equal to FILE);
    1  different from FILE, or the domain is permissive;
    3  inconclusive: the domain is not in the policy, or has no rule at all.

Needs setools 4 (Ubuntu: apt install setools). SPDX-License-Identifier: MIT
"""
import argparse
import sys
from collections import defaultdict

import setools

# Permissions that neither change nor contact anything.
PASSIVE = {
    "getattr", "read", "ioctl", "lock", "open", "map", "search", "execute", "execute_no_trans", "entrypoint",
    "use", "getopt", "watch", "recvfrom", "recv", "sigchld", "getsched", "view", "compute_av", "status",
    "quotaget", "audit_access",
}
# What every program does to itself.
OWN = {"fork", "signal", "signull", "sigkill", "sigstop", "setrlimit", "setsched", "getpgid", "getsession", "getcap", "setpgid"}
FILES = {"file", "dir", "lnk_file", "chr_file", "blk_file", "sock_file", "fifo_file", "anon_inode", "filesystem"}
RIGHTS = {"capability", "capability2", "cap_userns", "cap2_userns", "system", "security", "service", "dbus", "bpf",
          "perf_event", "io_uring", "lockdown", "kernel_service", "user_namespace"}


def ports(policy, name):
    """The ports of a type, or how many there are when it is a large set."""
    t = policy.lookup_type_or_attr(name)
    types = {str(x) for x in t.expand()}
    got = sorted({(str(c.protocol), c.ports.low, c.ports.high) for c in policy.portcons()
                  if str(c.context.type_) in types})
    text = [f"{p} {lo}" if lo == hi else f"{p} {lo}-{hi}" for p, lo, hi in got]
    return ", ".join(text) if len(text) <= 4 else f"{len(text)} port ranges"


def classify(policy, rule, perms, opened):
    target, cls = str(rule.target), str(rule.tclass)
    if cls.endswith("_socket") or cls == "socket":
        connect = perms & {"name_connect", "name_bind"}
        if connect:
            return "port", f"{target} {cls} ({ports(policy, target)})", connect
        contact = perms & {"connectto", "sendto"}
        if contact:
            return "peer", f"{target} {cls}", contact
        left = perms - PASSIVE
        return ("inherited" if left <= {"write", "append", "setopt", "shutdown", "setattr"} else "other",
                f"{target} {cls}", left)
    if cls in ("chr_file", "blk_file"):
        return "device", f"{target} {cls}", perms & ({"open", "read"} | (perms - PASSIVE))
    left = perms - PASSIVE
    if cls in FILES:
        if left and left <= {"write", "append"} and cls in ("file", "fifo_file") and not opened:
            return "inherited", f"{target} {cls}", left
        return "write", f"{target} {cls}", left
    if cls in ("process", "process2"):
        return "process", f"{target} {cls}", left
    if cls in RIGHTS:
        return "right", f"{target} {cls}", left
    return "other", f"{target} {cls}", left


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("policy")
    ap.add_argument("--domain", default="tactiq_refagent_t")
    ap.add_argument("--expect")
    a = ap.parse_args()
    p = setools.SELinuxPolicy(a.policy)
    try:
        t = p.lookup_type(a.domain)
    except setools.exception.InvalidType:
        print(f"INCONCLUSIVE: no type {a.domain} in this policy")
        return 3
    if t.ispermissive:
        print(f"FAIL: {a.domain} is permissive, the policy refuses it nothing")
        return 1
    found, rules = defaultdict(set), 0
    allow = list(setools.TERuleQuery(p, ruletype=["allow"], source=a.domain, source_indirect=True).results())
    # Opening and writing may be granted by two rules, one of them by attribute.
    can_open = {(str(x), str(r.tclass)) for r in allow if "open" in {str(y) for y in r.perms} for x in r.target.expand()}
    for r in allow:
        rules += 1
        perms = {str(x) for x in r.perms}
        cls = str(r.tclass)
        if str(r.target) != a.domain or cls in RIGHTS:
            kind, what, acts = classify(p, r, perms, any((str(x), cls) in can_open for x in r.target.expand()))
        elif cls == "socket" or cls.endswith("_socket"):
            kind, what, acts = "socket", cls, perms & {"create"}
        elif cls in ("process", "process2"):
            kind, what, acts = "process", f"itself {cls}", perms - PASSIVE - OWN
        else:
            continue  # its own files in /proc and its own pipes
        if not acts:
            continue
        try:
            what += f" if {r.conditional}"
        except setools.exception.RuleNotConditional:
            pass
        found[(kind, what)] |= acts
    if not rules:
        print(f"INCONCLUSIVE: no allow rule for {a.domain}")
        return 3
    order = ["port", "socket", "peer", "device", "write", "process", "right", "inherited", "other"]
    lines = [f"{k:9} {w} {{ {' '.join(sorted(v))} }}"
             for (k, w), v in sorted(found.items(), key=lambda x: (order.index(x[0][0]), x[0][1]))]
    print("\n".join(lines))
    print(f"-- {a.domain}: {rules} allow rules, {len(lines)} lines in the list", file=sys.stderr)
    if not a.expect:
        return 0
    want = [x.rstrip("\n") for x in open(a.expect) if x.strip()]
    new, gone = [x for x in lines if x not in want], [x for x in want if x not in lines]
    for x in new:
        print("NEW  " + x)
    for x in gone:
        print("GONE " + x)
    print("PASS: the list is the expected one" if not new and not gone else "FAIL: the list differs")
    return 1 if new or gone else 0


if __name__ == "__main__":
    sys.exit(main())
