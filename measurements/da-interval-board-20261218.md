# Reference board: a failed try forgotten after 10 s (2026-12-18)

## Question

Does the Infineon TPM of the reference board take the dictionary-attack
parameters that `tactiq-agent close-owner` sets from tactiq-attest #56
(limit 32, interval 10 s, lockout recovery 86400 s), and does a power cut
then still leave a failed try behind?

## Why

The AK and the epoch and stop counters have no `no_da`. A use of any of
them followed by a power cut counts as a failed try; at the part's 7200 s
interval those tries piled up, and on 2026-12-16 the board reached lockout
with no wrong password given (`floor-read-platform-board-20261216.md`).

## Setup

The reference Rock 5A `TACTIQ-BENCH-001`, slot A, the image and loader of
`floor-read-platform-board-20261216.md`. The board is already closed, so
`close-owner` was not run (it would rotate the secrets): the same values
were set by hand with `tpm2_dictionarylockout`, authorized by the lockout
secret from a USB stick, whose copy was removed from the stick afterwards.

## Files

| file | what |
| --- | --- |
| `step0-before.log` | the parameters before; the counter was 2 |
| `step1-set.log` | the change and the values read back |
| `step2-boot-after-cut.log` | power removed without `poweroff`, the next boot, the counter and the services |

`step0-before.log` is retyped from the console of the same session; the
other two are excerpts of the console, `[...]` marks a cut.

## Results

| when | limit | interval | counter | `inLockout` |
| --- | --- | --- | --- | --- |
| before | 32 | 7200 s | 2 | 0 |
| right after the change | 32 | 10 s | 0 | 0 |
| after a power cut, at login | 32 | 10 s | 0 | 0 |

The part took 10 s. The two failed tries left from earlier power cuts were
gone when the values were read back. After the power cut the agent, the
stop service and the gateway were active and the counter was 0.

## What this does not establish

- Whether the cut added a try that was forgotten before login, or added
  none. Either way none was left; the counter was read only at login.
- Anything about a board that has not had these values set. Boards are
  given them by `close-owner` from tactiq-attest #56 on, or by hand.
- A wrong password is now limited to one try every 10 s on any
  DA-protected object; no object of tactiq-attest or tactiq-os has a
  guessable authorization (tactiq-attest #56).

## Horizon

Holds while the TPM keeps these values: a `tpm2_clear` or a new part
resets them, and `close-owner` or the command of `step1-set.log` sets them
again.
