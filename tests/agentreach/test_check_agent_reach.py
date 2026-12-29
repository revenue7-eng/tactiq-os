#!/usr/bin/env python3
"""scripts/check-agent-reach.py against a policy taken from a board, and
against the same policy with one rule added.

A checker that lists what is allowed is only worth its list if a rule that was
not there before shows up. Each case below adds one, by the domain's name or
by an attribute it has, and the checker must refuse it and name it.

Needs setools and checkpolicy (Ubuntu: apt install setools checkpolicy).
"""
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOL = ROOT / "scripts/check-agent-reach.py"
BOARD = ROOT / "measurements/stop-acceptance-board-20261222/policy-board.v33"
EXPECT = pathlib.Path(__file__).with_name("reach-agent.txt")


def check(policy, *more):
    r = subprocess.run([sys.executable, str(TOOL), str(policy), "--expect", str(EXPECT), *more],
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


class Reach(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        conf = cls.dir / "board.conf"
        subprocess.run(["checkpolicy", "-M", "-b", "-F", "-o", conf, BOARD], check=True, capture_output=True)
        cls.conf = conf.read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def altered(self, *rules):
        at = self.conf.index("allow tactiq_refagent_t ")
        src, out = self.dir / "altered.conf", self.dir / "altered.bin"
        src.write_text(self.conf[:at] + "\n".join(rules) + "\n" + self.conf[at:])
        r = subprocess.run(["checkpolicy", "-M", "-c", "33", "-o", out, src], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        return out

    def test_the_policy_of_the_board_gives_the_expected_list(self):
        rc, out = check(BOARD)
        self.assertEqual(rc, 0, out)
        ports = [x for x in out.splitlines() if x.startswith("port ")]
        self.assertEqual(ports, ["port      agentgateway_port_t tcp_socket (tcp 49317) { name_connect }"])

    def test_the_same_policy_written_again_is_equal(self):
        rc, out = check(self.altered("# nothing"))
        self.assertEqual(rc, 0, out)

    def test_one_added_rule_is_named(self):
        cases = {
            "allow tactiq_refagent_t modbus_port_t:tcp_socket { name_connect };": "NEW  port      modbus_port_t",
            "allow tactiq_refagent_t self:udp_socket { create };": "NEW  socket    udp_socket",
            "allow tactiq_refagent_t tty_device_t:chr_file { open read };": "NEW  device    tty_device_t",
            "allow tactiq_refagent_t tactiq_stop_t:unix_stream_socket { connectto };": "NEW  peer      tactiq_stop_t",
            "allow tactiq_refagent_t agentgateway_conf_t:file { open write };": "NEW  write     agentgateway_conf_t",
            "allow tactiq_refagent_t agentgateway_log_t:file { append };": "NEW  inherited agentgateway_log_t",
            "allow tactiq_refagent_t tactiq_reftool_t:process { transition };": "NEW  process   tactiq_reftool_t",
            "allow tactiq_refagent_t tactiq_stop_t:process { signull };": "NEW  process   tactiq_stop_t",
            "allow tactiq_refagent_t self:process { execmem };": "NEW  process   itself",
            "allow tactiq_refagent_t self:capability { sys_rawio };": "NEW  right     tactiq_refagent_t capability",
            "allow tactiq_refagent_t init_t:system { reboot };": "NEW  right     init_t system",
        }
        for rule, line in cases.items():
            with self.subTest(rule=rule):
                rc, out = check(self.altered(rule))
                self.assertEqual(rc, 1, out[-400:])
                self.assertIn(line, out)

    def test_open_and_write_from_two_rules_are_one_write(self):
        rc, out = check(self.altered("allow domain agentgateway_conf_t:file { open };",
                                     "allow tactiq_refagent_t agentgateway_conf_t:file { write };"))
        self.assertEqual(rc, 1, out[-400:])
        self.assertIn("NEW  write     agentgateway_conf_t", out)

    def test_a_permissive_domain_fails(self):
        rc, out = check(self.altered("permissive tactiq_refagent_t;"))
        self.assertEqual(rc, 1, out[-400:])
        self.assertIn("permissive", out)

    def test_another_domain_has_another_list(self):
        rc, out = check(BOARD, "--domain", "tactiq_reftool_t")
        self.assertEqual(rc, 1, out[-400:])
        self.assertIn("NEW  port      modbus_port_t tcp_socket (tcp 502)", out)

    def test_no_such_domain_is_inconclusive(self):
        self.assertEqual(check(BOARD, "--domain", "no_such_t")[0], 3)


if __name__ == "__main__":
    unittest.main()
