# Development image on two hosts: the ext4 image and libjq (2026-12-11)

Check of tactiq-os #359: the three ext4 commits (`f5ad6fd` e2fsprogs without
host inode flags, `0596f59` fixed root file system size, `c301c91` fixed boot
file system UUID, hash seed and time) and the jq commit that follows them.
It closes the item #358 left open: PCR 1 across the two hosts.

## Result

`tactiq-image-dev`, built from published inputs only (`setup-layers.sh`,
`init-build.sh`, the layers in `integration/LAYERS.lock`, plus
`TACTIQ_VERITY_IMAGE = "tactiq-image-dev"` and
`TACTIQ_RAUC_ALLOW_LATE_FALLBACK = "1"`), on the home host and a RunPod host:

| What | `c301c91` | `c301c91` + jq commit |
|---|---|---|
| ext4 file system (size, superblock, inode tables) | identical on both hosts | identical |
| Root file system, by file content | differs in `/usr/lib/libjq.so.1.0.4` only | identical |
| ext4 image | differs in 800 bytes, all in libjq and its xattr block | identical |
| FIT, PCR 1 | differ through the verity root hash only | identical |

Values below are sha256 unless named otherwise. Where only a prefix is
given, the full value is in the build output of that day and was not copied
into this record.

## What differed before #359

Home `3514b66` against RunPod `ec82f20` (same root file system content):
per-file lists of the root file system equal, ext4 images different in
30643 bytes in 299 blocks, verity root hash `324eb180...` against
`de6a5638aa93ae3619d14757393143694ea6f587c1d14ab41183225f2638b904`. By block:
284 in inode tables, 3 superblock copies, 3 group descriptor blocks, 1 block
bitmap, 8 past the end of the smaller file system; none unexplained.

- 897 directory inodes differed in their flags, 0x20080000 against 0x80000:
  `EXT4_PROJINHERIT_FL`, set on every directory of the container disk, copied
  by `mke2fs -d` (`COPY_FLAGS_MASK` in `misc/create_inode.c`). Fixed by
  `f5ad6fd`.
- Block count 105546 at home, 105537 on RunPod: oe-core sizes the image from
  `du` of `IMAGE_ROOTFS` on the build host. Fixed by `0596f59`
  (`IMAGE_ROOTFS_SIZE = "393216"`, with a check that stops the build if the
  computed size exceeds it).
- The boot file system had a random UUID and directory hash seed and the
  build time. Fixed by `c301c91`.

## c301c91 on both hosts

| Artifact | Home | RunPod, cold build |
|---|---|---|
| `rootfs.ext4` | `35180826f3c371b95382134e864ceb3cbaf8d2eeb6faace6532ad89422942cee` | `8deba4413f41e172e9a025eaca179a90b648b372a6089c31851923f23d25774f` |
| `rootfs.bootext4` | `850adea8c8de972380908cd5e2e83841042c7fb5ec016a79bd1b14b2343c2fd0` | `b8caaf42b75930aa1743c8e6c143810134a48c6d7a64f175008e9dce6011527b` |
| `fitImage` | `8af85fdf55fc6d9bfc73422b3b7d6b82f61f2415a6506660c9314df9c1c6f70a` | `f5f598b80df0ac0502931080d4181abda705aa342ac7a333bdf3af0121f7d4f9` |
| `Image` | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | same |
| `u-boot.itb` | | `f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e` |
| verity root hash | `ae6e738143b331e07b9cfc2c42c062e238e6d8f0a01568ab027d576b3dce8f22` | `5fc931ce8a7b2c1cfeb02f6a974f40c1a1f3961e02d30b3b5a59361b834918a5` |
| per-file list of `rootfs.tar.gz` | `a95b6253b96ee102863ce85c62ea5b895ef6ae856e2e84cff3bb65203b486dbf` | `6d0e317cda4f50177999ec8ebacbd5d4a35258cd6671b2f23758c78b371658af` |

PCR reference (`mk-pcr-reference.py`):

| PCR | Home | RunPod |
|---|---|---|
| 0, 2 to 7, 9 | as RunPod | as home |
| 8 | `9759B4C66C9ED222FC882CC98E3822F964FD3F0659A6E0324D921B1B4A201E61` | same |
| 1 A | `C58099E0B1F24EF7D0976FE4CFBE981A45FBC26F7823056FDA32E72CC7CCE57B` | `9FED84DF6DF4E5FBC622E858F1A151CADF80301E2F72EFBD1A2AE99E95602746` |
| 1 B | `3106B9A1F0F84A2FA4FD79971ACD2F33B6375EBD3248395B619688BC3AE7687B` | `DD8DBD5FA6E8745B37CA6E2BDEDDD7411A2128A8294A7973638DFD50647BF0E7` |

The ext4 fixes held: `dumpe2fs -h` of the two images is identical (block
count 114688, UUID, hash seed, times), and the 800 differing bytes fall in
three blocks:

| Block | Bytes | What |
|---|---|---|
| 39083 | 20 | first block of libjq: file offsets 641 to 660, `.note.gnu.build-id` (`01777fd1...` at home, `ba540f14...` on RunPod) |
| 39177 | 4 | last block of libjq: file offsets 393353 to 393356, the `.gnu_debuglink` CRC |
| 39178 | 776 | the xattr block of libjq (`File ACL: 39178`): `security.ima` and `security.evm`, 393 bytes each, signed over the file content |

The rest follows from the root hash. The FIT kernels and the slot device
trees without `/chosen bootargs` are identical; the two command lines differ
in the verity root hash only. Of the three files in the boot file system
(`fitImage`, `rk3588s-rock-5a.dtb` `786c08a3...`, `boot/extlinux/extlinux.conf`
`a6bb2d48...`) only `fitImage` differs, and each equals the deploy
`fitImage` of its own build. The per-file lists differ in libjq and, as on
2026-12-10, in the mtime of `/etc`, `/etc/fstab`, `/etc/ima` and
`/etc/ima/ima-policy` in the tar archive only.

## libjq

`/usr/lib/libjq.so.1.0.4` was
`7223bd5462cc69f8abcbeee69130337d9f5daafb8fe5e871e59070c4f76e8146` in every
home build (`a7ff576`, `3514b66`, `c301c91`) and in the RunPod build of
2026-12-10 (its per-file list matched), and
`772aef877c9abd9eb92f3629c5f32abf05d9591ba7ba6a88bdac976dc9fa3460` in the
RunPod build of `c301c91`. The two stripped files differ in 24 bytes, the
build-id and the debuglink CRC; their strings are identical. The separate
debug files differ in 34 bytes: the build-id and 14 bytes in `.debug_line`
(directory indexes of the file table).

Cause, from the two `log.do_compile`: at home `src/lexer.lo` and
`src/parser.lo` were compiled from `../sources/jq-1.8.1/src/lexer.c` and
`parser.c`; on RunPod make first ran
`cp ../sources/jq-1.8.1/src/lexer.c src/lexer.c` and the same for the parser,
and compiled the copies. Without maintainer mode the jq Makefile (with the
meta-oe backport `0001-Support-building-with-disable-maintainer-mode-and-so.patch`)
copies a pre-generated file into the build directory when `lexer.l` or
`parser.y` is newer than it; that patch says this happens when the source is
fetched with Git. Which file is newer depends on the order in which checkout
and `do_patch` write them. The machine code is the same, the DWARF line table
is not.

The jq commit gives `lexer.c` and `lexer.h` the time of `lexer.l`, and
`parser.c` and `parser.h` the time of `parser.y`, before `do_compile`. A model
of the suffix rule with `VPATH` compiled the copy when `lexer.l` was newer and
the source-tree file after `touch -r`.

## With the jq commit

| Build | `rootfs.ext4` | `fitImage` | jq compiled from |
|---|---|---|---|
| RunPod: the `c301c91` build directory, jq commit applied, `cleansstate jq`, image rebuilt | `35180826f3c371b95382134e864ceb3cbaf8d2eeb6faace6532ad89422942cee` | `8af85fdf55fc6d9bfc73422b3b7d6b82f61f2415a6506660c9314df9c1c6f70a` | `../sources/jq-1.8.1/src/` |
| Home: jq commit applied, `cleansstate jq`, image rebuilt | `35180826f3c371b95382134e864ceb3cbaf8d2eeb6faace6532ad89422942cee` | `8af85fdf55fc6d9bfc73422b3b7d6b82f61f2415a6506660c9314df9c1c6f70a` | `../sources/jq-1.8.1/src/` |

The ext4 image and the FIT are identical byte for byte, so the verity root
hash, the command lines and the PCR reference computed from them are too.
The only `cp ../sources` left in the RunPod log is the man page
(`jq.1.prebuilt`).

## What ran

- Home host: WSL, Ubuntu, 4 threads; `DL_DIR` and `SSTATE_MIRRORS` pointed at
  existing stores, as the project build directories do. Layer set checked with
  `check-layers.sh --check` before each build.
- RunPod host: CPU pod, 32 vCPU, Ubuntu 24.04 container, user `builder`, no
  sstate from elsewhere. Git sources through
  `PREMIRRORS:prepend = "git://.*/.* https://downloads.yoctoproject.org/mirror/sources/ \n"`;
  the kernel mirror tarball downloaded with curl and placed in `DL_DIR`. The
  SSH session dropped at task 5487 of 6075; the build was resumed in the same
  build directory (44 tasks rerun, those interrupted).
- Comparisons are by artifact content: sha256, `cmp -l` mapped to ext4 blocks
  and ELF sections, `dumpe2fs -h`, `debugfs`, the per-file list of the root
  file system, the files of the boot file system, and the compile logs.

## Not covered

- One cold build of the final revision on a second host. On RunPod the final
  state is a cold build of `c301c91` with jq rebuilt from clean state after
  the jq commit, not a cold build of that commit.
- The boot file system and the per-file list after the jq commit were not
  compared again; the FIT they hold and the root file system they list are
  identical.
- Other recipes with pre-generated files that make may rebuild by file time.
  Only the files that differed in this pair were traced; another host or
  checkout order could expose another one.
- A build host of another architecture, and the release image (release
  keyring), as on 2026-12-10.
