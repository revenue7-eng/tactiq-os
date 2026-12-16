SUMMARY = "U-Boot bootloader for Rockchip RK3588 (mainline v2026.10)"
DESCRIPTION = "Builds mainline U-Boot v2026.10 for the Rock 5A. Mainline carries \
the RK3588 support that earlier required the Kwiboo fork (rk3xxx-2024.07, kept \
as u-boot-rockchip_2024.07-kwiboo.bb) and the fixes for CVE-2026-46728, \
CVE-2024-57256 and BRLY-2026-037..042 found against that fork."

LICENSE = "GPL-2.0-or-later"
LIC_FILES_CHKSUM = "file://Licenses/README;md5=2ca5f2c35c8cc335f0a19756634782f1"

# The default bootloader from rc14 on. Booted and checked on the reference
# Rock 5A on 2026-10-08: FIT signature check, TPM platform lock, PCR values
# equal to mk-pcr-reference, A/B environment written from Linux and imported
# by U-Boot. The Kwiboo recipe is kept one release as a fallback.

# Release tag v2026.10 (commit 5508406582f6f7120dce0c4b3059819a41788db2),
# GitHub archive of the tag, mirrored like the other BSP sources.
SRC_URI = "${TACTIQ_MIRROR}/u-boot-v2026.10.tar.gz"
SRC_URI[sha256sum] = "f943a88389c8fd70a6b0d061a88267465e143c7ca6ea2b75837ab20f5b60c739"

# Version-specific files (patches rebased onto v2026.10, config fragments
# with the option names of this release) come before the shared files/.
FILESEXTRAPATHS:prepend := "${THISDIR}/${BP}:${THISDIR}/files:"
SRC_URI += "file://0001-arm64-dts-rk3588s-rock-5a-add-TPM-2.0-on-spi4-for-U-.patch \
            file://0002-spi-rockchip-add-support-for-cs-gpios.patch \
            file://0003-configs-rock5a-rk3588s-declare-writeable-environment.patch \
            file://0004-arm64-dts-rk3588s-rock-5a-reserve-a-TPM-event-log-ar.patch \
            file://0005-rockchip-rk3588s-rock-5a-measure-the-images-SPL-load.patch \
            file://0006-rockchip-add-vm-uuid-derived-from-the-SoC-cpuid.patch"
SRC_URI += "file://env-mmc.cfg"
SRC_URI += "file://boot-ab.cfg"
SRC_URI += "file://env-lockdown.cfg"
SRC_URI += "file://fit-signature.cfg"
SRC_URI += "file://tpm-spi.cfg"
SRC_URI += "file://measured-boot.cfg"
SRC_URI += "file://tpm-lock.cfg"
SRC_URI += "file://fit-rollback.cfg"
SRC_URI += "file://fit-rollback-off.cfg"
SRC_URI += "file://spl-measured-boot.cfg"
SRC_URI += "file://machine-id.cfg"
SRC_URI += "file://tools.cfg"
SRC_URI += "file://net-off.cfg"
SRC_URI += "file://console-lockdown.cfg"
SRC_URI += "file://tactiq-boot.env"
SRC_URI += "file://tactiq-boot-fit.env"

# Default environment by boot method. "fit" boots the signed FIT with bootm
# and never reads extlinux.conf; "extlinux" keeps sysboot.
TACTIQ_UBOOT_ENV = "${@'tactiq-boot-fit.env' if d.getVar('TACTIQ_BOOT_METHOD') == 'fit' else 'tactiq-boot.env'}"
# FIT configuration names follow kernel-fit-image (conf-<dtb basename>) and
# the per-slot devicetrees of tactiq-slot-dtb.bb (slot B adds "-b").
TACTIQ_FIT_DTB = "${@os.path.basename(d.getVar('KERNEL_DEVICETREE').split()[0])}"
do_configure[vardeps] += "TACTIQ_UBOOT_ENV TACTIQ_FIT_DTB"

# Interactive U-Boot console, for bench builds only. Off unless a build sets
# it to "1" in its own local.conf. A loader carrying a FIT key other than the
# development key is never built with it (checked in do_configure).
TACTIQ_UBOOT_CONSOLE ??= "0"
do_configure[vardeps] += "TACTIQ_UBOOT_CONSOLE TACTIQ_FIT_KEY_NAME"

# Rollback floor check, on unless a bench build sets it to "0". "0" is a
# recovery loader for a development board whose TPM refuses the floor read:
# a loader up to v2.1.0-rc15 reads the floor index under its empty auth, which
# dictionary-attack lockout refuses (TPM_RC_LOCKOUT 0x921), and then no slot
# boots. Patch 0010 now reads it under platform authorization. It boots the
# signed FIT without the floor, so Linux can clear the lockout with the
# lockout auth; it is written over by the normal loader right after. Never
# with a FIT key other than the development key (checked in do_configure).
TACTIQ_FIT_ROLLBACK ??= "1"
do_configure[vardeps] += "TACTIQ_FIT_ROLLBACK"

TACTIQ_MIRROR ?= "https://github.com/revenue7-eng/tactiq-os/releases/download/bsp-mirror-2024.10/"

S = "${UNPACKDIR}/u-boot-2026.10"
B = "${WORKDIR}/build"

DEPENDS = "vim-native rkbin-native bc-native dtc-native flex-native bison-native \
           openssl-native python3-pyelftools-native swig-native"

inherit kernel-arch deploy python3native

EXTRA_OEMAKE = 'CROSS_COMPILE=${TARGET_PREFIX} \
                CC="${TARGET_PREFIX}gcc ${TOOLCHAIN_OPTIONS} ${DEBUG_PREFIX_MAP}" \
                V=1'
EXTRA_OEMAKE += 'HOSTCC="${BUILD_CC} ${BUILD_CFLAGS} ${BUILD_LDFLAGS}" \
                 HOSTSTRIP=true'
EXTRA_OEMAKE += 'STAGING_INCDIR=${STAGING_INCDIR_NATIVE} \
                 STAGING_LIBDIR=${STAGING_LIBDIR_NATIVE}'
EXTRA_OEMAKE += 'BL31=${STAGING_DATADIR_NATIVE}/rkbin/bin/rk35/rk3588_bl31_v1.47.elf \
                 ROCKCHIP_TPL=${STAGING_DATADIR_NATIVE}/rkbin/bin/rk35/rk3588_ddr_lp4_2112MHz_lp5_2400MHz_v1.18.bin'

UBOOT_MACHINE ??= ""

python () {
    if not d.getVar("UBOOT_MACHINE"):
        bb.fatal("UBOOT_MACHINE is not set — set it in the machine config "
                 "(e.g. UBOOT_MACHINE = \"rock5a-rk3588s_defconfig\")")
}

do_configure() {
    oe_runmake -C ${S} O=${B} ${UBOOT_MACHINE}
    if [ "${TACTIQ_UBOOT_CONSOLE}" = "1" ] && [ "${TACTIQ_FIT_KEY_NAME}" != "dev-fit" ]; then
        bbfatal "TACTIQ_UBOOT_CONSOLE=1 with FIT key '${TACTIQ_FIT_KEY_NAME}': the console is for development loaders only"
    fi
    rollback="${UNPACKDIR}/fit-rollback.cfg"
    if [ "${TACTIQ_FIT_ROLLBACK}" = "0" ]; then
        if [ "${TACTIQ_FIT_KEY_NAME}" != "dev-fit" ]; then
            bbfatal "TACTIQ_FIT_ROLLBACK=0 with FIT key '${TACTIQ_FIT_KEY_NAME}': the loader without the rollback floor is a development recovery loader only"
        fi
        rollback="${UNPACKDIR}/fit-rollback-off.cfg"
        bbwarn "TACTIQ_FIT_ROLLBACK=0: recovery loader WITHOUT the rollback floor check; write the normal loader back after recovery"
    fi
    lockdown=""
    [ "${TACTIQ_UBOOT_CONSOLE}" = "1" ] || lockdown="${UNPACKDIR}/console-lockdown.cfg"
    ${S}/scripts/kconfig/merge_config.sh -O ${B} -m ${B}/.config ${UNPACKDIR}/env-mmc.cfg ${UNPACKDIR}/boot-ab.cfg ${UNPACKDIR}/env-lockdown.cfg ${UNPACKDIR}/fit-signature.cfg ${UNPACKDIR}/tpm-spi.cfg ${UNPACKDIR}/measured-boot.cfg ${UNPACKDIR}/tpm-lock.cfg ${rollback} ${UNPACKDIR}/spl-measured-boot.cfg ${UNPACKDIR}/machine-id.cfg ${UNPACKDIR}/tools.cfg ${UNPACKDIR}/net-off.cfg ${lockdown}
    dtb="${TACTIQ_FIT_DTB}"
    sed -e "s|@FIT_CONF_A@|conf-${dtb}|g" -e "s|@FIT_CONF_B@|conf-${dtb%.dtb}-b.dtb|g" \
        ${UNPACKDIR}/${TACTIQ_UBOOT_ENV} > ${S}/tactiq-boot.env
    if grep -q "@FIT_CONF_" ${S}/tactiq-boot.env; then
        bbfatal "unresolved FIT configuration placeholder in ${TACTIQ_UBOOT_ENV}"
    fi
    oe_runmake -C ${S} O=${B} olddefconfig
    # olddefconfig drops a symbol with unmet dependencies without a word.
    grep -q '^CONFIG_OF_BOARD_SETUP=y$' ${B}/.config || \
        bbfatal "CONFIG_OF_BOARD_SETUP did not survive olddefconfig: no vm,uuid, machine-id stays random"
    grep -q '^CONFIG_MEASURED_BOOT=y$' ${B}/.config || \
        bbfatal "CONFIG_MEASURED_BOOT did not survive olddefconfig"
    grep -q '^CONFIG_TPM_V2=y$' ${B}/.config || \
        bbfatal "CONFIG_TPM_V2 did not survive olddefconfig"
    grep -q '^CONFIG_MEASURED_BOOT_LOCK_PLATFORM=y$' ${B}/.config || \
        bbfatal "CONFIG_MEASURED_BOOT_LOCK_PLATFORM did not survive olddefconfig: the OS would get the TPM platform hierarchy"
    if [ "${TACTIQ_FIT_ROLLBACK}" != "0" ]; then
        grep -q '^CONFIG_FIT_ROLLBACK_TPM=y$' ${B}/.config || \
            bbfatal "CONFIG_FIT_ROLLBACK_TPM did not survive olddefconfig: an older signed FIT would boot"
    else
        ! grep -q '^CONFIG_FIT_ROLLBACK_TPM=y$' ${B}/.config || \
            bbfatal "TACTIQ_FIT_ROLLBACK=0 but CONFIG_FIT_ROLLBACK_TPM is still set"
    fi
    grep -q '^CONFIG_ENV_FLAGS_LIST_STATIC="BOOT_ORDER:sw,BOOT_A_LEFT:dw,BOOT_B_LEFT:dw,fit_seen_A:sw,fit_seen_B:sw"$' ${B}/.config || \
        bbfatal "CONFIG_ENV_FLAGS_LIST_STATIC is not the A/B list with fit_seen_A and fit_seen_B: with ENV_WRITEABLE_LIST nothing would be imported from the saved environment, and without fit_seen the rollback floor would never be raised"
    ! grep -q '^CONFIG_NET=y$' ${B}/.config || \
        bbfatal "CONFIG_NET is still set: net-off.cfg did not apply"
    if [ "${TACTIQ_UBOOT_CONSOLE}" != "1" ]; then
        grep -q '^CONFIG_BOOTDELAY=-2$' ${B}/.config || \
            bbfatal "console lockdown: CONFIG_BOOTDELAY is not -2"
        ! grep -q '^CONFIG_CMD_TPM=y$' ${B}/.config || \
            bbfatal "console lockdown: CONFIG_CMD_TPM is still set"
    fi
}

do_compile() {
    unset LDFLAGS
    oe_runmake -C ${S} O=${B}
    oe_runmake -C ${S} O=${B} u-boot-initial-env
}

do_deploy() {
    install -d ${DEPLOYDIR}
    install -m 0644 ${B}/idbloader.img ${DEPLOYDIR}/idbloader.img
    install -m 0644 ${B}/u-boot.itb    ${DEPLOYDIR}/u-boot.itb
    install -m 0644 ${B}/u-boot-initial-env ${DEPLOYDIR}/u-boot-initial-env
}

addtask deploy after do_compile before do_build

do_install[noexec] = "1"
deltask do_install
deltask do_populate_sysroot

PROVIDES = "virtual/bootloader u-boot"

# --- FIT verification key in U-Boot control FDT ---
# Target established by reading dts/.dt.dtb.cmd: binman takes @fdt-SEQ inputs
# from -I $(dt_dir) per of-list, not from -d (the assembly description).
# u-boot.dtb is NOT the target. A pristine copy of the control FDT is kept so
# key insertion is idempotent and a key-name change cannot leave a stale
# required key in the image (all required keys must verify => stale key
# bricks boot). Known limit: if the source .dts is ever edited, the pristine
# copy goes stale and must be removed by hand (or cleansstate).
TACTIQ_FIT_KEY_DIR  ??= ""
TACTIQ_FIT_KEY_NAME ??= "dev-fit"
TACTIQ_FIT_KEY_REQUIRE ??= "conf"
TACTIQ_FIT_CONTROL_DTB ??= "${B}/dts/upstream/src/arm64/rockchip/rk3588s-rock-5a.dtb"

do_compile:append() {
    # Two dangerous states, both keyed off the boot method: a key in the control
    # FDT is only consulted when U-Boot actually boots a FIT.
    if [ "${TACTIQ_BOOT_METHOD}" = "fit" ]; then
        [ -n "${TACTIQ_FIT_KEY_DIR}" ] || \
            bbfatal "TACTIQ_BOOT_METHOD=fit but TACTIQ_FIT_KEY_DIR is empty: U-Boot would boot a FIT kernel it cannot verify"
        [ "${TACTIQ_FIT_SIGN_KERNEL}" = "1" ] || \
            bbfatal "TACTIQ_BOOT_METHOD=fit with a verification key in the control FDT, but TACTIQ_FIT_SIGN_KERNEL=0: the kernel FIT would be unsigned and the board would not boot"
        [ "${FIT_KERNEL_SIGN_KEYNAME}" = "${TACTIQ_FIT_KEY_NAME}" ] || \
            bbfatal "key name mismatch: control FDT gets '${TACTIQ_FIT_KEY_NAME}', kernel FIT is signed with '${FIT_KERNEL_SIGN_KEYNAME}'"
    fi
    if [ -z "${TACTIQ_FIT_KEY_DIR}" ]; then
        bbwarn "TACTIQ_FIT_KEY_DIR is not set - u-boot.itb has no FIT verification key"
        return
    fi
    [ -f "${TACTIQ_FIT_KEY_DIR}/${TACTIQ_FIT_KEY_NAME}.crt" ] || \
        bbfatal "certificate not found: ${TACTIQ_FIT_KEY_DIR}/${TACTIQ_FIT_KEY_NAME}.crt"
    [ -x "${B}/tools/fdt_add_pubkey" ] || bbfatal "tools/fdt_add_pubkey not built"
    [ -f "${TACTIQ_FIT_CONTROL_DTB}" ] || bbfatal "control FDT not found: ${TACTIQ_FIT_CONTROL_DTB}"

    # Keep/restore pristine control FDT: exactly one key, exactly the current one.
    if [ ! -f "${TACTIQ_FIT_CONTROL_DTB}.pristine" ]; then
        cp "${TACTIQ_FIT_CONTROL_DTB}" "${TACTIQ_FIT_CONTROL_DTB}.pristine"
    fi
    cp "${TACTIQ_FIT_CONTROL_DTB}.pristine" "${TACTIQ_FIT_CONTROL_DTB}"

    "${B}/tools/fdt_add_pubkey" -a sha256,rsa2048 \
        -k "${TACTIQ_FIT_KEY_DIR}" -n "${TACTIQ_FIT_KEY_NAME}" \
        -r "${TACTIQ_FIT_KEY_REQUIRE}" "${TACTIQ_FIT_CONTROL_DTB}"
    grep -qa "key-${TACTIQ_FIT_KEY_NAME}" "${TACTIQ_FIT_CONTROL_DTB}" || \
        bbfatal "fdt_add_pubkey reported success but key is absent in control FDT"

    oe_runmake -C ${S} O=${B}

    grep -qa "key-${TACTIQ_FIT_KEY_NAME}" "${B}/u-boot.itb" || \
        bbfatal "key did not reach u-boot.itb after repack"
}

# cve-check: this recipe is upstream U-Boot
CVE_PRODUCT = "denx:u-boot"
CVE_VERSION = "2026.10"

# Per-recipe CVE report: the bootloader is not part of the rootfs SBOM
inherit sbom-cve-check-recipe
SBOM_CVE_CHECK_SCAN_SCOPE = "target"
# Run with every loader build, so the release always has a report for the
# loader it ships (the image build pulls this recipe through do_deploy).
addtask sbom_cve_check_recipe after do_create_recipe_sbom before do_deploy

# --- Rock 5T, stage 1: boots the signed FIT, no TPM, no measured boot ---
# Everything below is an override for MACHINE=tactiq-rock5t. The Rock 5A
# datastore does not apply these overrides, so its tasks keep their
# signatures and its loader is not rebuilt.
#
# Left out on the 5T: the Rock 5A devicetree and defconfig patches (0001,
# 0003, 0004, 0005), the TPM and measurement fragments, and the vm,uuid
# fixup (0006, machine-id.cfg). 0006 defines ft_board_setup() in
# mach-rockchip, and the 5B/5T board file defines its own (it enables the
# FUSB302 USB-PD controller), so the two do not link together. Until the
# fixup is moved to a hook both boards can share, the 5T boots with a random
# machine-id. TPM, measurement and vm,uuid come back in stage 2.
SRC_URI:remove:tactiq-rock5t = " \
    file://0001-arm64-dts-rk3588s-rock-5a-add-TPM-2.0-on-spi4-for-U-.patch \
    file://0003-configs-rock5a-rk3588s-declare-writeable-environment.patch \
    file://0004-arm64-dts-rk3588s-rock-5a-reserve-a-TPM-event-log-ar.patch \
    file://0005-rockchip-rk3588s-rock-5a-measure-the-images-SPL-load.patch \
    file://0006-rockchip-add-vm-uuid-derived-from-the-SoC-cpuid.patch \
    file://tpm-spi.cfg file://measured-boot.cfg file://tpm-lock.cfg file://fit-rollback.cfg \
    file://spl-measured-boot.cfg file://machine-id.cfg"
SRC_URI:append:tactiq-rock5t = " file://rock5t.cfg"

TACTIQ_FIT_CONTROL_DTB:tactiq-rock5t = "${B}/dts/upstream/src/arm64/rockchip/rk3588-rock-5t.dtb"

do_configure:tactiq-rock5t() {
    oe_runmake -C ${S} O=${B} ${UBOOT_MACHINE}
    if [ "${TACTIQ_UBOOT_CONSOLE}" = "1" ] && [ "${TACTIQ_FIT_KEY_NAME}" != "dev-fit" ]; then
        bbfatal "TACTIQ_UBOOT_CONSOLE=1 with FIT key '${TACTIQ_FIT_KEY_NAME}': the console is for development loaders only"
    fi
    lockdown=""
    [ "${TACTIQ_UBOOT_CONSOLE}" = "1" ] || lockdown="${UNPACKDIR}/console-lockdown.cfg"
    ${S}/scripts/kconfig/merge_config.sh -O ${B} -m ${B}/.config ${UNPACKDIR}/env-mmc.cfg ${UNPACKDIR}/boot-ab.cfg ${UNPACKDIR}/env-lockdown.cfg ${UNPACKDIR}/fit-signature.cfg ${UNPACKDIR}/tools.cfg ${UNPACKDIR}/net-off.cfg ${UNPACKDIR}/rock5t.cfg ${lockdown}
    dtb="${TACTIQ_FIT_DTB}"
    sed -e "s|@FIT_CONF_A@|conf-${dtb}|g" -e "s|@FIT_CONF_B@|conf-${dtb%.dtb}-b.dtb|g" \
        ${UNPACKDIR}/${TACTIQ_UBOOT_ENV} > ${S}/tactiq-boot.env
    if grep -q "@FIT_CONF_" ${S}/tactiq-boot.env; then
        bbfatal "unresolved FIT configuration placeholder in ${TACTIQ_UBOOT_ENV}"
    fi
    oe_runmake -C ${S} O=${B} olddefconfig
    grep -q '^CONFIG_OF_LIST="rockchip/rk3588-rock-5t"$' ${B}/.config || \
        bbfatal "CONFIG_OF_LIST is not pinned to the 5T devicetree: the FIT key could land in a tree the board does not use"
    grep -q '^CONFIG_FIT_SIGNATURE=y$' ${B}/.config || \
        bbfatal "CONFIG_FIT_SIGNATURE did not survive olddefconfig"
    grep -q '^CONFIG_ENV_FLAGS_LIST_STATIC="BOOT_ORDER:sw,BOOT_A_LEFT:dw,BOOT_B_LEFT:dw"$' ${B}/.config || \
        bbfatal "CONFIG_ENV_FLAGS_LIST_STATIC is not the A/B list: with ENV_WRITEABLE_LIST nothing would be imported from the saved environment"
    ! grep -q '^CONFIG_NET=y$' ${B}/.config || \
        bbfatal "CONFIG_NET is still set: net-off.cfg did not apply"
    if [ "${TACTIQ_UBOOT_CONSOLE}" != "1" ]; then
        grep -q '^CONFIG_BOOTDELAY=-2$' ${B}/.config || \
            bbfatal "console lockdown: CONFIG_BOOTDELAY is not -2"
    fi
}

# Board-independent patches (TPM platform hierarchy lock, SM3 gated per
# build phase) come from the common layer. Kept as the last line so they
# apply after the board patches above, in the same order as before.
require recipes-bsp/u-boot/tactiq-u-boot-common.inc
