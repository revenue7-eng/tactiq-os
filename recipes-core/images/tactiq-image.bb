# TactiQ OS — PRODUCTION image profile (base)
# ============================================================================
# This recipe is the base of the image family. It defines the component set
# that ships to a device: no interactive login path, no SSH server, no policy
# management tooling, no bring-up utilities.
#
# The development profile (`tactiq-image-dev.bb`) requires this file and adds
# to it. A component present here reaches both profiles; a component present
# only in the development recipe cannot reach production by omission. This is
# the inverse of the previous arrangement, where production was derived from
# the development profile by removal and any forgotten `:remove` shipped a
# development component to a device.
#
# Build: MACHINE=tactiq-rock5a bitbake tactiq-image
# ============================================================================
SUMMARY = "TactiQ OS — production profile"
LICENSE = "MIT"

inherit core-image
inherit selinux-image

# /etc/tactiq-release is written by the image, not by a package: see the class.
inherit tactiq-release-identity

# ---------------------------------------------------------------------------
# Base: core-image-minimal (no kernel-modules group!)
# ---------------------------------------------------------------------------
IMAGE_INSTALL:append = " \
    packagegroup-core-boot \
"

# ---------------------------------------------------------------------------
# Kernel modules: only what the runtime needs (instead of kernel-modules
# which pulls in all ~500 modules built for the kernel).
# ---------------------------------------------------------------------------
# Crypto — required for TPM, mTLS, dm-verity
IMAGE_INSTALL:append = " \
    kernel-module-af-alg \
    kernel-module-algif-rng \
"

# Netfilter — required for the iptables firewall
IMAGE_INSTALL:append = " \
    kernel-module-ip-tables \
    kernel-module-ip6-tables \
    kernel-module-iptable-filter \
    kernel-module-iptable-nat \
    kernel-module-iptable-mangle \
    kernel-module-nf-conntrack \
    kernel-module-nf-nat \
    kernel-module-nf-defrag-ipv4 \
    kernel-module-nf-defrag-ipv6 \
    kernel-module-nf-reject-ipv4 \
    kernel-module-x-tables \
    kernel-module-xt-conntrack \
    kernel-module-xt-state \
    kernel-module-xt-tcpudp \
"
# NOTE(6.18): kernel-module-nfnetlink intentionally absent above —
# CONFIG_NETFILTER_NETLINK is builtin (=y) in the 6.18 linux-yocto config,
# so no module package is generated; nfnetlink is compiled into Image.

# ---------------------------------------------------------------------------
# Networking (required for mTLS attestation)
# ---------------------------------------------------------------------------
# No SSH server: the development profile adds one. A production image has no
# interactive login path.
IMAGE_INSTALL:append = " \
    openssl \
    openssl-bin \
    ca-certificates \
    chrony \
    iproute2 \
    iptables \
"

# ---------------------------------------------------------------------------
# TactiQ components
# ---------------------------------------------------------------------------
IMAGE_INSTALL:append = " \
    tactiq-agent \
    tactiq-config \
    tactiq-netperm \
    tactiq-cartridge-anchor \
"
# IMA measures and does not appraise: a release image carries the measurement
# rules of the development policy and no appraise rule
# (tactiq-ima-measure-policy). An image that signs its rootfs (ima-evm-rootfs,
# the development profile) installs its own policy, with the same measurement
# rules and appraisal, and does not get this package.
#
# The kernel accepts a custom policy only when the policy file itself carries
# an IMA signature that verifies against the .ima keyring ("signed policy file
# required"), and systemd freezes the boot when the load fails. On 20.11.2026 a
# release image built with the policy unsigned and without /etc/keys froze at
# 2.3 s (cause=IMA-signature-required). So the release signs that one file
# with the release IMA signer (IMA_EVM_PRIVKEY, a keygate anchor) and installs
# the signer certificate (IMA_EVM_X509, ima-evm-keys) where the kernel loads
# it into .ima (/etc/keys/x509_ima.der). Nothing else in the rootfs is signed
# and nothing is appraised. scripts/check-release-no-dev.py refuses a release
# rootfs where either half is missing.
#
# Evaluated when IMAGE_INSTALL is read, after a recipe that requires this one
# has set IMAGE_CLASSES.
IMAGE_INSTALL:append = " ${@'' if bb.utils.contains('IMAGE_CLASSES', 'ima-evm-rootfs', True, False, d) else 'tactiq-ima-measure-policy ima-evm-keys'}"
do_rootfs[depends] += "ima-evm-utils-native:do_populate_sysroot"

# After do_image's body and before do_image_<type> packs the filesystem, the
# same point at which the development image signs its policy
# (tactiq_ima_policy_mode). The policy is packaged at 0600 and labelled by the
# build-time setfiles pass before this runs, so the portable signature covers
# the mode and label it ships with. An image with ima-evm-rootfs signs its own
# policy and is left alone here.
tactiq_ima_release_sign_policy() {
    if [ "${@bb.utils.contains('IMAGE_CLASSES', 'ima-evm-rootfs', '1', '', d)}" = "1" ]; then
        return 0
    fi
    policy="${IMAGE_ROOTFS}${sysconfdir}/ima/ima-policy"
    [ -f "$policy" ] || bbfatal "tactiq-ima-measure-policy is in the image but $policy is not"
    [ -e "${IMAGE_ROOTFS}${sysconfdir}/keys/x509_ima.der" ] || \
        bbfatal "no ${sysconfdir}/keys/x509_ima.der in the image: IMA_EVM_X509 (${IMA_EVM_X509}) does not exist, and the kernel could not verify the policy"
    evmctl sign --imasig --portable -a sha256 --key "${IMA_EVM_PRIVKEY}" "$policy"
}
do_image[postfuncs] += "tactiq_ima_release_sign_policy"
do_image[file-checksums] += "${@'${IMA_EVM_PRIVKEY}:%s' % os.path.exists('${IMA_EVM_PRIVKEY}')}"
# Tool path: agentgateway, asking tactiq-stop before every tool call.
# The three come as one: agentgateway needs its config, and the config sends
# every call to tactiq-stop (RDEPENDS in their recipes). Up to the release
# after v2.1.0-rc15 they were in the development image only, because a
# release image had no operator channel: trip and recover needed a shell.
# The channel needs none now. The operator stops the agent with the physical
# stop input (tactiq-stop-input.service, gpio-keys KEY_STOP, the device tree
# patch 0007), and lifts the stop with a signed release on a USB flash drive
# read at boot (tactiq-operator-media in tactiq-config,
# tactiq-stop-recover.service). The same drive carries the verifier's nonce
# for the agent (TACTIQ_NONCE_FILE). Without the gateway no process reaches a
# tool (the neverallow in tactiq_fixes); with it every call is asked first and
# the gateway denies when the service is down (failureMode: deny).
#
# Provisioning stays a development-image step, as for the agent's AK: the stop
# counter is defined (tactiq-stop define) under the development image, and a
# release slot finds it in the TPM, with the identity in /data.
IMAGE_INSTALL:append = " agentgateway agentgateway-config tactiq-stop"

# Service users have the numbers of conf/tactiq-service-ids.txt, in the image
# too: files on /data keep a number, not a name (#376). A user of that list
# with another number stops the build. "other" users are not judged: their
# recipes are in another layer, which takes its number from the list.
TACTIQ_SERVICE_IDS = "${LAYERDIR_tactiq-os}/conf/tactiq-service-ids.txt"
ROOTFS_POSTPROCESS_COMMAND += "tactiq_check_service_ids"
do_rootfs[file-checksums] += "${TACTIQ_SERVICE_IDS}:True ${LAYERDIR_tactiq-os}/scripts/check-service-ids.py:True"
tactiq_check_service_ids() {
    python3 -I ${LAYERDIR_tactiq-os}/scripts/check-service-ids.py --ids "${TACTIQ_SERVICE_IDS}" \
        --etc "${IMAGE_ROOTFS}${sysconfdir}" || bbfatal "a service user has a number that is not its own"
}

# The journal anchor's peer table (tactiq-attest DDR-008): which uid may hand
# a head for which journal, by uid, as the service reads it. uids are given
# by useradd at build time, so the table is written from this rootfs's
# passwd, by name. One entry per writer, user=journal[+seal][+epoch]; a layer
# that adds a writer (the witness, in the Edge layer) appends its entry. The
# hook does nothing in an image without tactiq-anchor (the release, until the
# service is moved there), and fails the build when a named user is missing,
# rather than leave a writer out of the table.
TACTIQ_ANCHOR_PEERS ?= "agentgateway=gateway+seal+epoch"
ROOTFS_POSTPROCESS_COMMAND += "tactiq_anchor_peers"
tactiq_anchor_peers() {
    [ -e "${IMAGE_ROOTFS}/opt/tactiq/bin/tactiq-anchor" ] || return 0
    dir="${IMAGE_ROOTFS}${sysconfdir}/tactiq/anchor"
    install -d -m 0755 "$dir"
    out="$dir/peers"
    echo "# uid journal [seal] [epoch]; written at image build from TACTIQ_ANCHOR_PEERS" > "$out"
    for e in ${TACTIQ_ANCHOR_PEERS}; do
        user="${e%%=*}"
        rest="${e#*=}"
        journal="${rest%%+*}"
        flags=""
        case "$rest" in *+*) flags=$(echo "${rest#*+}" | tr '+' ' ') ;; esac
        uid=$(awk -F: -v u="$user" '$1 == u { print $3 }' "${IMAGE_ROOTFS}${sysconfdir}/passwd")
        [ -n "$uid" ] || bbfatal "TACTIQ_ANCHOR_PEERS names user $user, who is not in this image"
        [ "$uid" != "0" ] || bbfatal "TACTIQ_ANCHOR_PEERS names $user with uid 0; the service refuses it"
        echo "$uid $journal $flags" >> "$out"
    done
    chmod 0644 "$out"
}

# ---------------------------------------------------------------------------
# OTA Updates (RAUC A/B)
# ---------------------------------------------------------------------------
IMAGE_INSTALL:append = " rauc"

# Generates /etc/fw_env.config for the boot medium in use; RAUC cannot mark
# a slot good without it. See recipes-bsp/tactiq-fw-env.
IMAGE_INSTALL:append = " tactiq-fw-env"

# ---------------------------------------------------------------------------
# System utilities — minimal set
# ---------------------------------------------------------------------------
IMAGE_INSTALL:append = " \
    bash \
    procps \
"

# util-linux: install only the binaries the runtime uses, not the full
# package (~80 utilities).
IMAGE_INSTALL:append = " \
    util-linux-mount \
    util-linux-umount \
    util-linux-blkid \
    util-linux-lsblk \
    util-linux-findmnt \
    util-linux-dmesg \
    util-linux-hwclock \
    util-linux-losetup \
    util-linux-flock \
    util-linux-nsenter \
    util-linux-unshare \
    util-linux-agetty \
    util-linux-sulogin \
    util-linux-switch-root \
    util-linux-fsck \
    util-linux-fdisk \
"

# ---------------------------------------------------------------------------
# Security: SELinux runtime
#
# Enforcement needs libselinux (C) and the loaded policy. Relabeling of the
# empty /data partition on first boot needs setfiles, which is the only
# RDEPENDS of selinux-autorelabel. Policy management tooling (semodule,
# sesearch, semanage) is not required at runtime and ships only in the
# development profile: the full `policycoreutils` meta package hard-RDEPENDS
# selinux-python, which pulls setools and the whole python3 runtime.
#
# selinux-autorelabel is installed in NEITHER profile: runtime relabeling of
# the root filesystem does not exist on this system by design. The rootfs is
# labeled at build time; a bulk relabel would rewrite security.selinux
# everywhere and invalidate every EVM portable signature.
#
# audit ships in this profile and is not removable: it is an RDEPENDS of
# dbus-1, shadow-base, libsemanage2 and policycoreutils-setfiles. Verified
# 27.08.2026 against buildhistory depends.dot. Do not attempt to strip it;
# removing setfiles breaks /data labelling on first boot.
#
# That package is the library and /etc/libaudit.conf only. The daemon and
# /etc/audit are the separate package auditd, installed below; the
# v2.1.0-rc14 manifest has audit and no auditd. Its rules, the persistent
# log on /data and the bound on its size are in recipes-security/audit.
#
# Measured on the development image on the bench board: a record survives a
# cold restart, and with its rule removed the same event leaves no record
# (2026-11-04, slot B); with the syscall form of the rules, a boot leaves no
# SELinux denial (2026-11-05, slot A, cold start; counted in the journal and
# in audit.log after the last DAEMON_START). NOT ESTABLISHED: anything about
# the release image.
# Package presence in the manifest is not a working audit subsystem.
# External claims about logging must not rely on this line.
# ---------------------------------------------------------------------------
IMAGE_INSTALL:append = " \
    auditd \
    libselinux \
    policycoreutils-setfiles \
    policycoreutils-sestatus \
    refpolicy-targeted \
"

# ---------------------------------------------------------------------------
# Boot infrastructure — kernel devicetree blobs in rootfs /boot/
# ---------------------------------------------------------------------------
# extlinux loads the FDT from a path inside the rootfs (FDT = /boot/<dtb>).
# Without kernel-devicetree in IMAGE_INSTALL the .dtb files are deployed
# only to the boot_a FAT partition via IMAGE_BOOT_FILES (wic mechanism)
# and are absent from the rootfs, which causes extlinux to fail FDT load.
IMAGE_INSTALL:append = " kernel-devicetree"

# ---------------------------------------------------------------------------
# Image features
# ---------------------------------------------------------------------------
IMAGE_FEATURES += "read-only-rootfs"
# package-management is dropped — opkg is not useful on a read-only rootfs.
# ssh-server-openssh is added by the development profile only.

# ---------------------------------------------------------------------------
# Disk space — trimmed
# ---------------------------------------------------------------------------
IMAGE_ROOTFS_EXTRA_SPACE = "65536"
IMAGE_OVERHEAD_FACTOR = "1.15"

# The size of the ext4 must not depend on the build host. oe-core sizes it as
# max(du of IMAGE_ROOTFS * IMAGE_OVERHEAD_FACTOR, IMAGE_ROOTFS_SIZE) plus the
# extra space, and du of one tree differs between file systems. Measured on
# 2026-12-10: the same tree gave 105546 blocks at home and 105537 on a RunPod
# host, so the superblock, group descriptors, a block bitmap and the verity
# root hash differed. A fixed IMAGE_ROOTFS_SIZE above the computed value makes
# the max() take it on every host; tactiq_check_rootfs_size stops the build if
# the tree outgrows it, so host dependence cannot come back unnoticed.
IMAGE_ROOTFS_SIZE = "393216"

python tactiq_check_rootfs_size() {
    import oe.utils
    size_kb = oe.utils.directory_size(d.getVar('IMAGE_ROOTFS')) / 1024
    needed = size_kb * float(d.getVar('IMAGE_OVERHEAD_FACTOR'))
    fixed = int(d.getVar('IMAGE_ROOTFS_SIZE'))
    if needed > fixed:
        bb.fatal("root file system needs %d KiB with overhead, above the fixed "
                 "IMAGE_ROOTFS_SIZE of %d KiB; raise IMAGE_ROOTFS_SIZE, or the "
                 "image size would follow du on this build host" % (needed, fixed))
}
do_image_ext4[prefuncs] += "tactiq_check_rootfs_size"

# The superblock's s_kbytes_written counts what mke2fs wrote, which follows
# the holes of the source files on the build host; the e2fsprogs bbappend
# makes mke2fs leave it at 0 when the time is fixed. This check stops the
# build if an image still carries a count, so the dependence cannot come back
# unnoticed (a changed e2fsprogs, a lost patch, an unset fixed time).
python tactiq_check_kbytes_written() {
    import os, struct
    # The image this task wrote, by name: IMGDEPLOYDIR can also hold the link
    # without the stamp and images left by an earlier run that failed.
    path = os.path.join(d.getVar('IMGDEPLOYDIR'), d.getVar('IMAGE_NAME') + '.ext4')
    with open(path, 'rb') as f:
        f.seek(1024 + 0x178)
        kb = struct.unpack('<Q', f.read(8))[0]
    if kb != 0:
        bb.fatal("%s: s_kbytes_written is %d, not 0; the image depends on how "
                 "the build host wrote it (see the e2fsprogs bbappend)" % (path, kb))
}
do_image_ext4[postfuncs] += "tactiq_check_kbytes_written"

# ---------------------------------------------------------------------------
# Root account is locked
# ---------------------------------------------------------------------------
# The agent and its services run under their SELinux domains; there is no
# interactive root login path on a production image. The account is locked by
# setting an invalid password hash via the extrausers class.
#
# `inherit`, not `INHERIT +=`: INHERIT is resolved at configuration parse
# time. Written inside a recipe it adds the name to the list, but the class
# body never runs, so the `ROOTFS_POSTPROCESS_COMMAND += "set_user_group"`
# in extrausers.bbclass never takes effect and the account is not locked.
# Verify with:
#   bitbake-getvar -r tactiq-image --value ROOTFS_POSTPROCESS_COMMAND
# set_user_group must appear in the output.
inherit extrausers
EXTRA_USERS_PARAMS = "usermod -p '!' root;"

# ---------------------------------------------------------------------------
# Runtime-unneeded leaf packages (no in-image hard-RDEPENDS)
# ---------------------------------------------------------------------------
PACKAGE_EXCLUDE += "shared-mime-info libxml2"

# ---------------------------------------------------------------------------
# dm-verity hash tree
# ---------------------------------------------------------------------------
# image_types_verity is enabled distro-wide; listing the type here is what
# actually produces <image>.verity — the ext4 filesystem followed by its hash
# tree, written as one sequence with --no-superblock. The parameters needed to
# mount it (root hash, salt, block counts) land in <image>.verity-params and
# must travel with the image: without a superblock the artefact does not
# describe itself, so a flashed device cannot be checked against it alone.
#
# IMAGE_TYPEDEP:verity pulls in ext4, which IMAGE_FSTYPES already carries, so
# no extra filesystem is built.
#
# The wks writes rootfs_a from the .ext4.verity artefact and the RAUC bundle
# declares ext4.verity, so the generated tree is the one that reaches the
# device.
IMAGE_FSTYPES += "verity"
addtask image_wic after image_verity

# dm-verity presents the root device with a logical block size equal to its
# data block size (4096), and ext4 cannot mount a filesystem whose block size
# is smaller than that ("bad block size 1024"). mke2fs picks 1024-byte blocks
# for filesystems under 512 MB, which this rootfs is, so the block size is
# fixed here. -i 4096 is the oe-core default for ext4 and is kept.
#
# The same rootfs tree must give the same ext4, so that the same inputs give
# the same verity root hash. oe-core runs mkfs.ext4 and then fsck.ext4 -pfD
# with nothing fixed: mkfs picks a random filesystem UUID and directory hash
# seed and writes the current time into the superblock, and fsck writes the
# current time again (last write, last checked). Two runs over one tree then
# differ, tactiq-slot-dtb restored from sstate carries the root hash of an
# earlier run, and the check in image_types_bootext4.bbclass stops the build.
# -U and -E hash_seed fix the first two; E2FSPROGS_FAKE_TIME (mkfs) and
# E2FSCK_TIME (fsck) fix the time. Nothing reads this UUID: the wks copies
# the partition raw and the kernel mounts /dev/dm-0.
TACTIQ_ROOTFS_FS_UUID ?= "5e2f0d7a-1c3b-4f6e-9a8d-2b7c4e1f0a93"
EXTRA_IMAGECMD:ext4 = "-i 4096 -b 4096 -U ${TACTIQ_ROOTFS_FS_UUID} -E hash_seed=${TACTIQ_ROOTFS_FS_UUID}"
export E2FSPROGS_FAKE_TIME = "${REPRODUCIBLE_TIMESTAMP_ROOTFS}"
export E2FSCK_TIME = "${REPRODUCIBLE_TIMESTAMP_ROOTFS}"

# tactiq-slot-dtb needs these parameters before this image completes: the FIT
# it feeds goes into the boot partition of this image, so do_image_complete
# cannot be the handoff (a cycle). This task publishes the parameters file to
# DEPLOY_DIR_IMAGE right after do_image_verity, under a fixed name:
# <image>-<machine>.ext4.verity-params.
#
# Not an sstate task. Restored from sstate, it published the parameters of a
# rootfs from an earlier run while do_image_verity built a new one (the ext4
# was not bit-reproducible before the settings above, so the root hash
# differed between runs), and the
# slot built from that device tree failed verity at boot. As a plain task it
# only ever copies the parameters of the rootfs this build directory made.
do_deploy_verity_params() {
    src="${IMGDEPLOYDIR}/${IMAGE_LINK_NAME}.ext4.verity-params"
    [ -e "$src" ] || bbfatal "no verity parameters at $src"
    install -d "${DEPLOY_DIR_IMAGE}"
    install -m 0644 "$src" "${DEPLOY_DIR_IMAGE}/${PN}-${MACHINE}.ext4.verity-params"
}
addtask do_deploy_verity_params after do_image_verity before do_image_complete

# Boot partition image, built as a type of this recipe so that it can be
# ordered after do_image_verity. See classes-recipe/image_types_bootext4.bbclass.
inherit image_types_bootext4
IMAGE_FSTYPES += "bootext4"
IMAGE_TYPEDEP:wic:append = " bootext4"

# ---------------------------------------------------------------------------
# Network posture (decision)
# ---------------------------------------------------------------------------
# The production image carries no general-purpose HTTP client (curl ships
# only in the development profile, see tactiq-image-dev.bb) and no active
# network configuration for Ethernet. Networking is configured per
# deployment, explicitly, with no default route.
