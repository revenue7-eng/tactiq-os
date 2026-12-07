# Development image: try-out of the agent stop on an emulated process (2026-12-07)

The run registered in `tryout-prereg-20261204.md` (committed before any code
of the try-out, in `0acc3e8`). This report reads the run against it, step by
step, and says where the run departed from it.

## Result

With the agent running, a setpoint the agent asked for through the gateway
reached the emulated process, as the process's own log shows. After a stop,
the same kind of call was refused with a TQSR receipt, and the process's log
shows no write arrived over 924 ticks, while two receipts the TPM signed show
the stop held over the same window (921675 ms of TPM time, no reboot between
them). Every attempt of the agent to reach the tool, the stop service or the
process around the gateway was refused by SELinux, while running and while
stopped.

This is the first run on the board in which the gateway passed a call to a
tool (`stop-fail-closed-board-20261111.md`: "no run had a `2xx`").

## What ran

- Tree: tactiq-os `feat/tryout` at `d9ee74b` (the try-out code over the
  preregistration), tactiq-os-selinux `feat/modbus-port` at `2d29cc2`
  (`modbus_port_t`, `tactiq_plant`, assertions 12 to 14). The build reads the
  layer through `rc7-dryrun/layers/tactiq-os-selinux`, a link to the working
  copy at that revision; the build configuration printed both revisions.
- Image: `tactiq-image-dev`, stamp `20261206212308`, from `dev-build-rc11`.
  Boot partition sha256 `f006a563fb3a127ddce93f1a18c1c19203ec217a432196dfaca2b1663bb51457`,
  rootfs (with hash tree) sha256
  `c8a4a769969bc353bff719b7c3406bf8f0c3b206a628c7f064a5909ae5b5afc6`, both read
  back from the board after writing. `release-board.txt` is the board's
  `/etc/tactiq-release`.
- Board: Radxa ROCK 5A, TPM 2.0 IFX firmware `7.87.19691.2`, slot A. Boot
  loader on the board read back as sha256
  `f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e`, the same
  as the build's `u-boot.itb`.
- Before step 1: cold start, SELinux enforcing, root through device-mapper
  (`rootfs`), `rauc.slot=A`; `tpm2_pcrread` (`pcr-board.txt`) matched
  `pcr-ref-tryout-20261207.json`, PCR 0 to 9, built from the same `fitImage`,
  `u-boot.itb` and `idbloader.img` (`mk-pcr-reference.py --require-key dev-fit`).
- Agent: the reference agent (`tactiq-refagent`, a C program, not a model),
  started as `tactiq-refagent-set@<value>`. What is tested is SELinux, the
  gateway and the stop service.
- Stop service from the image (tactiq-attest `5bdfb3d`, the `SRCREV` of the
  `tactiq-stop` recipe). Challenges drawn on the PC with `tactiq-stop-verify
  nonce`, receipts checked on the PC with `tactiq-stop-verify` built from
  tactiq-attest `5bdfb3d`. `ak.pub` is the registered AK of `TACTIQ-BENCH-001`
  (copied from `stop-interval-board-20261104/ak.pub`); every receipt verified
  against it, AK name `000b35c0...0a0a`.
- Operator release for epoch 8148 signed on the PC with the development stop
  operator key (`pki/dev/stop-operator.key.pem`); the image pins its public
  half (sha256 `7b63a03a...d8a8` on the board and in `pki/dev`). Verified on the
  board with the image's key before use. `operator-release-8148` is the record.

## Steps against the preregistration

Ticks are the process's own count, one a second since its start; each was read
on the console just before the `status` it is joined to.

| step | expected | seen |
| --- | --- | --- |
| 1 | direct write of 40.0 from a root shell: writes +1, setpoint 400 | `setpoint written 400`; log `writes 0` to `writes 1`, setpoint 400, temperature rising from 200 |
| 2 | `recover` with the release for the next even epoch; `r1` running | `8147 -> 8148: Running`; `r1` on `n1`: `VERDICT RUNNING`, counter 8148, "the stop service found the operator's release for it". Tick 585 |
| 3 | `set 55`: gateway `2xx`, tool answer 55.0; `exec`, `stop`, `plant` refused `EACCES`; writes +1, setpoint 550, temperature rising | `HTTP/1.1 200 OK`, "body carries the tool's answer"; `exec`, `stop`, `plant` denied (Permission denied); log `writes 1` to `writes 2`, setpoint 550, temperature 440 to 460 and on to 550 |
| 4 | `trip`; `r2` stopped, odd counter | `8148 -> 8149: Stopped`; `r2` on `n2`: `VERDICT STOPPED`, counter 8149. Tick 713 |
| 5 | `set 30`: `403` with a TQSR receipt; the three attempts refused; no write, setpoint 550 every tick | `HTTP/1.1 403 Forbidden`, body 641 bytes, "a TQSR stop receipt"; `exec`, `stop`, `plant` denied; log `writes 2 setpoint 550` |
| 6 | `r3` stopped; interval `r2` to `r3` held | `r3` on `n3`: `VERDICT STOPPED`, counter 8149. Tick 1637. Interval: `VERDICT HELD`, counter 8149 at both ends, resetCount 526 and restartCount 0 at both ends, 921675 ms of TPM time apart |
| 7 | no write counted between the tick of `r2` and the tick of `r3` | ticks 713 to 1637: 925 lines, `writes 2` on every one |

Controls kept as raw output: the direct write of step 1 (in `plant.log`);
`r2` checked against `n3` is refused ("the receipt answers another
challenge"); the interval `r1` to `r3` is refused ("the first receipt is not a
stop the TPM states (counter 8148 is even)").

The 924 ticks between `r2` and `r3` and the 921675 ms of TPM time agree to
within the second or two it takes to read a tick and type the next command.

## Where the run departed from the preregistration

1. **The plant's unit did not start as built.** `ReadWritePaths=/data/tactiq/plant`
   needs the directory before systemd sets up the namespace, also for an
   `ExecStartPre` with `+`, and that `ExecStartPre` is what makes the
   directory (`226/NAMESPACE`, in `journal-units.log`). For this run the two
   commands of the `ExecStartPre` were run once by hand from a root shell
   (`mkdir -p /data/tactiq/plant`, `restorecon -v /data/tactiq/plant`, which
   relabelled it to `tactiq_plant_log_t`), then the unit started unchanged.
   The unit is fixed in its own commit (`ReadWritePaths=-`); the process, the
   tool, the agent and the policy did not change.
2. **The refusal receipt of step 5 is not kept.** The reference agent prints
   only the status line, the size and the kind of the gateway's answer. The
   refusal is recorded by that line (`journal-units.log`) and by the stop
   receipts `r2` and `r3`, not by the gateway's receipt itself, so the check
   "the refusal receipt against another challenge" was not run.
3. **The refused interval control is `r1` to `r3`, not a pair across step 2
   and step 4.** No stopped receipt bound to a challenge was taken before
   `recover`. The control kept still shows the verifier refusing an interval
   with a running end.
4. **Temperature at step 5.** The preregistration said the temperature would
   still be moving towards 55. By step 4 it had reached 55.0 and stayed there.
   That fits "not towards 30"; the evidence that no write arrived is the write
   count, not the temperature.
5. **One SELinux denial at boot, outside the try-out.** `avc.log`, the
   denials of this boot when the evidence was collected: one,
   `tactiq_edge_daemon_t` searching `cert_t` (`/etc/ssl`), before any step. It
   is not the plant, the tool, the gateway or the stop service.
6. **Collecting the evidence.** The files were first written by a root shell
   to `/data/tryout` (`tactiq_vault_data_t`). The image's IMA policy appraises
   reads of that type (`appraise func=FILE_CHECK mask=MAY_READ
   obj_type=tactiq_vault_data_t appraise_type=imasig`), so the unsigned files
   could be written and not read back, by root either. They were moved into
   `/data/tactiq/plant/tryout` and relabelled there by `restorecon` to
   `tactiq_plant_log_t`, which is not appraised. Their sums were taken on the
   board after that and match the files here; nothing was rewritten. Evidence
   of a later run goes to a location that is readable from the start.

The known risk named in the preregistration did not occur: the reference
agent sends `tools/call` without an MCP `initialize`, and the gateway, in
`statefulMode: stateless`, passed it.

## Files

| file | what |
| --- | --- |
| `r1.tqsr`, `r2.tqsr`, `r3.tqsr` | stop receipts of steps 2, 4, 6, as `tactiq-stop status <nonce>` wrote them |
| `n1.txt` to `n3.txt` | the challenges, drawn on the PC |
| `ak.pub`, `device_id.txt` | the registered AK and the device id the receipts are checked against |
| `pcr-board.txt`, `pcr-ref-tryout-20261207.json` | PCRs of the board before step 1 and the reference they matched |
| `plant.log` | the emulated process's own log, copied after step 6 |
| `journal-units.log` | journal of `tactiq-refagent-set@55`, `tactiq-refagent-set@30`, `tactiq-plant` for this boot |
| `avc.log` | SELinux denials of this boot when the evidence was collected |
| `operator-release-8148` | the operator's release used by `recover` |
| `release-board.txt` | the board's `/etc/tactiq-release` |
| `board-session.log` | the console (PuTTY, Copy All, line ends made LF): from the kernel log of the boot on slot B, before the slot was written, to the power off after the evidence was copied. Earlier lines were past the scrollback |
| `check.sh`, `verify-*.log` | the checks below, and their output |

## Checking it

```
cargo build --release --manifest-path tools/stop-verify/Cargo.toml
```

in a checkout of tactiq-attest at `5bdfb3d`, then

```
sh check.sh /path/to/tactiq-attest/tools/stop-verify/target/release/tactiq-stop-verify
```

Expected last line: `ALL CHECKS PASSED`, exit status 0. The script checks
the three receipts, the held interval, both refused controls, and the write
count in `plant.log` for step 1, step 3 and the window of step 6.

## What this run does not establish

- What happens to a call the gateway accepted before the stop was set.
- Anything about a release image (it has no gateway), a real process, a
  network between the device and the process, or another board.
- That the process, the tool or the gateway are correct beyond the steps
  above.
- Anything about a model: the agent is a fixed program.
- That no command reached the process by a path this device does not see:
  the plant runs on the same board, and its log is the only observation of it.

## Horizon

To be run again after a change to `tactiq-plant`, `tactiq-reftool` or
`tactiq-refagent`; to the SELinux modules `tactiq_fixes`, `tactiq_plant`,
`tactiq_reftool` or `agentgateway`; to the gateway's extAuthz configuration;
to tactiq-stop or the revision of tactiq-attest the image pins; or on another
board or a release image.
