# Development image: U-Boot reads the rollback floor while the TPM is in dictionary-attack lockout (2026-12-16)

## Questions

1. With the TPM in dictionary-attack lockout, does a loader that reads the
   floor under platform authorization boot the reference board?
2. In the same state, is the read the earlier loader used refused?
3. What do the attestation agent, the stop service and the gateway do on a
   boot in lockout, and do they come back when the lockout is cleared?
4. What makes the failed-tries counter grow without a wrong password?

## Why

On 2026-12-16 the reference board stopped booting: both slots ended in
U-Boot with `rollback: cannot read floor (0x921)`. `0x921` is
`TPM_RC_LOCKOUT`. The floor index `0x01500018` has no `TPMA_NV_NO_DA`, and
the loader read it under the index's own empty authorization, which lockout
refuses. The loader with this change reads the index under platform
authorization first and falls back to the index authorization.

v2.1.0-rc15 carries the earlier read.

## Setup

- Board: the Rock 5A reference board `TACTIQ-BENCH-001`, Infineon TPM,
  firmware 7.87.19691.2, slot A, a development image that reports
  `v2.1.0-rc15 (tactiq-image-dev)`. The image in the slot was not changed.
- Loader: built in the development tree from the commit that changes patch
  `0010`, development FIT key, written from the running system and read
  back: `idbloader.img` `bf89bbb3...`, `u-boot.itb` `20d2c84d...`.
- Lockout was set without wrong passwords: the failed-tries counter was 4,
  and `tpm2_dictionarylockout -s -n 1`, authorized by the lockout secret,
  lowered the limit from 32 to 1. The other two parameters were kept
  (7200 s, 86400 s).
- Power was removed after each `poweroff`.
- Question 4 was answered on swtpm 0.7.3 with tpm2-tools 5.6, not on the
  board. A power cut there is `kill -9` with no `TPM2_Shutdown`.
- The board has no time source; its journal reads November 27.

## Files

| file | what |
| --- | --- |
| `step1-loader-write.log` | TPM state before, the write and the read-back |
| `step2-normal-boot.log` | cold boot on the new loader, no lockout, PCR values |
| `pcr-match.txt` | those PCR values against the stored references |
| `step3-lockout-set.log` | lockout set; the read under the index authorization |
| `step4-boot-in-lockout.log` | cold boot in lockout, the services, the restore |
| `step5-boot-after-restore.log` | cold boot after the restore |
| `swtpm-da-count.sh`, `swtpm-da-count.log` | the counter on swtpm |

The board logs are excerpts of the console; `[...]` marks a cut (kernel and
service start messages, and the file listing of the USB stick). Step 4
starts at the U-Boot banner, where the console buffer began. Sums of every
file are in `SHA256SUMS`.

## Results

| boot | `inLockout` | counter / limit | U-Boot | agent, stop service |
| --- | --- | --- | --- | --- |
| step 2 | 0 | 4 / 32 | `Rollback index 2, floor 2 ... OK` | agent active |
| step 4 | 1 | 4 / 1 | `Rollback index 2, floor 2 ... OK` | both failed |
| step 5 | 0 | 0 / 32 | `Rollback index 2, floor 2 ... OK` | both active |

1. Yes. Linux came up with `inLockout: 1`. PCR 0 to 9 of step 2 match the
   reference built from this loader and image; the digest over PCR 0 to 9
   that the login screen prints is the same in steps 2, 4 and 5.
2. Yes. In step 3 `tpm2_nvread 0x1500018 -C 0x1500018` returned `0x921`.
   The fallback in the loader is that same read, so the value in step 4 can
   only have come from the platform read.
3. The agent failed on its epoch counter (`0x1500016`) and the stop service
   on its stop counter (`0x1500017`), both with `0x921`. systemd gave up
   after three restarts. The gateway stayed up and refused the call: `403`,
   `external authorization failed`. After the lockout was cleared both
   services were still `failed`; the next boot brought them back.
4. Use of an object without `NO_DA`, followed by a power cut:

   | five or three rounds on swtpm | counter |
   | --- | --- |
   | power cut, floor not read | no change |
   | floor read under its own authorization, power cut | +1 each |
   | the same read, clean shutdown | no change |
   | floor read under platform authorization, power cut | no change |
   | stop-type counter read, power cut | +1 each |
   | the same counter defined with `no_da`, power cut | no change |
   | quote by a key made by `tpm2_createak`, power cut | +1 each |

## What this does not establish

- That the board no longer reaches lockout. It still can: the agent's key
  and the epoch and stop counters have no `NO_DA`. The change keeps the
  board booting; attestation and the stop service are down until the
  lockout ends and the services are started again.
- That the platform read leaves the counter alone on the Infineon part.
  That was counted on swtpm only.
- That the earlier loader fails in the lockout set here. It was not booted
  in this run; its read was repeated from Linux (step 3).
- Anything about a release loader or another board. A board in the field
  gets the change only when its loader is replaced.
- The fallback path. No boot in this run had the platform hierarchy
  disabled before the floor was read.

## Horizon

Holds while the floor index keeps `ppread`, while U-Boot reads the floor
before it disables the platform hierarchy, and while platform authorization
is empty at that point. A change of any of these, or of the TPM part, means
running steps 3 to 5 again.
