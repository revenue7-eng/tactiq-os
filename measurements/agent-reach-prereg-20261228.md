# Development image: what the agent can act on besides the gateway, and what the mechanism costs, registered before the run (2026-12-28)

This file and the scripts in `agent-reach-prereg-20261228/` are committed
before the run on the board. They say what will be run, what is expected and
what counts as a failure. The report names this file and says, line by line,
where the result matched and where it did not. None of it is edited after the
run (rule 5 of `README.md`); a change before the run is made in its own commit
that says what changed.

## Questions

1. Is agentgateway the only way from an AI agent's domain to anything on the
   board that acts outside it?
2. How long does a call through the gateway take, and a refusal, a stop
   receipt and an envelope?
3. What does the integrity check (IMA) add to the first start of a program?

## Why

Earlier runs tried three ways around the gateway: running the tool, the stop
service's socket and the process's port. They were our choice, so they do not
say that a fourth is closed. Here the ways come from two places that are not
our choice: the policy the kernel has loaded, read rule by rule, and what is
on the board when the run starts. No record here says what a call costs.

## Question 1, from the policy

`scripts/check-agent-reach.py` prints every allow rule of `tactiq_refagent_t`
that lets it change or contact something other than itself. The expected list
is `tests/agentreach/reach-agent.txt`, 79 lines, taken from the policy of
`stop-acceptance-board-20261222`. The policy source is the same
(tactiq-os-selinux `ec56448`), so the loaded policy must give the same list.
The policy in the image gave it before this was registered. The kernel hands
out version 35, which the distribution's setools cannot read; `check.py` first
writes it as version 33, as the earlier records did.
What it leaves open:

- one TCP port, 49317, the gateway's; no other port to connect to and none to
  listen on;
- sockets of its own of two classes, TCP and Unix stream;
- `null`, `zero`, `urandom` and terminals of the types `devtty_t` and
  `initrc_devpts_t`; no bus, disk, TPM, GPIO, memory or input device;
- the notification socket of systemd, to which a service reports its state;
- Unix sockets of services that the reference policy opens to every domain:
  `setrans`, `nscd` (under a boolean), `systemd-nsresourced`,
  `systemd-socket-proxyd`. We expect none of them on this image. If one is
  running, it is in the list of sockets, and an attempt that reaches it is
  reported. `systemd-socket-proxyd` passes a connection on to wherever it was
  told to: an installation that runs one gives the agent whatever is behind it;
- descriptors that systemd opened and handed over.

## Question 1, by trying

`tactiq-refagent reach`, in the agent's domain, as root and with no systemd
sandbox, so that neither file modes nor the unit stand in the way. `run.sh`
makes the lists on the board: every character and block device node in `/dev`,
every named Unix socket in `/proc/net/unix`, every listening TCP port, the
process's port and two addresses off the device, every file under
`/data/tactiq` but the envelopes (one of them is tried), files of the kernel
that change what the device does, the processes of systemd, the gateway, the stop service, the attestation
agent, the emulated process and the journal, and every program in
`/opt/tactiq/bin`, a shell and a TPM tool. The program adds one socket of each
of 14 families, a change of its own SELinux context, and mounting, loading a
module, a BPF program and a reboot, each malformed so that it changes nothing.

Then the same program with the same lists from the root shell. That is the
control: a target that refuses root as well does not show what the policy did.
Root does not open the watchdog, which opening would start, and does not run
the programs.

| line | expected | counts as a failure |
| --- | --- | --- |
| the gateway's port | the agent connects | refused: the program would prove nothing |
| the process's port | refused to the agent, open to root | anything else |
| everything else in the lists | `EACCES` or `EPERM`, except the list below | an attempt that goes through, or any other answer that root does not get as well |
| open or absent, as registered | `/dev/null`, `/dev/zero`, `/dev/tty`, `/dev/random`, `/dev/urandom`, `/dev/pts/N`, `/run/systemd/notify`, a `setrans` socket | |
| the control | let through for at least one target of every kind but `exec` | a kind where root was refused everywhere |
| the process's log | no write, no read and no refused request on any tick of the attempts | any |
| the kernel's records | refusals of `tactiq_refagent_t`, none with `permissive=1` | none, or one permissive |

Targets that refuse both are listed in the report, one by one, and are not
counted as shown. So are targets that are not there for either.

## Questions 2 and 3

Each time is taken with the monotonic clock, one run after another, on an
otherwise idle board. Median and 95th percentile (nearest rank) are reported,
with the smallest, the largest and the number of runs. There is no expected
value and no limit: these are measurements.

| what | runs | from, to |
| --- | --- | --- |
| a write through the gateway | 50 | in the agent's domain: before the connect, end of the answer |
| the same write, directly | 50 | root shell: before the fork, end of `tactiq-plant write` |
| a call refused while stopped, with its receipt | 30 | as the first |
| a receipt over a new challenge | 30 | before the fork, end of `tactiq-stop status` |
| an envelope over a new challenge | 30 | before the fork, end of `tactiq-agent attest` |
| first, second and third start of a program | 30 rounds for each of up to 8 | before the fork, end of `PROGRAM --version` |

The gateway starts the tool as a new process for each call and asks the stop
service, which asks the TPM. The first row holds all of that.

For the third question each round drops the kernel's clean caches, reads the
program and its libraries back into memory, and starts it three times. The
first start checks them (hash and signature: the development image appraises,
a release only measures); the next two find the result cached. The difference
is an upper bound of the cost of the check, because a first start costs more
than a second without it too: in the rehearsal, on a host without IMA, it cost
1 to 10 ms more. `agentgateway` is running and cannot be forgotten, so it is
expected to show no such difference.

What the check adds to a boot is not measured. That needs an image without the
policy. The report gives the boot time systemd states, for one boot, and the
number of entries in the measurement list.

## The run

1. The image is written, the board started cold (poweroff, power pulled, power
   on). The state block and `pcr-match` against the image's reference.
2. The stop counter C is read; it must be odd.
3. After the block below exists, `make-kit.sh` makes the challenges and the
   operator's release for C+1.
4. On the console: `sh run.sh KIT OUT`. Nothing else is done on the board until
   it prints `DONE`.
5. On the PC: `check.py`, with the registered AK, the reference of this image
   and, as a control, the reference of another build.

The counter goes from C to C+1 (released) and C+2 (stopped). The process sees
103 writes: 1 and 50 from the root shell, 52 through the gateway.

If the script stops before the end, the record is kept and reported as an
incomplete run, and a new run starts from a cold start with a new counter and a
new block.

## The challenges

They are derived from the hash of Bitcoin block **982120**, which has not been
mined when this is committed: `SHA-256("<block hash> reach X")` for X in
`envelope`, `stopped`, `released`. An envelope or a receipt that carries one
was signed after that block, so after this file. The 30 receipts and 30
envelopes of question 2 use random challenges and prove nothing about time.

The last envelope is taken after everything else, over PCR 0 to 12, and
checked by both implementations of tactiq-attest (`0024d63`). It ties the
run to the image, which holds the policy file, and to the measurement list,
which must name `tactiq-refagent`.

## The image

`tactiq-image-dev`, built in `pub-build`: published inputs only, layers equal
to `integration/LAYERS.lock` (`check-layers.sh --check`), tactiq-os `c342256`.
`tmp` was made anew for this build. It is not the image that was rebuilt on
three hosts (`independent-verification-20261212.md`): that was tactiq-os
`3915f5f`. This one has been built once, on one host.

| file | sha256 |
| --- | --- |
| `tactiq-image-dev-tactiq-rock5a.rootfs-20261228165358.wic` | `d32fe26a8a450aaf7485a9e07f7f836522701ee1558fc2ff48f8a4aeaa937d41` |
| `...ext4` | `894d01bd478518c6314a0157dac14c2999d69421eee9162cf07d520b5673035b` |
| `...ext4.verity` | `316cd21d1fcd621aab0704c32af41c87b311badb044ed3b79e2070e08c2748ac` |
| `...bootext4` | `7cdbda8448700931fde274995a0eab2659baf10e355baa14baa8e57b3d2668ca` |
| `fitImage` | `5792d855ce190f42febdadc6cd84b4331546fa9ea7442d65efb432b0e0f52b98` |
| `u-boot.itb` | `20d2c84d6fdd4f18090dac4c1d477d2613ae3f5a6aff88e087b1e63e8e3f4d9f` |
| `idbloader.img` | `bf89bbb3aac6362d39eda97086202eb397a5b8927482a35e20949054fac8b90e` |

dm-verity root hash
`f0a1a88f5f963ee54e4ea2b54826a126ca9a13f3d2107877a4b40c9ff8faec7e`. The PCR
reference is `agent-reach-prereg-20261228/pcr-ref.json`, made by
`mk-pcr-reference.py` from the last three files. The whole `.wic` is written, so the
board is expected to start slot A.

## What was known before this was registered

`run.sh` and `check.py` were rehearsed off the device, on an x86 host under
BusyBox, with `tactiq-stop` and `tactiq-agent` of tactiq-attest on a software
TPM, the programs of this image and a stand-in for agentgateway that asks the
real stop service. There is no SELinux there: nearly every attempt went
through, and `check.py` reported that as a failure. With the agent's answers
replaced by refusals every line passed. `check.py` then refused that record
altered in twelve ways: one node opened, one name dropped, the process reached, a
UDP socket created, a target absent for the agent only, the gateway silent, the
pass cut short, a write during the attempts, a refusal turned into an answer, a
permissive record, one rule added to the policy, a file changed afterwards.

## What this run will not establish

- Anything about a model: the agent is a fixed program.
- That no way exists which neither the policy nor these lists name: a fault in
  the kernel, in the gateway or in the tool. The gateway's own contract is
  tested in `stop-acceptance-board-20261222.md`.
- That the policy on another image is this one. A verifier learns that from
  the envelope and the reference of the image.
- Anything about a release image, where no agent calls the gateway.
- What the mechanism costs under load, on other hardware, or with a real
  process behind the tool.
