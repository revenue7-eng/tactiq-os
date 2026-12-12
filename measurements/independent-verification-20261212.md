# INDEPENDENT_VERIFICATION.md section 5 followed on a fresh host (2026-12-12)

Check of tactiq-os #362: section 5, as it stands at `1211c64` on branch
`docs/independent-verification-dev`, followed command by command on a
host that had never built this tree.

## Result

A cold build of `tactiq-image-dev` at `3915f5f` on a fresh RunPod host
gave the six artifacts section 5.6 lists, byte for byte, and a PCR
reference equal to the published `pcr-ref.json` (`SAME`).

| Artifact | sha256 on this host | Section 5.6 |
|---|---|---|
| `rootfs.ext4` | `7ddc61f3ff4c64d1ae09c19e94589a77699175437b2b5714c1ddaf74fb019810` | the same |
| `rootfs.bootext4` | `061f52f6486fb1ded612db5062795215dc24c251440cc3ac3e0d6c7693a5b308` | the same |
| `fitImage` | `d7285f63de87ae29f012031f83030f92580d3c09b601eef4ca816fdb7d3b481c` | the same |
| `Image` | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` | the same |
| `u-boot.itb` | `f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e` | the same |
| `idbloader.img` | `cd6c6984d4d9787a868bdf20aaad437a5810fb02675274dc9ff5e23d16ac3310` | the same |

With the home host and the RunPod host of `host-independence-20261212.md`
this is the third host to build these bytes.

## What ran

- RunPod CPU pod, Ubuntu 24.04 container, root file system on overlayfs.
  Host details in `independent-verification-20261212/host-env.txt`.
- Every command of sections 5.1 to 5.6, in their order, including the
  optional `PREMIRRORS` line and kernel tarball of 5.3. All 6075 tasks ran,
  none reused; 87 min.
- One departure, known before the build: section 5.2 copies the
  reference from `main`, where it arrives only when #362 is merged; it was
  taken from the branch instead
  (`git show origin/docs/independent-verification-dev:...`). The copy is
  `independent-verification-20261212/pcr-ref-published.json`.
- A first pod for this pass came up on Ubuntu 20.04.6 (Python 3.8.10),
  where bitbake refuses to run. It was dropped and the pass started again on
  a 24.04 host; section 5.1 names 24.04.

## Earlier findings on section 5

The pass on the third host (`host-independence-20261212.md`) found four
things; three were in this document and are fixed at `1211c64`: no build
user created (5.1), the kernel tarball not fetched first (5.3), and the
reference missing at the revision checked out (5.2). The fourth was the
image itself (#363).

## Not covered

- A party other than the authors. The host was rented by the authors.
- `sbom-cve-check-update-nvd-native` clones
  `github.com/fkie-cad/nvd-json-data-feeds` during the build, which was the
  slowest download of this pass; section 5 does not fetch it first.
- A build host of another architecture.

## Files

`independent-verification-20261212/`: `sums.txt` (the artifact sums as
printed), `pcr-ref-rebuild.json` and `pcr-ref-published.json` (the two
references compared), `check-layers.txt` (`check-layers.sh --check`, all
layers `OK`, exit 0), `local.conf` (the build directory's),
`revision.txt`, `host-env.txt`. Sums in `SHA256SUMS`.
