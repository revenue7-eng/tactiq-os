# Kernel module signatures were trusted from every leaf of the Signing CA

| Field | Value |
|---|---|
| Advisory | 2026-11-30-module-signing-trust |
| Component | Linux kernel configuration and the builtin trusted keys, reference machine Rock 5A |
| Affected releases | v2.1.0-rc14 and earlier |
| Fixed in | v2.1.0-rc15 (`b7fd08b`, #330; enforcement from `317395c`, #310) |
| Internal record | SF-005, key log KL-017 |

## Summary

Up to and including rc14, the kernel trusted for module signatures every
certificate issued under the TactiQ Signing CA, not only the module signing
key. Any build key issued under that CA, such as the cartridge or CI signing
key, could sign a kernel module that the kernel accepted as signed.

In those releases the kernel did not refuse unsigned modules either. The
practical effect was therefore small: a module signed with one of those keys
loaded without the warning and taint mark that an unsigned module gets. This
advisory is published after rc15, as the release plan required.

## Issue

The kernel loads a module only if its signature verifies against a key in
the builtin trusted keyring (or in the secondary keyring, which these kernels
had enabled). It does not check key usage or extended key usage on the
signer's certificate.

In rc14 and earlier the builtin keyring was built from one bundle holding the
Root CA, the Signing CA and the IMA signer. A module signature that carried
its certificate therefore verified for any leaf below the Signing CA. A
signature without the certificate verified for the IMA signer, whose key was
in the bundle directly.

On the development image on 2026-11-24 a module signed by the IMA signer,
and modules signed by the cartridge and CI keys with the certificate carried,
loaded as signed. Unsigned modules and a module signed by a key outside the
chain were refused on that image, because it already ran with signature
enforcement from #310; the released kernels did not.

## Impact in the TactiQ OS threat model

Loading any module requires code execution as uid 0 with `CAP_SYS_MODULE`,
in a context that the SELinux policy allows to load modules. On rc14 and
earlier that position was already enough to load an unsigned module, because
signature enforcement was not on: `CONFIG_MODULE_SIG_FORCE` was not set and
`module.sig_enforce` was not on the kernel command line. This was stated in
`KERNEL_HARDENING.md` of those releases.

What the issue added for such an attacker, if they also held the private key
of a Signing CA leaf, was a module that did not mark the kernel as tainted by
an unsigned module. Those keys are held by TactiQ and are not on devices.
Release images up to rc14 did not measure with IMA (known issue
`ima-off-production`), so a module load was not recorded in a measurement
log either.

There are no devices in the field running these releases.

## Remedy

In rc15:

- `317395c` (#310): module signatures are enforced (`module.sig_enforce=1`),
  and lockdown is on in confidentiality mode.
- `b7fd08b` (#330): the IMA signer is issued by its own IMA CA, and the
  bundle in the builtin keyring is that CA alone; the builtin keyring holds
  the module signing key and the IMA CA. The secondary keyring is off.
- `mk-release.sh` runs `scripts/check-kernel-keyrings.py`, which refuses a
  release whose kernel keyring has another shape or whose IMA CA does not
  match the pinned release fingerprint.

Still open in rc15 and listed in its coverage manifest:

- `ima-ca-verifies-modules`: the kernel still does not check key usage, so
  the Release IMA CA verifies module signatures and a module signed by the
  release IMA signer loads. The IMA signer key is held offline with the
  module key.
- `no-blacklist-keyring`: a builtin key that leaks can be withdrawn only by
  a new kernel.
- `kernel-cert-check-config-only`: the release check reads the kernel
  configuration, not the published `vmlinux`; for rc15 the certificates in
  `vmlinux` were also compared by hand.

There is no fix for rc14 and earlier short of updating to rc15. Signed
release assets of earlier releases are not changed.

## Timeline

| Date | Event |
|---|---|
| 2026-11-10 | Module signature enforcement and lockdown merged (#310) |
| 2026-11-24 | Issue found; reproduced on the development image |
| 2026-11-25 | Fix merged (#330) and checked on the development image |
| 2026-11-27 | Release IMA CA created (KL-017) |
| 2026-11-30 | v2.1.0-rc15 released with the fix; this advisory |
