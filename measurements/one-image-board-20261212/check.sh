#!/bin/sh
# Re-runs the checks of one-image-board-20261212.md on the files kept here.
# usage: sh check.sh /path/to/tactiq-envelope-verify /path/to/tactiq-stop-verify
# Both built from tactiq-attest 868f6a1e (tools/envelope-verify, tools/stop-verify).
set -u
EV=${1:?usage: sh check.sh ENVELOPE-VERIFY STOP-VERIFY}
SV=${2:?usage: sh check.sh ENVELOPE-VERIFY STOP-VERIFY}
cd "$(dirname "$0")" || exit 2
DEV=$(cat device_id)
REF=pcr-ref.json
E=138747576320
IMA=ima-r0000000548.bin
fail=0
want() { # label expected-exit expected-text -- command...
    l=$1 x=$2 t=$3; shift 4
    "$@" > out.tmp 2>&1; rc=$?
    if [ "$rc" -eq "$x" ] && grep -q -- "$t" out.tmp; then echo "ok    $l"; else echo "FAIL  $l (exit $rc)"; cat out.tmp; fail=1; fi
}
want "envelope, N1, IMA list"      0 'VERDICT     ACCEPT'        -- "$EV" check $E --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --nonce "$(cat n1.txt)" --ima-log $IMA
want "envelope, N2"                1 'NonceMismatch'             -- "$EV" check $E --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --nonce "$(cat n2.txt)" --ima-log $IMA
want "envelope, no nonce"          1 'give --nonce'              -- "$EV" check $E --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --ima-log $IMA
want "envelope, changed signature" 1 'SignatureFail'             -- "$EV" check tamper-sig/$E --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --nonce "$(cat n1.txt)" --ima-log $IMA
want "envelope, IMA list cut"      1 'UnrecognizedState'         -- "$EV" check $E --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --nonce "$(cat n1.txt)" --ima-log ima-first10.bin
want "envelope, slot B"            1 'UnrecognizedState'         -- "$EV" check $E --ak ak.pub --device "$DEV" --pcr-ref $REF --slot B --nonce "$(cat n1.txt)" --ima-log $IMA
want "stop receipt, S1"            0 'VERDICT     STOPPED'       -- "$SV" check s1.tqsr --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --nonce "$(cat s1.txt)"
want "stop receipt, fresh nonce"   1 'another challenge'         -- "$SV" check s1.tqsr --ak ak.pub --device "$DEV" --pcr-ref $REF --slot A --nonce "$("$SV" nonce)"
want "stop receipt, slot B"        1 "not the reference build's" -- "$SV" check s1.tqsr --ak ak.pub --device "$DEV" --pcr-ref $REF --slot B --nonce "$(cat s1.txt)"
rm -f out.tmp
if [ "$fail" -eq 0 ]; then echo "ALL CHECKS PASSED"; exit 0; fi
exit 1
