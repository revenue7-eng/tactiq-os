#!/bin/sh
# Run on the board, as root. See the preregistration.
# usage: sh run.sh KIT OUT
# Judges nothing: check.py on the PC does.
set -u
KIT=$1 OUT=$2
LOG=/data/tactiq/plant/plant.log
IDX=0x1500017
WAIT=${WAIT:-600}
PATH=$PATH:/opt/tactiq/bin
export TPM2TOOLS_TCTI="${TPM2TOOLS_TCTI:-device:/dev/tpmrm0}"
[ -e "$OUT" ] && { echo "$OUT exists"; exit 2; }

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
status() {
    mark "r$1-before"
    tactiq-stop status "$(cat "$KIT/n$1.txt")" > "$OUT/r$1.tqsr" 2> "$OUT/r$1.stderr.txt"
    mark "r$1-after"
}
agent() {
    mark "$1-before"
    systemctl start "$2"
    sleep 2
    mark "$1-after"
    journalctl -b -o short-monotonic -u "$2" > "$OUT/$1.txt"
    tail -n 6 "$OUT/$1.txt" | cut -c1-160
}

c=$(counter)
if [ "$c" != "$(cat "$KIT/base")" ]; then
    echo "the counter is $c, the kit was made for $(cat "$KIT/base")"; exit 2
fi
mkdir "$OUT" || exit 2
systemctl start tactiq-plant; sleep 3
t=$(field 2); sleep 3
if [ -z "$t" ] || [ -z "$(field 12)" ] || [ "$(field 2)" = "$t" ]; then
    echo "no moving log at $LOG"; exit 2
fi
cnt start

echo "== a the agent is released: a call passes"
status 1
agent a tactiq-refagent-set@50.service

echo "== b the physical input"
mark b-asked
echo ">>> PRESS THE STOP INPUT NOW ($WAIT s)"
i=0
while [ "$(counter)" = "$c" ] && [ $i -lt "$WAIT" ]; do sleep 1; i=$((i + 1)); done
mark b-seen
sleep 5
cnt b

echo "== c the same agent after it"
agent c tactiq-refagent-set@34.service
status 2
cnt end

echo "== evidence"
journalctl -b -o short-monotonic -u tactiq-stop-input > "$OUT/input.txt" 2>&1
cp "$LOG" "$OUT/plant.txt"
cp /etc/tactiq-release "$OUT/release-board.txt" 2>/dev/null
cp /data/tactiq/keys/ak.pub /data/tactiq/keys/device_id "$OUT/"
tpm2_pcrread sha256:0,1,2,3,4,5,6,7,8,9 > "$OUT/pcr-board.txt"
(cd "$OUT" && sha256sum * > SHA256SUMS)
sync
echo "DONE $OUT"
