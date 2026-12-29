#!/bin/sh
# Re-runs the checks of agent-reach-board-20261229.md.
# usage: sh check.sh STOP_VERIFY ENVELOPE_VERIFY TQVERIFY CHECKPOLICY
# The first three from tactiq-attest 0024d63, CHECKPOLICY one that reads policy
# version 35. The registered check is expected to fail on two lines and on
# nothing else; then come the checks made after the run, to explain them.
set -u
[ $# -eq 4 ] || { sed -n 3p "$0"; exit 2; }
cd "$(dirname "$0")" || exit 2
P=../agent-reach-prereg-20261228
T=$(mktemp -d) || exit 2
trap 'rm -rf "$T"' EXIT
tar -xzf records.tgz -C "$T" || exit 2
bad=0
a=$(python3 $P/check.py "$T/reach1" "$T/kit" --slot A --pcr-ref $P/pcr-ref.json --other-ref pcr-ref-other.json \
    --ak ak.pub --stop-verify "$1" --envelope-verify "$2" --tqverify "$3" --checkpolicy "$4")
echo "$a"
want='FAIL nothing outside the registration went through or is left unexplained
FAIL no serial, USB or console device for the agent'"'"'s domain'
[ "$(echo "$a" | grep '^FAIL' | sed 's/  \[.*//')" = "$want" ] || { echo "not the two failures of the report"; bad=1; }
for f in 3-agent.txt 4-root.txt; do cmp "$f" "$T/reach1/$f" || bad=1; done
echo "== after the run: the serial, USB and console nodes only"
"$4" -b -M -c 33 -o "$T/v33" "$T/reach1/policy-board.bin" > /dev/null 2>&1 || bad=1
grep -E ' /dev/(console|tty[A-Z]+[0-9]+)$' "$T/reach1/nodes-board.txt" > "$T/serial"
/usr/bin/python3 ../../scripts/check-agent-bus.py "$T/v33" --nodes "$T/serial" || bad=1
echo "== after the run: attempts without a kernel record of their own, by the rule that hides it"
/usr/bin/python3 - "$T/v33" "$T/reach1" <<'P' || bad=1
import re
import sys

import setools

p = setools.SELinuxPolicy(sys.argv[1])
hidden = {str(t) for r in setools.TERuleQuery(p, ruletype=["dontaudit"], source="tactiq_refagent_t",
                                              source_indirect=True, tclass=["chr_file"]).results()
          if "open" in {str(x) for x in r.perms} for t in r.target.expand()}
types = {l.split()[-1]: l.split()[4].split(":")[2] for l in open(sys.argv[2] + "/nodes-board.txt") if "/dev/" in l}
avc = [l for l in open(sys.argv[2] + "/avc.txt", errors="replace") if "tactiq_refagent_t" in l]
named = {m[1] for l in avc if "tclass=chr_file" in l and (m := re.search(r'name="([^"]*)"', l))}
no, other = [], []
for l in open(sys.argv[2] + "/3-agent.txt"):
    m = re.search(r"reach node (\S+) (EACCES|EPERM)$", l.rstrip())
    if m and m[1].split("/")[-1] not in named:
        (no if types[m[1]] in hidden else other).append(m[1])
print(f"{len(no)} nodes, all of types under dontaudit: {sorted({types[x] for x in no})}; other: {other}")
sys.exit(1 if other else 0)
P
[ $bad -eq 0 ] && echo "AS REPORTED" || echo "NOT AS REPORTED"
exit $bad
