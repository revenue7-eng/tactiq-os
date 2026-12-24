#!/usr/bin/env python3
"""Compare the data partition after the run with the registration. Run on the PC.

usage: check.py TACTIQ KIT BASELINE --ak FILE --pcr-ref FILE --other-ref FILE
                --slot A|B --stop-verify BIN --envelope-verify BIN

TACTIQ    /data/tactiq of the exported partition (read only)
KIT       the kit made by make-releases.sh and make-nonces.sh
BASELINE  `ls` of stop/receipts and audit taken before the release was started
--ak         the registered AK, not the copy on the partition
--other-ref  the PCR reference of another build, which must be refused
Exit 0 only if every line is ok."""
import argparse, hashlib, pathlib, re, struct, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
for x in ("tactiq", "kit", "baseline"):
    ap.add_argument(x, type=pathlib.Path)
for x in ("ak", "pcr-ref", "other-ref", "slot", "stop-verify", "envelope-verify"):
    ap.add_argument("--" + x, required=True)
a = ap.parse_args()
dev = (a.tactiq / "keys/device_id").read_text().strip()
C = int((a.kit / "counter").read_text())
H = (a.kit / "block").read_text().strip()
N = {i: (a.kit / f"boot{i}/nonce").read_text().strip() for i in range(1, 7)}
old = set(a.baseline.read_text().split())
bad = 0


def ck(name, ok, seen=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + (f"  [{seen}]" if seen != "" else ""))


def run(*c):
    r = subprocess.run([str(x) for x in c], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def last(out):
    v = [l for l in out.splitlines() if l.strip() and not l.startswith("VERDICT")]
    r = [l for l in v if "refused at" in l or l.startswith("tactiq-")]
    r = r or [l for l in out.splitlines() if l.startswith("VERDICT")]
    return (r or v or [""])[-1][:140]


def common(ref=None, slot=None):
    return ["--ak", a.ak, "--device", dev, "--pcr-ref", ref or a.pcr_ref, "--slot", slot or a.slot]


other = "B" if a.slot == "A" else "A"
ck("challenges come from the block hash",
   all(N[i] == hashlib.sha256(f"{H} rc16 boot {i}".encode()).hexdigest() for i in N), H[:16])

# --- stop receipts ---------------------------------------------------------
rec = sorted((p for p in (a.tactiq / "stop/receipts").glob("*.tqsr") if p.name not in old),
             key=lambda p: p.name)
by = {}
for p in rec:
    m = re.fullmatch(r"(\d{20})-(boot|input|recover)(?:-\d+)?\.tqsr", p.name)
    if not m:
        ck(f"receipt {p.name}: known name", False)
        continue
    hit = [i for i in N if bytes.fromhex(N[i]) in p.read_bytes()]
    by.setdefault((hit[0] if hit else 0, m[2]), []).append((int(m[1]), p))

STOP, SERVICE, RUN = 0, 3, 2          # exit statuses of tactiq-stop-verify check
WORD = {STOP: "stopped, on the TPM's word", SERVICE: "stopped, on the service's word", RUN: "running"}
# The start made without the drive between boot 0 and boot 1 (see the registration):
# its press, if it took, is a receipt without a challenge, and boot 1 finds C+1.
pressed = (0, "input") in by
print("note the press made without the drive " + ("moved" if pressed else "did not move") + " the counter")
want = {(1, "boot"): (C + 1, STOP) if pressed else (C, SERVICE), (1, "input"): (C + 1, STOP),
        (2, "recover"): (C + 2, RUN), (2, "boot"): (C + 2, RUN), (2, "input"): (C + 3, STOP),
        (3, "boot"): (C + 3, STOP), (4, "boot"): (C + 3, STOP), (5, "boot"): (C + 3, STOP),
        (6, "recover"): (C + 4, RUN), (6, "boot"): (C + 4, RUN)}
for k, (count, rc) in want.items():
    got = by.get(k, [])
    ck(f"boot {k[0]}, {k[1]}: a receipt", bool(got), len(got))
    for c, p in got:
        s, out = run(a.stop_verify, "check", p, *common(), "--nonce", N[k[0]])
        ck(f"boot {k[0]}, {k[1]}: {WORD[rc]}, counter {count}", s == rc and c == count, f"exit {s}, counter {c}")
for c, p in by.get((0, "boot"), []):
    s, out = run(a.stop_verify, "check", p, *common(), "--no-nonce")
    ck(f"boot 0, no drive: stopped, no challenge, counter {C}", s in (3, 4) and c == C, f"exit {s}, counter {c}")
ck("boot 0 and the start without the drive: a receipt each", len(by.get((0, "boot"), [])) == 2, len(by.get((0, "boot"), [])))
for c, p in by.get((0, "input"), []):
    s, out = run(a.stop_verify, "check", p, *common(), "--no-nonce")
    ck(f"the start without the drive: stopped, no challenge, counter {C + 1}", s in (3, 4) and c == C + 1, f"exit {s}, counter {c}")
extra = sorted(k for k in by if k not in want and k[0] != 0)
ck("no other receipt", not extra, extra or "")

# --- envelopes -------------------------------------------------------------
def reset_count(p):
    b = p.read_bytes(); at = 6
    for _ in range(2):
        at += 2 + struct.unpack_from(">H", b, at)[0]
    return struct.unpack_from(">QII", b, at)[1]


env = {i: [] for i in range(7)}
for p in sorted((a.tactiq / "audit").glob("*.msg")):
    if p.name in old:
        continue
    b = p.with_suffix(".bundle")
    d = b.read_bytes() if b.exists() else b""
    hit = [i for i in N if bytes.fromhex(N[i]) in d]
    env[hit[0] if hit else 0].append(p.with_suffix(""))


def envelope(stem, nonce, ima=None, **k):
    if ima is None:
        ima = a.tactiq / "audit" / ("ima-r%010d.bin" % reset_count(stem.with_suffix(".attest")))
    return run(a.envelope_verify, "check", stem, *common(**k), "--ima-log", ima,
               *(["--nonce", nonce] if nonce else []))


resets = {}
for i, stems in env.items():
    ck(f"boot {i}: at least 3 envelopes", len(stems) >= 3, len(stems))
    r = [envelope(s, N.get(i)) for s in stems]
    # The agent saves the IMA list at most one cycle behind its quotes, and the
    # power is pulled: the last envelope of a boot may be newer than the list.
    if len(r) > 3 and r[-1][0] and "UnrecognizedState" in r[-1][1]:
        print(f"note boot {i}: the last envelope is not covered by the saved IMA list, not counted")
        stems, r = stems[:-1], r[:-1]
    no = [(s.name, last(o)) for s, (rc, o) in zip(stems, r) if rc]
    ck(f"boot {i}: every envelope accepted{', no challenge asked' if i == 0 else ''}", bool(stems) and not no, no[:2] or "")
    resets[i] = {reset_count(s.with_suffix(".attest")) for s in stems}
flat = sorted(resets[0]) + [min(resets[i]) for i in range(1, 7) if resets[i]]
ck("each start has its own TPM reset count, in order; two without a challenge",
   len(resets[0]) == 2 and all(len(resets[i]) == 1 for i in range(1, 7)) and flat == sorted(set(flat)) and len(flat) == 8, flat)

# --- what must be refused --------------------------------------------------
def refused(name, res, why):
    rc, out = res
    ck("refused: " + name, rc == 1 and why in out, f"exit {rc}, {last(out)}")


if env[1] and env[0] and (1, "input") in by and (2, "input") in by:
    s = env[1][0]
    refused("an envelope against another challenge", envelope(s, N[2]), "another challenge")
    refused("an envelope without a challenge", envelope(env[0][0], N[1]), "carries no nonce")
    refused("an envelope against the other slot", envelope(s, N[1], slot=other), "UnrecognizedState")
    refused("an envelope against another build", envelope(s, N[1], ref=a.other_ref), "UnrecognizedState")
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        for e in ("msg", "attest", "sig", "bundle"):
            (t / f"x.{e}").write_bytes(s.with_suffix("." + e).read_bytes())
        ima = a.tactiq / "audit" / ("ima-r%010d.bin" % reset_count(s.with_suffix(".attest")))
        g = bytearray((t / "x.sig").read_bytes()); g[-5] ^= 1; (t / "x.sig").write_bytes(g)
        refused("an envelope with one bit of the signature changed", envelope(t / "x", N[1], ima=ima), "signature")
        # the first ten entries of the list
        b = ima.read_bytes(); at = 0
        dl = 20
        for _ in range(10):
            n = struct.unpack_from("<I", b, at + 4 + dl)[0]
            at += 4 + dl + 4 + n
            at += 4 + struct.unpack_from("<I", b, at)[0]
        (t / "cut.bin").write_bytes(b[:at])
        refused("an envelope with the IMA list cut to 10 entries", envelope(s, N[1], ima=t / "cut.bin"), "UnrecognizedState")
        p = by[(1, "input")][0][1]
        chk = lambda f, n, **k: run(a.stop_verify, "check", f, *common(**k), "--nonce", n)
        refused("a stop receipt against another challenge", chk(p, N[2]), "another challenge")
        refused("a stop receipt against the other slot", chk(p, N[1], slot=other), "not the reference build")
        refused("a stop receipt against another build", chk(p, N[1], ref=a.other_ref), "not the reference build")
        g = bytearray(p.read_bytes()); g[len(g) // 2] ^= 1; (t / "r").write_bytes(g)
        refused("a stop receipt with one bit changed", chk(t / "r", N[1]), "")
        q = by[(3, "boot")][0][1] if (3, "boot") in by else None
        if q:
            refused("two stopped receipts across a power cycle as one interval",
                    run(a.stop_verify, "interval", by[(2, "input")][0][1], q, *common(),
                        "--nonce-first", N[2], "--nonce-second", N[3]), "the TPM was reset in between")
        else:
            ck("refused: interval across a power cycle", False, "no receipt of boot 3")
else:
    ck("material for the refusals", False)
print("ALL CHECKS PASSED" if not bad else f"{bad} CHECKS FAILED")
sys.exit(1 if bad else 0)
