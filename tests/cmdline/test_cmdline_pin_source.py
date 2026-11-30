#!/usr/bin/env python3
"""The pinned release command line matches the recipe that writes it.

security/cmdline-rock5a.json is what mk-release.sh compares the built
artefact with. recipes-kernel/devicetree/tactiq-slot-dtb.bb is what writes
/chosen bootargs into each slot's devicetree. Until this test, a change to
one without the other was found only at release time (#310 changed the
recipe, the pin was updated in #337 when mk-release.sh refused rc15).

Checked here, from the tree alone:
  - the pinned words equal the words the recipe emits after the verity
    table, in order, with $slot as {slot};
  - the slot devices and the verity name and options agree;
  - no other build file assigns the variables the recipe reads, so the
    defaults read here are the values a build uses. A bench local.conf is
    outside the tree, and mk-release.sh still refuses its artefact.

Each check has a test on altered text, so a check that stops working fails.
"""

import json
import os
import re
import shlex
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
RECIPE = 'recipes-kernel/devicetree/tactiq-slot-dtb.bb'
PIN = 'security/cmdline-rock5a.json'
READ_VARS = ('TACTIQ_COMMON_BOOTARGS', 'TACTIQ_EXTRA_BOOTARGS',
             'TACTIQ_SLOT_A_DEV', 'TACTIQ_SLOT_B_DEV')
BUILD_EXT = ('.conf', '.inc', '.bb', '.bbappend', '.bbclass')
SKIP_DIRS = {'.git', 'docs', 'measurements', 'tests'}


def read(rel):
    with open(os.path.join(ROOT, rel)) as f:
        return f.read()


def default(recipe, var):
    m = re.findall(r'^%s \?= "([^"]*)"$' % var, recipe, re.M)
    if len(m) != 1:
        raise AssertionError('%s: expected one "%s ?=" line, found %d'
                             % (RECIPE, var, len(m)))
    return m[0]


def emitted_words(recipe):
    """Words after the verity table, as the recipe writes them."""
    lines = re.findall(r'^\s*args="\$args (.*)\$\{TACTIQ_COMMON_BOOTARGS\}(.*)"$',
                       recipe, re.M)
    if len(lines) != 1:
        raise AssertionError('%s: expected one args line around '
                             'TACTIQ_COMMON_BOOTARGS, found %d' % (RECIPE, len(lines)))
    before, after = lines[0]
    common = default(recipe, 'TACTIQ_COMMON_BOOTARGS')
    words = before.split() + common.split() + after.split()
    return [w.replace('$slot', '{slot}') for w in words]


def verity_shape(recipe):
    """Name and trailing options of the dm-mod.create line."""
    m = re.search(r'args="dm-mod\.create=\\"([^,]*),', recipe)
    o = re.search(r'\$P_VERITY_SALT (\d+) ([^"\\]*)\\""', recipe)
    if not m or not o:
        raise AssertionError('%s: dm-mod.create line not found' % RECIPE)
    opts = o.group(2).split()
    if int(o.group(1)) != len(opts):
        raise AssertionError('%s: verity option count %s, options %s'
                             % (RECIPE, o.group(1), opts))
    return m.group(1), opts


def slot_devices(recipe):
    calls = re.findall(r'^\s*emit_dtb "[^"]*" "\$\{(TACTIQ_SLOT_[AB]_DEV)\}" ([AB])$',
                       recipe, re.M)
    return {slot: default(recipe, var) for var, slot in calls}


def compare(recipe, pin):
    """Every mismatch between recipe and pin, as text."""
    errs = []
    want = emitted_words(recipe)
    if pin['args'] != want:
        errs.append('args: pin %s, recipe %s' % (pin['args'], want))
    devs = slot_devices(recipe)
    pinned = {s: v['device'] for s, v in pin['slots'].items()}
    if devs != pinned:
        errs.append('slots: pin %s, recipe %s' % (pinned, devs))
    name, opts = verity_shape(recipe)
    if name != pin['verity']['name']:
        errs.append('verity name: pin %s, recipe %s' % (pin['verity']['name'], name))
    if opts != pin['verity']['options']:
        errs.append('verity options: pin %s, recipe %s' % (pin['verity']['options'], opts))
    return errs


def other_assignments(root):
    """Assignments of READ_VARS in build files other than the recipe."""
    pat = re.compile(r'^\s*(%s)(:\w+)*\s*(\?\?=|\?=|:=|\+=|=\+|\.=|=\.|=)'
                     % '|'.join(READ_VARS), re.M)
    hits = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if not f.endswith(BUILD_EXT):
                continue
            rel = os.path.relpath(os.path.join(d, f), root)
            with open(os.path.join(d, f), errors='replace') as fh:
                for m in pat.finditer(fh.read()):
                    if rel == RECIPE and m.group(1) != 'TACTIQ_EXTRA_BOOTARGS':
                        continue
                    hits.append('%s: %s' % (rel, m.group(0).strip()))
    return hits


class PinMatchesRecipe(unittest.TestCase):
    def setUp(self):
        self.recipe = read(RECIPE)
        self.pin = json.loads(read(PIN))

    def test_tree_matches(self):
        self.assertEqual(compare(self.recipe, self.pin), [])

    def test_no_other_assignment(self):
        self.assertEqual(other_assignments(ROOT), [])

    def test_pin_is_shlex_clean(self):
        # The release check splits the artefact with shlex; a pinned word
        # that does not survive that split could never match.
        for w in self.pin['args']:
            self.assertEqual(shlex.split(w), [w])

    # Altered text: each check must be able to fail.

    def test_word_added_to_recipe_fails(self):
        r = self.recipe.replace('sysctl.kernel.io_uring_disabled=2"',
                                'sysctl.kernel.io_uring_disabled=2 quiet"')
        self.assertNotEqual(r, self.recipe)
        self.assertTrue(any(e.startswith('args:') for e in compare(r, self.pin)))

    def test_word_dropped_from_pin_fails(self):
        p = json.loads(json.dumps(self.pin))
        p['args'].remove('module.sig_enforce=1')
        self.assertTrue(any(e.startswith('args:') for e in compare(self.recipe, p)))

    def test_reordered_pin_fails(self):
        p = json.loads(json.dumps(self.pin))
        p['args'][1], p['args'][2] = p['args'][2], p['args'][1]
        self.assertTrue(any(e.startswith('args:') for e in compare(self.recipe, p)))

    def test_slot_word_moved_fails(self):
        r = self.recipe.replace(' rauc.slot=$slot"', '"').replace(
            'root=/dev/dm-0 ${TACTIQ_COMMON_BOOTARGS}',
            'root=/dev/dm-0 rauc.slot=$slot ${TACTIQ_COMMON_BOOTARGS}')
        self.assertNotEqual(r, self.recipe)
        self.assertTrue(any(e.startswith('args:') for e in compare(r, self.pin)))

    def test_slot_device_fails(self):
        r = self.recipe.replace('TACTIQ_SLOT_B_DEV ?= "/dev/mmcblk0p4"',
                                'TACTIQ_SLOT_B_DEV ?= "/dev/mmcblk0p3"')
        self.assertNotEqual(r, self.recipe)
        self.assertTrue(any(e.startswith('slots:') for e in compare(r, self.pin)))

    def test_verity_option_fails(self):
        r = self.recipe.replace('1 ignore_zero_blocks\\""',
                                '2 ignore_zero_blocks check_at_most_once\\""')
        self.assertNotEqual(r, self.recipe)
        self.assertTrue(any(e.startswith('verity options:') for e in compare(r, self.pin)))

    def test_override_elsewhere_fails(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'conf', 'distro'))
            with open(os.path.join(d, 'conf', 'distro', 'x.conf'), 'w') as f:
                f.write('TACTIQ_COMMON_BOOTARGS:append = " quiet"\n'
                        'TACTIQ_EXTRA_BOOTARGS = "ima_appraise=enforce"\n')
            os.makedirs(os.path.join(d, 'docs'))
            with open(os.path.join(d, 'docs', 'bench.conf'), 'w') as f:
                f.write('TACTIQ_EXTRA_BOOTARGS = "ignored here"\n')
            self.assertEqual(len(other_assignments(d)), 2)


if __name__ == '__main__':
    unittest.main()
