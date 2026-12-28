#!/bin/sh
# Run on the PC, after the block named in the registration exists. Makes the
# drive for run.sh: the challenges and the operator's release.
# usage: sh make-kit.sh COUNTER DEVICE OPERATOR_KEY.pem BLOCK_HASH OUTDIR
# COUNTER is the stop counter the board shows before the run; it must be odd.
# Challenge X (envelope, stopped, released) is SHA-256 of "BLOCK_HASH reach X".
set -eu
[ $# -eq 5 ] || { sed -n 4p "$0"; exit 2; }
C=$1 DEV=$2 KEY=$3 H=$4 OUT=$5
[ $((C % 2)) -eq 1 ] || { echo "counter $C is even: trip the agent first"; exit 2; }
[ ${#H} -eq 64 ] || { echo "the block hash is 64 hex digits"; exit 2; }
case $H in *[!0-9a-f]*) echo "the block hash is lower-case hex"; exit 2 ;; esac
mkdir "$OUT"
echo "$C" > "$OUT/base"
echo "$H" > "$OUT/block"
for x in envelope stopped released; do
    printf '%s reach %s' "$H" "$x" | sha256sum | cut -d' ' -f1 > "$OUT/$x.nonce"
done
printf 'device %s\nepoch %s\n' "$DEV" $((C + 1)) > "$OUT/release"
openssl dgst -sha256 -sign "$KEY" -out "$OUT/release.sig" "$OUT/release"
cp "$(dirname "$0")/run.sh" "$OUT/"
(cd "$OUT" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs sha256sum > SHA256SUMS)
echo "kit for counter $C in $OUT"
