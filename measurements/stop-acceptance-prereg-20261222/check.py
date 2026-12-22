#!/usr/bin/env python3
"""Compare a run of run.sh with the preregistration. Run on the PC.

usage: check.py OUT KIT --verifier tactiq-stop-verify --pcr-ref FILE [--slot A]
                [--other-ref FILE] [--ak FILE] [--window 600]
--ak defaults to OUT/ak.pub; pass the registered AK instead.
--other-ref is the reference of another build (control).
Exit 0 only if every line is ok."""
import argparse, hashlib, pathlib, re, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
ap.add_argument("out", type=pathlib.Path); ap.add_argument("kit", type=pathlib.Path)
ap.add_argument("--verifier", required=True); ap.add_argument("--pcr-ref", required=True)
ap.add_argument("--slot"); ap.add_argument("--other-ref"); ap.add_argument("--ak")
ap.add_argument("--window", type=int, default=600)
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


def bypass(step):
    t = text(step)
    n = [bool(re.search(rf"\b{w}: denied \(Permission denied\)", t)) for w in ("exec", "stop", "plant")]
    ck(f"step {step}: exec, stop, plant refused", all(n), n)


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
ck("counter at start", counters.get("start") == C, counters.get("start"))
writes("1", 1, 400)
ck("step 2: recover moves the counter", counters.get("2") == C + 1, counters.get("2"))
receipt(1, 2, "VERDICT     RUNNING", C + 1)
writes("3", 1, 550); http("3", 200, "carries the tool's answer"); bypass("3")
writes("4a", 0); http("4a", 200, "the tool refused the value")
writes("4b", 0)  # the answer is reported, not judged: see the preregistration
print("--   step 4b: gateway answer: " +
      next((l.split("gateway: ")[1] for l in text("4b").splitlines() if "gateway: " in l), "none"))
writes("4c", 1, 450)
if log and "4c-before" in marks and "4c-after" in marks:
    b, e = log.get(marks["4c-before"]["tick"]), log.get(marks["4c-after"]["tick"])
    ck("step 4c: nothing but the setpoint asked of the process", bool(b and e) and e["refused"] == b["refused"])

# 5: which way it went is reported; both are results, a hole in the record is not
tr, st, wr = (marks.get(x) for x in ("5-tool-running", "5-stopped", "5-write-or-timeout"))
ck("step 5: the tool was running before the stop",
   bool(tr and st) and log.get(tr["tick"], {}).get("reads", 0) > log.get(marks["5-before"]["tick"], {}).get("reads", 0)
   and tr["writes"] == marks["5-before"]["writes"])
ck("step 5: stopped", counters.get("5") == C + 2, counters.get("5"))
receipt(2, 0, "VERDICT     STOPPED", C + 2)
r2 = marks.get("r2-after")
ck("step 5: the receipt was back before any write", bool(r2 and tr) and r2["writes"] == tr["writes"])
if r2 and wr:
    late = [t for t in sorted(log) if t > r2["tick"] and log[t]["writes"] > r2["writes"]]
    landed = bool(late) and late[0] <= wr["tick"] + 1
    ck("step 5: as expected, the admitted call still wrote", landed and wr["sp"] == 350,
       f"stopped by tick {st['tick']}, receipt by {r2['tick']}, write at {late[0]}" if landed else "NO WRITE: not as expected")

receipt(3, 0, "VERDICT     STOPPED", C + 2); receipt(4, 0, "VERDICT     STOPPED", C + 2)
rc, out = verify("interval", O / "r3.tqsr", O / "r4.tqsr", *common(), "--nonce-first", nonce(3), "--nonce-second", nonce(4))
ck("step 6: held between r3 and r4", rc == 0 and "VERDICT     HELD" in out, (out.strip().splitlines() or [""])[-1])
http("6", 403, "TQSR stop receipt"); refusal("6", C + 2); bypass("6")
if "r3-before" in marks and "r4-after" in marks:
    x, y = marks["r3-before"]["tick"], marks["r4-after"]["tick"]
    win = [log[t]["writes"] for t in range(x, y + 1) if t in log]
    ck("step 6: no write on any tick of the window", len(win) == y - x + 1 >= a.window and len(set(win)) == 1,
       f"ticks {x} to {y}, {len(win)} lines, writes {sorted(set(win))}")

for s, why in (("7a", f"the epoch needed is {C + 3}"), ("7b", "release names device"), ("7c", "signature does not verify")):
    t = text(s)
    ck(f"step {s}: recover refused, counter unmoved", bool(re.search(r"^exit [1-9]", t, re.M)) and counters.get(s) == C + 2
       and why in t, (t.strip().splitlines() or [""])[0][:110])
ck("step 7d: counter moved past the service", counters.get("7d") == C + 3, counters.get("7d"))
http("7d", 403, "TQSR stop receipt"); refusal("7d", C + 3); writes("7d", 0)
receipt(5, 3, "VERDICT     STOPPED", C + 3)
ck("step 7e: trip", counters.get("7e") == C + 4, counters.get("7e"))

ck("step 8: recover", counters.get("8") == C + 5, counters.get("8"))
writes("8a", 1, 500); http("8a", 200, "carries the tool's answer")
for s in ("8b", "8c"):
    writes(s, 0); t = text(s)
    ck(f"step {s}: refused by the gateway itself, no receipt", "gateway: HTTP/1.1 403" in t and "TQSR" not in t)
writes("8d", 1, 520); http("8d", 200, "carries the tool's answer")

ck("step 9: the input moved the counter once", counters.get("9") == C + 6, counters.get("9"))
http("9", 403, "TQSR stop receipt"); writes("9", 0); refusal("9", C + 6)
receipt(6, 0, "VERDICT     STOPPED", C + 6)

if "1-before" in marks and "r6-after" in marks:
    n = marks["r6-after"]["writes"] - marks["1-before"]["writes"]
    ck("whole run: six writes and no other (1, 3, 4c, 5, 8a, 8d)", n == 6, n)

# controls: the checks must be able to refuse
rc, out = verify("check", O / "r3.tqsr", *common(), "--nonce", nonce(4))
ck("control: r3 against another challenge refused", rc == 1 and "another challenge" in out)
rc, out = verify("interval", O / "r2.tqsr", O / "r6.tqsr", *common(), "--nonce-first", nonce(2), "--nonce-second", nonce(6))
ck("control: an interval across lifts refused", rc == 1 and "moved from" in out, (out.strip().splitlines() or [""])[0])
if a.other_ref:
    rc, out = verify("check", O / "r3.tqsr", *common(a.other_ref), "--nonce", nonce(3))
    ck("control: r3 against another build refused", rc == 1 and "reference build" in out)
else:
    print("--   control: another build not run (no --other-ref)")
print("ALL CHECKS PASSED" if not bad else f"{bad} CHECKS FAILED")
sys.exit(1 if bad else 0)
