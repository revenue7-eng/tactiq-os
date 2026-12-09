# Kernel image independent of the checkout directory (2026-12-09)

Check of tactiq-os #355 (`4e473ef`): `CONFIG_SYSTEM_TRUSTED_KEYS` named by a
path inside the kernel build tree instead of the absolute path of the IMA CA
certificate on the build host.

## Result

Two builds of `virtual/kernel` from one commit in two directories with paths
of different length gave different kernel images without the change and the
same kernel image with it.

| Revision | Directory `~/p` | Directory `~/a-much-longer-directory-for-the-path-check` |
|---|---|---|
| `0533d6b` (parent) | `6f2c0e699cae6f55de023cb066ec54e211a64367b43e58a01ec829936eaa87a3` | `29214b73e9932af55e6cad11bb7f030176435134652540abe2b56047e18af48d` |
| `4e473ef` (this change) | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` |

Values are sha256 of `arch/arm64/boot/Image` in the kernel build tree.

With the parent, the two `.config` files named the certificate as
`/home/builder/p/layers/tactiq-os/pki/dev/system-trusted-bundle.pem` and
`/home/builder/a-much-longer-directory-for-the-path-check/layers/tactiq-os/pki/dev/system-trusted-bundle.pem`.
With the change, both carry `CONFIG_SYSTEM_TRUSTED_KEYS="certs/tactiq-system-trusted.pem"`.

The certificate still reaches the kernel: `certs/tactiq-system-trusted.pem` in
the build tree has the same sha256 as `pki/dev/system-trusted-bundle.pem`
(`ec67dc990f4647829bc808af4f836aa3d21dcc7a5fc126ac976bbe042341b405`), and
`certs/x509_certificate_list`, from which the built-in keyring is compiled, is
1170 bytes and consists of that certificate's DER encoding (1170 bytes).

The change alters no other kernel option: `kernel-path-20261209/config-before.config` (parent tree
`3953143`, built on another host the same morning) and `kernel-path-20261209/config-after.config`
differ in the `CONFIG_SYSTEM_TRUSTED_KEYS` line only. Between `3953143` and
`0533d6b` only the SELinux layer pin moved.

## How it was found

A cold rebuild of `tactiq-image-dev` at `3953143` from published inputs only
(`setup-layers.sh`, `init-build.sh`, the layers in `integration/LAYERS.lock`)
on a RunPod host, compared with the PCR reference of the board image of the
same revision (`cleanup-board-20261208/pcr-ref-cleanup-20261208.json`) by
`mk-pcr-reference.py`:

- PCR 0, 2 to 7 and 9 matched; `u-boot.itb` was byte-identical
  (`f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e`).
- The slot devicetrees without `/chosen bootargs` matched in both slots.
- PCR 1 and the command line differed, as expected: the board image carries
  layers that are not in `LAYERS.lock`, so its root file system and dm-verity
  root hash differ.
- PCR 8 differed. The embedded configurations (`CONFIG_IKCONFIG=y`) differed in
  `CONFIG_SYSTEM_TRUSTED_KEYS` only, and the compressed block between
  `IKCFG_ST` and `IKCFG_ED` was 9 bytes longer on the longer path, which shifts
  `.rodata`: the two images had the same size and 5543 differing bytes, from
  offset 1450014 to 35235286.

The same rebuild found that `scripts/vendor-agentgateway.sh` hashed file modes:
under umask 0002 it reported a mismatch for a correct tree, under 0022 it
matched the recorded hash. Fixed in this change by `umask 022` in the script.

## What ran

- Host: RunPod CPU pod, 32 vCPU, 64 GB, Ubuntu 24.04 container, user
  `builder`, `BB_NUMBER_THREADS = "16"`, `PARALLEL_MAKE = "-j 16"`.
- Each directory: its own clone, `setup-layers.sh` (all layers pin-verified),
  `init-build.sh`, `SSTATE_SKIP_CREATION:pn-linux-yocto = "1"` so the kernel is
  never taken from shared state. The second directory took the toolchain from
  the first through `SSTATE_MIRRORS` and shared its `DL_DIR`; its kernel tasks
  ran (`Mirrors 481 Missed 14`). The kernel task inputs differ between the two
  directories anyway, because the certificate path is in them.
- Order: parent in `~/p`, parent in the long directory, `git checkout 4e473ef`
  in both, rebuild in `~/p`, rebuild in the long directory.
- `kernel-path-20261209/do_configure-p.log` and `do_configure-long.log`: the
  `do_configure` logs of the two rebuilds with the change; both record
  `Executing shell function tactiq_trusted_keys_relative` and its finish.

## Not covered

- The release kernel: built with the release keyring, not rebuilt here. The
  fix is in the recipe both use.
- The root file system: compared by targets 1 to 3 of
  `INDEPENDENT_VERIFICATION.md`, not by this record.
