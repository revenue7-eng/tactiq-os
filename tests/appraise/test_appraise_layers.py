#!/usr/bin/env python3
"""Tests for scripts/appraise-layers.py.

What this guards
----------------
appraise-layers.py turns one TPM quote, its logs and a signed RIM into the
per-layer outcomes of trace-spec section 3.1.5, and records which route
established each layer: the layer's event log, the RIM, or both. Its failure
modes are quiet: a layer reported established on a route that did not hold, a
separator-only layer reported as measured, a RIM accepted from the wrong signer,
a log that does not replay hidden behind a matching reference.

Evidence: the committed quote in measurements/tpm-quotes-dev-20261015 (rc14
development image, PCR 0 to 12, TCG2 boot log and IMA log). RIMs are built here
from that quote's own PCR values and signed with the development hierarchy in
pki/dev, so each case knows exactly which layers a reference should match.

Needs: python3, openssl, tpm2_checkquote (tpm2-tools).
Run: python3 tests/appraise/test_appraise_layers.py
"""

import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "scripts" / "appraise-layers.py"
EV = REPO / "measurements" / "tpm-quotes-dev-20261015"
PKI = REPO / "pki" / "dev"
NONCE = "8d61166e0b06211c22559c62d3bcb9d7c5d88b126818cc063ced5babc90288d4"

spec = importlib.util.spec_from_file_location("appraise_layers", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

fails = 0


def check(name, cond, detail=""):
    global fails
    print(f"{'ok  ' if cond else 'FAIL'} {name}{'' if cond else ': ' + detail}")
    fails += not cond


def quote_values():
    att = tool.parse_attest((EV / "quote.msg").read_bytes())
    return tool.pcr_file((EV / "quote.pcr").read_bytes(), att["sel"])


def make_rim(d, name, values, signer="rim-signer", alter=None, sel=range(10), raw=None, log=None):
    vals = {str(i): [values[i].hex()] for i in sel}
    for i, v in (alter or {}).items():
        vals[str(i)] = [v]
    for i, v in (raw or {}).items():
        vals[str(i)] = v
    rim = d / f"{name}.json"
    pcr = {"selection": list(sel), "values": vals}
    if log is not None:
        pcr["log"] = log
    rim.write_text(json.dumps({"pcr": pcr}))
    subprocess.run(
        ["openssl", "cms", "-sign", "-binary", "-noattr", "-md", "sha256",
         "-in", str(rim), "-signer", str(PKI / f"{signer}.pem"),
         "-inkey", str(PKI / f"{signer}.key.pem"), "-certfile", str(PKI / "signing-ca.pem"),
         "-outform", "DER", "-out", str(rim) + ".p7s"], check=True, capture_output=True)
    return rim


def run(d, *extra, pcr=True, logs=True, rim=None, root=None, attest=None, sig=None, ima=None):
    out = d / "out.json"
    cmd = [sys.executable, "-I", str(TOOL), "--ak", str(EV / "ak.pub"),
           "--attest", str(attest or EV / "quote.msg"), "--sig", str(sig or EV / "quote.sig"),
           "--json", str(out)]
    if pcr:
        cmd += ["--pcr", str(EV / "quote.pcr")]
    if logs:
        cmd += ["--bios-log", str(logs if isinstance(logs, Path) else EV / "quote.bios.log"),
                "--ima-log", str(ima or EV / "quote.ima.log")]
    if rim:
        cmd += ["--rim", str(rim), "--rim-p7s", str(rim) + ".p7s",
                "--root", str(root or PKI / "root-ca.pem")]
    r = subprocess.run(cmd + list(extra), capture_output=True, text=True)
    res = json.loads(out.read_text()) if out.exists() and r.returncode != 1 else None
    if out.exists():
        out.unlink()
    return r.returncode, r.stdout, res


def ascii_entry(pcr, path, fd):
    """One ima-ng line as ascii_runtime_measurements prints it, template hash right."""
    td = b"".join(struct.pack("<I", len(x)) + x for x in
                  (b"sha256:\0" + fd, path.encode() + b"\0", b""))
    return f"{pcr} {tool.hashlib.sha1(td).hexdigest()} ima-ng sha256:{fd.hex()} {path}\n"


def to_binary(text):
    """The same list in binary_runtime_measurements form (SHA-1 template digests)."""
    out = b""
    for line in text.splitlines():
        f = line.split()
        if not f:
            continue
        alg, dig = f[3].split(":", 1)
        parts = (alg.encode() + b":\0" + bytes.fromhex(dig), f[4].encode() + b"\0",
                 bytes.fromhex(f[5]) if len(f) > 5 else b"")
        td = b"".join(struct.pack("<I", len(x)) + x for x in parts)
        out += (struct.pack("<I", int(f[0])) + bytes.fromhex(f[1]) + struct.pack("<I", len(f[2]))
                + f[2].encode() + struct.pack("<I", len(td)) + td)
    return out


def layer(res, n):
    return ((res or {}).get("platform_measurement") or {}).get("layers", {}).get(f"pcr:{n}")


def main():
    for t in ("openssl", "tpm2_checkquote"):
        if not shutil.which(t):
            print(f"NOT ESTABLISHED: {t} is missing")
            return 2
    values = quote_values()
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        rim_all = make_rim(d, "all", values)
        rim_8 = make_rim(d, "pcr8", values, alter={8: "11" * 32})
        # Release RIMs select PCR 0 to 9, as the agent's quotes do. This quote selects
        # PCR 0 to 12, so the composite path needs a RIM over the same selection.
        rim_13 = make_rim(d, "all13", values, sel=range(13))
        rim_13_8 = make_rim(d, "pcr8-13", values, alter={8: "11" * 32}, sel=range(13))

        rc, out, res = run(d, "--qualifying-hex", NONCE,
                           "--require", "pcr:0,pcr:8,pcr:10,pcr:12")
        check("log route alone establishes the measured layers", rc == 0, out)
        check("separator-only PCR 2, 3, 5, 7 are layer-not-measured",
              all(layer(res, n) == {"outcome": "not-established", "reason": "layer-not-measured"}
                  for n in (2, 3, 5, 7)), json.dumps(res))
        check("reset-value PCR 11 is layer-not-measured",
              layer(res, 11) == {"outcome": "not-established", "reason": "layer-not-measured"})
        check("routes without a RIM are log only", res and res["routes"]["pcr:0"] == ["log"])

        rc, out, res = run(d, "--require", "pcr:0=both,pcr:8=both", rim=rim_all)
        check("matching RIM plus log gives both routes", rc == 0 and
              res["routes"]["pcr:0"] == ["log", "reference"], out)
        block = res["platform_measurement"]
        check("the 3.1.5 block carries outcome and reason only",
              all(set(v) <= {"outcome", "reason"} for v in block["layers"].values()))
        exp = "sha256:" + tool.hashlib.sha256(
            b"".join(values[i] for i in sorted(values))).hexdigest()
        check("the 3.1.5 measurement is the composite of the quoted values",
              block["measurement"] == exp)

        rc, out, res = run(d, "--require", "pcr:8=both", rim=rim_8)
        check("a layer the RIM does not match keeps the log route only",
              rc == 2 and res["routes"]["pcr:8"] == ["log"], out)
        rc, out, res = run(d, "--require", "pcr:8", rim=rim_8)
        check("without a named route the log route is enough", rc == 0, out)

        rc, out, res = run(d, "--require", "pcr:0", pcr=False, logs=False, rim=rim_all)
        check("a RIM over another selection leaves the values unknown",
              rc == 2 and res["platform_measurement"] is None, out)
        rc, out, res = run(d, "--require", "pcr:0", pcr=False, logs=False, rim=rim_13)
        check("no logs, no .pcr: the composite matches the RIM and rats establishes by reference",
              rc == 0 and layer(res, 0) == {"outcome": "established"}
              and res["routes"]["pcr:0"] == ["reference"], out)
        rc, out, res = run(d, "--require", "pcr:0", "--definition", "trace-text",
                           pcr=False, logs=False, rim=rim_13)
        check("trace-text does not count the reference route", rc == 2 and layer(res, 0) is None,
              out)
        rc, out, res = run(d, "--require", "pcr:0", pcr=False, logs=False, rim=rim_13_8)
        check("no logs, composite matches no RIM composite: nothing is established",
              rc == 2 and res["platform_measurement"] is None, out)

        bad_log = d / "bios.log"
        b = bytearray((EV / "quote.bios.log").read_bytes())
        o = 8 + 20
        o += 4 + struct.unpack("<I", b[o:o + 4])[0]
        o += 12 + 2 + 20 + 2          # first event: header, SHA-1 digest, SHA-256 alg id
        b[o] ^= 1
        bad_log.write_bytes(b)
        rc, out, res = run(d, "--require", "pcr:0", logs=bad_log, rim=rim_all)
        check("a log that does not replay is evidence-spans-multiple-boots even if the RIM matches",
              rc == 2 and layer(res, 0) == {"outcome": "not-established",
                                            "reason": "evidence-spans-multiple-boots"}, out)

        rc, out, res = run(d, "--require", "pcr:0", "--policy", "appraised", rim=rim_all)
        check("policy appraised reports measured-not-appraised",
              rc == 2 and layer(res, 0) == {"outcome": "not-established",
                                            "reason": "measured-not-appraised"}, out)

        rc, out, _ = run(d, "--qualifying-hex", "00" * 32)
        check("wrong qualifying data fails", rc == 1, out)
        rc, out, _ = run(d, "--qualifying-hex", "")
        check("an empty --qualifying-hex is refused as empty, not compared",
              rc == 1 and "is empty" in out, out)
        rc, out, res = run(d, "--qualifying-hex", NONCE)
        check("a checked nonce is reported as checked",
              rc == 0 and res["qualifying_checked"] is True and
              "qualifying data equals the expected value" in out, out)
        rc, out, res = run(d)
        check("no qualifying option is reported, not passed over in silence",
              rc == 0 and res["qualifying_checked"] is False and "NOT CHECKED" in out, out)

        # Section 3.1.5 class of #628 in trace-spec: an empty or mistyped value
        # must not read as a value that is present.
        for name, raw, why in (
                ("empty-string", {8: [""]}, "an empty string"),
                ("short", {8: ["11" * 31]}, "31 bytes"),
                ("number", {8: [123]}, "a number"),
                ("empty-list", {8: []}, "an empty list"),
                ("not-a-list", {8: values[8].hex()}, "a bare string")):
            bad = make_rim(d, "bad-" + name, values, raw=raw)
            rc, out, _ = run(d, rim=bad)
            check(f"a RIM whose PCR 8 value is {why} fails as malformed",
                  rc == 1 and "RIM: PCR 8" in out, out)
        bad_sig = d / "quote.sig"
        s = bytearray((EV / "quote.sig").read_bytes())
        s[20] ^= 1
        bad_sig.write_bytes(s)
        rc, out, _ = run(d, sig=bad_sig)
        check("a tampered signature fails", rc == 1, out)
        tampered = d / "tampered.json"
        tampered.write_text(rim_all.read_text().replace(values[0].hex(), "22" * 32))
        shutil.copy(str(rim_all) + ".p7s", str(tampered) + ".p7s")
        rc, out, _ = run(d, rim=tampered)
        check("a RIM changed after signing fails", rc == 1, out)
        rim_ima = make_rim(d, "ima", values, signer="ima-signer")
        rc, out, _ = run(d, rim=rim_ima)
        check("a RIM signed by a leaf without the RIM Signer EKU fails", rc == 1, out)
        rc, out, _ = run(d, rim=rim_all, root=PKI / "signing-ca.pem")
        check("a RIM checked against another root fails", rc == 1, out)
        rc, out, _ = run(d, "--require", "pcr:0=maybe")
        check("an unknown route in --require fails", rc == 1, out)

        # --- an IMA list copied after the quote, and a RIM with log PCRs ------
        ima_text = (EV / "quote.ima.log").read_text()
        n = sum(1 for l in ima_text.splitlines() if l.split())
        longer = d / "longer.ima.log"
        longer.write_text(ima_text + ascii_entry(10, "/usr/bin/later", b"\x07" * 32))
        rc, out, res = run(d, "--require", "pcr:10=log,pcr:12=log", rim=rim_all, ima=longer)
        check("a longer list still gives PCR 10 and 12 the log route (prefix)",
              rc == 0 and res["routes"]["pcr:10"] == ["log"], out)
        check("the report names how many entries the quote covers",
              f"covers entries 1 to {n} of {n + 1}; 1 were measured after it" in out, out)
        edited = d / "edited.ima.log"
        lines_ = ima_text.splitlines(keepends=True)
        k = next(i for i, l in enumerate(lines_) if l.startswith("10 ") and i > 3)
        f = lines_[k].split()
        lines_[k] = ascii_entry(10, f[4] + ".swapped", bytes.fromhex(f[3].split(":")[1]))
        edited.write_text("".join(lines_))
        rc, out, res = run(d, "--require", "pcr:10=log", rim=rim_all, ima=edited)
        check("a list with one entry swapped does not replay: spans multiple boots",
              rc == 2 and layer(res, 10) == {"outcome": "not-established",
                                             "reason": "evidence-spans-multiple-boots"}, out)

        rim_log = make_rim(d, "log", values, log={"pcrs": [10, 11, 12], "source": "ima"})
        rc, out, res = run(d, "--require", "pcr:0=both,pcr:10=log", pcr=False, rim=rim_log,
                           ima=longer)
        check("RIM 0-9 plus log PCRs 10-12, no .pcr: values from RIM and list prefix",
              rc == 0 and f"replayed through entry {n} of {n + 1}" in out, out)
        check("then PCR 0 has both routes, PCR 10 the log route",
              res and res["routes"]["pcr:0"] == ["log", "reference"]
              and res["routes"]["pcr:10"] == ["log"], json.dumps(res))
        binary = d / "quote.ima.bin"
        binary.write_bytes(to_binary(longer.read_text()))
        rc, out2, res2 = run(d, "--require", "pcr:0=both,pcr:10=log", pcr=False, rim=rim_log,
                             ima=binary)
        check("the binary form of the same list gives the same result",
              rc == 0 and res2 == res, out2)
        rc, out, _ = run(d, "--require", "pcr:0", pcr=False, rim=rim_log, ima=edited)
        check("RIM with log PCRs and a list that is not this boot's: values unknown",
              rc == 2 and "no composite of RIM values and a prefix" in out, out)
        rim_bad_log = make_rim(d, "badlog", values, log={"pcrs": [9, 10], "source": "ima"})
        rc, out, _ = run(d, rim=rim_bad_log)
        check("a RIM whose log PCRs overlap its selection fails", rc == 1, out)

        # --- the agent envelope: message, bundle, nonce ------------------------
        pd = bytes(range(32))
        def bundle(*secs):
            return b"".join(struct.pack(">HI", t, len(x)) + x for t, x in secs)
        def msg(b, digest=pd):
            return bytes(29) + digest + tool.hashlib.sha256(b).digest()
        n1, n2 = b"\x01" * 32, b"\x02" * 32
        b1 = bundle((5, n1))
        def env(m, b, nonce):
            try:
                return tool.check_envelope(m, b, pd, nonce)
            except tool.Failed as e:
                return str(e)
        check("envelope: the right nonce passes", isinstance(env(msg(b1), b1, n1), list))
        check("envelope: another nonce fails", "another challenge" in env(msg(b1), b1, n2))
        check("envelope: no nonce in the bundle fails", "no nonce" in env(msg(b""), b"", n1))
        check("envelope: a nonce nobody gave fails", "--nonce" in env(msg(b1), b1, None))
        check("envelope: no nonce on either side passes", isinstance(env(msg(b""), b"", None), list))
        b2 = bundle((5, n1), (5, n2))
        check("envelope: two nonces fail", "2 nonces" in env(msg(b2), b2, n1))
        check("envelope: a bundle that is not the signed one fails",
              "evidence_hash" in env(msg(b""), b1, n1))
        check("envelope: a message over another pcrDigest fails",
              "pcr_hash" in env(msg(b1, digest=bytes(32)), b1, n1))
        check("envelope: other sections are skipped",
              isinstance(env(msg(bundle((4, b"x"), (5, n1))), bundle((4, b"x"), (5, n1)), n1), list))
        rc, out, _ = run(d, "--bundle", str(binary))
        check("--bundle without the message as --qualifying-sha256-of fails", rc == 1, out)

    print(f"FAILED: {fails}" if fails else "ALL CHECKS PASSED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
