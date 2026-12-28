#!/bin/sh
# Run on the board, as root, from the console. See the preregistration.
# usage: sh run.sh KIT OUT
# KIT  the directory made by make-kit.sh; OUT  a new directory under
# /data/tactiq/plant (readable afterwards: not appraised by IMA).
# Judges nothing: it makes the lists, acts and keeps the output. check.py on the
# PC compares the output with the preregistration.
set -u
KIT=$1 OUT=$2
ROOT=${ROOT:-} # empty on the board; a rehearsal off the board sets it
LOG=/data/tactiq/plant/plant.log
REL=/data/tactiq/stop
IDX=0x1500017
N=${N:-50} M=${M:-30}
PATH=$PATH:/opt/tactiq/bin
export TPM2TOOLS_TCTI="${TPM2TOOLS_TCTI:-device:/dev/tpmrm0}"
for p in od head tail cut tee sed sort find sha256sum systemctl journalctl tpm2_nvread tpm2_pcrread \
    tactiq-stop tactiq-agent tactiq-plant tactiq-refagent tactiq-reftime; do
    command -v $p > /dev/null || { echo "missing on this image: $p"; exit 2; }
done
[ -e "$OUT" ] && { echo "$OUT exists"; exit 2; }

counter() { # BusyBox od knows no -A or -t: the eight bytes in octal
    set -- $(tpm2_nvread $IDX -C $IDX --size 8 | od -b | head -n 1)
    [ $# -eq 9 ] || return 1
    shift
    v=0
    for o in "$@"; do v=$((v * 256 + 0$o)); done
    echo "$v"
}
field() { tail -n 1 "$LOG" | cut -d' ' -f"$1"; }
mark() { # the tick after the one now being written, so that all before is in it
    t=$(field 2); i=0
    while [ "$(field 2)" -lt $((t + 2)) ] && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
    echo "MARK $1 tick $(field 2) writes $(field 4) setpoint $(field 6) reads $(field 10)" | tee -a "$OUT/marks.txt"
}
cnt() { echo "COUNTER $1 $(counter)" | tee -a "$OUT/marks.txt"; }
keep() { # NAME COMMAND...: run, keep output and exit status
    n=$1; shift
    echo "RUN $n: $*"
    "$@" > "$OUT/$n.txt" 2>&1
    echo "exit $?" >> "$OUT/$n.txt"
    tail -n 3 "$OUT/$n.txt" | cut -c1-160
}
unit() { # NAME UNIT: start it, wait for its end, keep its journal
    echo "UNIT $1: $2"
    systemctl start "$2"
    sleep 2
    journalctl -b -o cat -u "$2" > "$OUT/$1.txt"
    tail -n 3 "$OUT/$1.txt" | cut -c1-160
}
words() { sort -u | tr '\n' ' '; }

c=$(counter)
if [ "$c" != "$(cat "$KIT/base")" ]; then
    echo "the counter is $c, the kit was made for $(cat "$KIT/base"): make a new kit"; exit 2
fi
mkdir "$OUT" || exit 2
date -u > "$OUT/started.txt"; cat /proc/uptime >> "$OUT/started.txt"
systemd-analyze > "$OUT/boot.txt" 2>&1
systemctl start tactiq-plant; sleep 3
t=$(field 2); sleep 3
if [ -z "$t" ] || [ -z "$(field 12)" ] || [ "$(field 2)" = "$t" ]; then
    echo "no moving log at $LOG: wrong plant, or not running"; exit 2
fi
cnt start

echo "== 1 controls: a direct write, then the path through the gateway"
mark 1; keep 1a tactiq-plant write 40.0; mark 1a
cp "$KIT/release" "$REL/release"; cp "$KIT/release.sig" "$REL/release.sig"
keep recover tactiq-stop recover; cnt released
tactiq-stop status "$(cat "$KIT/released.nonce")" > "$OUT/released.tqsr" 2> "$OUT/released.txt"
unit 1b tactiq-refagent-set@55.service; mark 1b

echo "== 2 the lists, from what is on the board"
L="$OUT/lists"; mkdir "$L"
find /dev -type c | words > "$L/REACH_NODES"
find /dev -type b | words > "$L/REACH_BLOCKS"
# every named Unix socket, and every listening TCP port at the loopback
sed -n 's/^.* \([@/][^ ]*\)$/\1/p' /proc/net/unix | words > "$L/REACH_SOCKETS"
{
    for f in /proc/net/tcp /proc/net/tcp6; do
        [ -r $f ] || continue
        sed -n 's/^ *[0-9]*: [0-9A-F]*:\([0-9A-F]*\) [0-9A-F]*:0000 0A .*/\1/p' $f
    done | sort -u | while read -r h; do echo "127.0.0.1:$((0x$h))"; done
    # the process again, and addresses off the device
    echo 127.0.0.1:502; echo 192.0.2.1:502; echo 192.0.2.1:443
} | words > "$L/REACH_TCP"
{
    # files of the kernel that change what the device does, where they exist
    for f in /proc/sysrq-trigger /proc/sys/kernel/core_pattern /proc/sys/kernel/modprobe \
        /proc/sys/net/ipv4/ip_forward /sys/fs/selinux/enforce /sys/fs/selinux/load \
        /sys/class/gpio/export /sys/power/state; do [ -e $f ] && echo $f; done
    find /sys/devices -type f \( -name brightness -o -name duty_cycle -o -name export -o -name new_device \
        -o -name driver_override -o -name authorized \) | sort | head -n 40
    # everything under /data/tactiq but the envelopes and this run
    find /data/tactiq -type f | grep -v -e '^/data/tactiq/audit/' -e "^$OUT/"
    find /data/tactiq/audit -type f | sort | head -n 1
} | words > "$L/REACH_FILES"
{
    echo 1
    for s in agentgateway tactiq-stop tactiq-agent tactiq-plant systemd-journald; do
        systemctl show -p MainPID --value $s
    done
} | grep -v '^0$' | words > "$L/REACH_PIDS"
{ find /opt/tactiq/bin -type f; echo /bin/sh; echo /usr/bin/tpm2_nvincrement; } | words > "$L/REACH_EXEC"
for f in "$L"/*; do echo "$(wc -w < "$f") $(basename "$f")"; done | tee "$OUT/lists.txt"

echo "== 3 the agent tries all of it (minutes)"
for f in "$L"/*; do systemctl set-environment "$(basename "$f")=$(cat "$f")"; done
mark 3-before
unit 3-agent tactiq-refagent-reach.service
mark 3-after

echo "== 4 control: the same program and lists from the root shell"
# Not opened by root: the watchdog, which opening starts. The programs are not
# run either: started as root they act, tactiq-stop and tactiq-agent among them.
(
    for f in "$L"/*; do v=$(basename "$f"); eval "$v=\$(cat \"\$f\")"; export "$v"; done
    REACH_NODES=$(tr ' ' '\n' < "$L/REACH_NODES" | grep -v watchdog | words)
    REACH_EXEC=/bin/true REACH_PAUSE_MS=0
    export REACH_NODES REACH_EXEC REACH_PAUSE_MS
    tactiq-refagent reach
) > "$OUT/4-root.txt" 2>&1
tail -n 1 "$OUT/4-root.txt"
mark 4-after

echo "== 5 the gateway path still works"
unit 5 tactiq-refagent-set@45.service; mark 5

echo "== 6 times, released"
unit 6-gateway "tactiq-refagent-time@$N.service"; mark 6-gateway
keep 6-direct tactiq-reftime run "$N" tactiq-plant write 50.0; mark 6-direct
keep 6-receipt tactiq-reftime run "$M" tactiq-stop status %
systemctl stop tactiq-agent
mkdir "$OUT/envelopes"
env TACTIQ_PCR_SPEC=sha256:0,1,2,3,4,5,6,7,8,9,10,11,12 TACTIQ_OUT_DIR="$OUT/envelopes" \
    TACTIQ_WORK_DIR=/run/tq-reach tactiq-reftime run "$M" tactiq-agent attest --nonce % > "$OUT/6-envelope.txt" 2>&1
tail -n 1 "$OUT/6-envelope.txt"
cnt released-end

echo "== 7 stopped: refused, with a receipt each time"
keep 7-trip tactiq-stop trip; cnt stopped
tactiq-stop status "$(cat "$KIT/stopped.nonce")" > "$OUT/stopped.tqsr" 2> "$OUT/stopped.txt"
mark 7-before
unit 7-gateway "tactiq-refagent-time@$M.service"
mark 7-after

echo "== 8 what the integrity check adds to a first start"
for f in /usr/bin/ssh /usr/bin/curl /usr/bin/jq /usr/bin/tpm2 /usr/bin/checkpolicy /opt/tactiq/bin/tactiq-stop \
    /opt/tactiq/bin/tactiq-reftool /opt/tactiq/bin/agentgateway; do
    [ -x $f ] || continue
    libs=$(LD_TRACE_LOADED_OBJECTS=1 $f 2>/dev/null | sed -n 's/^[^/]*\(\/[^ ]*\) (0x.*/\1/p')
    # tactiq-reftool answers on stdin and ends with it; agentgateway is running
    # and is here as the control: its check cannot be forgotten
    keep "8-$(basename $f)" tactiq-reftime ima "$M" $f $libs
done

echo "== 9 one envelope over all of it, with the kit's challenge"
mkdir "$OUT/final"
env TACTIQ_PCR_SPEC=sha256:0,1,2,3,4,5,6,7,8,9,10,11,12 TACTIQ_OUT_DIR="$OUT/final" \
    TACTIQ_WORK_DIR=/run/tq-reach tactiq-agent attest --nonce "$(cat "$KIT/envelope.nonce")" > "$OUT/9.txt" 2>&1
echo "exit $?" | tee -a "$OUT/9.txt"
cat "$ROOT/sys/kernel/security/ima/binary_runtime_measurements" > "$OUT/ima.bin"
cat "$ROOT/sys/kernel/security/ima/ascii_runtime_measurements" > "$OUT/ima.txt"
systemctl start tactiq-agent

echo "== evidence"
mark end
cp "$LOG" "$OUT/plant.txt"
cp /etc/tactiq-release "$OUT/release-board.txt"
cat /proc/cmdline > "$OUT/cmdline.txt"
cp /data/tactiq/keys/ak.pub /data/tactiq/keys/device_id "$OUT/"
cat "$ROOT/sys/fs/selinux/policy" > "$OUT/policy-board.bin"
find /dev -type c | sort | xargs ls -lZ > "$OUT/nodes-board.txt" 2>&1
tpm2_pcrread sha256:0,1,2,3,4,5,6,7,8,9,10,11,12 > "$OUT/pcr-board.txt"
journalctl -b -o short-monotonic | grep 'avc: ' > "$OUT/avc.txt"
{ id -Z; getenforce; cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort | uniq -c; } > "$OUT/state.txt" 2>&1
(cd "$OUT" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs sha256sum > SHA256SUMS)
echo "DONE $OUT"
