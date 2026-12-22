#!/bin/sh
# Run on the PC. usage: sh make-kit.sh COUNTER /path/to/tactiq-stop-verify OUTDIR
# COUNTER is the stop counter the board shows; it must be even (agent released).
set -eu
[ $# -eq 3 ] || { sed -n 2p "$0"; exit 2; }
[ $(($1 % 2)) -eq 0 ] || { echo "counter $1 is odd: the agent is stopped"; exit 2; }
mkdir "$3"
echo "$1" > "$3/base"
for i in 1 2; do "$2" nonce > "$3/n$i.txt"; done
(cd "$3" && sha256sum base n1.txt n2.txt > SHA256SUMS)
echo "kit for counter $1 in $3"
