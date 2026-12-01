#!/usr/bin/env bash
# A tool that cannot run must not read as a failed check.
# scripts/verify-l3.sh is run with tpm2_checkquote replaced by a stub that
# exits 127 ("command not found"). Expected: exit 3 and no FAIL line.
#   case A: the stub fails every call, the start-up check must catch it
#   case B: the stub answers --version and fails the real calls, so the
#           guard at the call itself must catch it
# Needs network: the release is downloaded as in an ordinary run.
# Usage: test_tool_not_run.sh [TAG]   (default v2.1.0-rc15)
set -u
TAG=${1:-v2.1.0-rc15}
HERE=$(cd "$(dirname "$0")/../.." && pwd)
res=0
run_case() {
  name=$1; stub=$2
  S=$(mktemp -d)
  printf '%s\n' "$stub" > "$S/tpm2_checkquote"
  chmod +x "$S/tpm2_checkquote"
  out=$(PATH="$S:$PATH" bash "$HERE/scripts/verify-l3.sh" --tag "$TAG" 2>&1); rc=$?
  rm -rf "$S"
  # a changed copy not yet in a release is rightly reported as differing from
  # the published one; that single line is not counted
  nf=$(printf '%s\n' "$out" | grep '^FAIL ' | grep -vc 'this script differs from the verify-l3.sh listed in the release SHA256SUMS')
  if [ "$rc" -eq 3 ] && [ "$nf" -eq 0 ]; then echo "ok    $name: exit 3, no FAIL line"
  else echo "FAIL  $name: exit $rc, FAIL lines $nf (expected exit 3 and none)"; res=1; fi
}
run_case "A, tool never runs" '#!/bin/sh
exit 127'
run_case "B, tool runs only for --version" '#!/bin/sh
[ "$1" = --version ] && { echo "tpm2-tools stub"; exit 0; }
exit 127'
exit $res
