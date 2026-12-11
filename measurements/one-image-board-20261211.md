# Development image from published inputs: the seven conditions on one board (2026-12-11)

The run registered in `one-image-prereg-20261211.md` (tactiq-os #360,
committed before the run). This report reads the run against it.

## Result

On one image built only from published inputs, in one boot of one board, the
checks registered for the seven conditions gave the expected answer, refusals
included, with one exception: the row for `appraise-layers.py` was wrong in
the registration itself (below). Condition 1 holds in its first position only,
against a deployer without physical access to the board.

| # | Condition | Evidence | Result |
|---|---|---|---|
| 1 | measured by a root out of the deployer's reach | `tpm2_pcrread` after a cold start, and the agent's quote of PCR 0 to 12 | PCR 0 to 9 equal `pcr-ref-pub-20261211.json`, slot B, in full; the quote's PCR 0 to 9 are that reference's |
| 2 | key that cannot be extracted or used outside the measured state | the quote's signature; `ak.pub` | signature under the registered AK (TPM name `000b35c0...0a0a`); a changed signature refused; the AK is `fixedTPM`, `fixedParent`, `sensitiveDataOrigin`, `restricted`, `sign` |
| 3 | bound to the verifier's number | envelope made with `attest --nonce N1` | accepted with N1; refused with N2 (`NonceMismatch`) and without a nonce |
| 4 | offline check with the verifier's own implementation | tools built on the PC from tactiq-attest `868f6a1e` | every check above and below ran on the PC, offline |
| 5 | a verifiable stop | `tactiq-stop status S1` | `VERDICT STOPPED`, counter 8149 (odd) read and signed by the TPM; refused against a fresh nonce and against slot A |
| 6 | the configuration that ran is in the measurement | PCR 1 (dm-verity root hash on the command line) and PCR 10 to 12 from the IMA list of the same boot | the list replays to the quoted PCR 10 to 12 through entry 180 of 180; the list cut to 10 entries refused (`UnrecognizedState`) |
| 7 | the reference is reproducible | `pcr-ref-pub-20261211.json` | equal to the reference of the two-host build in `host-independence-20261211.md` |

Denials by SELinux in the boot of the run: 0.

## What ran

- Tree: tactiq-os `main` at `671fe9d`. Image `tactiq-image-dev` from
  `/home/andrew/pub-build`, published inputs only, stamp `20261211145746`.
  Slot B written with the boot partition (sha256
  `850adea8c8de972380908cd5e2e83841042c7fb5ec016a79bd1b14b2343c2fd0`) and the
  rootfs with hash tree (sha256
  `148c6e3d61ba8f9c176d97e8b3bb24be387e4b1f12295d7d75b58f69a0570d63`), both
  read back from the board with these sums.
- Board: Radxa ROCK 5A, TPM 2.0 Infineon firmware `7.87.19691.2`, boot loader
  `u-boot.itb` `f7e0a56d...` and `idbloader.img` `cd6c6984...`, the same as
  the build's (PCR 0 and 2 to 7 equal the reference).
- `/etc/tactiq-release` on the image names `v2.1.0-rc15` and `2026-11-27`:
  between releases a development build reports the tag it descends from
  (`recipes-core/tactiq-release/release-rev.inc`). The image is identified
  here by the slot sums and the PCR values, not by that file.
- Agent and stop service from tactiq-attest `868f6a1e`. AK of
  `TACTIQ-BENCH-001`, `ak.pub` sha256 `7305eb2f...04bd`, the same file as in
  `tryout-board-20261207/`.
- PC: `tactiq-envelope-verify` and `tactiq-stop-verify` built from
  tactiq-attest `868f6a1e` with cargo 1.96.0; `tpm2_print` from the PC's
  tpm2-tools; `scripts/appraise-layers.py` from tactiq-os `671fe9d`. Nonces
  drawn on the PC: N1 and N2 with `openssl rand -hex 32`, S1 with
  `tactiq-stop-verify nonce`. N2 never reached the board.

## Steps against the registration

1. Cold start. `unconfined_t`, `Enforcing`, `rauc.slot=B`, `rootfs` through
   device-mapper, 0 denials. `pcr-match`: `pcr-ref-pub-20261211.json` in
   full, slot B. As registered.
2. The envelope with N1. The first call wrote into
   `/data/tactiq/run-20261211`, a directory created for the run, and was
   refused by IMA: the directory took the type `tactiq_vault_data_t` from
   `/data/tactiq`, whose reads the policy appraises
   (`appraise func=FILE_CHECK mask=MAY_READ obj_type=tactiq_vault_data_t`),
   and the agent's reopening of its own `.part` file failed
   (`INTEGRITY_DATA ... cause=IMA-signature-required`). Counter value
   `138630135808` was spent and not used. The directory was removed and the
   run directory made inside the agent's own `/data/tactiq/audit`, type
   `tactiq_agent_audit_t`; the second call made envelope `138646913024`
   bound to N1, with the IMA list `ima-r0000000541.bin` (reset count 541)
   beside it. The registration named `/data/tactiq/run-20261211`; the label of
   a new directory under `/data/tactiq` was not checked when it was written.
3. `tactiq-stop trip`: `stop counter 8149: already Stopped, nothing done`,
   which the registration allows. `status S1` wrote `s1.tqsr`, 648 bytes.
4. `ak.pub`, `device_id`, `/etc/tactiq-release` copied. 0 denials.
5. The first boot with the USB drive in stopped after U-Boot's SPL checked
   `fdt-1`, before the kernel; after the console adapter and power were
   reconnected it booted normally, and the run directory was copied to the
   drive. Sums on the board and on the drive equal; sums on the PC equal.

## Checks against the registration

| Check | Expected | Result | Raw output |
|---|---|---|---|
| `pcr-match` | `pcr-ref-pub-20261211.json` in full, slot B | as expected | `pcr-match-step1.log` |
| envelope, N1, IMA list | `ACCEPT` | `VERDICT ACCEPT`, exit 0; PCR 10, 11, 12 through entry 180 of 180 (177, 1, 2) | `verify-main.log` |
| envelope, N2 | refused, another challenge | `REJECT NonceMismatch`, exit 1 | `verify-n2.log` |
| envelope, no nonce | refused, asks for `--nonce` | `REJECT NonceMismatch`, "give --nonce", exit 1 | `verify-no-nonce.log` |
| envelope, one bit of `.sig` changed | refused | `REJECT SignatureFail`, exit 1 | `verify-tamper-sig.log` |
| envelope, IMA list cut to 10 entries | refused, no prefix gives the digest | `REJECT UnrecognizedState`, exit 1 | `verify-ima-cut.log` |
| TPM name of `ak.pub` | `000b35c0...0a0a` | `000b35c0941662473b6dc78ce636d83dfcaf1bbdfa68bb69121dd9b3c0b414df0a0a` | this report |
| `appraise-layers.py` | exit 0 | exit 2, every layer unlisted | `appraise-layers.log` |
| stop receipt, S1 | `STOPPED`, odd counter | `VERDICT STOPPED`, 8149, exit 0 | `verify-stop.log` |
| stop receipt, fresh nonce | refused | `REFUSED`, another challenge, exit 1 | `verify-stop-fresh.log` |
| stop receipt, slot A | refused | `REFUSED`, not the reference build's, exit 1 | `verify-stop-slot-a.log` |
| reference against the two-host record | the same PCR values | the same | this report |
| denials | 0 | 0 | `board-session-steps1-4.log` |

The `appraise-layers.py` row was wrong when it was registered. Without
`--pcr` or a signed RIM the script does not derive PCR values from the logs
(its description: "Without --pcr the individual PCR values are not in the
evidence"), so with neither it leaves every layer unlisted; an agent envelope
carries no `.pcr` file, and there is no signed RIM for this build. It did
check what it can: the quote verifies under `ak.pub`, the message binds the
quoted digest and the bundle, the bundle carries N1. Condition 4 rests on
`tactiq-envelope-verify`; a second implementation was not shown.

Checked after the run, not registered: the attributes of `ak.pub`
(`ak-attributes.log`): `fixedtpm|fixedparent|sensitivedataorigin|userwithauth|restricted|sign`,
ECC NIST P-256. The TPM refuses to sign with a restricted key any data that
begins as its own attestation structures do (`TPM_GENERATED_VALUE`) unless
it produced that data itself, so the AK cannot sign a forged quote.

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
- A third party. The verifiers here are the authors, with tools built from
  published source on their PC.
- The release image.

## Horizon

This result stops holding for an image other than the one with the slot sums
above, for an agent, stop service or verifier from another revision of
tactiq-attest, and for another AK in the board's TPM.

## Files

All in `one-image-board-20261211/`, sums in `../SHA256SUMS`.

| File | What |
|---|---|
| `138646913024.{msg,attest,sig,bundle,tag}` | the envelope bound to N1, as the board wrote it |
| `ima-r0000000541.bin` | the IMA list the agent saved beside it |
| `boot.bios.log` | the boot event log of that boot |
| `s1.tqsr` | the stop receipt bound to S1 |
| `ak.pub`, `device_id`, `tactiq-release` | copied from the board |
| `n1.txt`, `n2.txt`, `s1.txt` | the nonces |
| `pcr-ref-pub-20261211.json` | the reference |
| `tamper-sig/` | copy of the envelope with one bit of `.sig` changed |
| `ima-first10.bin`, `ima-cut.py` | the list cut to 10 entries and the script that cut it |
| `verify-*.log`, `appraise-layers.log`, `appraise-layers.json`, `ak-attributes.log` | output of the checks |
| `pcr-match-step1.log` | `pcr-match` on step 1 |
| `board-session-steps1-4.log` | console output of steps 1 to 4, transcribed from what was pasted out of the console |
| `board-session-step5.log` | console session of step 5, kept with Copy All |
| `check.sh` | re-runs the envelope and receipt checks |
