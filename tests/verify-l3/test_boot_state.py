#!/usr/bin/env python3
"""scripts/verify-l3.sh on quotes that cover the PCRs IMA extends.

The quote and its measurement list are from the reference board
(measurements/one-image-board-20261212: PCR 0 to 12, slot A). The release
around them, its RIM and its keys, is made here, so only steps 6 to 8 are
judged: the registration steps have nothing to verify and fail.
Needs openssl and tpm2_checkquote; no network.
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
SCRIPT = os.path.join(ROOT, "scripts", "verify-l3.sh")
BOARD = os.path.join(ROOT, "measurements", "one-image-board-20261212")
OTHER = os.path.join(ROOT, "measurements", "one-image-board-20261211", "ima-r0000000541.bin")
Q, LIST = "138747576320", "ima-r0000000548.bin"
RIM_EKU = "2.25.209288284150790823604684143005475146259"
EV_EKU = "2.25.303991386130890852620485224389791976682"


def sh(*a, cwd):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True)


def read(p):
    with open(p, "rb") as f:
        return f.read()


class BootState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pki = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.pki)
        sh("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
           "-keyout", "root.key", "-out", "root.pem", "-subj", "/CN=test root", "-days", "2", cwd=cls.pki)
        for name, eku in (("rim", RIM_EKU), ("ev", EV_EKU)):
            with open(os.path.join(cls.pki, name + ".ext"), "w", encoding="utf-8") as f:
                f.write(f"extendedKeyUsage=critical,{eku}\n")
            sh("openssl", "req", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
               "-keyout", name + ".key", "-out", name + ".csr", "-subj", "/CN=" + name, cwd=cls.pki)
            sh("openssl", "x509", "-req", "-in", name + ".csr", "-CA", "root.pem", "-CAkey", "root.key",
               "-CAcreateserial", "-days", "2", "-extfile", name + ".ext", "-out", name + ".pem", cwd=cls.pki)
        cls.fp = subprocess.run(["openssl", "x509", "-in", "root.pem", "-noout", "-fingerprint", "-sha256"],
                                cwd=cls.pki, check=True, capture_output=True, text=True).stdout.strip().split("=")[1]

    def sign(self, name, path):
        sh("openssl", "cms", "-sign", "-binary", "-noattr", "-md", "sha256", "-in", path, "-signer",
           name + ".pem", "-inkey", name + ".key", "-outform", "DER", "-out", path + ".p7s", cwd=self.pki)

    def made_quote(self, pcrs):
        """a quote over `pcrs` with slot A values, under a key made here"""
        ref = json.loads(read(os.path.join(BOARD, "pcr-ref.json")))["pcr"]
        vals = [ref[str(i)]["A"] if isinstance(ref[str(i)], dict) else ref[str(i)] for i in range(10)]
        vals += ["00" * 32] * 14
        mask = sum(1 << i for i in pcrs).to_bytes(3, "little")
        digest = hashlib.sha256(b"".join(bytes.fromhex(vals[i]) for i in sorted(pcrs))).digest()
        name, extra = b"\x00\x0b" + bytes(32), hashlib.sha256(read(os.path.join(BOARD, Q + ".msg"))).digest()
        attest = (struct.pack(">IH", 0xff544347, 0x8018) + struct.pack(">H", len(name)) + name
                  + struct.pack(">H", len(extra)) + extra + struct.pack(">QIIB", 1, 548, 0, 1)
                  + struct.pack(">Q", 0x000700574ceb0200) + struct.pack(">IHB", 1, 0x000b, 3) + mask
                  + struct.pack(">H", 32) + digest)
        with open(os.path.join(self.pki, "att"), "wb") as f:
            f.write(attest)
        sh("openssl", "genrsa", "-out", "ak.key", "2048", cwd=self.pki)
        sh("openssl", "rsa", "-in", "ak.key", "-pubout", "-out", "ak.pem", cwd=self.pki)
        sh("openssl", "dgst", "-sha256", "-sign", "ak.key", "-out", "att.sig", "att", cwd=self.pki)
        sig = read(os.path.join(self.pki, "att.sig"))
        return {Q + ".attest": attest, Q + ".sig": struct.pack(">HHH", 0x0014, 0x000b, len(sig)) + sig,
                "ak.pub": read(os.path.join(self.pki, "ak.pem")), LIST: read(os.path.join(BOARD, LIST))}

    def run_script(self, files=None, log=(10, 11, 12), change=None):
        """lines of steps 6 to 8, for the evidence plus `files` {name: bytes}"""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        ref = json.loads(read(os.path.join(BOARD, "pcr-ref.json")))["pcr"]
        vals = {str(i): ref[str(i)] if isinstance(ref[str(i)], dict) else [ref[str(i)]] for i in range(10)}
        if change:
            change(vals)
        pcr = {"bank": "sha256", "selection": list(range(10)), "values": vals}
        if log:
            pcr["log"] = {"pcrs": list(log), "source": "ima"}
        with open(os.path.join(d, "rim-t.json"), "w", encoding="utf-8") as f:
            json.dump({"pcr": pcr}, f)
        self.sign("rim", os.path.join(d, "rim-t.json"))
        shutil.copy(os.path.join(self.pki, "root.pem"), os.path.join(d, "release-root-r2.pem"))
        ev = os.path.join(d, "l3-evidence-t")
        os.mkdir(ev)
        for f in (Q + ".msg", Q + ".attest", Q + ".sig", "ak.pub"):
            shutil.copy(os.path.join(BOARD, f), ev)
        shutil.copy(os.path.join(self.pki, "root.pem"), os.path.join(ev, "signing-ca.pem"))
        if files is None:
            files = {LIST: read(os.path.join(BOARD, LIST))}
        for name, data in files.items():
            with open(os.path.join(ev, name), "wb") as f:
                f.write(data)

        def sums(folder, names):
            with open(os.path.join(folder, "SHA256SUMS"), "w", encoding="utf-8") as f:
                for n in sorted(names):
                    f.write(f"{hashlib.sha256(read(os.path.join(folder, n))).hexdigest()}  {n}\n")
        sums(ev, os.listdir(ev))
        self.sign("ev", os.path.join(ev, "SHA256SUMS"))
        with tarfile.open(ev + ".tar.gz", "w:gz") as t:
            t.add(ev, "l3-evidence-t")
        shutil.rmtree(ev)
        sums(d, os.listdir(d))
        p = subprocess.run(["bash", SCRIPT, "--tag", "t", "--board", "t", "--root-fp", self.fp, "--dir", d,
                            "--ek-root", os.path.join(self.pki, "root.pem"),
                            "--ek-intermediate", os.path.join(self.pki, "root.pem")],
                           capture_output=True, text=True, check=False)
        self.assertIn("== step 6", p.stdout, p.stdout + p.stderr)
        self.assertNotIn("bootstate", p.stderr)  # no traceback out of steps 7 and 8
        out = p.stdout[p.stdout.index("== step 6"):]
        self.assertIn(f"PASS             quote {Q}", out, p.stdout)
        self.assertIn("PASS             RIM CMS", out, p.stdout)
        return out

    def refused(self, out, want, kind="FAIL            "):
        self.assertIn(kind + " boot state of quote " + Q, out)
        self.assertIn(want, out)
        self.assertNotIn(f"PASS             pcrDigest {Q}", out)
        self.assertNotIn("replayed to the quoted value", out)

    def test_board_quote(self):
        out = self.run_script()
        self.assertIn(f"PASS             pcrDigest {Q} matches the RIM (slot A) with {LIST} replayed to entry 176 of 176", out)
        self.assertIn("PASS             PCR 10: ", out)
        self.assertIn("PCR 13 to 23: not in the quote's selection; nothing", out)

    def test_list_longer_than_the_quote(self):
        data = read(os.path.join(BOARD, LIST))
        self.assertIn("matches the RIM (slot A)", self.run_script({LIST: data + data}))

    def test_list_cut_to_its_first_entries(self):
        self.refused(self.run_script({LIST: read(os.path.join(BOARD, "ima-first10.bin"))}), "gives the quoted pcrDigest")

    def test_list_of_another_boot(self):
        self.refused(self.run_script({LIST: read(OTHER)}), "gives the quoted pcrDigest")

    def test_edited_entry(self):
        data = bytearray(read(os.path.join(BOARD, LIST)))
        data[60] ^= 1
        self.refused(self.run_script({LIST: bytes(data)}), "digest is not that of its data")

    def test_empty_list(self):
        self.refused(self.run_script({LIST: b""}), "the list is empty")

    def test_no_list(self):
        self.refused(self.run_script({}), f"the archive has no {LIST}", "NOT ESTABLISHED ")

    def test_reference_that_does_not_cover_the_log_pcrs(self):
        self.refused(self.run_script(log=()), "the RIM covers")

    def test_quote_without_the_log_pcrs(self):
        quote = self.made_quote(range(10))
        self.refused(self.run_script(quote), "leaves out PCR [10, 11, 12]")
        # the same quote is a match for a RIM that names no log (up to rc15)
        self.assertIn(f"PASS             pcrDigest {Q} matches the RIM (slot A)", self.run_script(quote, log=()))

    def test_quote_with_a_part_of_the_log_pcrs(self):
        self.refused(self.run_script(self.made_quote(range(11))), "the RIM covers")

    def test_another_build(self):
        def other(vals):
            vals["1"] = {"A": "11" * 32, "B": "22" * 32}
        self.refused(self.run_script(change=other), "gives the quoted pcrDigest")


if __name__ == "__main__":
    unittest.main()
