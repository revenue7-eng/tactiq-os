#!/bin/sh
# Run on the PC. Makes the drive for run.sh: challenges and operator releases.
# usage: sh make-kit.sh COUNTER DEVICE OPERATOR_KEY.pem /path/to/tactiq-stop-verify OUTDIR
# COUNTER is the stop counter the board shows before the run; it must be odd.
set -eu
[ $# -eq 5 ] || { sed -n 3p "$0"; exit 2; }
C=$1 DEV=$2 KEY=$3 V=$4 OUT=$5
[ $((C % 2)) -eq 1 ] || { echo "counter $C is even: trip the agent first"; exit 2; }
mkdir "$OUT"
echo "$C" > "$OUT/base"
for i in 1 2 3 4 5 6; do "$V" nonce > "$OUT/n$i.txt"; done
rel() { # name device epoch key
    mkdir -p "$OUT/$1"
    printf 'device %s\nepoch %s\n' "$2" "$3" > "$OUT/$1/release"
    openssl dgst -sha256 -sign "$4" -out "$OUT/$1/release.sig" "$OUT/$1/release"
}
openssl ecparam -name prime256v1 -genkey -noout -out "$OUT/other.pem"
rel first "$DEV" $((C + 1)) "$KEY"          # steps 2 and 7a (used again)
# another device, same length: a valid name that is not this one
case $DEV in *X) other=${DEV%?}Y ;; *) other=${DEV%?}X ;; esac
rel other-device "$other" $((C + 3)) "$KEY" # 7b
rel other-key "$DEV" $((C + 3)) "$OUT/other.pem" # 7c
rel second "$DEV" $((C + 5)) "$KEY"         # step 8
rm "$OUT/other.pem"
(cd "$OUT" && find . -type f ! -name SHA256SUMS | sort | xargs sha256sum > SHA256SUMS)
echo "kit for counter $C in $OUT"
