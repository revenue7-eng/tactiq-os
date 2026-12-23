SUMMARY = "TactiQ agent stop service"
DESCRIPTION = "Answers agentgateway's extAuthz question before every tool \
call, on the Unix socket /run/tactiq-stop-authz.sock that systemd creates \
and hands over. The stop state is the parity of a TPM NV counter \
(odd = stopped); a refusal carries a receipt with the TPM's own NV_Certify of \
that counter and an AK quote over the boot PCRs, which the service checks \
before handing it out. A stop is lifted only by the operator's release, a \
record signed with the operator's key, whose public half this package \
installs."
HOMEPAGE = "https://github.com/revenue7-eng/tactiq-attest"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3b83ef96387f14655fc854ddc3c6bd57"
SPDX_PACKAGE_SUPPLIER_ref = "SPDX_SUPPLIER_tactiq"

# Same repository and revision as tactiq-agent: the stop service shares the
# envelope, the TPM layer and the AK with it, so the two are built from one
# tree. Keep the SRCREVs of tactiq-agent, tactiq-stop and tactiq-anchor equal.
SRCREV = "5ab2cbf72e3130fa4e22171a7b286d940e994362"
SRC_URI = "git://github.com/revenue7-eng/tactiq-attest.git;protocol=https;branch=main"
SRC_URI += "file://tactiq-stop.service file://tactiq-stop.socket file://tactiq-stop.tmpfiles"
# The operator channel without a shell: the physical stop input, and the
# release read from the operator's flash drive at boot (tactiq-config
# copies it off the drive, tactiq-operator-media).
SRC_URI += "file://tactiq-stop-input.service file://tactiq-stop-recover.service file://agentgateway-stop-input.conf"

# The workspace's crate list is shared with tactiq-agent: one Cargo.lock,
# and the stop service adds no crate the lock lacks (sha2 for the envelope,
# p256 for the operator release, both already there).
require tactiq-agent-crates.inc

inherit cargo cargo-update-recipe-crates systemd

# Only the stop service, and only its dependency tree (see the -p note in
# tactiq-agent_0.1.1.bb for why -p matters with this workspace).
CARGO_BUILD_FLAGS += "-p stop --bin tactiq-stop"

RUSTFLAGS += "--remap-path-prefix=${WORKDIR}=/usr/src/debug/${PN}/${PV}"
export SOURCE_DATE_EPOCH

# The service reaches the TPM through tpm2-tools, as the agent does.
# It reads the gateway config at start, but does not depend on its package:
# the dependency runs the other way (agentgateway-config requires this
# service), and a cycle would hide which one needs which. Without the config
# the service refuses to start, and the gateway, if any, denies every call.
RDEPENDS:${PN} = "tpm2-tools libtss2 libtss2-mu libtss2-tcti-device tactiq-agent tactiq-config"

SYSTEMD_SERVICE:${PN} = "tactiq-stop.socket tactiq-stop.service tactiq-stop-recover.service"
# The physical stop input exists where the device tree declares it (patch
# 0007, Rock 5A). The watcher treats a missing input as a stop, so it is
# enabled only there: on another board it would hold the agent stopped. The
# unit is installed everywhere and enabled where the machine sets
# TACTIQ_STOP_INPUT = "1" (tactiq-rock5a.conf).
TACTIQ_STOP_INPUT ??= "0"
SYSTEMD_SERVICE:${PN} += "${@'tactiq-stop-input.service' if d.getVar('TACTIQ_STOP_INPUT') == '1' else ''}"
# Enabled: the service refuses to start until the stop counter exists
# (`tactiq-stop define`) and the gateway config carries the extAuthz block it
# requires, and while it is down the gateway denies every tool call.
SYSTEMD_AUTO_ENABLE = "enable"

do_install:append() {
    install -d ${D}/opt/tactiq/bin
    install -m 0755 ${B}/target/${CARGO_TARGET_SUBDIR}/tactiq-stop ${D}/opt/tactiq/bin/tactiq-stop
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/tactiq-stop.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${UNPACKDIR}/tactiq-stop.socket ${D}${systemd_system_unitdir}/
    install -m 0644 ${UNPACKDIR}/tactiq-stop-input.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${UNPACKDIR}/tactiq-stop-recover.service ${D}${systemd_system_unitdir}/
    # Where the board has the stop input, the gateway runs only while its
    # watcher runs (see the drop-in).
    if [ "${TACTIQ_STOP_INPUT}" = "1" ]; then
        install -d ${D}${systemd_system_unitdir}/agentgateway.service.d
        install -m 0644 ${UNPACKDIR}/agentgateway-stop-input.conf ${D}${systemd_system_unitdir}/agentgateway.service.d/10-tactiq-stop-input.conf
    fi
    install -d ${D}${nonarch_libdir}/tmpfiles.d
    install -m 0644 ${UNPACKDIR}/tactiq-stop.tmpfiles ${D}${nonarch_libdir}/tmpfiles.d/tactiq-stop.conf
    # The operator's public key for stop releases, on the dm-verity root.
    # Development default in pki/dev; a production build points
    # TACTIQ_STOP_OPERATOR_PUBKEY outside the tree, or tactiq-keygate halts
    # parsing. Without it the service refuses to start.
    install -d ${D}${datadir}/tactiq
    install -m 0644 ${TACTIQ_STOP_OPERATOR_PUBKEY} ${D}${datadir}/tactiq/stop-operator.pem
    rm -rf ${D}${bindir}
}
do_install[file-checksums] += "${TACTIQ_STOP_OPERATOR_PUBKEY}:True"

FILES:${PN} = " \
    /opt/tactiq/bin/tactiq-stop \
    ${systemd_system_unitdir}/tactiq-stop.service \
    ${systemd_system_unitdir}/tactiq-stop.socket \
    ${systemd_system_unitdir}/tactiq-stop-input.service \
    ${systemd_system_unitdir}/tactiq-stop-recover.service \
    ${systemd_system_unitdir}/agentgateway.service.d \
    ${nonarch_libdir}/tmpfiles.d/tactiq-stop.conf \
    ${datadir}/tactiq/stop-operator.pem \
"
