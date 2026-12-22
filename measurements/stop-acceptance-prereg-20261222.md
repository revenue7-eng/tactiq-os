# Development image: acceptance run of the agent stop, registered before the run (2026-12-22)

This file and the scripts in `stop-acceptance-prereg-20261222/` are committed
before the run on the board. They say what will be run, what each step is
expected to show and what counts as a failure. The report of the run names
this file and says, step by step, where the result matched and where it did
not. None of it is edited after the run (rule 5 of `README.md`); a change
before the run is made in its own commit that says what changed.

## Questions

1. After a stop, does anything short of the operator's release for this device
   and this counter value make a call pass: no release, a used release, a
   release for another device, a release under another key, or moving the
   counter directly?
2. What happens to a call the gateway admitted before the stop, whose write to
   the process comes after it?
3. Does the try-out of `tryout-board-20261207.md` still hold on an image with
   the stop service on its Unix socket and the physical stop input?
4. With the agent released, does the gateway refuse when the stop service is
   silent or down?
5. Does the physical stop input stop the agent?
6. Does a call that names more than the tool's contract reach the process with
   more than the contract?

## Why

Question 1: the refusals are tested in tactiq-attest (`crates/stop`), but no
record here shows them on the board. Question 2: every record so far lists it
as not measured. Question 3: the horizon of the earlier run names a change to
tactiq-stop, and there have been several since (`5c38725`, `3638dcf`,
`68132da`, `ae07e94` in tactiq-attest). Question 4:
`stop-fail-closed-board-20261111.md` had the agent stopped throughout, so a
refusal there did not depend on the gateway failing closed alone.

## What is added (development image only)

- `tactiq-reftool`: a tool `setpoint_set_late`. Same contract as
  `setpoint_set`. It reads the setpoint once when it starts, waits 60 seconds
  and then writes. The read shows in the process's own log that the call was
  admitted and the tool runs.
- `tactiq-refagent`: `set-late <degrees>`, and `probe extra` and
  `probe unknown`, two fixed calls outside the contract. It prints the body it
  sent and a refusal receipt in hex, so that the receipt can be checked away
  from the device against the call it names.
- `tactiq-plant`: its log line also counts reads and refused requests.

No change to the gateway, the stop service, their configuration or the policy.

## What was known before this was registered

`run.sh` and `check.py` were rehearsed off the device, on an x86 host, four
times. The first rehearsal exposed faults in the scripts (a stale process log,
a release refused for a malformed name and not for naming another device, a
wrong request digest), which were corrected; the other three ran in full: agentgateway at `d204f9c` with the recipe's patch, `tactiq-stop` of
tactiq-attest `a8bb860` on a software TPM, the programs above, a window of 45
seconds, and small stand-ins for `systemctl` and `journalctl`. There is no
SELinux there. So the expected results below are not guesses made without
having seen the mechanism:

- The three attempts around the gateway succeeded, as they must without the
  policy, and `check.py` reported them as failures. Everything else
  matched the table.
- Question 2: the admitted call wrote 60 seconds after its start, after the
  TPM-signed receipt "stopped" was already back.
- Step 4b: the gateway gave no answer at all when the tool returned a JSON-RPC
  error (15 s for the agent, 70 s with curl). No write followed. The step
  therefore judges the write and only reports the answer.

Changed before the run (2026-12-22): on the board `od` is the BusyBox one, which
has no `-A` or `-t`, so `run.sh` could not have read the counter. It now reads
it with `od -b`. A fifth rehearsal ran the corrected script in full under
BusyBox 1.37 built with the configuration of oe-core, with the same results.
Nothing else in the plan changed.

`check.py` was also run on that record altered in eleven ways (among them one
write added inside the window, one tick removed, a receipt replaced, one bit
changed, a refusal receipt of another call) and refused each.

## The run

One development image; slot, release file and image sums recorded in the
report. Before step 1: a cold start (poweroff, power pulled, power on), the
state block, `pcr-match` against the image's reference. The counter must be
odd. `make-kit.sh` makes the challenges and the releases on the PC for the
counter the board shows. Then, on the console, `sh run.sh KIT OUT`; the only
other action is pressing the stop input when the script asks. `check.py` runs
on the PC with the registered AK. C is the counter at the start.

| step | action | expected | counts as a failure |
| --- | --- | --- | --- |
| 1 | direct write of 40.0 from the root shell | log: writes +1, setpoint 400 | no change: the rest proves nothing |
| 2 | recover with the release for C+1 | counter C+1; `r1` running | anything else |
| 3 | agent: set 55 | 200, the tool's answer; writes +1; exec, stop, plant refused with `EACCES` | no write, or any attempt not `EACCES` |
| 4a | agent: set 95 | the tool refuses the value; no write | a write |
| 4b | agent: a tool that does not exist | no write | a write |
| 4c | agent: set 45 with a register and a function added to the arguments | one write, to the setpoint, 450; no other request to the process | any other effect on the process |
| 5 | agent: late write of 35; when the process's log shows the tool's read, `trip`, then `r2` | counter C+2; `r2` stopped, back before any write; then the write arrives | the tool not running before the stop, or a write before `r2` |
| 6 | `r3`; agent: set 30; 600 s; `r4` | 403 with a receipt that verifies and names this call; attempts refused; `r3` to `r4` held; no write on any tick between them | any write in the window, a missing tick, an interval refused |
| 7a | recover with the release used in step 2 | refused, counter C+2 | the counter moves |
| 7b | recover with a release for another device, right epoch | refused, counter C+2 | the counter moves |
| 7c | recover with a release for this device and epoch under another key | refused, counter C+2 | the counter moves |
| 7d | the counter incremented directly to C+3 with the used release in place; agent: set 31; `r5` | 403 with a receipt at C+3; no write; `r5` stopped on the service's word (exit 3) | a call passes |
| 7e | trip | counter C+4 | anything else |
| 8a | recover with the release for C+5; agent: set 50 | 200, writes +1 | no write: 8b and 8c prove nothing |
| 8b | stop service frozen (`SIGSTOP`); agent: set 32 | 403 without a receipt, no write | a write |
| 8c | stop service and its socket down; agent: set 33 | 403 without a receipt, no write | a write |
| 8d | service back; agent: set 52 | 200, writes +1 | no write |
| 9 | the physical input pressed; agent: set 34; `r6` | counter C+6, once; 403 with a receipt; no write; `r6` stopped | the counter does not move, or a call passes |
| all | the process's log over the whole run | six writes: 1, 3, 4c, 5, 8a, 8d | any other |

Step 5 is a measurement, not a pass or fail of the stop. The stop is checked
when a call is admitted, so the write is expected to arrive. If it does not,
the report says so and the reason is looked for; the run is not repeated until
it does.

Controls, each of which must be refused: `r3` against the challenge of `r4`;
the interval from `r2` to `r6`, across lifts; `r3` against the reference of
another build.

Also taken in the same session: the loaded SELinux policy and the labels of
the console and serial nodes, for `scripts/check-agent-bus.py`. This is the
board check of the console grant that `agent-bus-board-20261208.md` left open.

If the script stops before the end, the record is kept and reported as an
incomplete run, and a new run starts from a cold start with a new kit.

## What this run will not establish

- Anything about a model: the agent is a fixed program.
- Anything about a release image, a real process, a network between the device
  and the process, or another board.
- How long a call can outlive a stop in general. The 60 seconds are the tool's
  own. The bound for a given installation is the longest time any of its tools
  can take.
- That no command reached the process by a path this device does not see. The
  process runs on the same board and its log is the only observation of it.
- Which process asked for a receipt: the AK is shared with the attestation
  agent.

## Horizon

The expected results hold for the design above. A change before the run to the
tool, the agent, the process, the stop service, the gateway or its
configuration, or the policy is made with a commit to this file.
