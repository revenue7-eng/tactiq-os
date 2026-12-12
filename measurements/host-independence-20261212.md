# Development image on a third host: the ext4 superblock's write counter (2026-12-12)

Check of tactiq-os #363. A cold build of `tactiq-image-dev` at `671fe9d`
on a third host, made by following section 5 of
`INDEPENDENT_VERIFICATION.md` (branch `docs/independent-verification-dev`,
tactiq-os #362), gave an ext4 image that differed from the two earlier
hosts (`host-independence-20261211.md`). This record traces the difference
to the byte, and shows the fix on two hosts.

## Result

| What | Before #363 (`671fe9d`) | With #363 (`c451290`) |
|---|---|---|
| Root file system, file by file | identical on the third host and at home | |
| ext4 image | differs in 15 bytes: `s_kbytes_written` and the superblock checksum, in the primary and both backup superblocks | identical on two hosts |
| FIT, PCR 1 | differ through the verity root hash | identical on two hosts |

## The difference

| Artifact | Home | Third host, cold |
|---|---|---|
| `rootfs.ext4` | `35180826f3c371b95382134e864ceb3cbaf8d2eeb6faace6532ad89422942cee` | `0a38b308ada6abea2c33793ecfc5a48bd3971b55fe97d87d5fdbfe995bea21b5` |
| `rootfs.bootext4` | `850adea8c8de972380908cd5e2e83841042c7fb5ec016a79bd1b14b2343c2fd0` | `4ca5c7efa70a6a23e867565386b8559b3f7b74373f34102e6089580944b1a1db` |
| `fitImage` | `8af85fdf55fc6d9bfc73422b3b7d6b82f61f2415a6506660c9314df9c1c6f70a` | `56b8800e15c085f94c2bd630e4414c6168f06a94c5c1c6315a4c0eb87c85c9e6` |
| `Image`, `u-boot.itb`, `idbloader.img` | `ed1dbc40...`, `f7e0a56d...`, `cd6c6984...` | the same |

The per-file lists of the two `rootfs.tar.gz` are equal apart from the
mtime column. `dumpe2fs -h` of the two ext4 images differs only in
`Checksum`. `cmp -l` gives 15 bytes: file offsets 1401 and 2045 to 2048
in block 0, and the same two places in blocks 32768 and 98304 (the backup
superblocks). Offset 1401 is byte `0x178` of the superblock,
`s_kbytes_written`; 2045 to 2048 is `s_checksum`. The counter is 323657
at home and 323617 on the third host. `dumpe2fs` prints it rounded
("Lifetime writes: 316 MB" on both), which is why its output showed only
the checksum.

`s_kbytes_written` is a record of the process, not of the result: on
close, libext2fs adds to it the bytes its I/O manager wrote
(`lib/ext2fs/closefs.c`), and mke2fs sets it to 1 at creation so that the
addition happens. The same 16 MB file system made from the same small
tree gave 329 on ext4 and on tmpfs and 4501 on a drvfs mount of a Windows
disk.

On the two build hosts the image files were on ext4 and on overlayfs,
which gave the same counter in that test. The difference comes from the
source tree. It has one sparse file, `usr/lib/locale/locale-archive`
(`find -printf '%s %b'`), with the same content on both hosts and
different holes: 60064 bytes unallocated at home, 47776 on the third host.
mke2fs -d reads a source file by its data ranges, so the same bytes with
other holes are written in another sequence. Reproduced without a build:
the home `locale-archive` copied once with `cp --sparse=always` (2936 KiB
allocated) and once with `--sparse=never` (3004 KiB), each in a tree of
its own, made into ext4 with the build's options gave counters 3037 and
2997, 40 kB apart as between the two hosts, and in the same direction
(the sparser file, the larger count). The images differed in the counter,
the checksum, and the times of the one inode, which the experiment's two
copies took from their creation.

## The fix

#363 adds a second e2fsprogs patch: mke2fs does not set
`s_kbytes_written` to 1 when the time is fixed (`SOURCE_DATE_EPOCH` or
`E2FSPROGS_FAKE_TIME`), so it stays 0 and `ext2fs_close2` adds nothing.
Tested on mke2fs 1.47.4 with both patches: a source file with the same
bytes and different holes gives counters 3157 and 3001 without a fixed
time, and byte-identical images with either variable set.

A postfunc of `do_image_ext4` in `tactiq-image.bb` stops the build if the
root file system image still carries a count. Its first two versions
stopped the builds themselves: they counted the `.ext4` files in
`IMGDEPLOYDIR`, which also holds the link without the stamp and images
left by a run that failed. The third reads `${IMAGE_NAME}.ext4`, the file
the task wrote.

## With #363 (`c451290`)

| Artifact | Home | Third host |
|---|---|---|
| `s_kbytes_written`, `rootfs.ext4` and `rootfs.bootext4` | 0, 0 | 0, 0 |
| `rootfs.ext4` | `7ddc61f3ff4c64d1ae09c19e94589a77699175437b2b5714c1ddaf74fb019810` | the same |
| `rootfs.bootext4` | `061f52f6486fb1ded612db5062795215dc24c251440cc3ac3e0d6c7693a5b308` | the same |
| `fitImage` | `d7285f63de87ae29f012031f83030f92580d3c09b601eef4ca816fdb7d3b481c` | the same |
| `Image` | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | the same |

PCR references from `mk-pcr-reference.py --require-key dev-fit` on the two
builds are equal: PCR 1 A
`1C5622190FCCE4D02863C258F013A6A61D4B2C5030C6B5D041E4939760CA75E9`, B
`AE2FBCFDD708299ECB2109E9822394714A1E4C731B4998F827109AE3D22C7E5B`, PCR 8
`9759B4C66C9ED222FC882CC98E3822F964FD3F0659A6E0324D921B1B4A201E61`
(unchanged), PCR 0 and 2 to 7 and 9 as before.

## What ran

- Third host: RunPod CPU pod, 32 vCPU, root file system on overlayfs,
  user `builder`, no shared state or download cache from elsewhere. The
  cold build of `671fe9d` ran all 6075 tasks (none reused), 61 min 35 s.
  Optional `PREMIRRORS` line and kernel tarball as in section 5.3.
  `meta-rauc` commit `3f172aa4...` against `881cc0ed...` at home: the
  layer is rebuilt by `setup-meta-rauc.sh` with a new committer date;
  tree `ce25181e...` on both, checked by `check-layers.sh --check`.
- With #363 the third host rebuilt incrementally in the same build
  directory (e2fsprogs-native and the images). The home build also ran
  incrementally; a power loss of the home machine interrupted it once, and
  it was resumed in the same build directory.
- Following section 5 also found, apart from this: the user it requires
  is not created by any of its commands; and section 5.6 compares with
  `measurements/one-image-board-20261211/pcr-ref-pub-20261211.json`, which
  does not exist at `671fe9d`, the revision section 5.2 checks out. Both
  go into the next revision of section 5.

## Not covered

- A cold build of `c451290` on the third host: there it is the cold build
  of `671fe9d` with e2fsprogs-native and the images rebuilt.
- The board. It runs the image of `671fe9d` (`one-image-board-20261211.md`),
  whose counter is 323657: that image is reproduced byte for byte only on
  a host where `locale-archive` gets the same holes as at home.
- Other sparse files: this tree has one. A package that brings another is
  covered by the fix, not by this record.
