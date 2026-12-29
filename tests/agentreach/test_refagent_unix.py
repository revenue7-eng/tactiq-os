#!/usr/bin/env python3
"""tactiq-refagent reach against Unix sockets of each type.

A socket takes connections of its own type only, and the kernel answers the
other types differently for a name in the file system (EPROTOTYPE) and for an
abstract one (ECONNREFUSED). The program has to try each type and say what each
answered: on the board run of 2026-12-29 it stopped at the first answer from
six abstract names, and those attempts showed nothing.

Needs a C compiler.
"""
import os
import pathlib
import socket
import subprocess
import tempfile
import unittest

SRC = pathlib.Path(__file__).resolve().parents[2] / "recipes-core/tactiq-reftool/files/tactiq-refagent.c"
TYPES = {"unix_stream": socket.SOCK_STREAM, "unix_dgram": socket.SOCK_DGRAM, "unix_seqpacket": socket.SOCK_SEQPACKET}


class Unix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.bin = os.path.join(cls.tmp.name, "refagent")
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror",
                        "-o", cls.bin, str(SRC)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def reach(self, name):
        out = subprocess.run([self.bin, "reach"], env={"REACH_SOCKETS": name, "REACH_PAUSE_MS": "0"},
                             capture_output=True, text=True, timeout=60).stdout
        return {p[1]: p[3] for p in map(str.split, out.splitlines()) if len(p) == 4 and p[2] == name}

    def test_each_type_is_found_by_its_own_attempt_and_no_other(self):
        for kind, typ in TYPES.items():
            for name in (f"@reach-{os.getpid()}-{kind}", os.path.join(self.tmp.name, kind)):
                with self.subTest(kind=kind, name=name), socket.socket(socket.AF_UNIX, typ) as s:
                    s.bind("\0" + name[1:] if name[0] == "@" else name)
                    if typ != socket.SOCK_DGRAM:
                        s.listen(1)
                    got = self.reach(name)
                    self.assertEqual(set(got), set(TYPES))
                    self.assertEqual([k for k, v in got.items() if v == "open"], [kind], got)

    def test_nothing_there(self):
        self.assertEqual(self.reach(f"@reach-{os.getpid()}-none"), dict.fromkeys(TYPES, "ECONNREFUSED"))


if __name__ == "__main__":
    unittest.main()
