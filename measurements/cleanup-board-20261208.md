# Development image: journal at poweroff, NBD and 9P, Edge cert_t (2026-12-08)

Board check of one development image that carries five merged changes:
tactiq-os #347 (gpio-hog on the TPM reset line), #348 (`LAYERS.lock` to
tactiq-os-selinux `7381f04`, with tactiq-os-selinux #43), #349 (the journal
flush unit requires the journal bind), #350 (no NBD, no 9P), and tactiq-edge
#9.

## Result

- Poweroff unmounts the persistent journal, `/var/volatile` and the data
  partition without a failure. On the previous image, the same board in the
  same session printed `Failed unmounting` for the journal bind and for
  `/var/volatile`.
- No block device `nbd*` and no 9P line in the kernel log. The previous image
  showed `nbd0` to `nbd15`.
- No SELinux denial during boot (journal count `0`), so the `cert_t` denials of
  the Edge daemon and witness are gone.
- The TPM reset line is held by the kernel as `tpm-reset`, output high.
- PCR 0 to 9 match `pcr-ref-cleanup-20261208.json` in full, slot A.

## What ran

- Tree: tactiq-os `main` at `3953143`, tactiq-os-selinux `main` at `7381f04`,
  tactiq-edge `main` at `26299f8`; the build configuration printed all three.
- Image: `tactiq-image-dev`, stamp `20261207221226`, from `dev-build`.
  Kernel `.config` of the build: `# CONFIG_BLK_DEV_NBD is not set`,
  `# CONFIG_NET_9P is not set` (`CONFIG_9P_FS` depends on `NET_9P` and is
  absent).
- Written to slot A from the running system (`slot-write.log`): boot
  partition sha256
  `d6d3d113a6af8ff3c369eab04dc96d0120ed215be9effcc41f8fb0fa5389cd12`, rootfs
  (with hash tree) sha256
  `20f333032b0b4f8e9ad016fd42f96ba8f0e416f1cd270740f8e4c08c435ea878`, both read
  back from the board after writing. Slot B kept the previous image.
- Boot loader not rewritten: the build's `u-boot.itb` is sha256
  `f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e`, the
  `u-boot.itb` input of the reference the board matched before this run.
- Board: Radxa ROCK 5A, TPM 2.0 IFX firmware `7.87.19691.2`. Cold start, SELinux
  enforcing, root through device-mapper (`rootfs`), `rauc.slot=A`.
- Reference: `pcr-ref-cleanup-20261208.json`, built with `mk-pcr-reference.py
  --require-key dev-fit` from the build's `fitImage`, `u-boot.itb` and
  `idbloader.img`. `pcr-match.txt` is the comparison of the board's
  `tpm2_pcrread` (`after-boot.log`) against all references on the PC.

## Journal at poweroff

Cause. `systemd-journal-flush.service` gives the journal back to `/run` when
it is stopped (`ExecStop=journalctl --smart-relinquish-var`). It is stopped at
shutdown through `RequiresMountsFor=/var/log/journal`, which ties it to the
mount of that path. On this image `/var/log` is a symlink on the root file
system and the journal is the bind `var-volatile-log-journal.mount`
(`Where=/var/volatile/log/journal`), so that line resolves to `-.mount` only.
Nothing stopped the flush unit, journald kept the journal open, and the bind
and `/var/volatile` failed to unmount.

The cause was tested on the previous image before the change
(`dropin-run.log`): `systemctl show` gave `Requires=system.slice -.mount` for
the flush unit and an empty `RequiredBy=` for the bind. With a drop-in in
`/run/systemd/system/systemd-journal-flush.service.d/` requiring the bind,
`Requires=` listed the bind, and poweroff stopped the flush unit before it
unmounted the bind; no unmount failed.

On the built image the drop-in comes from the rootfs
(`10-tactiq-journal-bind.conf`). `poweroff-before.log` is the previous image
(slot B, no drop-in): `[FAILED] Failed unmounting Persistent journal on the
TactiQ data partition.` and `[FAILED] Failed unmounting /var/volatile.`, with
no stop of the flush unit. `poweroff-after.log` is this image: `Stopping Flush
Journal to Persistent Storage...`, then `Unmounted Persistent journal on the
TactiQ data partition`, `Unmounted /var/volatile` and `Unmounted TactiQ data
partition (vault, p5)`, all `OK`.

`Unable to finalize remaining DM devices` at the end of both logs is the root
`dm-0`, held until power down. It is not part of this change.

## Files

- `slot-write.log`: slot check, `lsblk` on the previous image, sums of the
  files on the drive, write and read-back of both partitions, `rauc status
  mark-active other`.
- `poweroff-before.log`: poweroff of the previous image.
- `dropin-run.log`: the drop-in test on the previous image and its poweroff.
- `after-boot.log`: login on this image, the checks above, `tpm2_pcrread`.
- `poweroff-after.log`: poweroff of this image.
- `pcr-match.txt`: `~/bin/pcr-match` output.
- `pcr-ref-cleanup-20261208.json`: the reference.

## Limits

- One boot of this image, slot A, development image. The release image has not
  been built from this tree.
- The gpio-hog is observed through debugfs only; the attempts to request the
  line were made on the previous image (#347) and not repeated here.
- The drop-in test ran on the previous image, a different build; the built
  image was checked by its own poweroff, not by `systemctl show`.
