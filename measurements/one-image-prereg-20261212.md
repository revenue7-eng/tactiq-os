# Development image from published inputs: the seven conditions on one board, second run, registered before the run (2026-12-12)

This file is written and committed before the run, as
`one-image-prereg-20261211.md` was for the first. The report of the run
will name this file and read the run against it, step by step. This file
is not edited after the run.

## Why a second run

The first run (`one-image-board-20261211.md`) used the image of
`671fe9d`. A third build host then showed that image's ext4 superblock to
depend on the build host (`s_kbytes_written`, `host-independence-20261212.md`),
fixed in #363. The image of `3915f5f` is the same on two hosts byte for
byte and is the one `INDEPENDENT_VERIFICATION.md` section 5 tells a
verifier to rebuild. This run puts that image on the board and repeats
the checks of the first run, so that condition 7 holds for the image the
board runs.

The question and the table of conditions are those of
`one-image-prereg-20261211.md`. Condition 1 is shown in its first position
only, as there.

## Changes against the first registration

Known before this run, from the first one:

- Image: `tactiq-image-dev` of `3915f5f` (built at `c451290`, the same
  image), boot partition sha256
  `061f52f6486fb1ded612db5062795215dc24c251440cc3ac3e0d6c7693a5b308`, root
  file system ext4 sha256
  `7ddc61f3ff4c64d1ae09c19e94589a77699175437b2b5714c1ddaf74fb019810`
  (written to the slot with its hash tree, `.ext4.verity`).
- Reference: `measurements/independent-verification-3915f5f/pcr-ref.json`,
  the one section 5 publishes.
- Slot: the board runs slot B with the first run's image; this image goes
  into slot A, and the reference is read for slot A.
- Output directory: `/data/tactiq/audit/run-20261212`, made inside the
  agent's audit directory so that it takes `tactiq_agent_audit_t`; its
  label is read with `ls -Zd` before the first call. A new directory
  directly under `/data/tactiq` takes `tactiq_vault_data_t`, whose reads
  IMA appraises.
- The stop service is called as `/opt/tactiq/bin/tactiq-stop`.
- The `appraise-layers.py` check is not registered: without `--pcr` or a
  signed RIM it does not derive PCR values (first run).
- The attributes of `ak.pub` are registered as a check.
- The stop is in force on the board (counter 8149 after the first run) and
  stays in the TPM across the slot change; `trip` reporting it already in
  force is expected.

## Steps on the board

All in the console as root.

0. Delivery: write the boot partition and the rootfs with hash tree into
   slot A (`/dev/mmcblk0p1`, `/dev/mmcblk0p2`) from the running slot B,
   read both back with their sums, `rauc status mark-active other`,
   `poweroff`.
1. Cold start (power removed). `rauc.slot=A`; record `id -Z`, `getenforce`,
   the device-mapper name, the denial count of the boot, and
   `tpm2_pcrread sha256:0,...,12`; compare PCR 0 to 9 on the PC
   (`~/bin/pcr-match`).
2. `systemctl stop tactiq-agent`; `mkdir /data/tactiq/audit/run-20261212`
   and `ls -Zd` of it; then, with `TPM2TOOLS_TCTI=device:/dev/tpmrm0`,
   `TACTIQ_PCR_SPEC=sha256:0,1,2,3,4,5,6,7,8,9,10,11,12`,
   `TACTIQ_OUT_DIR=/data/tactiq/audit/run-20261212` and
   `TACTIQ_WORK_DIR=/run/tq-run-20261212`,
   `/opt/tactiq/bin/tactiq-agent attest --nonce <N1>`; copy the boot event
   log into the run directory; `systemctl start tactiq-agent`.
3. `/opt/tactiq/bin/tactiq-stop trip`, then
   `/opt/tactiq/bin/tactiq-stop status <S1> > /data/tactiq/audit/run-20261212/s1.tqsr`.
4. Copy `ak.pub`, `device_id` and `/etc/tactiq-release` into the run
   directory; the denial count again; `poweroff`.
5. Next boot with a USB drive inserted while powered off: copy the run
   directory to the drive, with sums on both sides.

Nonces are drawn on the PC before step 2: `N1`, `N2` with
`openssl rand -hex 32`, `S1` with `tactiq-stop-verify nonce`. `N2` never
reaches the board. The tools on the PC are those of the first run, built
from tactiq-attest `868f6a1e`.

## Checks on the PC, with the expected answer

| # | Check | Expected | Refusal |
|---|---|---|---|
| 1 | `pcr-match` on the PCR read in step 1 | the published reference in full, slot A | any other line |
| 1, 2, 3, 6 | `tactiq-envelope-verify check <stem> --ak ak.pub --device TACTIQ-BENCH-001 --pcr-ref pcr-ref.json --slot A --nonce <N1> --ima-log <ima list>` | `VERDICT ACCEPT`, exit 0, the list replayed to its last entry | anything else |
| 3 | same, with `--nonce <N2>` | `REJECT NonceMismatch` | accepted |
| 3 | same, without `--nonce` | refused, asks for `--nonce` | accepted |
| 2 | same, with one bit of a copy of `.sig` changed | `REJECT SignatureFail` | accepted |
| 6 | same, with the IMA list cut to its first 10 entries | `REJECT UnrecognizedState` | accepted |
| 1 | same as the main check, with `--slot B` | refused, not the reference build's | accepted |
| 2 | TPM name of `ak.pub` | `000b35c0941662473b6dc78ce636d83dfcaf1bbdfa68bb69121dd9b3c0b414df0a0a` | another name |
| 2 | `tpm2_print -t TPM2B_PUBLIC ak.pub` | attributes include `fixedtpm`, `fixedparent`, `sensitivedataorigin`, `restricted`, `sign` | any of them missing |
| 5 | `tactiq-stop-verify check s1.tqsr --ak ak.pub --device TACTIQ-BENCH-001 --pcr-ref pcr-ref.json --slot A --nonce <S1>` | `VERDICT STOPPED`, odd counter | anything else |
| 5 | same, with a fresh nonce | `REFUSED`, another challenge | accepted |
| 5 | same, with `--slot B` | `REFUSED`, not the reference build's | accepted |
| 7 | `pcr-ref.json` against `host-independence-20261212.md` | PCR 1 A `1C562219...`, B `AE2FBCFD...`, PCR 8 `9759B4C6...` | another value |
| | denials in steps 1 and 4 | `0` | more than 0 is recorded with the domain |

A result that differs from this table is recorded as it is, with the
output, and the run is not repeated until it is explained.

## What this run does not show

As in the first registration: condition 1 against the owner of the board;
condition 5 beyond the receipt (the gateway's refusal at an odd counter
was shown on another image); condition 6 as a proof that no path around
the mechanism exists; the envelope is made by `tactiq-agent attest` run
as root from the console, not in the service's domain; a third party; the
release image.
