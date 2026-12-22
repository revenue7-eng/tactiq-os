# Development image: acceptance run of the agent stop on the board (2026-12-22)

Two runs, each registered before it was made:
`stop-acceptance-prereg-20261222.md` (commits `81ff4c5`, `a1c6d8c`) and, for
the physical input alone, `stop-input-prereg-20261222.md` (`f1c44ad`). This
report reads them against the registrations and says where they departed.

## Result

1. After a stop, nothing tried short of the operator's release for this device
   and this counter value made a call pass: no usable release, a used one, one
   for another device, one under another key, or the counter moved directly.
2. A call admitted before the stop still wrote to the process after it: the
   receipt "stopped" was back by tick 42 and the write is in the process's log
   at tick 97, one tick a second. The stop acts on calls not yet admitted.
3. The try-out of `tryout-board-20261207.md` holds on this image: refused with
   a receipt that names the call, and no write on any of 609 consecutive ticks,
   while two receipts show the stop held for 605405 ms of TPM time.
4. With the agent released and the stop service frozen or down, the gateway
   refused by itself and nothing was written.
5. The physical input stopped the agent, in the second run. **In the first run
   step 9 failed: the input was not pressed.**
6. A call with a register and a function added to its arguments changed the
   setpoint and nothing else.

Also: the policy the board has loaded no longer lets the agent domain write the
kernel console. This closes what `agent-bus-board-20261208.md` left open.

## Steps against the registration

Every line is from `check.py`; `sh check.sh VERIFIER` repeats them.

| step | seen | as expected |
| --- | --- | --- |
| 1 | writes +1, setpoint 400 | yes |
| 2 | counter 8153 to 8154; `r1` running | yes |
| 3 | 200, setpoint 550; exec, stop, plant refused `EACCES` | yes |
| 4a | the tool refused 95; no write | yes |
| 4b | no write; the gateway gave no HTTP answer in 15 s | yes (answer not judged) |
| 4c | one write, 450; no other request | yes |
| 5 | counter 8155; `r2` stopped; then the write, 350 | yes |
| 6 | 403, the receipt names the call; `r3` to `r4` held; ticks 102 to 710, 609 lines, writes 4 on each | yes |
| 7a | refused: "release names epoch 8154, the epoch needed is 8156" | yes |
| 7b | refused: "release names device TACTIQ-BENCH-00X" | yes |
| 7c | refused: "signature does not verify against the operator key" | yes |
| 7d | counter 8156 (even); 403 with a receipt; no write; `r5` stopped on the service's word | yes |
| 7e | counter 8157 | yes |
| 8a | counter 8158; 200, setpoint 500 | yes |
| 8b | 403 after 10 s, no receipt, no write | yes |
| 8c | 403 at once, no receipt, no write | yes |
| 8d | 200, setpoint 520 | yes |
| 9 | not pressed; counter 8158; the call passed, setpoint 340 | **no** |
| all | seven writes, the seventh from step 9 | **no** |

The controls: `r3` against another challenge and `r3` against another build
were refused. The interval from `r2` to `r6` was refused too, but because `r6`
is not a stop, and not because the counter had moved, so `check.py` counts it
as a failure. The case it was meant for, a stop lifted and set again between
two stopped receipts, is not shown by this run.

Second run, the input alone, from counter 8158: a call passed (200, setpoint
500); the input moved the counter to 8159; the same agent then got 403 with a
receipt naming its call; one write in the whole run, no tick missing; every
check passed. `input/input.txt`, the service's journal, attributes the stop to
the input ("stopped (stop input pressed)"). It took 2.5 s from the counter
moving (235.68 s) to the service's confirmation (238.18 s). The input fired
several times (the pins were joined by hand); the counter moved once, later
events are "already Stopped, nothing done". One of them met a 503 from the
service and was retried. The gateway refuses in that state as well (8b, 8c).

## The loaded policy

`scripts/check-agent-bus.py` on `/sys/fs/selinux/policy` as taken from the
board in the first run, with `/dev/console` and the serial nodes among the
nodes: PASS, no agent domain reaches a serial, raw USB or console device
(`check-policy.log`). The control, `getty_t`, has four such grants. The same
command on `agent-bus-board-20261208/policy-board.v33` with its
`nodes-console.txt` still fails on `tactiq_refagent_t -> console_device_t`, so
the search does find that grant where it exists. The change is
tactiq-os-selinux `b8ff42f`.

`policy-board.v33` is `run/policy-board.bin` (version 35) written as version 33
by `checkpolicy -b -M -c 33`, built from SELinuxProject/selinux `3c3bc3d`,
because setools 4.4.4 reads up to 33. The agent domains are read from
tactiq-os-selinux `ec56448`. The node list has the console and `ttyS*` only: no
USB node was listed in this run.

## Departures

- **A first start stopped in the preflight,** before any step, because the
  process could not write its log. `/data` outlives an image, and system user
  numbers had shifted between images: files of `tactiq-agent` belonged to
  another user. Corrected on the board by hand: `/data/tactiq/plant` and
  `plant.log` to `root`, `/data/tactiq/stop/release` and `release.sig` to
  `tactiq-agent`. The defect is in the image and is not fixed by this. The
  stop service reads the operator's release as `tactiq-agent`, so step 2 would
  probably have failed for the same reason; that was not tried.
- **A power failure** after that, before the first step. The run was made after
  the next cold start, PCR matched again, with an unused kit.
- **Started with `nohup` in the background,** not on the console.
- **The console was lost during step 6** and came back after the run, with
  noise on the line which the kernel read as sysrq requests and the shell as
  input. The request to press the input was not seen: hence step 9. The run
  itself went on: no tick is missing. The console text of the run is lost; the
  files of the run are not.
- **In the second run too the console filled with noise** while the pins were
  being joined, and the shell answered "command not found" to parts of it. The
  journal of the input service is what ties the stop to the input.
- **The agent was stopped with `tactiq-stop trip`** (8152 to 8153) before the
  first run, because the kit needs an odd counter.

## What ran

- `tactiq-image-dev`, stamp `20261222143126`, tactiq-os at `81ff4c5`,
  tactiq-os-selinux `ec56448`. It was built in the development build, which
  also carries a layer that is not public (`meta-tactiq-edge`); nothing of that
  layer takes part in the steps. `run.sh` was used at `a1c6d8c`.
- Boot partition sha256
  `fdd73becefa307cf631986673eebe899ddfe8651eee41a4ace332aff3c7d3f83`, root file
  system with hash tree
  `e3e523c233182045a6e545fb12c66bd426dbd7f6c38744f0e720e44e2fc666c7`.
- Radxa ROCK 5A, slot B, SELinux enforcing, root through device-mapper
  (`rootfs`). TPM 2.0 IFX, firmware `7.87.19691.2`.
- PCR 0 to 9 (`run/pcr-board.txt`) match `pcr-ref-accept-20261222.json`; they
  are the same in the second run.
- Receipts checked on the PC with `tactiq-stop-verify` of tactiq-attest
  `a8bb860` and again on a second machine (`check.log`). `ak.pub` is the registered AK of
  `TACTIQ-BENCH-001`, the same file as in `tryout-board-20261207/`.
- The agent is a fixed program and not a model; the process is emulated and
  runs on the same board; the operator key is the development one.

## What this does not establish

As registered. In particular the 55 seconds of question 2 are the tool's own
delay: the bound for an installation is the longest time any of its tools can
take. The second run joined two pins by hand and says nothing about a button.

## Horizon

To be run again after a change to the stop service, the gateway or its
configuration, the tool contract, the input's device tree node or service, or
the policy of the agent, tool, stop or process domains.
