#!/usr/bin/env python3
"""Tests for scripts/check-release-no-dev.py.

The dev recipe parsed is the real one in the tree. The package check runs on
the manifest of the published v2.1.0-rc14 release, kept here as
manifest-v2.1.0-rc14.txt. Rootfs checks run on an in-memory file tree, so the
tests need no debugfs.
"""

import importlib.util
import io
import os
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
spec = importlib.util.spec_from_file_location(
    'check_release_no_dev', os.path.join(ROOT, 'scripts', 'check-release-no-dev.py'))
nd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nd)

DEV_RECIPE = os.path.join(ROOT, 'recipes-core', 'images', 'tactiq-image-dev.bb')
RC14_MANIFEST = os.path.join(HERE, 'manifest-v2.1.0-rc14.txt')


def text(path):
    with open(path) as f:
        return f.read()

CLEAN = {
    '/etc/shadow': 'root:!:19000:0:99999:7:::\n',
    '/etc/passwd': 'root:x:0:0:root:/root:/bin/sh\n',
    '/etc/pam.d/common-auth': 'auth\t[success=1 default=ignore]\tpam_unix.so nullok_secure\n',
    '/etc/audit/auditd.conf': 'log_file = /var/log/audit/audit.log\n',
}


# What a loadable release policy needs besides its text: an IMA signature on
# the file and the signer certificate the kernel loads into .ima.
SIGNED = {'security.selinux', 'security.ima', 'security.evm'}
KEY = '/etc/keys/x509_ima.der'


class FakeFs:
    def __init__(self, files, xattrs=None):
        self.files = dict(files)
        self.xa = dict(xattrs or {})

    def read(self, path):
        return self.files.get(path)

    def exists(self, path):
        return path in self.files

    def xattrs(self, path):
        return sorted(self.xa.get(path, {'security.selinux'}))

    def listdir(self, path):
        pre = path.rstrip('/') + '/'
        return sorted(p[len(pre):] for p in self.files
                      if p.startswith(pre) and '/' not in p[len(pre):])


class NoDevTest(unittest.TestCase):

    def setUp(self):
        self.dev = nd.parse_dev_recipe(DEV_RECIPE)
        self.checks, self.unknown = nd.required_checks(self.dev)

    def rootfs(self, changes=None, xattrs=None, signed_policy=True):
        files = dict(CLEAN)
        for path, v in (changes or {}).items():
            if v is None:
                files.pop(path, None)
            else:
                files[path] = v
        xa = dict(xattrs or {})
        if signed_policy and '/etc/ima/ima-policy' in files:
            files.setdefault(KEY, 'der')
            xa.setdefault('/etc/ima/ima-policy', SIGNED)
        fs = FakeFs(files, xa)
        return nd.check_rootfs(fs, self.checks) + nd.check_ima_present(fs)

    def test_dev_recipe_fully_covered(self):
        self.assertEqual(self.unknown, [])
        for p in ('openssh-sshd', 'jq', 'tactiq-status', 'libtss2-tcti-mssim', 'curl'):
            self.assertIn(p, self.dev['packages'])
        self.assertEqual(self.checks, {'root-locked', 'pam-nullok', 'postinst-logging',
                                       'no-appraise-policy'})

    def test_unknown_addition_is_reported(self):
        with tempfile.NamedTemporaryFile('w', suffix='.bb', delete=False) as f:
            f.write(text(DEV_RECIPE) + '\nEXTRA_IMAGE_FEATURES:append = " tools-debug"\n')
        try:
            _, unknown = nd.required_checks(nd.parse_dev_recipe(f.name))
        finally:
            os.unlink(f.name)
        self.assertEqual(unknown, ['image feature tools-debug'])

    def test_rc14_manifest_has_no_dev_packages(self):
        # v2.1.0-rc14 shipped agentgateway and its config, disabled. They
        # were development-only from 27.10.2026 until the release image got
        # an operator channel without a shell; the tool path is part of the
        # release image again, so rc14 has no development package.
        self.assertEqual(nd.check_manifest(RC14_MANIFEST, self.dev['packages']), [])

    def test_tool_path_is_not_a_dev_package(self):
        for p in ('agentgateway', 'agentgateway-config', 'tactiq-stop'):
            self.assertNotIn(p, self.dev['packages'])
        self.assertIn('tactiq-reftool', self.dev['packages'])

    def test_dev_package_in_manifest(self):
        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            # rc14 without the tool path, which it predates (see above).
            base = ''.join(l for l in text(RC14_MANIFEST).splitlines(True)
                           if not l.startswith('agentgateway'))
            f.write(base + 'openssh-sshd cortexa76-cortexa55 9.9p2-r0\n')
        try:
            problems = nd.check_manifest(f.name, self.dev['packages'])
        finally:
            os.unlink(f.name)
        self.assertEqual(problems, ['development package in the release image: openssh-sshd'])

    def test_clean_rootfs(self):
        self.assertEqual(self.rootfs(), [])

    def refused(self, changes, needle):
        p = self.rootfs(changes)
        self.assertTrue(any(needle in x for x in p), 'no problem mentions %r: %s' % (needle, p))

    def test_empty_root_password(self):
        self.refused({'/etc/shadow': 'root::19000:0:99999:7:::\n'}, 'root is not locked')

    def test_root_with_hash(self):
        self.refused({'/etc/shadow': 'root:$6$abc$def:19000:0:99999:7:::\n'}, 'root is not locked')

    def test_empty_passwd_field(self):
        self.refused({'/etc/passwd': 'root::0:0:root:/root:/bin/sh\n'}, 'empty password field')

    def test_pam_nullok(self):
        self.refused({'/etc/pam.d/common-auth': 'auth required pam_unix.so nullok\n'},
                     'accepts empty passwords')

    def test_pam_nullok_secure_is_fine(self):
        self.assertEqual(self.rootfs({'/etc/pam.d/login': 'auth required pam_unix.so nullok_secure\n'}), [])

    def test_postinst_logging(self):
        self.refused({'/etc/default/postinst': 'POSTINST_LOGGING=1\nLOGFILE=/var/log/x\n'},
                     'postinst logging')

    def test_ima_appraise_policy(self):
        self.refused({'/etc/ima/ima-policy': 'measure func=BPRM_CHECK\n'
                      'appraise func=BPRM_CHECK appraise_type=imasig\n'}, 'appraise rule')

    def test_development_ima_policy_refused(self):
        self.refused({'/etc/ima/ima-policy': text(os.path.join(
            ROOT, 'recipes-security', 'ima-policy', 'files', 'tactiq-ima-appraise.policy'))},
            'appraise rule')

    def test_release_ima_policy_accepted(self):
        # The release image carries this file (tactiq-ima-measure-policy).
        self.assertEqual(self.rootfs({'/etc/ima/ima-policy': text(os.path.join(
            ROOT, 'recipes-security', 'ima-policy', 'files', 'tactiq-ima-measure.policy'))}), [])

    def release_policy(self):
        return {'/etc/ima/ima-policy': text(os.path.join(
            ROOT, 'recipes-security', 'ima-policy', 'files', 'tactiq-ima-measure.policy'))}

    def test_release_policy_unsigned_refused(self):
        # The release image of 20.11.2026: the policy with only its SELinux
        # label, and no /etc/keys at all. It froze at boot.
        p = self.rootfs(self.release_policy(), signed_policy=False)
        self.assertTrue(any('no IMA signature' in x for x in p), p)
        self.assertTrue(any('x509_ima.der is missing' in x for x in p), p)

    def test_release_policy_signed_without_key_refused(self):
        p = self.rootfs(self.release_policy(),
                        xattrs={'/etc/ima/ima-policy': SIGNED}, signed_policy=False)
        self.assertEqual(p, ['/etc/keys/x509_ima.der is missing: the kernel has no key '
                             'to verify the IMA policy with and the boot freezes'])

    def test_release_policy_key_without_signature_refused(self):
        changes = dict(self.release_policy(), **{KEY: 'der'})
        p = self.rootfs(changes, signed_policy=False)
        self.assertEqual(len(p), 1, p)
        self.assertIn('no IMA signature', p[0])

    def test_no_policy_needs_no_key(self):
        # rc14 shipped no policy; nothing to load, nothing to verify.
        self.assertEqual(self.rootfs(), [])

    def test_commented_appraise_is_not_a_rule(self):
        self.assertEqual(self.rootfs({'/etc/ima/ima-policy':
                                      '# appraise func=BPRM_CHECK\nmeasure func=BPRM_CHECK\n'}), [])


class ExitStatus(unittest.TestCase):
    """main() keeps development content (1) apart from an IMA policy the
    kernel will not load (4), so mk-release.sh can waive one and not the
    other."""

    def run_main(self, files, dev_problems=(), loadable=()):
        fs = FakeFs(files, {})
        argv = ['--dev-recipe', DEV_RECIPE, '--manifest', 'unused',
                '--rootfs', 'unused', '--kernel-config', 'unused']
        with mock.patch.object(nd, 'Rootfs', lambda path: fs), \
             mock.patch.object(nd, 'check_manifest', return_value=list(dev_problems)), \
             mock.patch.object(nd, 'check_ima_loadable', return_value=(list(loadable), False)), \
             mock.patch('sys.stderr', new_callable=io.StringIO), \
             mock.patch('sys.stdout', new_callable=io.StringIO):
            return nd.main(argv)

    def test_clean(self):
        self.assertEqual(self.run_main(dict(CLEAN)), 0)

    def test_dev_content_only(self):
        self.assertEqual(self.run_main(dict(CLEAN), dev_problems=['dev package']),
                         nd.EXIT_DEV_CONTENT)

    def test_unloadable_policy_only(self):
        self.assertEqual(self.run_main(dict(CLEAN), loadable=['does not verify']),
                         nd.EXIT_IMA_UNLOADABLE)

    def test_unsigned_policy_is_unloadable_not_dev_content(self):
        files = dict(CLEAN, **{'/etc/ima/ima-policy': 'measure func=BPRM_CHECK\n'})
        self.assertEqual(self.run_main(files), nd.EXIT_IMA_UNLOADABLE)

    def test_both(self):
        self.assertEqual(self.run_main(dict(CLEAN), dev_problems=['dev package'],
                                       loadable=['does not verify']),
                         nd.EXIT_DEV_CONTENT | nd.EXIT_IMA_UNLOADABLE)

    def test_check_rootfs_leaves_ima_to_check_ima_present(self):
        files = dict(CLEAN, **{'/etc/ima/ima-policy': 'measure func=BPRM_CHECK\n'})
        self.assertEqual(nd.check_rootfs(FakeFs(files, {}),
                                         {'root-locked', 'pam-nullok', 'postinst-logging'}), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
