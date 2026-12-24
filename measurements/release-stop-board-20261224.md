# Release v2.1.0-rc16 on the board: the agent stop and the verifier's challenge (2026-12-24)

The run registered in `release-stop-prereg-20261224.md` (#384, changed before
boot 1 by #385 and #386). This report reads it against the registration and
says where it departed.

## Result

On the release image, with no login and no command given to the board:

1. The physical input stops the agent. Two presses moved the TPM counter, 8160
   to 8161 and 8162 to 8163; the second is signed for the challenge of its
   boot.
2. The stop outlives a power cycle. A used release, a release with no
   signature and a release under another key did not lift it.
3. The operator's release on a flash drive lifted it, twice (8162, 8164).
4. All 100 envelopes of boots 1 to 6 are accepted with the challenge of their
   own boot, PCR 0 to 9 equal to the published reference, PCR 10 to 12
   replayed from the IMA list.

**The registered check as a whole did not pass: 4 of its 53 lines failed.** All
four are about the starts before boot 1. The board had started the release
twice more than the registration says (below). Every line about boots 1 to 6
passed.

No tool call was made. This run shows the state of the stop on a release, not
that the gateway refuses a call there; for that see
`stop-acceptance-board-20261222.md`, a development image.

## Boots 1 to 6

Challenges: from block 981433,
`000000000000000000014d87142235bdb36de81be65fe0f7600f41d8ba4ab8dc`, first seen
by us after #385 was merged. "Word" is what `tactiq-stop-verify` rests on.

| boot | drive | receipts | TPM reset | envelopes | as registered |
| --- | --- | --- | --- | --- | --- |
| 1 | challenge | 8161 stopped, TPM's word; after the press the same | 710 | 40 | yes, as changed by #386 |
| 2 | challenge, release for 8162 | 8162 running; after the press 8163 stopped, TPM's word | 713 | 14 | yes |
| 3 | challenge, the same release | 8163 stopped | 714 | 11 | yes |
| 4 | challenge, release for 8164, no signature | 8163 stopped | 715 | 16 | yes |
| 5 | challenge, release for 8164, development key | 8163 stopped | 716 | 9 | yes |
| 6 | challenge, release for 8164 | 8164 running | 717 | 10 | yes |

The press of boot 1 found the agent stopped already, by the press of the start
before it, and moved nothing, as #386 foresaw. So the press that is both a
change of state and bound to a challenge is the one of boot 2.

The service's own reasons for the three refusals, from the journal of the
board, which is not evidence:

- boot 3: "release names epoch 8162, the epoch needed is 8164"
- boot 4: "no /run/tactiq-operator/stop/release.sig on the operator media"
- boot 5: "release: signature does not verify against the operator key"

The journal holds no SELinux denial in any start of the release.

The eleven controls (another challenge, no challenge, the other slot, another
build, one bit changed, the IMA list cut, an interval across a power cycle)
were refused, ten in the registered check. The eleventh, an envelope without a
challenge, failed there because the check took its example from a start whose
IMA list is gone; it is refused, for the registered reason, in the second pass
of `check.log`.

## Departures

**Two starts the registration does not know.** The journal on the data
partition has ten starts of the release, not eight:

| start | length | in the registration |
| --- | --- | --- |
| first | about 7 s | no |
| second, TPM reset 697, no drive | about 26 min | no |
| third, reset 704, no drive | about 5 min | boot 0 |
| fourth, reset 707, no drive, input pressed | about 24 min | the start of #386 |
| fifth to tenth | 4 to 20 min | boots 1 to 6 |

The operator remembers an ordinary start before the one that stopped in the
loader, and none that was cut short. The first start is full of noise on the
serial console (197 help lines of SysRq); its end is not explained. The start
that stopped in the loader leaves nothing in the journal, since its kernel did
not run; its console is `console-loader-stop.log`.

So #385 is wrong where it says that the *first* power-on of the release
stopped in the loader: the release had started before. The two starts came
after the registration was merged and before any challenge existed. They carry
none and say nothing against boots 1 to 6. Their effect is on the check: a
third receipt without a challenge, and 53 envelopes of reset 697 whose IMA list
the agent had already dropped (it keeps eight), so that their PCR 10 to 12
cannot be replayed. The receipt of that start is accepted.

`check.log` holds both passes: everything on the partition, 4 lines failed;
and the same without the start of reset 697, all passed. The second pass was
chosen after seeing the first. `check.py` was not changed.

**TPM resets with no start of ours.** The reset count goes 697, 704, 707, 710,
713 and then by one. One of the missing ones is the stop in the loader. The
others are not explained; a power plug that makes contact more than once would
do it. From boot 2 on there are none.

**The console** was lost and reopened during the run, and carried noise. The
kernel took some of it for SysRq requests; the three it recognised it answered
with "This sysrq operation is disabled".

**The registration's order.** Boot 0 was meant to be the first start. The two
changes to the registration were made after starts of the release, and say so.

## What this does not show

As registered, and unchanged by the result: no tool call, model or process; not
which process asked for a receipt; not that root on this device cannot replay
its measurements or go around the gateway; nothing against the owner of the
board, whose SPL is not authenticated; nothing about a button (two leads were
joined by hand) or about how fast the input acts; nothing about another board.
We made the run ourselves.

## Setup

- Board: Radxa Rock 5A, eMMC, Infineon SLB9670 TPM 2.0, firmware
  7.87.19691.2; AK registered as `TACTIQ-BENCH-001`, sha256 `7305eb2f...04bd`.
- Image: `tactiq-image`, stamp `20261223154245`, tactiq-os `ab02348`,
  tactiq-os-selinux `ec56448`, release keys, slot B. `fitImage` read back from
  the slot, and both loader files from the eMMC, before the first start: equal
  to the build.
- Verifiers: `tactiq-stop-verify` and `tactiq-envelope-verify` of tactiq-attest
  `5ab2cbf`. Both are ours.
- The data partition was exported from the unpowered board in maskrom, 4 GiB,
  sha256 `d269dd714f76f19d39825eca07bbdfbecac9e7a6bdcebc0b05746eb69a93f432`. A
  copy was mounted once to replay its journal, the power having been pulled,
  and read from then on read only.

## Files

`release-stop-board-20261224/`: `records.tgz` (what the release wrote:
envelopes, IMA lists, all receipts; the operator's kit; the list taken before
the first start), `check.sh` and its output `check.log`, `ak.pub`,
`journal-services.log` (lines of the services, the kernel and the starts),
`console-boot0.log`, `console-loader-stop.log`. The export itself is not
published: it holds the whole journal and older records.

## Horizon

Run again after a change to the stop service, its units or its SELinux
policy, to the agent's handling of the challenge, to the operator media path,
to the device tree of the stop input, or to the format of envelopes or
receipts.
