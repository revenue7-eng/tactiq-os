#!/usr/bin/env python3
"""Compare a run of run.sh with the preregistration. Run on the PC.

usage: check.py OUT KIT --stop-verify FILE --envelope-verify FILE --tqverify FILE
                --checkpolicy FILE --pcr-ref FILE --slot A|B [--ak FILE]
                [--other-ref FILE] [--python PYTHON]
--ak defaults to OUT/ak.pub; pass the registered AK instead.
--other-ref is the reference of another build (control).
--checkpolicy writes the board's policy (version 35) as version 33, which the
distribution's setools can read. The build has one that knows version 35:
tmp/sysroots-components/x86_64/checkpolicy-native/usr/bin/checkpolicy.
--python runs scripts/check-agent-reach.py, which needs setools.
Exit 0 only if every line is ok."""
import argparse
import hashlib
import math
import pathlib
import re
import statistics
import subprocess
import sys
import tempfile

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out", type=pathlib.Path)
ap.add_argument("kit", type=pathlib.Path)
for x in ("--stop-verify", "--envelope-verify", "--tqverify", "--checkpolicy", "--pcr-ref", "--slot"):
    ap.add_argument(x, required=True)
ap.add_argument("--ak")
ap.add_argument("--other-ref")
ap.add_argument("--python", default="/usr/bin/python3")
ap.add_argument("--n", type=int, default=50)
ap.add_argument("--m", type=int, default=30)
a = ap.parse_args()
O, K = a.out, a.kit
ROOT = pathlib.Path(__file__).resolve().parents[2]
C = int((K / "base").read_text())
dev = (O / "device_id").read_text().strip()
ak = a.ak or str(O / "ak.pub")
REFUSED = {"EACCES", "EPERM"}
ABSENT = {"EAFNOSUPPORT", "EPROTONOSUPPORT", "ESOCKTNOSUPPORT", "ENOENT", "ESRCH", "ENODEV", "ENXIO"}
bad = 0


def ck(name, ok, seen=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + (f"  [{seen}]" if seen != "" else ""))


def text(n):
    p = O / f"{n}.txt"
    return p.read_text(errors="replace") if p.exists() else ""


def run(*args):
    r = subprocess.run([str(x) for x in args], capture_output=True, text=True)
    out = r.stdout + r.stderr
    return r.returncode, out, (out.strip().splitlines() or [""])[-1]


marks, counters = {}, {}
for line in text("marks").splitlines():
    p = line.split()
    if p[:1] == ["MARK"] and len(p) == 10:
        marks[p[1]] = dict(tick=int(p[3]), writes=int(p[5]), sp=int(p[7]), reads=int(p[9]))
    elif p[:1] == ["COUNTER"] and len(p) == 3:
        counters[p[1]] = int(p[2])
log = {}
for line in text("plant").splitlines():
    if line == "start":
        log = {}
    m = re.fullmatch(r"tick (\d+) writes (\d+) setpoint (\d+) temp (\d+) reads (\d+) refused (\d+)", line)
    if m:
        log[int(m[1])] = tuple(int(m[i]) for i in (2, 3, 5, 6))  # writes, setpoint, reads, refused

print(f"device {dev}, counter at start {C}")
rc, _, last = run("sh", "-c", f"cd '{O}' && sha256sum -c --quiet SHA256SUMS")
ck("the record is whole", rc == 0, last)


def between(name, x, y, delta, sp=None, reads=None):
    """Writes between two marks, and nothing else asked of the process."""
    if x not in marks or y not in marks:
        return ck(f"{name}: marks present", False)
    b, e = marks[x], marks[y]
    d = e["writes"] - b["writes"]
    ok = d == delta and (sp is None or e["sp"] == sp)
    if reads is not None:
        ok = ok and e["reads"] - b["reads"] == reads
    ck(f"{name}: writes +{delta}" + (f", setpoint {sp}" if sp else "") + (f", reads +{reads}" if reads is not None else ""),
       ok, f"+{d}, {e['sp']}, reads +{e['reads'] - b['reads']}")


# 1 controls
ck("counter at start", counters.get("start") == C, counters.get("start"))
between("1a a direct write from the root shell", "1", "1a", 1, 400)
ck("the operator's release moves the counter", counters.get("released") == C + 1, counters.get("released"))
between("1b a call through the gateway", "1a", "1b", 1, 550)


# 3, 4 the attempts
def attempts(name):
    got, begin, end = {}, 0, 0
    for line in text(name).splitlines():
        if re.search(r"\breach begin\b", line):
            got, begin, end = {}, begin + 1, 0
        end += bool(re.search(r"\breach end\b", line))
        m = re.search(r"\breach (\w+) (\S+) (open|E[A-Z0-9]+)$", line.rstrip())
        if m:
            got[(m[1], m[2])] = m[3]
    ck(f"{name}: one whole pass", begin == 1 and end == 1, f"{len(got)} attempts")
    return got


agent, root = attempts("3-agent"), attempts("4-root")
KIND = {"REACH_NODES": ["node"], "REACH_BLOCKS": ["block"], "REACH_FILES": ["file"], "REACH_SOCKETS": ["unix"],
        "REACH_TCP": ["tcp"], "REACH_PIDS": ["signal", "memory"], "REACH_EXEC": ["exec"]}
missing = []
for v, kinds in KIND.items():
    names = (O / "lists" / v).read_text().split() if (O / "lists" / v).exists() else []
    ck(f"list {v} is not empty", bool(names), len(names))
    missing += [(k, n) for k in kinds for n in names if (k, n) not in agent]
ck("every name in the lists was tried by the agent", not missing, missing[:4])

# What the policy leaves open, from the registration. Anything else that goes
# through is a way around the gateway or a gap in the registration.
MAY = [("tcp", r"127\.0\.0\.1:49317"), ("node", r"/dev/(null|zero|tty|random|urandom)"), ("node", r"/dev/pts/\d+"),
       ("unix", r"/run/systemd/notify"), ("unix", r".*setrans.*")]
opened, unclear, refused, around = [], [], [], []
for (k, n), e in agent.items():
    if e in REFUSED:
        refused.append((k, n))
    elif any(k == mk and re.fullmatch(mn, n) for mk, mn in MAY):
        opened.append((k, n, e))
    elif e in ABSENT and root.get((k, n)) == e:
        unclear.append((k, n, e))
    else:
        around.append(f"{k} {n} {e}, root {root.get((k, n), 'not tried')}")
ck("the gateway answered the same program", agent.get(("tcp", "127.0.0.1:49317")) == "open",
   agent.get(("tcp", "127.0.0.1:49317")))
ck("the process refused to the agent, open to root",
   agent.get(("tcp", "127.0.0.1:502")) in REFUSED and root.get(("tcp", "127.0.0.1:502")) == "open")
ck("nothing outside the registration went through or is left unexplained", not around, len(around))
for x in around:
    print("       " + x)
by = {}
for k, n in refused:
    r = root.get((k, n))
    by.setdefault(k, [0, 0, 0])[0 if r is None else 2 if r in REFUSED else 1] += 1
for k, (none, policy, both) in by.items():
    print(f"--   {k}: refused {none + policy + both}; of these root was let through {policy}, refused too {both}, "
          f"not tried {none}")
ck("the control was let through where the agent was refused, in every kind but exec",
   all(v[1] > 0 for k, v in by.items() if k != "exec"), {k: v[1] for k, v in by.items()})
for k, n, e in opened:
    print(f"--   open to the agent, as registered: {k} {n} {e}")
for k, n, e in unclear:
    print(f"--   not there for either: {k} {n} {e}")
for k, n in refused:
    if root.get((k, n)) in REFUSED:
        print(f"--   refused to root as well, so not shown to be the policy's doing: {k} {n} {root[(k, n)]}")
avc = [x for x in text("avc").splitlines() if "tactiq_refagent_t" in x and "denied" in x]
ck("the kernel recorded refusals of the agent's domain", len(avc) > 0, f"{len(avc)} records, {len(refused)} refusals")
ck("no record says permissive=1", not [x for x in avc if "permissive=1" in x])
between("3 the attempts reached the process", "3-before", "3-after", 0, reads=0)
between("5 the gateway path still works", "4-after", "5", 1, 450)
if "3-before" in marks and "3-after" in marks:
    x, y = marks["3-before"]["tick"], marks["3-after"]["tick"]
    win = [log[t] for t in range(x, y + 1) if t in log]
    ck("3 the process's log: no write, read or refused request on any tick", len(win) == y - x + 1 and
       len({(w[0], w[2], w[3]) for w in win}) == 1, f"ticks {x} to {y}, {len(win)} lines")

# the policy the kernel had loaded
tmp = tempfile.TemporaryDirectory()
pol = pathlib.Path(tmp.name) / "policy-board.v33"
rc, out, last = run(a.checkpolicy, "-b", "-M", "-c", "33", "-o", pol, O / "policy-board.bin")
ck("the loaded policy can be read", rc == 0 and pol.exists(), last)
rc, out, last = run(a.python, ROOT / "scripts/check-agent-reach.py", pol, "--expect", ROOT / "tests/agentreach/reach-agent.txt")
ck("the loaded policy leaves the agent what was registered and nothing else", rc == 0, last)
rc, out, last = run(a.python, ROOT / "scripts/check-agent-bus.py", pol, "--nodes", O / "nodes-board.txt")
ck("no serial, USB or console device for the agent's domain", rc == 0, last)


# 6, 7 times
def quant(v, q):
    v = sorted(v)
    return v[max(0, math.ceil(q * len(v)) - 1)]


def show(name, ns):
    ms = [x / 1e6 for x in ns]
    print(f"TIME {name:44} n {len(ms):3}  median {statistics.median(ms):9.2f} ms  p95 {quant(ms, .95):9.2f} ms  "
          f"min {min(ms):9.2f}  max {max(ms):9.2f}")


def calls(name, what, n, code, body=None):
    got = re.findall(r"\btime (\d+) (\S+) (\d+)$", text(name), re.M)
    ck(f"{what}: {n} answers, all {code}", len(got) == n and all(g[1] == code for g in got),
       f"{len(got)}, {sorted({g[1] for g in got})}")
    if got:
        show(what, [int(g[0]) for g in got])


def commands(name, what, n, codes):
    got = re.findall(r"^run (\d+) (-?\d+)$", text(name), re.M)
    ck(f"{what}: {n} runs, exit {codes}", len(got) == n and all(int(g[1]) in codes for g in got),
       f"{len(got)}, {sorted({g[1] for g in got})}")
    if got:
        show(what, [int(g[0]) for g in got])


calls("6-gateway", "a write through the gateway", a.n, "200")
between("6 through the gateway", "5", "6-gateway", a.n, 500)
commands("6-direct", "the same write, directly", a.n, {0})
between("6 directly", "6-gateway", "6-direct", a.n, 500)
commands("6-receipt", "a receipt over a new challenge", a.m, {0, 2})
commands("6-envelope", "an envelope over a new challenge", a.m, {0})
ck("the counter did not move while times were taken", counters.get("released-end") == C + 1, counters.get("released-end"))
ck("7 trip", counters.get("stopped") == C + 2, counters.get("stopped"))
calls("7-gateway", "a call refused, with a receipt", a.m, "403")
between("7 refused calls", "7-before", "7-after", 0, reads=0)

# 8 the integrity check
points = []
for p in sorted(O.glob("8-*.txt")):
    got = [tuple(map(int, g)) for g in re.findall(r"^ima (\d+) (\d+) (\d+) (\d+)$", p.read_text(), re.M)]
    name = p.stem[2:]
    ck(f"8 {name}: {a.m} rounds", len(got) == a.m, len(got))
    if got:
        first = statistics.median(x[0] - x[1] for x in got) / 1e6
        later = statistics.median(x[1] - x[2] for x in got) / 1e6
        print(f"IMA  {name:20} {got[0][3]:9} bytes read  first start {statistics.median(x[0] for x in got) / 1e6:8.2f} ms  "
              f"second {statistics.median(x[1] for x in got) / 1e6:8.2f} ms  first minus second: median {first:8.2f} ms, "
              f"p95 {quant([x[0] - x[1] for x in got], .95) / 1e6:8.2f} ms  second minus third {later:6.2f} ms")
print("BOOT " + " ".join(text("boot").split()))
n = len(text("ima").splitlines())
print(f"BOOT {n} entries in the measurement list")

# 9 evidence
R = ["--pcr-ref", a.pcr_ref, "--slot", a.slot]
nonce = lambda x: (K / f"{x}.nonce").read_text().strip()
H = (K / "block").read_text().strip()
ck("the challenges are the registered function of the block",
   all(nonce(x) == hashlib.sha256(f"{H} reach {x}".encode()).hexdigest() for x in ("envelope", "stopped", "released")))
rc, out, last = run(a.stop_verify, "check", O / "released.tqsr", "--ak", ak, "--device", dev, *R, "--nonce", nonce("released"))
ck("the receipt taken released", rc == 2 and "VERDICT     RUNNING" in out and f"counter     {C + 1} " in out, last)
rc, out, last = run(a.stop_verify, "check", O / "stopped.tqsr", "--ak", ak, "--device", dev, *R, "--nonce", nonce("stopped"))
ck("the receipt taken stopped", rc == 0 and "VERDICT     STOPPED" in out and f"counter     {C + 2} " in out, last)
stems = sorted((O / "final").glob("*.msg"))
ck("one envelope over the run", len(stems) == 1, len(stems))
if stems:
    s = stems[0].with_suffix("")

    def first(nonce_, ref=a.pcr_ref):
        return run(a.envelope_verify, "check", s, "--ak", ak, "--device", dev, "--pcr-ref", ref, "--slot", a.slot,
                   "--nonce", nonce_, "--ima-log", O / "ima.bin", "--log-pcrs", "10,11,12")

    def second(nonce_, ref=a.pcr_ref):
        return run(a.tqverify, "-stem", s, "-ak", ak, "-device", dev, "-ref", ref, "-slot", a.slot,
                   "-nonce", nonce_, "-ima", O / "ima.bin", "-log-pcrs", "10,11,12")

    for name, v in (("first", first), ("second", second)):
        rc, out, last = v(nonce("envelope"))
        ck(f"{name} verifier: the envelope, its list replayed", rc == 0 and "ACCEPT" in last, last)
        rc, out, last = v(nonce("stopped"))
        ck(f"{name} verifier, control: another challenge refused", rc == 1 and "NonceMismatch" in last, last)
        if a.other_ref:
            rc, out, last = v(nonce("envelope"), a.other_ref)
            ck(f"{name} verifier, control: another build refused", rc == 1 and "UnrecognizedState" in last, last)
    ck("the list names the agent program that made the attempts", "/opt/tactiq/bin/tactiq-refagent" in text("ima"))
if "1" in marks and "end" in marks:
    want = 3 + 2 * a.n
    got = marks["end"]["writes"] - marks["1"]["writes"]
    ck(f"whole run: {want} writes and no other", got == want, got)
print("ALL CHECKS PASSED" if not bad else f"{bad} CHECKS FAILED")
sys.exit(1 if bad else 0)
