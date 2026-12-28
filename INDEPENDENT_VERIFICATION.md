# Independent verification of a TactiQ OS release

This document describes how a third party — with no access to the
build host, no vendor-supplied caches, and no relationship with the
project — can verify that a published TactiQ OS release corresponds to
the source code in this repository.

The procedure has two layers. The first (§1) verifies the release
without rebuilding anything: signatures, transparency log, artifact
integrity, SBOM structure. It completes in under an hour on a laptop.
The second (§2) rebuilds the release from source on the verifier's own
infrastructure and compares hashes. It requires a build host.

Either layer can be executed independently. The first is sufficient to
show that the release was produced by the declared workflow from the
declared source state; the second is what independently establishes
that the source state actually reproduces the shipped binaries.

The procedure applies to `v2.1.0-rc6`; later releases follow the same
structure, with the tag substituted throughout.

§5 is a separate, complete procedure for the development image
`tactiq-image-dev` at revision `3915f5f`, built from published inputs
only, with the expected sums of its artifacts and its PCR reference.

## 0. Prerequisites

Everything the verifier needs is public:

- this repository at tag `v2.1.0-rc6`
- the release assets published on the GitHub release page
- the upstream Yocto and layer repositories referenced by
  `integration/LAYERS.lock`
- for §2 only: a build host meeting the requirements in §2.1

No credentials, no caches, no configuration files from the build host
are used at any step. If any step below appears to require something
that is not in this list, it is a defect in the release and should be
reported.

## 1. Verification without rebuild

**Purpose.** Confirm that the published release artifacts were signed
by the release workflow of this repository, that their integrity has
not been tampered with, and that the SBOM shipped with them is a
well-formed enumeration of what was built.

**Tools.** `cosign` v2.2 or later, `curl`, `openssl`, `jq`,
`sha256sum`. Installation of `cosign` is covered in `VERIFY.md`.

**Steps.** Follow `VERIFY.md` sections 1–7 verbatim, substituting
`TAG=v2.1.0-rc6`. On successful completion the verifier has established:

- **Signature.** The cosign signature over `SHA256SUMS` verifies
  against the workflow identity
  `https://github.com/revenue7-eng/tactiq-os/.github/workflows/release-sign.yml@refs/tags/v2.1.0-rc6`
  and the OIDC issuer `https://token.actions.githubusercontent.com`.
  The signing certificate is a short-lived Fulcio certificate — no
  long-lived key is trusted.
- **Transparency log.** The corresponding Rekor entry (index
  `2194858421` for rc6, listed in `VERIFY.md §7` for later releases)
  contains a hash of the same `SHA256SUMS` and is fixed in the
  append-only log; any post-hoc substitution would be visible.
- **Artifact integrity.** Every release asset's SHA-256 matches its
  entry in the signed `SHA256SUMS`.
- **SBOM.** `sbom-rock5a.spdx.json` is a valid SPDX 3.0.1 document.
  Each installed package listed in `manifest-rock5a.txt` corresponds
  to a `software_Package` entry; each file has a `software_File`
  entry with a SHA-256 checksum.

This layer of verification does not by itself establish that the
signed binaries were built from the sources in this repository — that
is what §2 does. It does establish that the signed set is internally
consistent and reproducibly identifiable.

## 2. Verification by independent rebuild

**Purpose.** Rebuild the release on an independent build host from
this repository's sources at tag `v2.1.0-rc6`, and confirm that the
resulting artifacts have the same content as the published release.

### 2.1. Build host requirements

- 16 vCPU, 64 GB RAM, 500 GB free disk. Smaller hosts work, more
  slowly.
- Ubuntu 24.04 LTS or equivalent, with the Yocto host prerequisites
  installed (see the Yocto Project documentation for the current
  package list).
- `cargo` installed with rustup, for the agentgateway vendoring step in
  §2.3a. rustup takes the toolchain pinned by agentgateway's own
  `rust-toolchain.toml`; a distribution `cargo` ignores that file.
- Network access to GitHub and the Yocto Project git servers for
  the initial clone; the build itself is offline after `DL_DIR`
  is populated.

No shared caches, mirrors, or artifacts from any other build host are
used. `SSTATE_MIRRORS` is not set. If the verifier chooses to populate
`DL_DIR` from a mirror ahead of time, this does not affect the
verification: source tarballs are content-addressed by upstream
recipes and their SHA-256 is checked on unpack.

### 2.2. Assemble the layer set

```
git clone -b v2.1.0-rc6 https://github.com/revenue7-eng/tactiq-os
cd tactiq-os
./scripts/setup-layers.sh ../layers
```

`setup-layers.sh` reads `integration/LAYERS.lock` and clones every
listed upstream repository at the pinned commit. It fails if any
`HEAD` does not equal its pin. For `meta-rauc` — which has no
upstream `wrynose` branch — it delegates to `setup-meta-rauc.sh`,
which reconstructs the layer by applying a local patch to a pinned
`scarthgap` commit and verifies the result against a hard-coded tree
hash. Origin and provenance of every pin are documented in
`integration/LAYERS.lock`.

### 2.3. Initialize the build directory

```
./scripts/init-build.sh ../layers ./build
```

`init-build.sh` expands `conf/bblayers.conf.in` and `conf/local.conf.in`
into `./build/conf/` with absolute paths pointing at `../layers`. The
templates are minimal: everything security-relevant (SELinux, TPM2,
RAUC, `BUILD_REPRODUCIBLE_BINARIES`, PACKAGE_CLASSES, INHERIT +=
"archiver", sbom-cve-check, security CFLAGS, kernel SPDX inclusion)
is set in `conf/distro/tactiq.conf` and inherited by activating
`DISTRO = "tactiq"`. The verifier can inspect both files in the
build directory before running bitbake.

### 2.3a. Vendor the agentgateway crate tree

```
./scripts/vendor-agentgateway.sh ./build/downloads
```

`agentgateway` builds from a vendored crate tree because three of its
dependencies come from git forks that the crate fetcher cannot express.
The script clones the pinned revision, runs `cargo vendor --locked`, and
refuses to proceed unless the resulting tree hashes to the value recorded
in the script. Without this step `bitbake tactiq-image` fails in
`agentgateway:do_configure` with "vendored crate tree missing". The step
was introduced in #115 and first documented here after the `v2.1.0-rc9`
cold builds failed on it.

The release image `tactiq-image` contains agentgateway again, since it has
an operator channel without a shell (see `recipes-core/images/tactiq-image.bb`);
the step is needed for both images.

The hashed tarball carries file modes, and `cargo vendor` creates files
with the caller's umask. The script sets `umask 022` itself. Copies of it
from before 2026-12-09 do not: under umask 0002, the default for a user
made with `useradd` on Ubuntu, they report a hash mismatch for a tree
whose content is correct.

### 2.4. Build

```
source ../layers/openembedded-core/oe-init-build-env ./build
bitbake tactiq-image
```

Build time is not stated here. The figures previously given were taken
on hosts running other work at the same time and do not describe a
build on a dedicated host.

### 2.5. Compare

Four comparison targets. The first three cover the root file system and
the device tree; the fourth covers what the board measures at boot.

1. **Per-file SBOM.** For every `software_File` entry in the newly
   built SBOM (`tmp/deploy/images/tactiq-rock5a/tactiq-image-tactiq-rock5a.rootfs.spdx.json`)
   and the published `sbom-rock5a.spdx.json`, compare the SHA-256
   under the identical file path.
2. **Device tree.** SHA-256 of `rk3588s-rock-5a.dtb` in
   `tmp/deploy/images/tactiq-rock5a/` must match the corresponding
   entry in the signed `SHA256SUMS`.
3. **Rootfs tarball.** The published `sbom-rock5a.spdx.json` records
   the SHA-256 of the rootfs tarball entry. If the verifier's build
   produces a matching tarball hash, the rootfs is bit-identical.
4. **PCR reference.** Build the reference from the verifier's own boot
   artifacts with the published generator and compare it with the
   published reference of the same build:

   ```
   python3 ../layers/tactiq-os/scripts/mk-pcr-reference.py \
     --fit tmp/deploy/images/tactiq-rock5a/fitImage \
     --uboot tmp/deploy/images/tactiq-rock5a/u-boot.itb \
     --idbloader tmp/deploy/images/tactiq-rock5a/idbloader.img \
     --out pcr-ref-rebuild.json
   ```

   PCR 0 and 2 to 7 and 9 cover the boot loader, PCR 8 the kernel, PCR 1
   the slot device tree together with the kernel command line. The
   command line carries the dm-verity root hash, so PCR 1 can match only
   where target 3 matches. Targets 1 to 3 do not look at the kernel
   image or the FIT at all; before this target was added, a kernel that
   depended on the build host passed them (see below).

What counts as an expected divergence is a property of the specific
release, not of the procedure, and is stated here per release.
Anything divergent that is not listed for the release under
verification is a finding, and §4 applies.

#### v2.1.0-rc6

| Class | Expected | Reason |
|---|---|---|
| Image containers (`.ext4`, `.wic`, `.wic.bmap`, `.wic.gz`) | yes | ext4 metadata: filesystem UUID, inode timestamps, mkfs timestamp |
| `/etc/tactiq-release` | yes | records build identity, volatile by design |
| Kernel image, 18 kernel modules, 4 kernel-meta logs | yes, for this release only | unpinned module-signing key, see below |
| Anything else | no | finding |

Excluding the classes above, userspace reproduces per-file: 38,694 of
38,695 files identical on an independent cold rebuild, on unrelated
infrastructure, twelve days after the reference build.

The kernel-side exception is not a tolerance. In `v2.1.0-rc6`,
`CONFIG_MODULE_SIG` was enabled with `CONFIG_MODULE_SIG_KEY` left at
its default, so the kernel build generated a fresh RSA key pair on
every build starting from a clean tree: the certificate was compiled
into the built-in keyring and the private half signed every module
under `CONFIG_MODULE_SIG_ALL`. The signing key was an unpinned build
input. The key that signed the published `rc6` artifacts was
ephemeral and no longer exists, so no party can byte-reproduce the
`rc6` kernel image or its modules. For `rc6`, kernel integrity rests
on signed-artifact provenance (§1) and on IMA runtime measurement of
the running system, not on independent rebuild and not on a measured
pre-kernel chain, which is not present — see
[`BOOT_CHAIN.md`](BOOT_CHAIN.md) section Per-stage status. The device tree lies outside the signing path
and does reproduce, which is why it is target 2 above.

This defect was found by executing this procedure against our own
release. It is fixed forward: the signing key is now a pinned,
published development artifact, and two independent cold builds of
the fixed tree, sharing no build state, produced a bit-identical
`rootfs.tar.gz` (SHA-256
`41b668379ae8561206896ec9ad62b71ba9a04d9c48c112ade32c4d696d1b7140`),
with divergence confined to the image containers. The measurement is
in `docs/reproducibility/`.

Filesystem-image bit-identity remains a known open item, documented
in `SUPPLY_CHAIN.md`.

#### Kernel image: build-path dependence (found 2026-12-09)

| Class | Expected | Reason |
|---|---|---|
| Kernel image, FIT, PCR 8 | yes, for builds before the fix | absolute build path in the embedded kernel configuration |

meta-integrity writes `CONFIG_SYSTEM_TRUSTED_KEYS` as the absolute path
of the IMA CA certificate on the build host, and `CONFIG_IKCONFIG=y`
compresses the whole `.config` into the kernel image. A different
checkout directory changes the length of that string, the size of the
compressed block, and the layout of everything after it. Found by a
cold rebuild of `tactiq-image-dev` on an unrelated host: boot loader
(PCR 0, 2 to 7, 9) and the slot device trees without `bootargs`
reproduced, the kernel did not, and the two embedded configurations
differed in that one line. The earlier per-file comparisons could not
see it: the kernel image is not in the root file system, and the two
August builds ran in identical paths.

This affects every build in which the IMA CA certificate is compiled
into the kernel, development and release, until the fix in
`recipes-kernel/linux/linux-yocto_%.bbappend` (section 5a). The fix
copies the certificate into the kernel build tree and names it by a
relative path. Its check is two cold builds of one commit in different
directories with no shared state: without the fix the two kernels
differed, with it they are byte-identical. The record is
`measurements/kernel-path-20261209.md`.

## 3. What a successful verification proves, and what it does not

Successful completion of §1 proves that the release artifacts were
signed by the declared workflow at the declared tag and have not been
altered since. Successful completion of §2 proves that these artifacts
correspond to the sources in this repository at the declared tag, for
the file set that the release under verification reproduces (§2.5).
Where a release carries a documented kernel-side exception, that part
of the image is covered by §1 alone.
Together, they establish the property claimed by the accompanying
paper (§5): that an independent party can determine, without vendor
participation, whether the deployed binary matches the published
source.

They do not prove that the source code itself is free of defects,
functional or malicious. Reviewing the source is a separate activity;
what this procedure guarantees is that reviewing the source at
`v2.1.0-rc6` is equivalent to reviewing what the vendor shipped.

## 4. Reporting a discrepancy

If any step of §1 fails, or if §2 produces a divergence outside the
documented exception list, please open an issue in this repository
with the step number, the observed output, and the host environment.
A failed verification is signal, not noise: it is either a defect in
the release or a defect in the procedure, and both are our responsibility
to fix.

## 5. Development image from published inputs, revision `3915f5f`

**Purpose.** Rebuild `tactiq-image-dev` at commit `3915f5f` from this
repository and the layers in its `integration/LAYERS.lock`, and confirm
that the image and its boot artifacts are byte-identical to the ones
recorded in `measurements/host-independence-20261212.md` for two hosts,
and that the PCR reference built from them equals the published one,
`measurements/independent-verification-3915f5f/pcr-ref.json`.

The development image is signed with the development keys in `pki/dev`,
which are published on purpose. A verifier therefore reproduces the
signatures too (the FIT, the IMA signatures in the root file system),
not only the content. The release image is signed with keys that are
not published and is covered by §1 and §2, not by this section.

Commits after `3915f5f` that change only documentation and
`measurements/` do not change the image; this section is checked
against `3915f5f` itself.

### 5.1. Host

- x86_64, Ubuntu 24.04, 32 vCPU and 64 GB RAM used for the record; at
  least 250 GB free disk on a local file system (not a network volume).
- No shared state, download cache or mirror from another build host.
- As root, the packages and an ordinary user for the build (bitbake
  refuses to run as root); the rest of this section runs as that user:

  ```
  apt-get update
  apt-get install -y build-essential chrpath cpio debianutils diffstat file gawk gcc git iputils-ping libacl1 liblz4-tool locales lz4 python3 python3-git python3-jinja2 python3-pexpect python3-pip python3-subunit socat texinfo unzip wget xz-utils zstd curl tmux
  locale-gen en_US.UTF-8
  useradd -m -s /bin/bash builder
  su - builder
  ```
- Ubuntu 23.10 and later forbid unprivileged user namespaces through
  AppArmor, and bitbake stops with `User namespaces are not usable by
  BitBake`. On such a host, as root, until the next reboot:

  ```
  sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
  ```

  The recorded passes ran in containers where the restriction was not in
  force, so they did not meet it.

### 5.2. Sources

As the build user, in its home directory. The published reference is
taken from `main` first: it was added after `3915f5f` and is not in the
tree once `3915f5f` is checked out.

```
git clone https://github.com/revenue7-eng/tactiq-os.git ~/tactiq-os
cp ~/tactiq-os/measurements/independent-verification-3915f5f/pcr-ref.json ~/pcr-ref-published.json
git -C ~/tactiq-os checkout 3915f5f
~/tactiq-os/scripts/setup-layers.sh ~/layers
~/tactiq-os/scripts/check-layers.sh --check ~/layers
```

`check-layers.sh --check` must report no `FAIL`.

### 5.3. Build directory

```
~/tactiq-os/scripts/init-build.sh ~/layers ~/build
printf '%s\n' 'TACTIQ_VERITY_IMAGE = "tactiq-image-dev"' 'TACTIQ_RAUC_ALLOW_LATE_FALLBACK = "1"' >> ~/build/conf/local.conf
```

The two lines are the only addition to the template.
`TACTIQ_VERITY_IMAGE` names the image whose dm-verity table goes into the
kernel command line of the signed slot device trees; without it the build
of `tactiq-image-dev` is refused at `do_image_bootext4`.
`TACTIQ_RAUC_ALLOW_LATE_FALLBACK = "1"` drops `prevent-late-fallback` from
the RAUC system configuration, so a development board keeps the other slot
as a fallback; the build refuses it with any keyring other than the
development one. Neither line names a path or a host.

Optional, does not change any artifact: if fetching from the Yocto git
server is slow, Git sources can be taken from the Yocto source mirror by
adding

```
PREMIRRORS:prepend = "git://.*/.* https://downloads.yoctoproject.org/mirror/sources/ \n"
```

to `~/build/conf/local.conf`. Revisions are checked against the recipes
either way. With that line the kernel's repository comes as one large
tarball, which bitbake's own download fetches slowly from that server;
fetching it first with curl avoids the wait, and bitbake checks it like any
other download:

```
mkdir -p ~/build/downloads
curl -fL -o ~/build/downloads/git2_git.yoctoproject.org.linux-yocto.git.tar.gz https://downloads.yoctoproject.org/mirror/sources/git2_git.yoctoproject.org.linux-yocto.git.tar.gz
touch ~/build/downloads/git2_git.yoctoproject.org.linux-yocto.git.tar.gz.done
```

### 5.4. agentgateway crate tree

```
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
. ~/.cargo/env
~/tactiq-os/scripts/vendor-agentgateway.sh ~/build/downloads
```

The script must end with `OK matches recorded hash`.

### 5.5. Build

On a remote host, run the build inside `tmux new -s build`: if the SSH
session drops, the bitbake client goes with it, and `tmux attach -t build`
returns to the running build.

```
. ~/layers/openembedded-core/oe-init-build-env ~/build
bitbake tactiq-image-dev
```

The build stops at `do_image_ext4` if the root file system image carries a
write count in its superblock (`s_kbytes_written`, #363); that is a
finding, not a step to work around.

### 5.6. Compare

In `~/build/tmp/deploy/images/tactiq-rock5a/`:

```
sha256sum tactiq-image-dev-tactiq-rock5a.rootfs.ext4 tactiq-image-dev-tactiq-rock5a.rootfs.bootext4 fitImage Image u-boot.itb idbloader.img
python3 ~/tactiq-os/scripts/mk-pcr-reference.py --fit fitImage --uboot u-boot.itb --idbloader idbloader.img --require-key dev-fit --out ~/pcr-ref-rebuild.json
python3 -c "import json,sys;a=json.load(open(sys.argv[1]))['pcr'];b=json.load(open(sys.argv[2]))['pcr'];print('SAME' if a==b else 'DIFFER')" ~/pcr-ref-rebuild.json ~/pcr-ref-published.json
```

Expected: every sum below, and `SAME`.

| Artifact | Expected sha256 |
|---|---|
| `rootfs.ext4` | `7ddc61f3ff4c64d1ae09c19e94589a77699175437b2b5714c1ddaf74fb019810` |
| `rootfs.bootext4` | `061f52f6486fb1ded612db5062795215dc24c251440cc3ac3e0d6c7693a5b308` |
| `fitImage` | `d7285f63de87ae29f012031f83030f92580d3c09b601eef4ca816fdb7d3b481c` |
| `Image` | `ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281` |
| `u-boot.itb` | `f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e` |
| `idbloader.img` | `cd6c6984d4d9787a868bdf20aaad437a5810fb02675274dc9ff5e23d16ac3310` |

All six were the same on two hosts (`host-independence-20261212.md`). No
divergence is expected. The images are independent of the build host since
#358 (kernel), #359 (inode flags, image size, boot file system UUID, hash
seed and time, jq) and #363 (the superblock's write counter). A difference
in any artifact is a finding: report it as in §4, with the output of
`cmp -l` between the two files where you have both, and the build
directory kept.

### 5.7. Short form: boot loader and kernel only

`scripts/rebuild-boot.sh` runs the steps above for three of the six files,
`Image`, `u-boot.itb` and `idbloader.img`: 875 build tasks instead of 6075,
and no agentgateway crate tree. It checks the host first and says what is
missing.

```
curl -fLO https://raw.githubusercontent.com/revenue7-eng/tactiq-os/main/scripts/rebuild-boot.sh
bash rebuild-boot.sh
```

It ends with `match` or `DIFFERS` for each file and leaves a `report.txt`
to send, whichever way it went. All three matched on a home machine (Ubuntu
24.04 under WSL2, 4 threads, 11 GB of RAM) in a new directory with nothing
reused from other builds: about five hours with most of the downloads, 35 GB
on disk. That run was started with a larger set of tasks and finished with
the present one, so it is an upper figure. It does not cover the root file system,
the FIT image or the PCR reference.

### 5.8. What a match shows

That `pcr-ref.json`, the reference a board running this image is checked
against, is what this source state builds, on the verifier's own host,
with the verifier's own tools: the measurement comes from source that can
be read. It does not show what that source does; that is reviewing the
source.
