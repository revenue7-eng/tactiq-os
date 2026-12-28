#!/usr/bin/env bash
#
# rebuild-boot.sh: build the boot loader and the kernel of the TactiQ OS
# development image from published source on your own machine, and compare
# the result with the published SHA-256 sums.
#
# This is the short form of INDEPENDENT_VERIFICATION.md section 5: the same
# revision, layers and configuration, three of its six files, 875 build tasks
# instead of 6075. It needs no board and no key.
#
# Usage, as an ordinary user (bitbake refuses root):
#   rebuild-boot.sh [--dry-run] [work-dir]        default: ~/tactiq-rebuild
#
#   --dry-run   prepare everything, let bitbake plan the build, build nothing
#
# After a network failure run the same command again: finished steps and
# finished build tasks are kept. The script itself writes only to the work
# directory and removes nothing.
#
# Exit: 0 all three files match, 1 at least one differs, 2 no result.
#
set -euo pipefail

REPO=https://github.com/revenue7-eng/tactiq-os.git
REV=3915f5f
# INDEPENDENT_VERIFICATION.md section 5.6
EXPECTED='ed1dbc4035768fd76cf8fe916a546bb0bade5b3c03920b4c5ec8979ccaa62281  Image
f7e0a56d40b8ab9c607ff81b2c34461fbd267dda03c068c4c4155653c709b08e  u-boot.itb
cd6c6984d4d9787a868bdf20aaad437a5810fb02675274dc9ff5e23d16ac3310  idbloader.img'
PACKAGES="build-essential chrpath cpio curl debianutils diffstat file gawk gcc git libacl1 locales lz4 python3 python3-git python3-jinja2 python3-pexpect python3-subunit rpcsvc-proto socat texinfo unzip wget xz-utils zstd"

stop() { printf '\nSTOP: %s\n' "$*" >&2; exit 2; }
step() { printf '\n== %s\n' "$*"; }

DRY=0
WORK=
for A in "$@"; do
  case "$A" in
    --dry-run) DRY=1;;
    -h|--help) sed -n '3,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0;;
    -*) stop "unknown option $A";;
    *) [ -z "$WORK" ] || stop "one work directory, please"; WORK="$A";;
  esac
done
WORK="${WORK:-$HOME/tactiq-rebuild}"

step "1/5 this machine"
[ "$(id -u)" -ne 0 ] || stop "run as an ordinary user: bitbake refuses to run as root"
[ "$(uname -m)" = x86_64 ] || stop "x86_64 needed, this is $(uname -m): the sums were recorded on x86_64 only"
MISSING=
for T in chrpath cpio curl diffstat file g++ gawk gcc git lz4c make makeinfo patch perl python3 rpcgen socat unzip wget xz zstd pzstd; do
  command -v "$T" >/dev/null || MISSING="$MISSING $T"
done
grep -qi '^en_US\.utf-\?8$' <<< "$(locale -a 2>/dev/null)" || MISSING="$MISSING locale:en_US.UTF-8"
[ -z "$MISSING" ] || stop "not found:$MISSING
On Ubuntu 24.04:
  sudo apt-get update
  sudo apt-get install -y $PACKAGES
  sudo locale-gen en_US.UTF-8"
# Ubuntu 23.10 and later forbid unprivileged user namespaces through
# AppArmor; bitbake isolates its build tasks from the network with them.
python3 - <<'P' || stop "user namespaces are blocked, and bitbake needs them.
On Ubuntu 24.04, until the next reboot:
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
Afterwards set it back to 1, or reboot."
import ctypes, os, sys
uid = os.getuid()
if ctypes.CDLL(None, use_errno=True).unshare(0x10000000) != 0:
    sys.exit(1)
try:
    open("/proc/self/uid_map", "w").write("%d %d 1" % (uid, uid))
except OSError:
    sys.exit(1)
sys.exit(os.getuid() != uid)
P
mkdir -p "$WORK"
WORK="$(cd "$WORK" && pwd)"
case "$WORK" in *[!A-Za-z0-9/._-]*) stop "bitbake needs a plain path (letters, digits, . _ -), not $WORK";; esac
FS="$(stat -f -c %T "$WORK")"
case "$FS" in v9fs|fuseblk|nfs|msdos|cifs|smb2) stop "$WORK is on $FS. Choose a directory on a local Linux file system";; esac
OS="$(. /etc/os-release; echo "${PRETTY_NAME:-unknown}")"
CPU="$(nproc)"
RAM="$(awk '/^MemTotal/{printf "%.0f", $2/1048576}' /proc/meminfo)"
echo "$OS, $CPU threads, $RAM GB RAM, $(df -h --output=avail "$WORK" | tail -1 | tr -d ' ') free in $WORK"

step "2/5 source at $REV"
[ -d "$WORK/tactiq-os/.git" ] || git clone -q "$REPO" "$WORK/tactiq-os"
git -C "$WORK/tactiq-os" checkout -q "$REV"
[ -z "$(git -C "$WORK/tactiq-os" status --porcelain)" ] || stop "$WORK/tactiq-os has local changes"
git -C "$WORK/tactiq-os" log -1 --format='%H'

step "3/5 layers at the revisions in integration/LAYERS.lock"
# One layer is put together with "git am". A commit signature required by the
# user's own git configuration would stop it.
GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false \
  "$WORK/tactiq-os/scripts/setup-layers.sh" "$WORK/layers" || stop "a layer is missing, see the message above.
If it was a download, run the same command again."
"$WORK/tactiq-os/scripts/check-layers.sh" --check "$WORK/layers" || stop "the layers are not the recorded ones"

step "4/5 build"
CONF="$WORK/build/conf/local.conf"
if [ ! -e "$WORK/build/conf/.rebuild-boot" ]; then
  [ ! -e "$CONF" ] || stop "$WORK/build was not made by this script. Choose another work directory"
  "$WORK/tactiq-os/scripts/init-build.sh" "$WORK/layers" "$WORK/build" >/dev/null
  # Section 5.3: the two lines of the recorded build, and the optional
  # source mirror. Revisions are checked against the recipes either way.
  printf '%s\n' 'TACTIQ_VERITY_IMAGE = "tactiq-image-dev"' \
    'TACTIQ_RAUC_ALLOW_LATE_FALLBACK = "1"' \
    'PREMIRRORS:prepend = "git://.*/.* https://downloads.yoctoproject.org/mirror/sources/ \n"' >> "$CONF"
  : > "$WORK/build/conf/.rebuild-boot"
fi
# bitbake takes the kernel's repository from the mirror as one large file and
# fetches it slowly; curl can also continue it after a failure.
K=git2_git.yoctoproject.org.linux-yocto.git.tar.gz
if [ "$DRY" -eq 0 ] && [ ! -e "$WORK/build/downloads/$K.done" ]; then
  echo "fetching the kernel source"
  mkdir -p "$WORK/build/downloads"
  curl -fL -C - --retry 5 -o "$WORK/build/downloads/$K" "https://downloads.yoctoproject.org/mirror/sources/$K" \
    || stop "the kernel source was not fetched. Run the same command again"
  touch "$WORK/build/downloads/$K.done"
fi
export LANG=en_US.UTF-8
unset BBPATH BB_ENV_PASSTHROUGH_ADDITIONS TEMPLATECONF SSTATE_DIR DL_DIR SSTATE_MIRRORS MACHINE DISTRO
START="$(date +%s)"
# Up to the compiler's output and no further. The steps after it only copy
# these files, but in this configuration they also wait for a scan against the
# CVE databases, which are large and have no part in the comparison.
TARGETS="u-boot-rockchip:do_compile virtual/kernel:do_compile"
set +eu
. "$WORK/layers/openembedded-core/oe-init-build-env" "$WORK/build" >/dev/null
RC=$?
set -eu
[ "$RC" -eq 0 ] || stop "the build environment did not start"
if [ "$DRY" -eq 1 ]; then
  bitbake -n $TARGETS || stop "bitbake cannot plan the build"
  printf '\nDry run: nothing was built and nothing compared.\n'
  exit 2
fi
# Build time over all runs up to the one that finished, interrupted ones too.
count() {
  [ -e "$WORK/build/.finished" ] && return
  echo $(( $(cat "$WORK/build/.seconds" 2>/dev/null || echo 0) + $(date +%s) - START )) > "$WORK/build/.seconds"
}
trap 'count; exit 2' INT TERM
RC=0
bitbake $TARGETS || RC=$?
trap - INT TERM
count
[ "$RC" -eq 0 ] || stop "the build did not finish, see the messages above.
If it was a download, run the same command again."
: > "$WORK/build/.finished"

step "5/5 compare"
UB="$(bitbake-getvar -q -r u-boot-rockchip --value B)" && KB="$(bitbake-getvar -q -r virtual/kernel --value B)" \
  || stop "bitbake does not say where the files are"
BAD=0
ROWS=
while read -r WANT NAME; do
  case "$NAME" in Image) F="$KB/arch/arm64/boot/Image";; *) F="$UB/$NAME";; esac
  [ -f "$F" ] || stop "$F is missing"
  GOT="$(sha256sum < "$F" | cut -d' ' -f1)"
  if [ "$GOT" = "$WANT" ]; then V=match; else V=DIFFERS; BAD=1; fi
  ROWS="$ROWS$(printf '%-8s %-14s %s' "$V" "$NAME" "$GOT")
"
done <<< "$EXPECTED"
REPORT="$WORK/report.txt"
{
  echo "TactiQ OS, boot loader and kernel rebuilt at $(git -C "$WORK/tactiq-os" rev-parse HEAD)"
  printf '%s' "$ROWS"
  echo "host: $OS, $CPU threads, $RAM GB RAM"
  echo "build: $(( ($(cat "$WORK/build/.seconds") + 59) / 60 )) min, $(du -sh "$WORK" 2>/dev/null | cut -f1) on disk"
} | tee "$REPORT"
echo
if [ "$BAD" -eq 0 ]; then
  echo "The source you can read gives the published boot loader and kernel"
  echo "of the development image. The release image is signed with other keys."
else
  echo "At least one file differs. That is a finding, please keep $WORK."
fi
echo "Match or not, please send $REPORT:"
echo "  https://github.com/revenue7-eng/tactiq-os/issues"
exit "$BAD"
