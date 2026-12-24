#!/bin/sh
# Repeat the check of this run. usage: sh check.sh STOP_VERIFY ENVELOPE_VERIFY
# (tactiq-stop-verify and tactiq-envelope-verify of tactiq-attest 5ab2cbf)
# First everything on the partition, as registered; then the same without the
# start of TPM reset 697, which the registration does not know (see the report).
[ $# -eq 2 ] || { sed -n 2p "$0"; exit 2; }
sv=$(realpath "$1") ev=$(realpath "$2")
cd "$(dirname "$0")" || exit 2
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
tar -C "$t" -xzf records.tgz
r=$t/records p=../release-stop-prereg-20261224
run() {
    python3 -B $p/check.py "$r/tactiq" "$r/kit" "$r/rc16-baseline.txt" --ak ak.pub \
        --pcr-ref $p/pcr-ref.json --other-ref ../stop-acceptance-board-20261222/pcr-ref-accept-20261222.json \
        --slot B --stop-verify "$sv" --envelope-verify "$ev" 2>&1 | sed "s#$t/##g"
}
echo "== everything on the partition"; run
rm "$r"/tactiq/audit/139770986* "$r/tactiq/stop/receipts/00000000000000008160-boot-2.tqsr"
echo "== without the start of reset 697"; run
