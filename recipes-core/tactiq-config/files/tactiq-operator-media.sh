#!/bin/sh
# tactiq-operator-media: read the operator's USB flash drive at boot.
#
# A release image has no shell, so the operator reaches the device with a
# flash drive put in before power-on (never into a running board). The drive
# carries a file system labelled TQ-OPERATOR and, optionally:
#   nonce              the verifier's nonce for this boot, hex, one optional LF
#   stop/release       the operator's signed release of an agent stop
#   stop/release.sig
# This script copies those files, bounded in size, into /run/tactiq-operator
# and unmounts the drive. It checks nothing else: the agent refuses a
# malformed nonce (tactiq-agent run), and tactiq-stop recover-from refuses a
# release that does not verify for the next running epoch. What a drive can
# do: leave the agent stopped (no or a bad release), give envelopes without a
# nonce (no nonce file), or keep the attestation agent down for this boot (a
# malformed nonce file: tactiq-agent run refuses to start rather than attest
# to a challenge it cannot read). It cannot lift a stop without the
# operator's key. The mount is read-only, nosuid, nodev, noexec, FAT only (the
# smallest file system parser the kernel offers here), in this unit's own
# mount namespace (PrivateMounts=yes), so it is never visible to any other
# process.
#
# Exit status is 0 whenever the drive is absent or unreadable: no drive is the
# normal case, and the services that use these files decide on their own.
set -u
LABEL=TQ-OPERATOR
OUT=/run/tactiq-operator
DEV=/dev/disk/by-label/$LABEL
WAIT=${TACTIQ_OPERATOR_WAIT:-10}

mkdir -p "$OUT/stop"
chmod 0755 "$OUT" "$OUT/stop"
# Label the directory before any exit below. Created here, it carries this
# unit's runtime type, which neither reader may search: without a drive the
# agent then cannot tell "no nonce" from "unreadable nonce" and refuses to
# start. Files copied in later take the directory's type; the restorecon at
# the end is kept for them all the same.
restorecon -R "$OUT"

i=0
while [ ! -e "$DEV" ] && [ "$i" -lt "$WAIT" ]; do
    sleep 1
    i=$((i + 1))
done
if [ ! -e "$DEV" ]; then
    echo "tactiq-operator-media: no drive labelled $LABEL"
    exit 0
fi

MNT=$(mktemp -d /run/tactiq-operator-mnt.XXXXXX) || exit 0
if ! mount -t vfat -o ro,nosuid,nodev,noexec,noatime "$DEV" "$MNT"; then
    echo "tactiq-operator-media: cannot mount $DEV"
    rmdir "$MNT"
    exit 0
fi

# copy SRC DST MAX: a regular file, not a link, at most MAX bytes.
copy() {
    src=$1 dst=$2 max=$3
    [ -e "$src" ] || return 0
    if [ -L "$src" ] || [ ! -f "$src" ]; then
        echo "tactiq-operator-media: ${src#$MNT/} is not a regular file, ignored"
        return 0
    fi
    n=$(wc -c < "$src")
    if [ "$n" -gt "$max" ]; then
        echo "tactiq-operator-media: ${src#$MNT/} is $n bytes, more than $max, ignored"
        return 0
    fi
    cp "$src" "$dst.new" && chmod 0644 "$dst.new" && mv "$dst.new" "$dst" &&
        echo "tactiq-operator-media: ${src#$MNT/}: $n bytes"
}

# Limits: a 64-byte nonce in hex and one LF; tactiq-stop's MAX_RECORD and
# MAX_SIG (crates/stop/src/release.rs).
copy "$MNT/nonce" "$OUT/nonce" 129
copy "$MNT/stop/release" "$OUT/stop/release" 256
copy "$MNT/stop/release.sig" "$OUT/stop/release.sig" 80

umount "$MNT"
rmdir "$MNT"
restorecon -R "$OUT" 2>/dev/null
exit 0
