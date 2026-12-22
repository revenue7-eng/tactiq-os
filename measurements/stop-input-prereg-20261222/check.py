#!/usr/bin/env python3
"""Compare a run of run.sh with the preregistration. Run on the PC.

usage: check.py OUT KIT --verifier tactiq-stop-verify --pcr-ref FILE [--slot A] [--ak FILE]
--ak defaults to OUT/ak.pub; pass the registered AK instead.
Exit 0 only if every line is ok."""
import argparse, hashlib, pathlib, re, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
ap.add_argument("out", type=pathlib.Path); ap.add_argument("kit", type=pathlib.Path)
ap.add_argument("--verifier", required=True); ap.add_argument("--pcr-ref", required=True)
ap.add_argument("--slot"); ap.add_argument("--ak")
a = ap.parse_args()
O, K = a.out, a.kit
dev = (O / "device_id").read_text().strip()
ak = a.ak or str(O / "ak.pub")
C = int((K / "base").read_text())
bad = 0


def ck(name, ok, seen=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + (f"  [{seen}]" if seen != "" else ""))


def text(n):
    p = O / f"{n}.txt"
    return p.read_text(errors="replace") if p.exists() else ""


marks, counters = {}, {}
for l in text("marks").splitlines():
    p = l.split()
    if p[0] == "MARK" and len(p) == 8:
        marks[p[1]] = dict(tick=int(p[3]), writes=int(p[5]), sp=int(p[7]))
    elif p[0] == "COUNTER":
        counters[p[1]] = int(p[2])
# the last start of the plant is this run's
log = {}
for l in text("plant").splitlines():
    if l == "start":
        log = {}
    m = re.fullmatch(r"tick (\d+) writes (\d+) setpoint (\d+) temp (\d+) reads (\d+) refused (\d+)", l)
    if m:
        t, w, s, te, r, x = map(int, m.groups())
        log[t] = dict(writes=w, sp=s, temp=te, reads=r, refused=x)


def verify(*args):
    r = subprocess.run([a.verifier, *map(str, args)], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def common(ref=None):
    ref = ref or a.pcr_ref
    return ["--ak", ak, "--device", dev, "--pcr-ref", ref] + (["--slot", a.slot] if a.slot else [])


def nonce(i):
    return (K / f"n{i}.txt").read_text().strip()


def receipt(i, rc, verdict, count):
    got, out = verify("check", O / f"r{i}.tqsr", *common(), "--nonce", nonce(i))
    ck(f"r{i}: {verdict}, counter {count}", got == rc and verdict in out and f"counter     {count} " in out,
       f"exit {got}, " + (out.strip().splitlines() or [""])[-1])


def writes(step, delta, sp=None):
    b, e = marks.get(f"{step}-before"), marks.get(f"{step}-after")
    if not b or not e:
        return ck(f"step {step}: marks present", False)
    d = e["writes"] - b["writes"]
    ck(f"step {step}: writes +{delta}" + (f", setpoint {sp}" if sp else ""),
       d == delta and (sp is None or e["sp"] == sp), f"+{d}, {e['sp']}")


def http(step, code, what):
    t = text(step)
    ck(f"step {step}: {code}, {what}", f"gateway: HTTP/1.1 {code}" in t and what in t,
       next((l.split("gateway: ")[1] for l in t.splitlines() if "gateway: " in l), "no answer"))


def refusal(step, count):
    """The 403 body: a verified refusal of exactly the call that was sent."""
    t = text(step)
    r, s = re.search(r"\breceipt ([0-9a-f]+)", t), re.search(r"\bsent ([0-9a-f]+)", t)
    if not r or not s:
        return ck(f"step {step}: receipt kept", False)
    with tempfile.NamedTemporaryFile(suffix=".tqsr") as f:
        f.write(bytes.fromhex(r[1])); f.flush()
        rc, out = verify("check", f.name, *common(), "--no-nonce")
    # attest-stop, request_digest: tag, method, NUL, path, NUL, body
    d = hashlib.sha256(b"tactiq-stop/request/v1\0POST\0/mcp\0" + bytes.fromhex(s[1])).hexdigest()
    ck(f"step {step}: receipt verifies, counter {count}, names the call sent",
       rc in (3, 4) and f"counter     {count} " in out and d in out, f"exit {rc}")


print(f"device {dev}, counter at start {C}")
ck("counter at start, even", counters.get("start") == C and C % 2 == 0, counters.get("start"))
receipt(1, 2, "VERDICT     RUNNING", C)
writes("a", 1, 500); http("a", 200, "carries the tool's answer")
ck("step b: the input moved the counter once", counters.get("b") == C + 1 == counters.get("end"), counters.get("b"))
http("c", 403, "TQSR stop receipt"); writes("c", 0); refusal("c", C + 1)
receipt(2, 0, "VERDICT     STOPPED", C + 1)
if "r1-before" in marks and "r2-after" in marks:
    x, y = marks["r1-before"], marks["r2-after"]
    ck("whole run: one write and no other", y["writes"] - x["writes"] == 1, y["writes"] - x["writes"])
    n = [t for t in range(x["tick"], y["tick"] + 1) if t in log]
    ck("no tick missing", len(n) == y["tick"] - x["tick"] + 1, len(n))
rc, out = verify("check", O / "r2.tqsr", *common(), "--nonce", nonce(1))
ck("control: r2 against another challenge refused", rc == 1 and "another challenge" in out)
print("--   the input service said:")
for l in text("input").splitlines()[-4:]:
    print("     " + l[:150])
print("ALL CHECKS PASSED" if not bad else f"{bad} CHECKS FAILED")
sys.exit(1 if bad else 0)
