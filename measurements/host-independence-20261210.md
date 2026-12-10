# Development image on two hosts: three build-host dependencies (2026-12-10)

Check of the three commits of tactiq-os #358: `a7ff576` (kernel built with
gzip-native), `99c4d22` (agentgateway vendor tree named by a fixed path),
`ec82f20` (fixed const-random seed for agentgateway).

## Result

`tactiq-image-dev`, built from published inputs only (`setup-layers.sh`,
`init-build.sh`, the layers in `integration/LAYERS.lock`, plus
`TACTIQ_VERITY_IMAGE = "tactiq-image-dev"` and
`TACTIQ_RAUC_ALLOW_LATE_FALLBACK = "1"`), on two hosts:

| What | Before | After |
|---|---|---|
| Kernel image | differs between hosts | identical on both hosts (`a7ff576`) |
| agentgateway | differs between hosts, and between two builds on one host | identical across two clean builds with `DL_DIR` at different paths (`ec82f20`) |
| Root file system, by file content | differs in `/opt/tactiq/bin/agentgateway` only | not yet compared across hosts at `ec82f20` |

Values below are sha256.

### Kernel

| Build | Kernel `Image` | IKCONFIG block |
|---|---|---|
| `c5f5ead`, home host, first (cold) build | `bd951ec85f87947a10f331c973fcf360b5d0b5b483150450ff1983cd09be059b` | 65815 bytes |
| `4e473ef` (#355), RunPod host, kernel rebuilt in directories that had built the image before | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | 65750 bytes |
| `a7ff576`, home host, kernel from clean state | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | 65750 bytes |
| `a7ff576`, RunPod host, cold build | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | |

The two kernels of the first two rows had identical `.config` text (extracted
from `IKCFG_ST` to `IKCFG_ED`) and identical version strings. The 65815-byte
block equals, byte for byte, the build host's `/usr/bin/gzip` (GNU gzip 1.12)
run with the kernel's flags (`-n -9`) on that `.config`; the 65750-byte block
equals `pigz -n -9` (pigz 2.8 from the build's native sysroot) on the same
text. The 65 bytes shift `.rodata`: most of the 7.8 million differing bytes of
the two images fall in `kallsyms_seqs_of_names`, `kallsyms_names`,
`kallsyms_offsets` and tables after them.

Cause: at the oe-core pin `gzip-native` (provided by `pigz-native`) is only in
the kernel's `do_deploy[depends]`. A cold `do_compile` finds no native gzip and
runs the host's from HOSTTOOLS; a rebuild after `do_deploy` finds pigz in the
recipe sysroot. oe-core master changed this in `c9ef88f433`, not on wrynose.
`a7ff576` makes the same change in the kernel bbappend.

The #355 check built both of its kernels on one host after a full image build,
so both used pigz; it showed independence from the checkout path, not from the
build host or from whether the build was cold.

### agentgateway

| Build | `/opt/tactiq/bin/agentgateway` (stripped) | Paths under `/home/` in the binary |
|---|---|---|
| `a7ff576`, home host | `0efe64a634dc67866058148884dd58c11f2f0d553435b53cee0add39573073f3` | 1593, the home `DL_DIR` |
| `a7ff576`, RunPod host | `a4c8220efd21d4ff227e7de1a2a064fa5881de7a42f66b167df17bc0211fc56b` | 1593, `/home/builder/pub-build/downloads` |
| `99c4d22`, RunPod, `DL_DIR` default | `9e69df9a20b4bf257f715f3442c7afc44f292bc53c2fe5f8c2554f1ce18a9aac` | 0 |
| `99c4d22`, RunPod, `DL_DIR` moved, clean | `5bbe6ce3cef4dea61419f384ce04537f7a2b768000b97bd4770b16106f7251eb` | 0 |
| `ec82f20`, RunPod, `DL_DIR` moved, clean | `23eb55fe7b4e862de753a060fc593a79c78d5235b9ee4b983bd8bed379585f23` | 0 |
| `ec82f20`, RunPod, `DL_DIR` default, clean | `23eb55fe7b4e862de753a060fc593a79c78d5235b9ee4b983bd8bed379585f23` | 0 |

The vendored crate tree lives in `DL_DIR`, outside `WORKDIR`, and the recipe
remapped only `WORKDIR`, so rustc wrote the absolute vendor path into panic
locations. With that remapped (`99c4d22`), two builds with `DL_DIR` at
different paths still differed in 94 bytes: `.note.gnu.build-id` (file offsets
696 to 715), the `.gnu_debuglink` checksum (42839708 to 42839711), and
17699516 to 17699638 in `.text`, which is
`ahash::random_state::RandomState::from_keys`: the two 64-bit constants it
loads with `mov`/`movk`. ahash takes these keys at compile time from
const-random, which draws them from getrandom unless `CONST_RANDOM_SEED` is
set (`const-random-macro/src/span.rs`, `option_env!`). So agentgateway was not
reproducible even on one host. `ec82f20` sets the seed; the two clean builds
of the last two rows, one with `DL_DIR` at
`/home/builder/dl-moved-elsewhere`, one at `/home/builder/pub-build/downloads`,
gave the same binary. That the second of them compiled afresh from the default
`DL_DIR` is shown by its `log.do_compile`, written by that run, which names
`pub-build/downloads/agentgateway-vendor` in 696 lines; the `log.do_compile` of
the `99c4d22` run with `DL_DIR` moved names `dl-moved-elsewhere` in 3 lines.
The log of the first `ec82f20` run was not kept: the second run replaced it.

### Root file system

At `a7ff576` the per-file list of `rootfs.tar.gz` (name, mode, owner, sha256
of content or link target) of the two hosts differed in the content of
`/opt/tactiq/bin/agentgateway` only, out of 7941 entries. Four entries also
differed in mtime only (`/etc`, `/etc/fstab`, `/etc/ima`,
`/etc/ima/ima-policy`): they carry the build time in the tar archive. In the
ext4 image the inode times are clamped (`/etc` reads 2011-04-06 in `debugfs`),
so this reaches neither the root hash nor PCR 1.

## PCR reference (mk-pcr-reference.py)

| PCR | Home `a7ff576` | RunPod `a7ff576` | RunPod `ec82f20` |
|---|---|---|---|
| 0, 2 to 7, 9 | as RunPod | as home | unchanged |
| 8 | `9759B4C66C9ED222FC882CC98E3822F964FD3F0659A6E0324D921B1B4A201E61` | same | same |
| 1 A | `CD295EBAE6579EF54230C1457B6439E7AE95F401DF10E6E4EDB2D7D1FF493F20` | `6A4918866B4EA7355CDFCE2B9DF3ED396E69D8C6A3606B4EB8BCD1AD29528804` | `F8BF2DBAFFBE58ACC95ED28790EDC25584D057EC3767DCCCC4E8582CD00E3A9C` |
| 1 B | `E3EF0EBEA0F8ECB471E30E855718232AEDBD2F595D4B3A8BF594EFA10FB797D1` | `3AEC164629943F3A12986FCBC22182FC6C5D328FA18C435F3A22CBD0FA5B8DFC` | `69F384513A948B088D552A81C13C08E5FA6982E7B999E29B9C14721A222ED0F7` |
| verity root hash | `19b4e021b7f3caf00b604f2184fdf940e6c70ffbd4bab70d481229d8ea14a4ce` | `f92853cc48b0978a396760fcdae4dc2875d792bc5492034270e3230b20bc1fef` | `de6a5638aa93ae3619d14757393143694ea6f587c1d14ab41183225f2638b904` |

`u-boot.itb` was `f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e`
in every build, as on 2026-12-09.

## What ran

- Home host: WSL, Ubuntu, 4 threads; `DL_DIR` and `SSTATE_MIRRORS` pointed at
  existing stores, as the project build directories do. Layer set checked with
  `check-layers.sh --check` before each build.
- RunPod host: CPU pod, 32 vCPU, Ubuntu 24.04 container, user `builder`, no
  sstate from elsewhere. Git sources were fetched through
  `PREMIRRORS:prepend = "git://.*/.* https://downloads.yoctoproject.org/mirror/sources/ \n"`
  because the git server was slow; the kernel and pefile mirror tarballs were
  downloaded with curl and placed in `DL_DIR`. Revisions are checked against
  the recipes either way.
- Each comparison is by artifact content (sha256, `cmp -l`, the kernel's
  embedded configuration, the per-file list of the root file system), not by
  which tasks ran. On the home host a rebuild after the kernel change kept the
  old IKCONFIG block (kbuild did not rerun the compression, whose command line
  had not changed), and after `cleansstate` of the kernel the FIT and boot
  partition were reused from state built on the stale kernel; both showed up
  only in the artifacts.

## Not covered

- PCR 1 across the two hosts at `ec82f20`: the home host has not rebuilt
  agentgateway and the image with all three changes. The root file systems
  differed only in agentgateway, and agentgateway is now identical across
  `DL_DIR` paths and builds on one host; that it is identical across hosts is
  expected, not measured.
- A build host of another architecture (build-arch contamination fixed on
  oe-core master after the pin for python3, openssl and others). Both hosts
  here were x86_64.
- The release image: built with the release keyring, not rebuilt here.
