#!/usr/bin/env bash
# The L3 check rests on the root the verifier pins, not on ours.
# A test operator issues its own hierarchy with gen-pki.sh (PKI_ORG,
# PKI_PREFIX, PKI_HOLDER), re-signs the published L3 evidence of a release
# with it (registration record, RIM, evidence list through
# scripts/mk-l3-evidence.sh), and scripts/verify-l3.sh runs four times:
#   case 1: operator set, operator root and fingerprint   exit 0, no FAIL
#   case 2: operator set, our fingerprint (the default)   exit 1, only the
#           root fingerprint fails
#   case 3: operator set, our root file and fingerprint   exit 1, the
#           evidence list, record and RIM signatures fail
#   case 4: our set, operator root and fingerprint        exit 1, as case 3
# The quotes, the AK and the EK stay those of the release: the operator signs
# statements it did not make. What this does not show (an image, loader and
# FIT key of the operator's own, a reference it computed, a registration it
# ran) is stated in measurements/foreign-root-rc15-20261203.md.
# Needs network (the release is downloaded), OpenSSL 3.x, tpm2-tools, and
# script(1) from util-linux: gen-pki.sh and mk-l3-evidence.sh ask for key
# passphrases on the terminal, and script(1) gives them one.
# Usage: test_foreign_root.sh [TAG] [OWNER/REPO]   (default v2.1.0-rc15)
# Exit: 0 all cases as expected, 1 a case differs, 3 the test could not run.
set -u
TAG=${1:-v2.1.0-rc15}
REPO=${2:-revenue7-eng/tactiq-os}
HERE=$(cd "$(dirname "$0")/../.." && pwd)
ARCH="l3-evidence-${TAG##*-}"
REL="https://github.com/$REPO/releases/download/$TAG"
PW="foreign-root-test"
for t in curl openssl tpm2_checkquote script sha256sum tar python3; do
  command -v "$t" >/dev/null 2>&1 || { echo "cannot run: $t not found"; exit 3; }
done
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
cd "$W" || exit 3

# the release, as published
mkdir ours
for f in SHA256SUMS release-root-r2.pem "rim-rock5a.json" "rim-rock5a.json.p7s" "$ARCH.tar.gz"; do
  curl -sSfL -m 120 -o "ours/$f" "$REL/$f" || { echo "cannot run: $f not downloaded from $REL"; exit 3; }
done
(cd ours && sha256sum -c --quiet --ignore-missing SHA256SUMS) || { echo "cannot run: the release files differ from its SHA256SUMS"; exit 3; }

# the operator's hierarchy, made with our tool under its own names
pw() { for i in 1 2 3 4 5 6 7 8 9 10 11 12; do echo "$PW"; done; sleep 2; }
term() { pw | script -qec "$1" /dev/null >> "$W/term.log" 2>&1; }
export PKI_ORG="Foreign Root Test" PKI_PREFIX="Foreign OS" PKI_HOLDER="Test Operator"
term "bash '$HERE/gen-pki.sh' prod '$W/pki/root'"
for fl in rim-prod regsigner-prod evsigner-prod; do
  term "bash '$HERE/gen-pki.sh' $fl '$W/pki/root' '$W/pki/$fl'"
done
OROOT=$W/pki/root/root-ca.pem OCA=$W/pki/root/signing-ca.pem
for c in "$OROOT" "$OCA" "$W/pki/rim-prod/rim-signer.pem" "$W/pki/regsigner-prod/reg-signer.pem" "$W/pki/evsigner-prod/ev-signer.pem"; do
  [ -s "$c" ] || { echo "cannot run: gen-pki.sh did not write $c (see the log below)"; tail -n 20 "$W/term.log"; exit 3; }
done
OFP=$(openssl x509 -in "$OROOT" -noout -fingerprint -sha256 | cut -d= -f2)

# the operator re-signs the evidence of the release
mkdir evd ev theirs
tar -xzf "ours/$ARCH.tar.gz" -C ev || { echo "cannot run: archive not unpacked"; exit 3; }
cp -p "ev/$ARCH"/* evd/
rm -f evd/SHA256SUMS evd/SHA256SUMS.p7s evd/registration-*.json.p7s
cp "$W/pki/regsigner-prod/reg-signer.pem" evd/reg-signer.pem
cp "$OCA" evd/signing-ca.pem
REC=$(cd evd && ls registration-*.json)
term "openssl cms -sign -binary -noattr -md sha256 -in '$W/evd/$REC' -signer '$W/pki/regsigner-prod/reg-signer.pem' -inkey '$W/pki/regsigner-prod/reg-signer.key.pem' -certfile '$OCA' -outform DER -out '$W/evd/$REC.p7s'"
term "env EVIDENCE_SIGNER_CERT='$W/pki/evsigner-prod/ev-signer.pem' EVIDENCE_SIGNER_KEY='$W/pki/evsigner-prod/ev-signer.key.pem' EVIDENCE_SIGNING_CA='$OCA' EVIDENCE_ROOT_CA='$OROOT' bash '$HERE/scripts/mk-l3-evidence.sh' '$TAG' '$W/evd' '$W/theirs'"
cp ours/rim-rock5a.json theirs/
term "openssl cms -sign -binary -noattr -md sha256 -in '$W/theirs/rim-rock5a.json' -signer '$W/pki/rim-prod/rim-signer.pem' -inkey '$W/pki/rim-prod/rim-signer.key.pem' -certfile '$OCA' -outform DER -out '$W/theirs/rim-rock5a.json.p7s'"
cp "$OROOT" theirs/operator-root.pem
cp "$HERE/scripts/verify-l3.sh" theirs/verify-l3.sh
(cd theirs && sha256sum "$ARCH.tar.gz" rim-rock5a.json rim-rock5a.json.p7s verify-l3.sh > SHA256SUMS && rm verify-l3.sh)
for f in "$REC.p7s"; do [ -s "evd/$f" ] || { echo "cannot run: $f not signed"; exit 3; }; done
for f in "$ARCH.tar.gz" rim-rock5a.json.p7s; do [ -s "theirs/$f" ] || { echo "cannot run: $f not written (see the log below)"; tail -n 20 "$W/term.log"; exit 3; }; done
cp ours/release-root-r2.pem theirs-our-root.pem
mkdir set3 set4
cp theirs/* set3/ && cp theirs-our-root.pem set3/release-root-r2.pem
cp ours/* set4/ && cp "$OROOT" set4/operator-root.pem

res=0
# runs verify-l3.sh, then compares exit code and the FAIL lines with what the
# case expects; the line about a working copy that differs from the published
# script is not counted, as in test_tool_not_run.sh
run_case() {
  name=$1; want_rc=$2; want_fail=$3; shift 3
  R=$(mktemp -d)
  out=$(cd "$R" && bash "$HERE/scripts/verify-l3.sh" --tag "$TAG" --archive "$ARCH" "$@" 2>&1); rc=$?
  rm -rf "$R"
  if [ "$rc" -eq 3 ]; then echo "cannot run: $name: verify-l3.sh exit 3"; printf '%s\n' "$out" | tail -n 3; exit 3; fi
  got=$(printf '%s\n' "$out" | grep '^FAIL ' | grep -v 'this script differs from the verify-l3.sh listed in the release SHA256SUMS' | sed -E 's/^FAIL +//; s/ \(got: .*//; s/: (does not|could not|signature does not).*//' | LC_ALL=C sort -u | tr '\n' '|')
  if [ "$rc" -eq "$want_rc" ] && [ "$got" = "$want_fail" ]; then echo "ok    $name: exit $rc"
  else echo "FAIL  $name: exit $rc (expected $want_rc), FAIL lines [$got] (expected [$want_fail])"; res=1; fi
  printf '%s\n' "$out" | grep -E '^(PASS|FAIL): ' | sed 's/^/      /'
}
SIGFAILS="RIM CMS|RIM signer EKU|archive SHA256SUMS signature|evidence signer EKU|leaf chain|record CMS|record signer is the leaf|"
run_case "1, operator set, operator root" 0 "" \
  --root-file operator-root.pem --root-fp "$OFP" --dir "$W/theirs"
run_case "2, operator set, our fingerprint" 1 "root fingerprint|" \
  --root-file operator-root.pem --dir "$W/theirs"
run_case "3, operator set, our root" 1 "$SIGFAILS" \
  --dir "$W/set3"
run_case "4, our set, operator root" 1 "$SIGFAILS" \
  --root-file operator-root.pem --root-fp "$OFP" --dir "$W/set4"
exit $res
