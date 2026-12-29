#!/usr/bin/env python3
"""
check-agent-bus.py: assertion 11 of tactiq_fixes, read from a binary policy.

Usage:
    check-agent-bus.py POLICY [--src DIR] [--nodes FILE] [--control DOMAIN]

POLICY is a compiled kernel policy, normally the one taken from a running
board (/sys/fs/selinux/policy), so the answer is about what the kernel has
loaded, not about the source tree.

The check: no allow rule in the policy, conditional rules included and in
either branch, lets an AI agent domain do any of open, read, write, append,
ioctl, map on a chr_file of a bus device type.

A compiled policy keeps no attribute that only rules expand: neither
tactiq_ai_agent_domain (used by the neverallow blocks alone) nor
serial_device survives into the kernel policy. So the two sets come from
outside it:
  agent domains  every "typeattribute X tactiq_ai_agent_domain" in the .te
                 files under --src (tactiq-os-selinux at the image's pin);
                 without --src, tactiq_refagent_t;
  bus devices    tty_device_t usbtty_device_t virtio_device_t (the members
                 of serial_device named in tactiq_fixes.te) and usb_device_t,
                 plus every type found in --nodes, the output of
                 "ls -lZ" over the board's serial and USB device nodes, so a
                 node labelled with an unexpected type is checked as well. Booleans are not consulted:
a rule under a boolean that is off today counts, since a boolean can be
switched at run time (patch 0006 removed exactly such a branch).

The control: the same search, with a domain that must reach a serial device
(getty_t by default) as the source, has to find at least one rule. If it
finds none, the search would find nothing for anyone and the result for the
agent says nothing.

A permissive agent domain fails the check as well: the kernel then allows
it everything without any allow rule.

Also printed: the rules conditioned on init_daemons_use_tty that touch a
serial device. With patch 0006 there are none; on a policy built before it
there are, and the agent check fails on them.

Exit status:
    0  no grant from an agent domain to a bus device, control found grants;
    1  at least one grant from an agent domain to a bus device;
    3  inconclusive: no agent domain, a named type missing from the policy,
       no label read from --nodes, a node there that is no serial or USB
       device (/dev/null and the like), or the control found nothing.

Needs setools 4 (Ubuntu: apt install setools). SPDX-License-Identifier: MIT
"""
import argparse
import re
import sys

import setools

PERMS = {"open", "read", "write", "append", "ioctl", "map"}
BUS = {"tty_device_t", "usbtty_device_t", "virtio_device_t", "usb_device_t"}
# Nodes every domain may open. In --nodes their types would count as buses.
NOT_BUS = {"/dev/" + x for x in ("null", "zero", "full", "random", "urandom", "tty", "ptmx")}


def agents_from_src(src):
    import pathlib
    out = set()
    pat = re.compile(r"^\s*typeattribute\s+(\w+)\s+([\w,\s]+);")
    for f in sorted(pathlib.Path(src).rglob("*.te")):
        for line in f.read_text(errors="replace").splitlines():
            m = pat.match(line)
            if m and "tactiq_ai_agent_domain" in re.split(r"[,\s]+", m.group(2)):
                out.add(m.group(1))
    return out


def types_from_nodes(path):
    out = set()
    for line in open(path, errors="replace"):
        if not line.startswith("c"):
            continue  # character device nodes only, not the directories
        for m in re.finditer(r"\w+:\w+:(\w+):s\d", line):
            out.add(m.group(1))
    return out


def not_bus(path):
    return sorted({line.split()[-1] for line in open(path, errors="replace") if line.startswith("c")} & NOT_BUS)


def has_type(p, name):
    try:
        p.lookup_type(name)
        return True
    except setools.exception.InvalidType:
        return False


def cond_text(rule):
    try:
        c = rule.conditional
    except setools.exception.RuleNotConditional:
        return "unconditional"
    return "if ({}) branch {}".format(c, rule.conditional_block)


def grants(p, sources, targets):
    """Allow rules on chr_file from any of sources to any of targets with a
    permission in PERMS. Returns (source, target, perms, condition, rule)."""
    found = []
    q = setools.TERuleQuery(p, ruletype=["allow"], tclass=["chr_file"])
    for rule in q.results():
        hit = PERMS & {str(x) for x in rule.perms}
        if not hit:
            continue
        for r in rule.expand():
            s, t = str(r.source), str(r.target)
            if s in sources and t in targets:
                found.append((s, t, sorted(hit), cond_text(rule), str(rule)))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("policy")
    ap.add_argument("--src", help="tactiq-os-selinux tree at the image's pin")
    ap.add_argument("--nodes", help="ls -lZ output for the board's device nodes")
    ap.add_argument("--control", default="getty_t")
    a = ap.parse_args()

    p = setools.SELinuxPolicy(a.policy)
    print("policy: {} (version {})".format(a.policy, p.version))

    agents = agents_from_src(a.src) if a.src else {"tactiq_refagent_t"}
    bus = set(BUS)
    if a.nodes:
        other = not_bus(a.nodes)
        if other:
            print("INCONCLUSIVE: {} lists nodes that are no serial or USB device: {}".format(a.nodes, " ".join(other)))
            return 3
        found = types_from_nodes(a.nodes)
        print("types on the board's nodes: {}".format(" ".join(sorted(found)) or "(none read)"))
        if not found:
            print("INCONCLUSIVE: no SELinux label read from {}".format(a.nodes))
            return 3
        bus |= found
    print("agent domains: {}".format(" ".join(sorted(agents)) or "(none)"))
    print("bus devices:   {}".format(" ".join(sorted(bus))))
    if not agents:
        print("INCONCLUSIVE: no agent domain, the assertion holds of nothing")
        return 3
    missing = sorted(t for t in agents | bus if not has_type(p, t))
    if missing:
        print("INCONCLUSIVE: not in the policy: {}".format(" ".join(missing)))
        return 3

    if not has_type(p, a.control):
        print("INCONCLUSIVE: control domain {} not in the policy".format(a.control))
        return 3
    ctl = grants(p, {a.control}, bus)
    print("control {}: {} grant(s) to bus devices".format(a.control, len(ctl)))
    for s, t, perms, cond, _ in ctl[:5]:
        print("  {} -> {} {} [{}]".format(s, t, ",".join(perms), cond))

    tun = []
    for b in p.bools():
        if str(b) == "init_daemons_use_tty":
            q = setools.TERuleQuery(p, ruletype=["allow"], tclass=["chr_file"],
                                    boolean=["init_daemons_use_tty"])
            tun = [r for r in q.results()
                   if any(str(x.target) in bus for x in r.expand())]
            print("boolean init_daemons_use_tty: present, state {}, "
                  "{} rule(s) under it reach a bus device".format(b.state, len(tun)))
            break
    else:
        print("boolean init_daemons_use_tty: absent")

    perm = sorted(t for t in agents if p.lookup_type(t).ispermissive)
    for t in perm:
        print("PERMISSIVE {}: the kernel allows it everything and only logs".format(t))

    bad = grants(p, agents, bus)
    for s, t, perms, cond, rule in bad:
        print("GRANT {} -> {} {} [{}]".format(s, t, ",".join(perms), cond))
        print("      from: {}".format(rule))

    if perm:
        print("RESULT: FAIL, permissive agent domain(s): {}".format(" ".join(perm)))
        return 1
    if bad:
        print("RESULT: FAIL, {} grant(s) from an agent domain to a bus device".format(len(bad)))
        return 1
    if not ctl:
        print("RESULT: INCONCLUSIVE, the control found no grant either")
        return 3
    print("RESULT: PASS, no agent domain reaches a serial or raw USB device")
    return 0


if __name__ == "__main__":
    sys.exit(main())
