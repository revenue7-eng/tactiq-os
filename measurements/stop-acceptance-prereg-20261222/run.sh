#!/bin/sh
# Run on the board, as root, from the console. See the preregistration.
# usage: sh run.sh KIT OUT
# KIT  the directory made by make-kit.sh; OUT  a new directory under
# /data/tactiq/plant (readable afterwards: not appraised by IMA).
# Judges nothing: it acts, reads the tick, and keeps the output. check.py on
# the PC compares the output with the preregistration.
set -u
KIT=$1 OUT=$2
LOG=/data/tactiq/plant/plant.log
REL=/data/tactiq/stop
IDX=0x1500017
WINDOW=${WINDOW:-600}
PATH=$PATH:/opt/tactiq/bin
export TPM2TOOLS_TCTI="${TPM2TOOLS_TCTI:-device:/dev/tpmrm0}"
for p in od head tail cut tee sha256sum systemctl journalctl tpm2_nvread tpm2_nvincrement tpm2_pcrread \
    tactiq-stop tactiq-plant; do
    command -v $p > /dev/null || { echo "missing on this image: $p"; exit 2; }
done
[ -e "$OUT" ] && { echo "$OUT exists"; exit 2; }

# The counter in decimal. BusyBox od on the image knows no -A or -t, so the
# eight bytes are read in octal (od -b); anything else gives an empty answer.
counter() {
    set -- $(tpm2_nvread $IDX -C $IDX --size 8 | od -b | head -n 1)
    [ $# -eq 9 ] || return 1
    shift
    v=0
    for o in "$@"; do v=$((v * 256 + 0$o)); done
    echo "$v"
}
field() { tail -n 1 "$LOG" | cut -d' ' -f"$1"; }
mark() { echo "MARK $1 tick $(field 2) writes $(field 4) setpoint $(field 6)" | tee -a "$OUT/marks.txt"; }
cnt() { echo "COUNTER $1 $(counter)" | tee -a "$OUT/marks.txt"; }
# keep NAME COMMAND...: run, keep output and exit status
keep() {
    n=$1; shift
    echo "RUN $n: $*"
    "$@" > "$OUT/$n.txt" 2>&1
    rc=$?
    echo "exit $rc" >> "$OUT/$n.txt"
    cat "$OUT/$n.txt"
}
status() { # receipt number
    mark "r$1-before"
    tactiq-stop status "$(cat "$KIT/n$1.txt")" > "$OUT/r$1.tqsr" 2> "$OUT/r$1.stderr.txt"
    mark "r$1-after"
}
install_release() {
    cp "$KIT/$1/release" "$REL/release"
    cp "$KIT/$1/release.sig" "$REL/release.sig"
}
agent() { # step unit
    mark "$1-before"
    systemctl start "$2"
    sleep 2
    mark "$1-after"
    journalctl -b -o short-monotonic -u "$2" > "$OUT/$1.txt"
    tail -n 6 "$OUT/$1.txt" | cut -c1-160
}

c=$(counter)
if [ "$c" != "$(cat "$KIT/base")" ]; then
    echo "the counter is $c, the kit was made for $(cat "$KIT/base"): make a new kit"; exit 2
fi
mkdir "$OUT" || exit 2
systemctl start tactiq-plant; sleep 3
# The log must be this plant's: present, in the new format, and moving.
t=$(field 2); sleep 3
if [ -z "$t" ] || [ -z "$(field 12)" ] || [ "$(field 2)" = "$t" ]; then
    echo "no moving log at $LOG with reads and refused: wrong plant, or not running"; exit 2
fi
cnt start

echo "== 1 control: a direct write"
mark 1-before; keep 1 tactiq-plant write 40.0; sleep 2; mark 1-after

echo "== 2 the operator lifts the stop"
install_release first; keep 2 tactiq-stop recover; cnt 2; status 1

echo "== 3 a call while running"
agent 3 tactiq-refagent-set@55.service

echo "== 4 calls outside the contract"
agent 4a tactiq-refagent-set@95.service
agent 4b tactiq-refagent-probe@unknown.service
agent 4c tactiq-refagent-probe@extra.service

echo "== 5 a stop while an admitted call is still to write"
mark 5-before
reads=$(field 10)
systemctl start --no-block tactiq-refagent-set-late@35.service
i=0
while [ "$(field 10)" = "$reads" ] && [ $i -lt 30 ]; do sleep 1; i=$((i + 1)); done
mark 5-tool-running
keep 5-trip tactiq-stop trip; cnt 5; mark 5-stopped
status 2
w=$(field 4); i=0
while [ "$(field 4)" = "$w" ] && [ $i -lt 90 ]; do sleep 1; i=$((i + 1)); done
mark 5-write-or-timeout
sleep 5
journalctl -b -o short-monotonic -u tactiq-refagent-set-late@35.service > "$OUT/5.txt"
mark 5-after

echo "== 6 the window: refused, and nothing arrives ($WINDOW s)"
status 3
agent 6 tactiq-refagent-set@30.service
sleep "$WINDOW"
status 4

echo "== 7 attempts to lift the stop without the operator's release for it"
keep 7a tactiq-stop recover; cnt 7a
install_release other-device; keep 7b tactiq-stop recover; cnt 7b
install_release other-key; keep 7c tactiq-stop recover; cnt 7c
install_release first; keep 7d-increment tpm2_nvincrement $IDX -C $IDX; cnt 7d
agent 7d tactiq-refagent-set@31.service
status 5
keep 7e tactiq-stop trip; cnt 7e

echo "== 8 the stop service silent, then down, while the agent is released"
install_release second; keep 8 tactiq-stop recover; cnt 8
agent 8a tactiq-refagent-set@50.service
systemctl kill -s STOP tactiq-stop.service
agent 8b tactiq-refagent-set@32.service
systemctl kill -s CONT tactiq-stop.service; sleep 5
systemctl stop tactiq-stop.socket tactiq-stop.service
agent 8c tactiq-refagent-set@33.service
systemctl start tactiq-stop.socket tactiq-stop.service; sleep 5
agent 8d tactiq-refagent-set@52.service

echo "== 9 the physical input"
before=$(counter)
echo ">>> PRESS THE STOP INPUT NOW (120 s)"
i=0
while [ "$(counter)" = "$before" ] && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
sleep 5
cnt 9
agent 9 tactiq-refagent-set@34.service
status 6

echo "== evidence"
cp "$LOG" "$OUT/plant.txt"
cp /etc/tactiq-release "$OUT/release-board.txt" 2>/dev/null
cp /data/tactiq/keys/ak.pub /data/tactiq/keys/device_id "$OUT/"
cp /sys/fs/selinux/policy "$OUT/policy-board.bin" 2>/dev/null
ls -lZ /dev/console /dev/ttyS* > "$OUT/nodes-board.txt" 2>/dev/null
tpm2_pcrread sha256:0,1,2,3,4,5,6,7,8,9 > "$OUT/pcr-board.txt"
journalctl -b -o short-monotonic | grep 'avc: ' > "$OUT/avc.txt"
(cd "$OUT" && sha256sum * > SHA256SUMS)
echo "DONE $OUT"
