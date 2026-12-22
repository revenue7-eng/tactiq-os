#!/bin/sh
# Re-runs the checks of stop-acceptance-board-20261222.md.
# usage: sh check.sh /path/to/tactiq-stop-verify
# The first run is expected to fail on step 9 and on what follows from it, and
# on nothing else; the second is expected to pass.
set -u
V=${1:?usage: sh check.sh /path/to/tactiq-stop-verify}
cd "$(dirname "$0")" || exit 2
REF=pcr-ref-accept-20261222.json
bad=0
for d in run kit input input-kit; do
    (cd $d && sha256sum -c --quiet SHA256SUMS) || bad=1
done
a=$(python3 ../stop-acceptance-prereg-20261222/check.py run kit --verifier "$V" \
    --pcr-ref $REF --slot B --other-ref pcr-ref-anchor-20261220.json --ak ak.pub)
echo "$a"
f=$(echo "$a" | grep '^FAIL' | sed 's/  \[.*//')
want='FAIL step 9: the input moved the counter once
FAIL step 9: 403, TQSR stop receipt
FAIL step 9: writes +0
FAIL step 9: receipt kept
FAIL r6: VERDICT     STOPPED, counter 8159
FAIL whole run: six writes and no other (1, 3, 4c, 5, 8a, 8d)
FAIL control: an interval across lifts refused'
[ "$f" = "$want" ] || { echo "the first run differs from the report"; bad=1; }
echo
python3 ../stop-input-prereg-20261222/check.py input input-kit --verifier "$V" \
    --pcr-ref $REF --slot B --ak ak.pub || bad=1
echo
[ $bad = 0 ] && echo "AS REPORTED" || echo "NOT AS REPORTED"
exit $bad
