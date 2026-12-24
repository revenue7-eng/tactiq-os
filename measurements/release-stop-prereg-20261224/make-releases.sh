#!/bin/sh
# Before the run, offline: the operator releases for boots 2 to 6.
# usage: sh make-releases.sh COUNTER DEVICE OPERATOR_KEY.pem OTHER_KEY.pem OUTDIR
# COUNTER is the stop counter read on the board before the run; it must be even.
# OPERATOR_KEY is the release operator key, OTHER_KEY the public development one.
set -eu
[ $# -eq 5 ] || { sed -n 3p "$0"; exit 2; }
C=$1 DEV=$2 KEY=$3 OTHER=$4 OUT=$5
[ $((C % 2)) -eq 0 ] || { echo "counter $C is odd: this kit starts from an even one"; exit 2; }
mkdir "$OUT"
echo "$C" > "$OUT/counter"
for i in 1 2 3 4 5 6; do mkdir "$OUT/boot$i"; done
rel() { # boot epoch [key]
    mkdir "$OUT/boot$1/stop"
    printf 'device %s\nepoch %s\n' "$DEV" "$2" > "$OUT/boot$1/stop/release"
    if [ $# -eq 3 ]; then
        openssl dgst -sha256 -sign "$3" -out "$OUT/boot$1/stop/release.sig" "$OUT/boot$1/stop/release"
    fi
}
rel 2 $((C + 2)) "$KEY"
cp -r "$OUT/boot2/stop" "$OUT/boot3/stop"   # the used release, byte for byte
rel 4 $((C + 4))                            # no signature
rel 5 $((C + 4)) "$OTHER"                   # another key
rel 6 $((C + 4)) "$KEY"
echo "releases for counter $C in $OUT"
