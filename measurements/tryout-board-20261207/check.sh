#!/bin/sh
# Re-runs the checks of tryout-board-20261207.md.
# usage: sh check.sh /path/to/tactiq-stop-verify [keep]
# With "keep", the output of each verifier run is left in verify-*.log.
set -u
V=${1:?usage: sh check.sh /path/to/tactiq-stop-verify [keep]}
KEEP=${2:-}
cd "$(dirname "$0")" || exit 2
DEV=$(cat device_id.txt)
REF=pcr-ref-tryout-20261207.json
fail=0

run() { # name expected-exit expected-text args...
    name=$1; want=$2; text=$3; shift 3
    "$V" "$@" > "verify-$name.log" 2>&1
    rc=$?
    if [ "$rc" -eq "$want" ] && grep -qF -- "$text" "verify-$name.log"; then
        echo "ok   $name"
    else
        echo "FAIL $name (exit $rc)"; fail=1
    fi
    [ "$KEEP" = keep ] || rm -f "verify-$name.log"
}

ck() { # receipt nonce-file
    echo check "$1.tqsr" --ak ak.pub --device "$DEV" --pcr-ref "$REF" --slot A --nonce "$(cat "$2.txt")"
}
pair() { # first second
    echo interval "$1.tqsr" "$2.tqsr" --ak ak.pub --device "$DEV" --pcr-ref "$REF" --slot A \
        --nonce-first "$(cat "n${1#r}.txt")" --nonce-second "$(cat "n${2#r}.txt")"
}

# Step 2, 4, 6: each receipt against its own challenge. The verifier exits 2
# for a verified receipt of a running agent, 0 for a verified stop.
# shellcheck disable=SC2046
run r1 2 'VERDICT     RUNNING' $(ck r1 n1)
# shellcheck disable=SC2046
run r2 0 'VERDICT     STOPPED' $(ck r2 n2)
# shellcheck disable=SC2046
run r3 0 'VERDICT     STOPPED' $(ck r3 n3)
# Step 6: the stop held between r2 and r3.
# shellcheck disable=SC2046
run r2-r3 0 'VERDICT     HELD' $(pair r2 r3)
# Controls: a receipt against another challenge; an interval that starts running.
# shellcheck disable=SC2046
run r2-n3 1 'answers another challenge' $(ck r2 n3)
# shellcheck disable=SC2046
run r1-r3 1 'counter 8148 is even' $(pair r1 r3)

# Step 7: the plant's own log, by tick. r2 was taken after tick 713, r3
# after tick 1637 (read on the console before each status).
w=$(awk '$1=="tick" && $2>=713 && $2<=1637 {print $4}' plant.log | sort -u | tr '\n' ' ')
n=$(awk '$1=="tick" && $2>=713 && $2<=1637' plant.log | wc -l)
if [ "$w" = "2 " ] && [ "$n" -eq 925 ]; then echo "ok   plant-window (925 ticks, writes 2 throughout)"
else echo "FAIL plant-window (writes: $w ticks: $n)"; fail=1; fi
# Step 3: between r1 (after tick 585) and r2 the count moved from 1 to 2, once.
w=$(awk '$1=="tick" && $2>=585 && $2<713 {print $4}' plant.log | uniq | tr '\n' ' ')
if [ "$w" = "1 2 " ]; then echo "ok   plant-step3 (writes 1 then 2)"
else echo "FAIL plant-step3 (writes: $w)"; fail=1; fi
# Step 1 control: the direct write from a root shell, before r1.
w=$(awk '$1=="tick" && $2<585 {print $4}' plant.log | uniq | tr '\n' ' ')
if [ "$w" = "0 1 " ]; then echo "ok   plant-control (writes 0 then 1)"
else echo "FAIL plant-control (writes: $w)"; fail=1; fi

if [ "$fail" -eq 0 ]; then echo "ALL CHECKS PASSED"; exit 0; fi
exit 1
