#!/bin/sh
# After the block named in the registration exists: the verifier's challenges.
# usage: sh make-nonces.sh OUTDIR BLOCK_HASH
# Challenge of boot N: SHA-256 of "BLOCK_HASH rc16 boot N", in ASCII, no newline.
set -eu
[ $# -eq 2 ] || { sed -n 3p "$0"; exit 2; }
OUT=$1 H=$2
[ ${#H} -eq 64 ] || { echo "the block hash is 64 hex digits"; exit 2; }
case $H in *[!0-9a-f]*) echo "the block hash is lower-case hex"; exit 2 ;; esac
[ ! -e "$OUT/block" ] || { echo "$OUT already has its challenges"; exit 2; }
for i in 1 2 3 4 5 6; do
    printf '%s rc16 boot %s' "$H" "$i" | sha256sum | cut -d' ' -f1 > "$OUT/boot$i/nonce"
done
echo "$H" > "$OUT/block"
(cd "$OUT" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | xargs sha256sum > SHA256SUMS)
cat "$OUT"/boot?/nonce
