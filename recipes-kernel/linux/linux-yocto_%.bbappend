# TactiQ OS — linux-yocto bbappend (core layer, vendor-agnostic).
#
# Owns two concerns, kept together because they all target linux-yocto
# regardless of which BSP is active:
#   1. Security kernel fragment delivery (tactiq-security.cfg)
#   3. extlinux configuration via tactiq-extlinux-deploy.bbclass
# (Section 2, the kernel pin, is not here; see below.)
#
# Per-vendor adjustments (serial console etc.) are made by overriding
# individual UBOOT_EXTLINUX_* variables in BSP layer includes
# (rk3588.inc / mtkXXXX.inc / tegraXXX.inc).

# ===========================================================================
# 1. Security kernel fragment
# ===========================================================================
FILESEXTRAPATHS:prepend := "${THISDIR}/${PN}:"
SRC_URI += "file://tactiq-security.cfg"
SRC_URI += "file://tactiq-netfilter-legacy.cfg"
SRC_URI += "file://tactiq-ot-disable.cfg"
SRC_URI += "file://tactiq-verity.cfg"
SRC_URI += "file://tactiq-ima-keyring.cfg"
# features/ima/ima.scc would be applied after these fragments and turn the
# secondary keyring back on; tactiq-ima.cfg carries its values instead.
KERNEL_FEATURES:remove:tactiq = "features/ima/ima.scc"
SRC_URI:append:tactiq = " file://tactiq-ima.cfg"
SRC_URI += "file://tactiq-lockup.cfg"
SRC_URI += "file://tactiq-pstore.cfg"

# ===========================================================================
# 2. Kernel pin: not in this file
# ===========================================================================
# A bbappend cannot choose which linux-yocto recipe is built: version
# selection happens before any recipe is parsed, so PREFERRED_VERSION set
# here had no effect. The series is chosen in conf/distro/tactiq.conf. The
# exact kernel source is fixed by the openembedded-core pin in
# integration/LAYERS.lock: linux-yocto_6.18.bb there sets SRCREV_machine and
# SRCREV_meta, so a separate SRCREV pin here would only duplicate it. A
# kernel bump is an openembedded-core bump, reviewed with a CVE scan.
#
# Exception: a CVE fix may be carried as a patch in SRC_URI (section 1),
# with a "CVE: CVE-YYYY-NNNNN" line in its header so cve-check records it,
# when the CVE is reachable in our configuration (a network path on an
# image with a network interface, or an enabled subsystem) and the
# openembedded-core pin has no fix. SRCREV is still not set here. The
# patch is removed by the openembedded-core bump that carries the fix.

# ===========================================================================
# 3. extlinux configuration (tactiq-extlinux-deploy.bbclass)
# ===========================================================================
# The tactiq-extlinux-deploy class (in core layer classes-recipe/) wraps
# oe-core's uboot-extlinux-config.bbclass and adds the install + deploy
# stages that the upstream class deliberately leaves to consumers. It also
# sets the master flag UBOOT_EXTLINUX = "1" so we do not need to repeat it
# here. See classes-recipe/tactiq-extlinux-deploy.bbclass for the contract.

inherit tactiq-extlinux-deploy


# ---- Label / menu identity ----
# Generic label "tactiq" — board-agnostic. RAUC will switch between
# "tactiq" (slot A active) and "tactiq-fallback" (slot B active) by
# regenerating extlinux.conf during slot transitions.
UBOOT_EXTLINUX_LABELS = "tactiq"
UBOOT_EXTLINUX_DEFAULT_LABEL = "tactiq"

# ---- Kernel + DTB paths (relative to boot_a partition root) ----
# Kernel (Image, or fitImage when TACTIQ_BOOT_METHOD = "fit") and DTB live in the root of boot_a. U-Boot bootstd finds extlinux.conf
# at boot_a:/boot/extlinux/extlinux.conf (GPT bootable flag on boot_a only;
# rootfs_a and other partitions are skipped as non-bootable by bootstd).
UBOOT_EXTLINUX_KERNEL_IMAGE = "/${TACTIQ_BOOT_KERNEL_FILE}"

# Pick the first DTB from KERNEL_DEVICETREE; basename only, no /boot/ prefix.
# Single-DTB convention is enforced by board configs (rock5a → rk3588s-rock-5a.dtb).
TACTIQ_EXTLINUX_FDT_extlinux = "${@'/' + os.path.basename((d.getVar('KERNEL_DEVICETREE') or '').strip().split()[0]) if (d.getVar('KERNEL_DEVICETREE') or '').strip() else ''}"
TACTIQ_EXTLINUX_FDT_fit = "/${TACTIQ_BOOT_KERNEL_FILE}"
UBOOT_EXTLINUX_FDT = "${TACTIQ_EXTLINUX_FDT_${TACTIQ_BOOT_METHOD}}"

# ---- Kernel command line (rc4: slot A only, rc5+ adds RAUC bootcount) ----
UBOOT_EXTLINUX_ROOT ?= "root=PARTLABEL=__RAUC_PART__"
# panic=N sets panic_timeout so a failed root mount reboots into the next A/B attempt.
# NOT kernel.panic=N: without the sysctl. prefix the kernel ignores it, panic hangs, and
# BOOT_x_LEFT never reaches zero (measured on rock5a, 2026-09-03).
UBOOT_EXTLINUX_KERNEL_ARGS ?= "rootwait rw rootfstype=ext4 earlycon panic=5"

# Default console: framebuffer only. BSP layers override with serial.
# rk3588.inc:   UBOOT_EXTLINUX_CONSOLE = "console=tty1 console=ttyS2,1500000n8"
UBOOT_EXTLINUX_CONSOLE ?= "console=tty1"

# ===========================================================================
# 4. NPU enablement (NPU-build ONLY — scoped to the "npu" override token)
# ===========================================================================
# These appends fire only for MACHINE=tactiq-rock5a-npu, which injects the
# "npu" override. The hardened release machine (tactiq-rock5a) does not
# carry the token, so neither the rocket kernel fragment nor the NPU device
# tree overlay can enter a release image. Build the NPU machine in a
# SEPARATE build dir; never in the qualified release tmp.
#
# Delivery follows the proven security-fragment path (SRC_URI file://):
#   - tactiq-npu.cfg : DRM_ACCEL + DRM_ACCEL_ROCKET=m + ROCKCHIP_IOMMU=y
#   - 0001-...npu.patch : adds rk3588s-rock-5a-npu.dtso + Makefile *-dtbs rule
SRC_URI:append:npu = " file://tactiq-npu.cfg"
SRC_URI:append:npu = " file://0001-arm64-dts-rk3588s-rock-5a-enable-npu.patch"

# ===========================================================================
# 5. Module signing key (pinned — reproducibility of the signed module set)
# ===========================================================================
# CONFIG_MODULE_SIG_KEY defaults to certs/signing_key.pem. When that file is
# absent the kernel build generates a fresh RSA key per build — the marker is
# CN = "Build time autogenerated kernel key" in the generated certs/x509.genkey.
# The public half is compiled into the built-in keyring, so the kernel image
# differs between builds; the private half signs every module under
# CONFIG_MODULE_SIG_ALL=y, so every .ko differs as well. Two independent builds
# therefore cannot agree on the kernel or on any module, and the divergence is
# invisible in version strings and build paths.
#
# A development key is pinned in-tree, mirroring the RAUC development keyring
# and the rest of pki/dev/ (see pki/README.md: these private keys are public by
# design). Signatures are deterministic because CONFIG_MODULE_SIG_KEY_TYPE_RSA=y
# selects PKCS#1 v1.5. The development key is delivered through SRC_URI, so
# bitbake tracks its content in the task hash.
#
# A release build sets TACTIQ_MODULE_SIG_KEY to a path outside the tree: the
# release keys are held offline on encrypted media and attached only for the
# build (pki/README.md, RELEASE_INTEGRITY.md §2.3), not taken from CI secrets.
# Such a path is not in SRC_URI, and a variable holding a path puts only the
# path string into the task hash, not the file. The anonymous function below
# adds the file itself to do_configure[file-checksums] whenever TACTIQ_KEYRING
# is not "dev", so a different key under the same path changes the hash and
# rebuilds the kernel instead of reusing a kernel signed with the old key.
FILESEXTRAPATHS:prepend := "${LAYERDIR_tactiq-os}/pki/dev/module-signing:"
SRC_URI += "file://module-signing-dev.pem"
TACTIQ_MODULE_SIG_KEY ?= "${UNPACKDIR}/module-signing-dev.pem"

python () {
    if d.getVar('TACTIQ_KEYRING') != 'dev':
        d.appendVarFlag('do_configure', 'file-checksums',
                        ' %s:True' % d.getVar('TACTIQ_MODULE_SIG_KEY'))
}

do_configure:append() {
    install -d ${B}/certs
    install -m 0600 "${TACTIQ_MODULE_SIG_KEY}" ${B}/certs/tactiq-module-signing.pem
}


# ===========================================================================
# 5a. Built-in trusted keys by a path inside the build tree
# ===========================================================================
# meta-integrity (recipes-kernel/linux/linux_ima.inc) writes
# CONFIG_SYSTEM_TRUSTED_KEYS="${IMA_EVM_ROOT_CA}" into .config, an absolute
# path on the build host. With CONFIG_IKCONFIG=y the whole .config is
# compressed into the kernel image, so the image depended on where the layers
# were checked out: two builds of one commit in different directories gave
# different kernels (PCR 8). Measured on 2026-12-09: the two .config
# files differed in this line only; the IKCONFIG block grew by 9 bytes and
# shifted .rodata, 5543 bytes of the image differed.
#
# The certificate is copied into ${B}/certs and named by a relative path, as
# the module signing key above already is. This runs as a postfunc of
# do_configure, after every do_configure:append including meta-integrity's,
# so layer order does not decide which value wins. Its content is a task
# input: with a relative path, a different certificate under the same name
# would otherwise not rebuild the kernel.
TACTIQ_TRUSTED_KEYS_REL = "certs/tactiq-system-trusted.pem"

do_configure[file-checksums] += "${IMA_EVM_ROOT_CA}:True"
do_configure[postfuncs] += "tactiq_trusted_keys_relative"

tactiq_trusted_keys_relative() {
    if grep -q '^CONFIG_SYSTEM_TRUSTED_KEYS="[^"]' ${B}/.config; then
        install -d ${B}/certs
        install -m 0644 "${IMA_EVM_ROOT_CA}" ${B}/${TACTIQ_TRUSTED_KEYS_REL}
        sed -i 's|^CONFIG_SYSTEM_TRUSTED_KEYS=.*|CONFIG_SYSTEM_TRUSTED_KEYS="${TACTIQ_TRUSTED_KEYS_REL}"|' ${B}/.config
    fi
}


# ===========================================================================
# 5b. gzip-native for the whole kernel build (oe-core c9ef88f433)
# ===========================================================================
# The kernel compresses .config into the image (CONFIG_IKCONFIG=y) with
# "gzip". At the oe-core pin gzip-native is only in do_deploy[depends], so
# do_compile ran the build host's gzip from HOSTTOOLS and the image depended
# on it. Measured on 2026-12-10: one commit built on two hosts gave identical
# .config text but IKCONFIG blocks of 65750 and 65815 bytes; the longer one
# equals the build host's gzip 1.12 run with the kernel's flags (-n -9) on
# that .config. The 65 bytes shifted .rodata, and kallsyms and the tables
# after it differed.
#
# oe-core master fixed this in c9ef88f433 ("kernel.bbclass: add gzip-native
# to DEPENDS", not on wrynose). This is the same change, made here until the
# pin carries it; it is then redundant and can go.
DEPENDS += "gzip-native"


# ===========================================================================
# 6. Board device tree additions (scoped per machine)
# ===========================================================================
# This is a core, vendor-agnostic layer: an unscoped rockchip DTS patch would
# also be applied to non-rockchip machines and fail there. Every entry in this
# section must therefore carry a machine or override scope.
#
#   - 0002-...tpm-on-spi4.patch : enables spi4 and adds a TPM 2.0 node
#     (infineon,slb9670).
#   - 0004-...add-ramoops.patch : reserves the pstore/ram area that
#     CONFIG_PSTORE_RAM needs. Board-specific: the address is chosen
#     against this board's memory map and U-Boot load addresses.
#   - 0006-...hog-tpm-reset.patch : holds the TPM reset line (GPIO1_B5)
#     as a gpio-hog driven high, so a process in the running system
#     cannot request it and pulse the TPM reset (SF-006).
#   - 0007-...agent-stop-input.patch : the physical stop input of the
#     operator channel, GPIO1_B3 (header pin 7) as a gpio-keys KEY_STOP,
#     held by the kernel; tactiq-stop reads it as an input event.
SRC_URI:append:tactiq-rock5a = " file://0002-arm64-dts-rk3588s-rock-5a-add-tpm-on-spi4.patch"
SRC_URI:append:tactiq-rock5a = " file://0004-arm64-dts-rk3588s-rock-5a-add-ramoops.patch"
SRC_URI:append:tactiq-rock5a = " file://0005-arm64-dts-rk3588s-rock-5a-expose-tpm-event-log.patch"
SRC_URI:append:tactiq-rock5a = " file://0006-arm64-dts-rk3588s-rock-5a-hog-tpm-reset.patch"
SRC_URI:append:tactiq-rock5a = " file://0007-arm64-dts-rk3588s-rock-5a-agent-stop-input.patch"

# =============================================================================
# 7. Kernel driver fixes (machine-neutral)
# =============================================================================
#
# These patches touch drivers, not board device trees, and apply to any
# machine built from this layer. No override scope is needed or wanted:
# scoping them per machine would silently reintroduce the defect on a new
# board.
#
#   - 0003-...force-synchronous-probe.patch : IMA runs at late_initcall and
#     checks for a TPM chip once; asynchronous probe can miss that window,
#     leaving IMA permanently in TPM-bypass.
#
SRC_URI:append = " file://0003-tpm_tis_spi-force-synchronous-probe.patch"
