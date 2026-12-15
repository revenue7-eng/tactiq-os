# Development image on operator IMA and module keys: refusal of supplier-signed code (2026-12-15)

Board check for the operator takeover test (paper proposal SPE/IATMI APOGCE
2027, 27APOG-P-902-SPE). Question: when the file integrity (IMA) key and the
kernel module signing key are replaced by keys the operator issued, does the
device refuse a program and a kernel module signed only by the supplier, and
run the operator's?

## Result

Yes, for both. On the image built with the operator's keys:

| Check | Signed by the operator (slot A) | Signed by the supplier (slot B, mounted read-only) |
|---|---|---|
| Program `/usr/bin/evmctl` | runs, prints `evmctl 1.5` | `Permission denied`; kernel: `integrity: Request for unknown key 'id:cc67b774' in '.ima' keyring. err -11` |
| Module `x_tables.ko` | loads, listed by `lsmod` | `insmod`: `Key was rejected by service`; kernel: `Loading of module with unavailable key is rejected` |

Both slots carry the same kernel release string
(`6.18.54-yocto-standard-00167-ga95c9071bd51`) and `x_tables` has no
dependencies, so the module refusal is the signature check, not a version or
symbol mismatch.

## What ran

- Tree: tactiq-os `main` at `003e47e`, tactiq-os-selinux `f1d4f94`,
  tactiq-edge `26299f8` (development build with the closed layers).
- Operator keys, issued outside the repository with `gen-pki.sh`:
  `PKI_ORG=Operator PKI_PREFIX=Operator ./gen-pki.sh ima-prod DIR` and
  `PKI_ORG=Operator PKI_PREFIX=Operator ./gen-pki.sh modsign-prod DIR`.
  Resulting names: `Operator Release IMA CA`, `Operator Release IMA Signer`
  (subject key id ends `d1c3c6f7`), `Operator release module signing key`.
- Build: `tactiq-image-dev` with two overrides in `local.conf`,
  `IMA_EVM_KEY_DIR` (the operator IMA directory) and `TACTIQ_MODULE_SIG_KEY`
  (the operator module key). The FIT signing key and the boot loader were not
  changed: they stay on the development key `dev-fit`.
- Before flashing, on the build host:
  - the kernel in `fitImage` carries `Operator Release IMA CA` and
    `Operator release module signing key`, and neither development
    certificate (`grep -a -c`: 2, 2, 0, 0);
  - `modinfo -F signer` on `nf_nat.ko` from the modules archive:
    `Operator release module signing key`;
  - `security.ima` of `/opt/tactiq/bin/tactiq-agent` in the rootfs starts
    `03 02 04 d1 c3 c6 f7`: an IMA v2 signature, sha256, operator key id.
- Image stamp `20261215090142`. Root hash
  `cd34d58739d7811d1b60fa393bbd2d41ca8527153d6caacefc4c6dfd03833cd4`, present
  in both slot devicetrees of the boot image. Written to slot A, read back on
  the board:
  - boot `049524f7e9df7d7bcb9609688266ddb838e41ffdd1eddfa8ab194a6b47c73eca`
  - rootfs (`.ext4.verity`, 676376576 bytes)
    `1afff3fd0454b254242004a5290ec832b00d47aeaa0b7c02b00bdd877427450d`
- Board: Radxa ROCK 5A, TPM 2.0 IFX firmware `7.87.19691.2`. Slot A after a
  cold start, SELinux enforcing, root `dm-0` (`rootfs`), IMA policy with 4
  appraise rules, `module.sig_enforce=1` and `lockdown=confidentiality` on the
  kernel command line.
- Slot B held the development image (rc15 tree, development keys), mounted
  with `mount -t ext4 -o ro,noload /dev/mmcblk0p4`.

## Steps

1. Boot log of slot A: `Loaded X.509 cert 'Operator release module signing
   key: b895447385d41cea74c4842c1813b13543965932'`, `Loaded X.509 cert
   'Operator Release IMA CA: cb9203bb0ad602f898e7306f2c1c63c5471bed96'`,
   `Loaded X.509 cert 'Operator Release IMA Signer:
   a68672d45226f2f372ff7d048ba07292d1c3c6f7'`. `/proc/keys` lists these three
   and no development key. (Slot B, same day, loads `TactiQ OS development
   module signing key` and `TactiQ OS DEVELOPMENT IMA CA - NOT FOR
   PRODUCTION`.)
2. `getfattr -n security.ima -e hex` on `/usr/bin/evmctl` (slot A) and
   `/tmp/sb/usr/bin/evmctl` (slot B): key ids `d1c3c6f7` and `cc67b774`. Same
   size, 69656 bytes. `evmctl` is a regular ELF, not a link to busybox, so the
   slot B path runs the slot B file.
3. `/usr/bin/evmctl --version` printed `evmctl 1.5`;
   `/tmp/sb/usr/bin/evmctl --version` failed with `Permission denied`, and the
   kernel logged the unknown key `cc67b774`.
4. `modinfo -F depends` on `x_tables.ko`: empty. `modinfo -F signer` on the
   slot A and slot B copies: `Operator release module signing key` and
   `TactiQ OS development module signing key`.
5. `insmod` of the slot B copy: `Key was rejected by service`, kernel
   `Loading of module with unavailable key is rejected`. `insmod` of the slot A
   copy: no error, `x_tables` in `lsmod`. Afterwards `rmmod x_tables`.

## Observations

- The attestation agent was `active` on slot A, although `/data` holds files
  written under the development image.
- `ipv6` was already loaded at boot on slot A: operator-signed modules load
  without a manual step.
- A development image with the closed layers does not build from `main` since
  `0596f59`: its root file system needs about 514 MiB, above the fixed
  `IMAGE_ROOTFS_SIZE` of 384 MiB. This run set
  `IMAGE_ROOTFS_SIZE:pn-tactiq-image-dev = "589824"` in `local.conf`. An image
  from the published inputs alone is not affected.

## Limits

- The loader and the FIT signature stay on the development key; the first
  stage of the loader is not authenticated (no key in the RK3588 OTP). Control
  of what boots is therefore not established by this run; see the proposal.
- No PCR reference was built for slot A; this image is a test image and no
  quote was taken on it.
- `board.log` starts in the kernel log of the slot B boot (the U-Boot and
  early kernel lines of that boot were not captured). It contains UART noise
  at one point before the write to slot A; the commands after it were retyped.

## Files

- `operator-keys-board-20261215/board.log`: the console, unedited: slot B
  boot, checks of the files on the USB stick, the write of slot A with read
  back, `rauc status mark-active other`, the cold start into slot A, the
  checks and refusals above, and the return to slot B (`rmmod x_tables`,
  `umount`, `marked slot(s) rootfs.1 as active`, power off).
- `operator-keys-board-20261215/operator-ima-ca.pem`: the operator IMA CA
  certificate, compiled into the kernel (`system-trusted-bundle.pem` of
  `gen-pki.sh ima-prod`).
- `operator-keys-board-20261215/operator-ima-signer.pem`: the IMA signer
  certificate whose key signed the rootfs (subject key id ends `d1c3c6f7`).
- `operator-keys-board-20261215/operator-module-signing.crt`: the certificate
  part of the module signing key, compiled into the kernel.

The private keys are not published.
