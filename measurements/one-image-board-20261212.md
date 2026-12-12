# Development image from published inputs: the seven conditions on one board, second run (2026-12-12)

The run registered in `one-image-prereg-20261212.md` (tactiq-os #364,
committed before the run). This report reads the run against it.

## Result

On the image of `3915f5f`, the one `INDEPENDENT_VERIFICATION.md` section 5
tells a verifier to rebuild and that was rebuilt byte for byte on a clean
host (`independent-verification-20261212.md`), in one boot of one board,
every registered check gave a refusal or acceptance as registered. One row
was refused for a reason other than the one the registration names (below).
Condition 1 holds in its first position only, against a deployer without
physical access to the board.

| # | Condition | Evidence | Result |
|---|---|---|---|
| 1 | measured by a root out of the deployer's reach | `tpm2_pcrread` after a cold start, and the agent's quote of PCR 0 to 12 | PCR 0 to 9 equal the published reference `independent-verification-3915f5f/pcr-ref.json`, slot A, in full; the quote's PCR 0 to 9 are that reference's; the same envelope is refused against slot B |
| 2 | key that cannot be extracted or used outside the measured state | the quote's signature; `ak.pub` | signature under the registered AK (TPM name `000b35c0...0a0a`); a changed signature refused; the AK is `fixedTPM`, `fixedParent`, `sensitiveDataOrigin`, `restricted`, `sign` |
| 3 | bound to the verifier's number | envelope made with `attest --nonce N1` | accepted with N1; refused with N2 (`NonceMismatch`) and without a nonce |
| 4 | offline check with the verifier's own implementation | tools built on the PC from tactiq-attest `868f6a1e` | every check above and below ran on the PC, offline |
| 5 | a verifiable stop | `tactiq-stop status S1` | `VERDICT STOPPED`, counter 8149 (odd) read and signed by the TPM; refused against a fresh nonce and against slot B |
| 6 | the configuration that ran is in the measurement | PCR 1 (dm-verity root hash on the command line) and PCR 10 to 12 from the IMA list of the same boot | the list replays to the quoted PCR 10 to 12 through entry 176 of 176; the list cut to 10 entries refused (`UnrecognizedState`) |
| 7 | the reference is reproducible | the published reference | built from published inputs on two hosts and on a clean host, the same file; its PCR 1 A `1C562219...`, B `AE2FBCFD...` and PCR 8 `9759B4C6...` are those of `host-independence-20261212.md` |

Denials by SELinux in the boot of the run: 0.

## What ran

- Tree: tactiq-os `main` at `3915f5f`. Image `tactiq-image-dev` built at
  `c451290` from published inputs, the same image (`host-independence-20261212.md`),
  stamp `20261212081505`. Before delivery the build's boot partition
  (sha256 `061f52f6486fb1ded612db5062795215dc24c251440cc3ac3e0d6c7693a5b308`)
  and root file system (ext4 sha256
  `7ddc61f3ff4c64d1ae09c19e94589a77699175437b2b5714c1ddaf74fb019810`) were
  checked against the sums section 5 publishes. Slot A was written with the
  boot partition and with the root file system with its hash tree (sha256
  `fb722f66582291f041edcedee6334423218af842a6694d43cdef516d48337688`), both
  read back from the board with these sums.
- Board: Radxa ROCK 5A, TPM 2.0 Infineon firmware `7.87.19691.2`, the boot
  loader of the first run (PCR 0 and 2 to 7 equal the reference).
- `/etc/tactiq-release` on the image names `v2.1.0-rc15` and `2026-11-27`,
  the same file as in the first run (`tactiq-release`, sha256 `f845c739...`).
  The image is identified here by the slot sums and the PCR values, not by
  that file.
- Agent and stop service from tactiq-attest `868f6a1e`. AK of
  `TACTIQ-BENCH-001`, `ak.pub` sha256 `7305eb2f...04bd`, the same file as in
  the first run.
- PC: `tactiq-envelope-verify` and `tactiq-stop-verify` built from
  tactiq-attest `868f6a1e` with cargo 1.96.0, the tools of the first run;
  `tpm2_print` from the PC's tpm2-tools; `ima-cut.py` of the first run
  (`one-image-board-20261211/ima-cut.py`). Nonces drawn on the PC: N1 and N2
  with `openssl rand -hex 32`, S1 with `tactiq-stop-verify nonce`. N2 never
  reached the board.

## Steps against the registration

0. From slot B: the boot partition into `/dev/mmcblk0p1` (`256+0 records`),
   the root file system with hash tree into `/dev/mmcblk0p2`
   (`451+1 records`), both read back with the sums above;
   `rauc status mark-active other`, then `rauc status`: booted B, activated A.
   `poweroff`. As registered.
1. Cold start (power removed). U-Boot booted slot A; the command line carries
   `rauc.slot=A` and the new verity root hash. `unconfined_t`, `Enforcing`,
   `rootfs` through device-mapper, 0 denials. `pcr-match`: the published
   reference in full, slot A, and the reference of the home build of
   `c451290`, which is the same file. The USB drive stayed in the board
   through this cold start (the kernel saw it, `usb-storage 5-1.1:1.0`); the
   registration does not ask for it to be out, and PCR 0 to 9 are the
   reference's.
2. Run directory `/data/tactiq/audit/run-20261212`, label read before the
   first call: `tactiq_agent_audit_t`. The first call made envelope
   `138747576320` bound to N1, with the IMA list `ima-r0000000548.bin` (reset
   count 548) beside it. The boot event log copied beside them. As
   registered.
3. `tactiq-stop trip`: `stop counter 8149: already Stopped, nothing done`,
   as registered. `status S1` wrote `s1.tqsr`, 648 bytes.
4. `ak.pub`, `device_id`, `/etc/tactiq-release` copied. 0 denials.
   `poweroff`.
5. Next boot, with the USB drive in since it was powered off: the run
   directory copied to the drive. Sums on the board and on the drive equal;
   sums on the PC equal (11 files).

## Checks against the registration

| Check | Expected | Result | Raw output |
|---|---|---|---|
| `pcr-match` | the published reference in full, slot A | as expected | `pcr-match-step1.log` |
| envelope, N1, IMA list | `ACCEPT` | `VERDICT ACCEPT`, exit 0; PCR 10, 11, 12 through entry 176 of 176 (174, 0, 2) | `verify-main.log` |
| envelope, N2 | `REJECT NonceMismatch` | `REJECT NonceMismatch`, exit 1 | `verify-n2.log` |
| envelope, no nonce | refused, asks for `--nonce` | `REJECT NonceMismatch`, "give --nonce", exit 1 | `verify-no-nonce.log` |
| envelope, one bit of `.sig` changed | `REJECT SignatureFail` | `REJECT SignatureFail`, exit 1 | `verify-tamper-sig.log` |
| envelope, IMA list cut to 10 entries | `REJECT UnrecognizedState` | `REJECT UnrecognizedState`, exit 1 | `verify-ima-cut.log` |
| envelope, `--slot B` | refused, not the reference build's | refused: `REJECT UnrecognizedState`, exit 1 | `verify-slot-b.log` |
| TPM name of `ak.pub` | `000b35c0...0a0a` | `000b35c0941662473b6dc78ce636d83dfcaf1bbdfa68bb69121dd9b3c0b414df0a0a` | `verify-main.log` |
| attributes of `ak.pub` | `fixedtpm`, `fixedparent`, `sensitivedataorigin`, `restricted`, `sign` | `fixedtpm\|fixedparent\|sensitivedataorigin\|userwithauth\|restricted\|sign`, exit 0 | `ak-attributes.log` |
| stop receipt, S1 | `STOPPED`, odd counter | `VERDICT STOPPED`, 8149, exit 0 | `verify-stop.log` |
| stop receipt, fresh nonce | `REFUSED`, another challenge | `REFUSED`, "the receipt answers another challenge", exit 1 | `verify-stop-fresh.log` |
| stop receipt, `--slot B` | `REFUSED`, not the reference build's | `REFUSED`, "the boot PCRs are not the reference build's", exit 1 | `verify-stop-slot-b.log` |
| reference against the two-host record | PCR 1 A `1C562219...`, B `AE2FBCFD...`, PCR 8 `9759B4C6...` | the same | `pcr-ref.json` |
| denials in steps 1 and 4 | `0` | `0`, `0` | `board-session-steps0-4.log` |

The envelope against slot B was refused, but not for the reason the
registration names. The registration took the wording of the receipt
verifier ("not the reference build's") for the envelope verifier without
checking it. The envelope verifier replays the IMA list on top of the
reference's PCR 0 to 9 for the slot given, and with slot B's PCR 1 no prefix
of the list gives the quoted digest, so it answers `UnrecognizedState`
("either those PCRs are not the reference's or the list is not this
boot's"). The refusal is the one the row was registered to show; its name is
not.

The attributes of `ak.pub` are those of the first run (`ak-attributes.log`
has the same sum). The TPM refuses to sign with a restricted key any data
that begins as its own attestation structures do (`TPM_GENERATED_VALUE`)
unless it produced that data itself, so the AK cannot sign a forged quote.

## What this run does not show

- Condition 1 against the owner of the board: discrete TPM on an external bus,
  first boot stage not authenticated.
- Condition 5 beyond the receipt. The receipt shows, signed by the TPM, an odd
  stop counter in this build; that the gateway refuses a call at an odd
  counter was shown on another image (`tryout-board-20261207.md`), not here.
  `service confirms: calls are refused` in step 3 is the service's own word.
- Condition 6 as a proof that no path around the mechanism exists (see the
  registration).
- The envelope with N1 was made by `tactiq-agent attest` run as root from the
  console, in `unconfined_t`, with the service stopped; its format, AK and
  counter are the service's, its SELinux domain is not.
- A second implementation of the envelope check. Condition 4 rests on
  `tactiq-envelope-verify`.
- A third party. The verifiers here are the authors, with tools built from
  published source on their PC. The clean-host rebuild of the image
  (`independent-verification-20261212.md`) was also done by the authors.
- The release image.

## Horizon

This result stops holding for an image other than the one with the slot sums
above, for an agent, stop service or verifier from another revision of
tactiq-attest, and for another AK in the board's TPM.

## Files

All in `one-image-board-20261212/`, sums in `../SHA256SUMS`.

| File | What |
|---|---|
| `138747576320.{msg,attest,sig,bundle,tag}` | the envelope bound to N1, as the board wrote it |
| `ima-r0000000548.bin` | the IMA list the agent saved beside it |
| `boot.bios.log` | the boot event log of that boot |
| `s1.tqsr` | the stop receipt bound to S1 |
| `ak.pub`, `device_id`, `tactiq-release` | copied from the board |
| `n1.txt`, `n2.txt`, `s1.txt` | the nonces |
| `pcr-ref.json` | the published reference, a copy of `independent-verification-3915f5f/pcr-ref.json` |
| `tamper-sig/` | copy of the envelope with the lowest bit of the last byte of `.sig` changed |
| `ima-first10.bin` | the list cut to 10 entries with `one-image-board-20261211/ima-cut.py` |
| `verify-*.log`, `ak-attributes.log` | output of the checks, each ending with its exit code |
| `pcr-match-step1.log` | `pcr-match` on step 1 |
| `board-session-steps0-4.log` | console session of steps 0 to 4, kept with Copy All; it begins inside the boot before step 0, where the console's buffer began |
| `board-session-step5.log` | console session of step 5, kept with Copy All; it begins with the end of step 4 |
| `check.sh` | re-runs the envelope and receipt checks |
