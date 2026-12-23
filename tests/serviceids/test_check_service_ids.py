#!/usr/bin/env python3
"""Tests for scripts/check-service-ids.py.

Each case starts from this repository's own recipes and list, or from a small
passwd and group, and changes one thing. The check must pass before the change
and fail, or say that it did not run, after it.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(ROOT, "scripts", "check-service-ids.py")
IDS = os.path.join(ROOT, "conf", "tactiq-service-ids.txt")
AGENT = "recipes-core/tactiq-agent/tactiq-agent_0.1.1.bb"
ANCHOR = "recipes-core/tactiq-agent/tactiq-anchor_0.1.0.bb"
GATEWAY = "recipes-connectivity/agentgateway/agentgateway_1.1.0.bb"

PASSWD = ("root:x:0:0:root:/root:/bin/sh\n"
          "tactiq-agent:x:90:90::/var/lib/tactiq-agent:/sbin/nologin\n"
          "agentgateway:x:91:91::/home/agentgateway:/sbin/nologin\n"
          "systemd-network:x:998:998::/:/sbin/nologin\n")
GROUP = "root:x:0:\ntactiq-agent:x:90:\nagentgateway:x:91:\ntss:x:990:tactiq-agent\n"


def run(*args):
    p = subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True, check=False)
    return p.returncode, p.stdout + p.stderr


class Recipes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        for f in (AGENT, ANCHOR, GATEWAY):
            os.makedirs(os.path.dirname(os.path.join(self.tmp, f)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, f), os.path.join(self.tmp, f))
        self.assertEqual(run("--root", self.tmp)[0], 0)

    def change(self, path, old, new):
        full = os.path.join(self.tmp, path)
        with open(full, encoding="utf-8") as f:
            s = f.read()
        self.assertIn(old, s)
        with open(full, "w", encoding="utf-8") as f:
            f.write(s.replace(old, new))

    def refused(self, want):
        code, out = run("--root", self.tmp)
        self.assertEqual(code, 1, out)
        self.assertIn(want, out)

    def test_repository(self):
        self.assertEqual(run()[0], 0)

    def test_user_without_number(self):
        self.change(AGENT, "--uid 90 ", "")
        self.refused("user tactiq-agent has no fixed number")

    def test_group_without_number(self):
        self.change(ANCHOR, "--gid 92 ", "")
        self.refused("group tactiq-anchor has no fixed number")

    def test_wrong_number(self):
        self.change(GATEWAY, "--uid 91", "--uid 92")
        self.refused("user agentgateway has 92, the list says 91")

    def test_unknown_user(self):
        with open(os.path.join(self.tmp, "new.bb"), "w", encoding="utf-8") as f:
            f.write('USERADD_PARAM:${PN} = "--system newuser"\n')
        self.refused("new.bb:1: user newuser is not in the list")

    def test_second_user_after_semicolon(self):
        self.change(GATEWAY, 'agentgateway agentgateway"', 'agentgateway agentgateway; --system other"')
        self.refused("user other is not in the list")

    def test_listed_user_gone(self):
        os.remove(os.path.join(self.tmp, ANCHOR))
        self.refused("tactiq-anchor 92 is marked here")

    def test_nothing_found_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as empty:
            code, out = run("--root", empty)
        self.assertEqual(code, 2, out)
        self.assertIn("NOT CHECKED", out)


class List(unittest.TestCase):
    def ids(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ids")
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            return run("--ids", p)

    def test_number_in_useradds_range(self):
        self.assertEqual(self.ids("tactiq-agent 996 here\n")[0], 2)

    def test_number_twice(self):
        self.assertEqual(self.ids("a 90 here\nb 90 other\n")[0], 2)

    def test_empty(self):
        self.assertEqual(self.ids("# nothing\n")[0], 2)

    def test_missing(self):
        self.assertEqual(run("--ids", "/nonexistent")[0], 2)


class Image(unittest.TestCase):
    def image(self, passwd=PASSWD, group=GROUP):
        with tempfile.TemporaryDirectory() as d:
            for name, text in (("passwd", passwd), ("group", group)):
                if text is not None:
                    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                        f.write(text)
            return run("--etc", d)

    def test_release_without_anchor(self):
        code, out = self.image()
        self.assertEqual(code, 0, out)

    def test_moved_user(self):
        code, out = self.image(PASSWD.replace("agent:x:90:90", "agent:x:996:90"))
        self.assertEqual(code, 1, out)
        self.assertIn("tactiq-agent has 996", out)

    def test_moved_group(self):
        self.assertEqual(self.image(group=GROUP.replace("agentgateway:x:91", "agentgateway:x:995"))[0], 1)

    def test_stranger_in_the_range(self):
        self.assertEqual(self.image(PASSWD + "someone:x:95:95::/:/bin/false\n")[0], 1)

    def test_other_layer_is_reported_not_judged(self):
        code, out = self.image(PASSWD + "tactiq-witness:x:988:988::/:/sbin/nologin\n")
        self.assertEqual(code, 0, out)
        self.assertIn("the list reserves 94", out)

    def test_no_passwd(self):
        self.assertEqual(self.image(passwd=None)[0], 2)

    def test_not_an_images_passwd(self):
        self.assertEqual(self.image(passwd="tactiq-agent:x:90:90::/:/x\n")[0], 2)


if __name__ == "__main__":
    unittest.main()
