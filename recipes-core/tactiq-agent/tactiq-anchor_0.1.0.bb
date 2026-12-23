SUMMARY = "TactiQ journal anchor service"
DESCRIPTION = "Holds the heads of append-only journals (the witness, the \
gateway, the agent's memory) in a TPM NV index of type extend, so that no \
edit of the storage, no root process and no reboot can rewrite a journal \
unseen. It writes a ledger of every anchor before the extend, spends NV \
writes from two token buckets, gives the gateway its epoch, and answers \
journal writers on a local Unix socket. tactiq-attest DDR-008."
HOMEPAGE = "https://github.com/revenue7-eng/tactiq-attest"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3b83ef96387f14655fc854ddc3c6bd57"
SPDX_PACKAGE_SUPPLIER_ref = "SPDX_SUPPLIER_tactiq"

# Same repository and revision as tactiq-agent and tactiq-stop: one tree, one
# Cargo.lock. Keep the three SRCREVs equal.
SRCREV = "5ab2cbf72e3130fa4e22171a7b286d940e994362"
SRC_URI = "git://github.com/revenue7-eng/tactiq-attest.git;protocol=https;branch=main"
SRC_URI += "file://tactiq-anchor.service file://tactiq-anchor.tmpfiles"

# The crate list is the workspace's, shared with tactiq-agent; the anchor
# service adds libc, which the lock already has.
require tactiq-agent-crates.inc

inherit cargo cargo-update-recipe-crates systemd useradd

# Only the anchor service and its dependency tree (see the -p note in
# tactiq-agent_0.1.1.bb).
CARGO_BUILD_FLAGS += "-p anchor --bin tactiq-anchor"

RUSTFLAGS += "--remap-path-prefix=${WORKDIR}=/usr/src/debug/${PN}/${PV}"
export SOURCE_DATE_EPOCH

# The TPM through tpm2-tools, as the agent and the stop service. tactiq-config
# makes /data/tactiq/anchor for this user (data-tactiq-dirs.service).
RDEPENDS:${PN} = "tpm2-tools libtss2 libtss2-mu libtss2-tcti-device tactiq-config"

# A user of its own (DDR-008 decision 6), in group tss for /dev/tpmrm0.
USERADD_PACKAGES = "${PN}"
# Fixed number: conf/tactiq-service-ids.txt.
USERADD_PARAM:${PN} = "--system --uid 92 --no-create-home --shell /sbin/nologin \
                       --home-dir /nonexistent -g tactiq-anchor --groups tss \
                       tactiq-anchor"
GROUPADD_PARAM:${PN} = "--system --gid 92 tactiq-anchor"
USERADD_DEPENDS = "tpm2-tss"

SYSTEMD_SERVICE:${PN} = "tactiq-anchor.service"
# Enabled: an unprovisioned device (indexes not defined) fails three times
# and stops, visibly.
SYSTEMD_AUTO_ENABLE = "enable"

do_install:append() {
    install -d ${D}/opt/tactiq/bin
    install -m 0755 ${B}/target/${CARGO_TARGET_SUBDIR}/tactiq-anchor ${D}/opt/tactiq/bin/tactiq-anchor
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/tactiq-anchor.service ${D}${systemd_system_unitdir}/
    install -d ${D}${nonarch_libdir}/tmpfiles.d
    install -m 0644 ${UNPACKDIR}/tactiq-anchor.tmpfiles ${D}${nonarch_libdir}/tmpfiles.d/tactiq-anchor.conf
    rm -rf ${D}${bindir}
}

FILES:${PN} = " \
    /opt/tactiq/bin/tactiq-anchor \
    ${systemd_system_unitdir}/tactiq-anchor.service \
    ${nonarch_libdir}/tmpfiles.d/tactiq-anchor.conf \
"
