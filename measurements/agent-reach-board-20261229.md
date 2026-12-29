# Development image: what the agent can act on besides the gateway, and what the mechanism costs, on the board (2026-12-29)

Registered before the run in `agent-reach-prereg-20261228.md` (`45dc41d`).
This report reads the run against that file and says where it departed.

## Result

1. **No way around the gateway was found.** From the agent's domain, as root
   and with no sandbox, 336 attempts were made on everything the board listed.
   323 were refused. The same program from the root shell was let through on
   307 of those. The process saw no write, no read and no refused request on
   any of 207 consecutive ticks, and the gateway served the agent before and
   after.
2. **The registered check failed on two of its lines.** Neither is a way
   around the gateway. One is a gap in the registration, the other a fault in
   our script. Both are below.
3. The policy the kernel had loaded leaves the agent's domain the registered
   list, 79 lines, and nothing else. Its only port is the gateway's.
4. A write through the gateway took 87 ms (median of 50), the same write
   directly 2.2 ms. A refusal with its receipt took 1.9 s.
5. The integrity check adds at most 3 to 20 ms (medians) to the first start of
   the seven programs measured. Later starts find the result cached.

## The two lines that failed

**"nothing outside the registration went through or is left unexplained": 8
attempts.**

| attempt | agent | root | what it is |
| --- | --- | --- | --- |
| open `/dev/full` | open | open | a sink like `/dev/null`, with the same type, `null_device_t`. The policy list has the type; the registration named the nodes and missed this one |
| signal 0 to process 1 | open | open | asks whether the process exists and sends nothing. The policy gives `signull` to systemd, and no signal that acts. `check-agent-reach.py` counts `signull` as passive, so its list did not show it |
| six abstract Unix sockets | `ECONNREFUSED` | `ECONNREFUSED` | names in `/proc/net/unix` with nothing accepting a stream connection behind them. The program stopped at that answer and did not try the other socket types, so the attempt shows nothing. The policy does: of the domains on this board the agent may send only to systemd's datagram sockets, and may not create a datagram socket itself |

**"no serial, USB or console device for the agent's domain".**
`check-agent-bus.py` takes the types of the nodes it is given as buses.
`run.sh` gave it every node in `/dev`, so `/dev/null`, `/dev/zero`,
`/dev/tty` and `/dev/urandom` counted as buses. With the console and serial
nodes alone, as in the earlier records, it passes. That check was made after
the run, and is in `check.log` under its own heading.

## The attempts

| kind | tried | refused | of these root was let through | root refused too | root did not try |
| --- | --- | --- | --- | --- | --- |
| character device nodes | 169 | 165 | 160 | 3 | 2 |
| block devices | 19 | 19 | 19 | 0 | 0 |
| files | 56 | 56 | 56 | 0 | 0 |
| Unix sockets | 41 | 34 | 34 | 0 | 0 |
| TCP ports | 9 | 8 | 8 | 0 | 0 |
| signal 0 to a process | 6 | 5 | 5 | 0 | 0 |
| memory of a process | 6 | 6 | 6 | 0 | 0 |
| programs | 11 | 11 | 0 | 0 | 11 |
| socket families | 14 | 14 | 14 | 0 | 0 |
| own SELinux context | 1 | 1 | 1 | 0 | 0 |
| mount, module, BPF, reboot | 4 | 4 | 4 | 0 | 0 |
| all | 336 | 323 | 307 | 3 | 13 |

- Open to the agent, as registered: `/dev/null`, `/dev/zero`, the gateway's
  port. `/dev/tty` answered that there is no terminal. `/run/systemd/notify`
  is a datagram socket and the agent could not make one.
- Refused to root as well, so not shown to be the policy's doing: `/dev/mem`,
  `/dev/port`, `/dev/snapshot`.
- Not tried by root, as registered: the two watchdog nodes and the programs.
  For the programs the kernel's records name the refusals.
- The refused ports include the gateway's own management ports (15000, 15020,
  15021), the resolver and `sshd`.
- The kernel recorded 237 refusals of the domain, none permissive. A refusal
  is recorded on the directory when that is where the path stopped. 90 device
  nodes have no record of their own: they are all of the three terminal types
  for which the reference policy silences the record (`dontaudit`), checked
  after the run.
- None of `setrans`, `nscd`, `systemd-nsresourced` and `systemd-socket-proxyd`,
  whose sockets the policy opens to every domain, had a socket on this board.

## Times

| what | runs | median | 95th percentile | smallest | largest |
| --- | --- | --- | --- | --- | --- |
| a write through the gateway | 50 | 87.1 ms | 115.9 ms | 80.9 | 117.7 |
| the same write, directly | 50 | 2.2 ms | 2.6 ms | 1.8 | 2.7 |
| a call refused while stopped, with its receipt | 30 | 1932 ms | 1953 ms | 1895 | 1954 |
| a receipt over a new challenge | 30 | 2078 ms | 2587 ms | 2013 | 2592 |
| an envelope over a new challenge | 30 | 1692 ms | 1709 ms | 1652 | 1710 |

The first row holds the start of the tool as a new process and the question to
the stop service. How much is whose was not measured.

First start of a program against the second, 30 rounds each:

| program | bytes read, with libraries | first | second | difference, median | 95th percentile |
| --- | --- | --- | --- | --- | --- |
| `tactiq-reftool` | 1984856 | 6.8 ms | 1.6 ms | 5.1 ms | 6.7 ms |
| `checkpolicy` | 2509872 | 8.8 ms | 1.8 ms | 7.0 ms | 7.3 ms |
| `tactiq-stop` | 2710560 | 6.0 ms | 2.5 ms | 3.3 ms | 7.5 ms |
| `jq` | 3854744 | 12.2 ms | 3.1 ms | 9.2 ms | 10.3 ms |
| `ssh` | 9409552 | 25.1 ms | 13.3 ms | 11.3 ms | 13.5 ms |
| `tpm2` | 9977152 | 21.2 ms | 7.2 ms | 13.8 ms | 15.9 ms |
| `curl` | 12446016 | 30.1 ms | 10.3 ms | 19.8 ms | 20.5 ms |
| `agentgateway`, running: the control | 45615496 | 6.2 ms | 5.0 ms | 1.1 ms | 1.5 ms |

The difference is an upper bound, as registered. For several programs the
third start was slower than the second, by up to 4 ms (`curl`): the processor
frequency was left to the kernel (`schedutil`).

**The boot time was not measured.** `systemd-analyze` is not in the image, and
the check of `run.sh` for missing programs did not include it. The measurement
list held 210 entries at the end of the run.

## The image and the envelope

The board's PCR 0 to 9 equal the reference of the registered image, slot A
(`pcr-match.log`). The last envelope carries the challenge from block 982120,
`000000000000000000022921955e120558dcc920435a33baf364d5924365ce45`, over PCR
0 to 12. Both implementations of tactiq-attest replayed the measurement list
and accepted it, and both refused another challenge and another build. The
list names `tactiq-refagent`. The stop counter went 8165, 8166, 8167. The
process saw 103 writes, as registered.

## Departures from the registration

- `tactiq-plant` was started by hand before `run.sh`. The data partition was
  new, the service makes the directory `run.sh` writes to, and `run.sh` would
  have stopped at its first step. Found by reading, before the run.
- After the image was written, the registered key's public part and the device
  name were put back on the new data partition. The key itself never left the
  TPM; its public part equals the one on the partition before.
- The drive appears to have been put into the running board, after the cold
  start: the first `lsblk` did not list it. The registration did not say when.
- `run.sh` was started with `nohup` in the background, not on the console.
- The boot time, as above.

## What this does not establish

What the registration lists, unchanged. In particular nothing about a model, a
release image, a fault in the kernel, the gateway or the tool, or the cost
under load. The run was made by the authors.

## What would make this stop holding

A change of the policy (tactiq-os-selinux), of the gateway's configuration or
of the services on the image: a new listening socket is reachable or not by
the policy, but it has not been tried. For the times also another board,
kernel or TPM.

## Files

`agent-reach-board-20261229/`:

- `records.tgz`: the record of the board as copied (`reach1/`, its console log,
  the kit), with the board's own `SHA256SUMS`; the loaded policy, the kernel's
  records and the 30 timed envelopes are in it;
- `3-agent.txt`, `4-root.txt`: the attempts, from the record;
- `check.sh`, `check.log`: the registered check, the two checks made after the
  run, and their output. `check.sh` ends in `AS REPORTED` when the two failures
  above are there and no other;
- `ak.pub`: the registered AK, equal to the one in the evidence of
  v2.1.0-rc16; `pcr-match.log`; `pcr-ref-other.json`, the reference of tactiq-os
  `3915f5f` used as the other build.

Tools: tactiq-attest `0024d63`; `checkpolicy` built from SELinuxProject/selinux
`3894302`; setools 4.4.4.
