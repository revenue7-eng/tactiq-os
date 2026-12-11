# Development image from published inputs: the seven conditions on one board, registered before the run (2026-12-11)

This file is written and committed before the run. It states what will be
run, what each step is expected to show, and what counts as a refusal. The
report of the run will name this file and say, step by step, where the result
matched and where it did not. This file is not edited after the run (rule 5
of `README.md`); a change of plan before the run is made in its own commit
that says what changed.

## Question

Do the seven conditions of verification without trust hold together, in one
run, on one board, on one image built only from published inputs?

| # | Condition | Shown here by |
|---|---|---|
| 1 | The state of the mechanism is measured by a root out of the deployer's reach | the agent's quote of PCR 0 to 12, PCR 0 to 9 against the published-input reference |
| 2 | Signed with a key that cannot be extracted or used outside the measured state | the quote's signature under the registered AK of `TACTIQ-BENCH-001` |
| 3 | The answer is bound to a number the verifier chose | `tactiq-agent attest --nonce`, checked with that nonce and refused with another |
| 4 | Checked offline with the verifier's own implementation of a published description | the checks run on a PC, with tools built there from published source, two implementations |
| 5 | Only a refusal by the mechanism counts, including a verifiable stop | a stop receipt (TQSR) checked off the device against a nonce chosen off the device |
| 6 | The mechanism is on the only path, and that shows in the measurement of the configuration | PCR 1 (dm-verity root hash over the root file system, gateway policy and stop service included) and PCR 10 to 12 replayed from the IMA list of the same boot |
| 7 | The reference is reproducible | the reference was built from published inputs on two hosts that gave the same bytes (`host-independence-20261211.md`) |

Condition 1 is shown in its first position only: against a deployer without
physical access to the board. The board's first boot stage is not
authenticated (no key fused in the SoC), and the board's discrete TPM can be
reset by its owner; this run does not address the owner of the board.

## What exists before this run

- tactiq-os `main` at `671fe9d`. Image `tactiq-image-dev`, built in
  `/home/andrew/pub-build` from published inputs only, stamp
  `20261211145746`: boot partition sha256
  `850adea8c8de972380908cd5e2e83841042c7fb5ec016a79bd1b14b2343c2fd0`, rootfs
  with hash tree sha256
  `148c6e3d61ba8f9c176d97e8b3bb24be387e4b1f12295d7d75b58f69a0570d63`.
- Written to slot B of the board on 2026-12-11 and read back with these sums.
  Before this file was written the board was cold-started from slot B once and
  `tpm2_pcrread` matched `pcr-ref-pub-20261211.json` (PCR 0 to 9, slot B) in
  full; that check is repeated as step 1 below.
- Reference: `pcr-ref-pub-20261211.json`, from `mk-pcr-reference.py
  --require-key dev-fit` on that build's `fitImage`, `u-boot.itb`
  (`f7e0a56d...`) and `idbloader.img` (`cd6c6984...`). The same values as
  `host-independence-20261211.md` gives for both hosts.
- Agent and stop service from tactiq-attest `868f6a1e` (the `SRCREV` of
  `tactiq-agent` and `tactiq-stop`). The AK is the registered one: `ak.pub`
  sha256 `7305eb2f...04bd`, TPM name `000b35c0...0a0a`, as in
  `stop-interval-board-20261104/` and `tryout-board-20261207/`.

## Tools on the PC

Built on the PC from the published repository, not taken from the board:

- `tactiq-envelope-verify` and `tactiq-stop-verify` from tactiq-attest
  `868f6a1e` (`tools/envelope-verify`, `tools/stop-verify`);
- `scripts/appraise-layers.py` from tactiq-os `671fe9d`, with the PC's
  `tpm2_checkquote`.

Nonces are drawn on the PC: `N1` and `N2` for the agent
(`openssl rand -hex 32`), `S1` for the stop (`tactiq-stop-verify nonce`),
written to `n1.txt`, `n2.txt`, `s1.txt` before step 2. `N2` is never given to
the board.

## Steps on the board

All in the console as root. Output files go to `/data/tactiq/run-20261211`.
The full console session is kept as `board-session.log`.

1. Cold start (power removed). Record `id -Z`, the state block of
   `RUNBOOK_flash` section 7, `journalctl -b --no-pager | grep -c
   'avc:.*denied'`, and `tpm2_pcrread sha256:0,...,12`. Compare PCR 0 to 9
   with every reference on the PC (`~/bin/pcr-match`).
2. `systemctl stop tactiq-agent` (so that the service and the one-shot do not
   draw counter values at the same time). Then
   `TPM2TOOLS_TCTI=device:/dev/tpmrm0 TACTIQ_PCR_SPEC=sha256:0,1,2,3,4,5,6,7,8,9,10,11,12 TACTIQ_OUT_DIR=/data/tactiq/run-20261211 TACTIQ_WORK_DIR=/run/tq-run-20261211 /opt/tactiq/bin/tactiq-agent attest --nonce <N1>`.
   The agent reads the IMA list from securityfs and saves it beside the
   envelope. Then copy `/sys/kernel/security/tpm0/binary_bios_measurements`
   to `boot.bios.log` in the same directory, and `systemctl start
   tactiq-agent`. The one-shot runs as root from the console, not in the
   service's domain; the envelope format, the AK and the counter are the
   service's.
3. `tactiq-stop trip` (if the stop is already in force it is recorded as
   such, not treated as a failure), then
   `tactiq-stop status <S1> > /data/tactiq/run-20261211/s1.tqsr`. The stop is
   left in force; releasing it is not part of this run.
4. Copy `/data/tactiq/keys/ak.pub`, `/data/tactiq/keys/device_id` and
   `/etc/tactiq-release` into the run directory. `poweroff`.
5. Next boot with a USB drive inserted while powered off: copy the run
   directory to the drive. Nothing else is done in that boot.

## Checks on the PC, with the expected answer

| # | Check | Expected | Refusal |
|---|---|---|---|
| 1 | `pcr-match` on the PCR read in step 1 | `pcr-ref-pub-20261211.json` matches in full, slot B | any other line |
| 1, 2, 3, 6 | `tactiq-envelope-verify check <stem> --ak ak.pub --device TACTIQ-BENCH-001 --pcr-ref pcr-ref-pub-20261211.json --slot B --nonce <N1> --ima-log <ima list>` | `VERDICT ACCEPT`, exit 0; PCR 10 to 12 taken from the IMA list, the last covered entry named | anything else |
| 3 | same, with `--nonce <N2>` | refused, another challenge | accepted |
| 3 | same, without `--nonce` | refused, asks for `--nonce` | accepted |
| 2 | same as the main check, with one byte of a copy of `.sig` changed | refused | accepted |
| 6 | same as the main check, with the IMA list cut to its first 10 entries | refused: no prefix of the list gives the quoted digest | accepted |
| 2 | TPM name of `ak.pub` | `000b35c0...0a0a`, the registered name | another name |
| 1, 4, 6 | `appraise-layers.py --ak ak.pub --attest <stem>.attest --sig <stem>.sig --qualifying-sha256-of <stem>.msg --bundle <stem>.bundle --nonce <N1> --bios-log boot.bios.log --ima-log <ima list> --require pcr:0,pcr:1,pcr:2,pcr:3,pcr:4,pcr:5,pcr:6,pcr:7,pcr:8,pcr:9,pcr:10,pcr:11,pcr:12` | exit 0; PCR 0 to 9 by the boot log, 10 to 12 by the IMA list | exit 1 or 2 |
| 5 | `tactiq-stop-verify check s1.tqsr --ak ak.pub --device TACTIQ-BENCH-001 --pcr-ref pcr-ref-pub-20261211.json --slot B --nonce <S1>` | `VERDICT STOPPED`, exit 0, odd counter | anything else |
| 5 | same, with a fresh `tactiq-stop-verify nonce` | refused, another challenge | accepted |
| 5 | same, with `--slot A` | refused, not the reference build's | accepted |
| 7 | the reference against `host-independence-20261211.md` | PCR 0 to 9 as recorded there for both hosts | another value |
| | `journalctl` denial count in step 1 | `0` | more than 0 is recorded, and the report says which domain |

A result that differs from this table is recorded as it is, with the output,
and the run is not repeated until it is explained.

## What this run does not show

- Condition 1 against the owner of the board (discrete TPM on an external bus,
  unauthenticated first boot stage).
- Condition 6 as a proof that no path around the mechanism exists. The run
  shows that the configuration that ran (root file system under dm-verity,
  executables and data reads in the IMA list) is the one measured and
  quoted; whether that configuration leaves a path around the gateway is a
  question about the configuration itself (`tryout-board-20261207.md` tests it
  for the agent's domain).
- A third party. The verifier here is the authors, on their PC, with tools
  built from published source.
- The release image. This is the development image.
