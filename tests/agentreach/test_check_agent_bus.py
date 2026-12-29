#!/usr/bin/env python3
"""scripts/check-agent-bus.py: what it is given as the board's buses.

The types of the nodes in --nodes are checked as buses. A list of every node
in /dev therefore makes a bus of /dev/null: the board run of 2026-12-29 failed
that way, with nothing wrong on the board. Such a list is now refused.
"""
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
M = ROOT / "measurements"
POLICY = M / "stop-acceptance-board-20261222/policy-board.v33"


def check(nodes):
    r = subprocess.run([sys.executable, str(ROOT / "scripts/check-agent-bus.py"), str(POLICY), "--nodes", str(nodes)],
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


class Nodes(unittest.TestCase):
    def test_the_serial_and_console_nodes_of_a_board(self):
        rc, out = check(M / "stop-acceptance-board-20261222/run/nodes-board.txt")
        self.assertEqual(rc, 0, out[-300:])

    def test_every_node_of_a_board_is_refused_as_a_list_of_buses(self):
        with tempfile.TemporaryDirectory() as t, \
                tarfile.open(M / "agent-reach-board-20261229/records.tgz") as f:
            p = pathlib.Path(t) / "nodes"
            p.write_bytes(f.extractfile("reach1/nodes-board.txt").read())
            rc, out = check(p)
        self.assertEqual(rc, 3, out[-300:])
        self.assertIn("/dev/null", out)


if __name__ == "__main__":
    unittest.main()
