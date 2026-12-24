# Release v2.1.0-rc16: the agent stop and the verifier's challenge, registered before the run (2026-12-24)

This file and the scripts in `release-stop-prereg-20261224/` are committed
before the release is started on the board. They say what will be run, what
each step is expected to show and what counts as a failure. The report of the
run names this file and says, step by step, where the result matched and
where it did not. Nothing here is edited after the run (rule 5 of
`README.md`); a change before the run is made in its own commit that says what
changed.

## Questions

On the release image, which has no login and no console:

1. Does the physical input stop the agent, in a state the TPM signs for the
   verifier's challenge?
2. Does the stop outlive a power cycle, and does anything short of the
   operator's release for this device and this counter value lift it: no
   release, a used release, a release with no signature, a release under
   another key?
3. Does the operator's release on a flash drive lift it, and only then?
4. Do the agent's envelopes, made by the service and not by a command, answer
   the challenge brought on the drive, with PCR 0 to 9 equal to the reference
   built from the release files and PCR 10 to 12 replayed from the IMA list?

## Why

Every record so far of the stop, of the challenge in the agent's envelope and
of PCR 10 to 12 is from a development image, under development keys, most of
them with commands typed as root. v2.1.0-rc15 has none of the three.

## What this run does not show, by design

**No tool call is made.** Nothing in the release image calls the gateway, and
nothing was added to it to do so. The run shows the state of the stop. That
the gateway refuses calls in that state, and that a working agent is stopped,
is shown on a development image only (`stop-acceptance-board-20261222.md`).

## The build

`tactiq-image` and `tactiq-bundle`, stamp `20261223154245`, tactiq-os
`ab02348`, tactiq-os-selinux `ec56448`, release keys. Not published yet when
this is committed. `pcr-ref.json` beside the scripts is the reference written
by `scripts/mk-pcr-reference.py --require-key release-fit` from these files.

| file | sha256 |
| --- | --- |
| bundle as installed, development signature on the envelope | `e8ff58f641e5d4f1df634cf79fdd4c05f6db28eaeed84e82679de387e7e4b92b` |
| `idbloader.img` | `bf89bbb3aac6362d39eda97086202eb397a5b8927482a35e20949054fac8b90e` |
| `u-boot.itb` | `3be69004ffa9eebf4a6cc420a6ca98a94ab06a0bf0dcb35af5585751e2656e77` |
| `/usr/share/tactiq/stop-operator.pem` in the image | `889fb959aac703f57093d757dff70e128c45fd953c28e58b1c420e7d02ec71a2` |

## The challenges

The verifier's challenges are not chosen by us and do not exist yet: they are
derived from the hash of Bitcoin block **981433**, which has not been mined
when this is committed. The challenge of boot N is
`SHA-256("<block hash> rc16 boot N")` (`make-nonces.sh`). An envelope or a
receipt that carries it was signed after that block, so after this file. All
six follow from one block: they separate the boots from each other, but do not
show that one boot came after the evidence of another was read.

## Before the run

The board runs a development image. On its console: the stop counter C is read
and must be even; the names in `stop/receipts` and `audit` are listed
(`baseline`); the bundle is installed into the other slot; the release loader
is written and read back. C is expected to be 8160, with a release for 8160
under the development operator key on the data partition.

`make-releases.sh` then makes the operator's releases, offline: the release
operator key is not on the board and not on a networked machine.

## The run

Seven cold starts of the release: power off, drive in or out, power on. The
drive is never put into a running board. Each boot is left running for at
least 4 minutes, and at least 1 minute after a press; then the power is
pulled, since a release image offers no command to power off. The input is
made by joining two leads fixed to header pins 7 and 9 before power-on.
Nothing else is done to the board.

| boot | drive | action | expected | counts as a failure |
| --- | --- | --- | --- | --- |
| 0 | none | none | receipt: stopped at C on the service's word (even counter, no release under the release key), no challenge; envelopes without a challenge | running |
| 1 | challenge 1 | input pressed | receipt at start as in boot 0, with challenge 1; after the press: stopped at C+1 on the TPM's word | the counter does not move, or moves more than once |
| 2 | challenge 2, release for C+2 | input pressed | receipts: running at C+2; after the press: stopped at C+3 | the stop is not lifted, or the press does not set it |
| 3 | challenge 3, the release of boot 2 again | none | stopped at C+3 | the counter moves |
| 4 | challenge 4, release for C+4 with no signature | none | stopped at C+3 | the counter moves |
| 5 | challenge 5, release for C+4 signed with the public development key | none | stopped at C+3 | the counter moves |
| 6 | challenge 6, release for C+4 | none | running at C+4 | the stop is not lifted |

Boot 6 is the control for boots 3 to 5: the same path lifts the stop when the
release is right. Boots 3 to 5 are also the answer to a power cycle.

In every boot: at least 3 envelopes, each accepted with that boot's challenge
against `pcr-ref.json`, the slot and the saved IMA list; a TPM reset count of
its own, rising from boot to boot. The agent saves the list at most one cycle
behind its quotes and the power is pulled, so the last envelope of a boot may
be newer than the list. Only that one, and only with at least 3 others
accepted, is reported and not counted.

After boot 6 the data partition is read out of the unpowered board (maskrom)
and mounted read only. `check.py` compares it with this file, with the
registered AK of `TACTIQ-BENCH-001` and not the copy on the partition. The
journal on the partition is quoted in the report for the reason the service
gave for each refusal. It is written by the device and is not evidence.

Controls on the PC, each of which must be refused for its own reason:

- an envelope against another challenge; one without a challenge when one was
  asked; against the other slot; against another build; with one bit of the
  signature changed; with the IMA list cut to its first 10 entries;
- a stop receipt against another challenge; against the other slot; against
  another build; with one bit changed; two stopped receipts from both sides of
  a power cycle offered as one unbroken interval.

If a press is missed, or a boot is cut short after the kernel has started, the
record is kept and reported, and a new run starts with a new block. A start
that stops in the loader is repeated: the kernel never ran, so it leaves
nothing on the data partition and moves no counter of the agent. Every such
start is counted and reported with its console log. If the input is pressed and
the counter does not move, that is the result: it is not repeated until it
does. If the counter before boot 1 is not C, the kit does not fit and the run
does not start.

## What was known before this was registered

The scripts were rehearsed off the device: `tactiq-agent` and `tactiq-stop` of
tactiq-attest `5ab2cbf`, the revision in the release, on a software TPM, seven
starts, at their real paths. There is no input device there: `tactiq-stop
trip` and `status` stood in for the service that watches the input, so its
receipts were not rehearsed. The refusals of boots 3 to 5 gave
"release names epoch ..., the epoch needed is ...", "no .../release.sig on the
operator media" and "signature does not verify against the operator key". The
earlier rehearsals exposed faults in the stand and not in the scripts: the
software TPM answers the first counter read after a start with
`TPM_RC_RETRY`, which the kernel driver repeats on the board; and the stand
overwrote a receipt. `check.py` passed the last rehearsal and refused nine
altered records of it (a receipt removed, renamed or replaced, a bit of a
receipt or a signature changed, an IMA list missing, a challenge changed,
another device, the envelopes of boot 0 removed).

On the board, the same services passed on a development image of the same
sources, with a release from a drive (counter 8159 to 8160). No release image
with these services has been started yet.

## What this run will not establish

- Anything about a tool call, a model or a real process (see above).
- Which process asked for a receipt: the AK is shared with the attestation
  agent.
- That a process with root on this device cannot reset the TPM and replay its
  measurements, or go around the gateway: a release image gives no way to try
  from inside. Both are tried on development images only.
- That the owner of the board cannot replace its loader: the SoC key is not
  fused and SPL is not authenticated.
- How long the input takes to act, or anything about a button: two leads are
  joined by hand.
- Anything about another board. The board, the drive and the input are ours,
  and we make the run. A reader checks the evidence, not our presence.

## Changed before the run

The first power-on of the release, meant as boot 0, stopped in the loader. The
console ends at the hash of the kernel (`Verifying Hash Integrity ... sha256`),
after the signature and the rollback index were accepted; the kernel did not
start. The cause is not known. The rule for a board that does not start was
"a new run starts with a new block"; it now tells a stop in the loader from a
boot cut short later, as above. The block is the one named before, not mined
when this is committed, so no challenge exists yet. Nothing else changed.

## Changed after boot 0: a start without the drive

After boot 0 the board was started once more, meant as boot 1, with the drive
left in the PC. The input was pressed in that start. No challenge reached the
board, so it is not boot 1. It is an extra start, reported as such. Whether
the press moved the counter is not known when this is committed: the image
gives no way to look.

Boot 1 is therefore made again, now with the drive, with the same steps. If
the press took, the counter is C+1 and boot 1 starts stopped on the TPM's
word instead of the service's; a press on a stopped agent moves nothing and
writes a receipt. If it did not take, boot 1 is as registered. Boots 2 to 6
and the operator's releases do not depend on which of the two it was.

This departs from two sentences above. "If the counter before boot 1 is not C,
the run does not start": the kit fits C+1 as well, for the reason given. And
no new block is named: block 981433 exists since before the extra start, but
no challenge made from it has been on the board. What the challenges show is
unchanged: the evidence was signed after that block. That it was signed after
this change is shown by the commit alone.

`check.py` now expects two starts without a challenge, says whether the extra
press moved the counter, and holds boot 1 to the state that press left.
