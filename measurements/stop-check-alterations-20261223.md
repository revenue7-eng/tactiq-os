# Can the checker of the stop acceptance run fail? Eleven altered records (2026-12-23)

`stop-acceptance-prereg-20261222.md` says that `check.py` refused a rehearsal
record altered in eleven ways. Those altered records were not kept. This
repeats the test on a published record, so that it can be run by anyone.

## Result

Eleven alterations of the first run of `stop-acceptance-board-20261222`, each
made to a fresh copy: 11 of 11 caught (`alter.log`). Among them: one write
added inside the window, one log line removed, a receipt replaced, one bit
changed, the refusal receipt of another call.

That record fails seven checks as it stands, because the stop input was not
pressed. An alteration counts as caught only if a check that passes on the
untouched record fails on the altered one.

## What ran

`python3 stop-check-alterations-20261223/alter.py VERIFIER`, on an x86 host,
Python 3.13, tactiq-os `92abe5f`, `tactiq-stop-verify` of tactiq-attest
`a8bb860`. No device is needed.

## What this does not show

That every alteration is caught. The process log is not signed: someone who
rewrites it consistently, together with the marks, is not caught by this check.
Written after the run it tests, so it is not part of the registration.

## Horizon

To be run again after a change to `check.py` or to the verifier.
