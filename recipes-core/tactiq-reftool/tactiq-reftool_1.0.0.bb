SUMMARY = "TactiQ OS reference tool and reference agent for the tool boundary"
DESCRIPTION = "Two small programs for the development image. tactiq-reftool \
is an MCP server on stdio with one tool, valve_status, that returns a fixed \
answer; agentgateway starts it as a child process, as agentgateway-config \
requires of every tool. tactiq-refagent tries to run the tool itself and to \
connect around the gateway, which its SELinux domain must refuse, and then \
calls the tool through agentgateway. Together they show the tool boundary of \
the policy acting on the board. \
For the try-out of the agent stop, tactiq-plant is an emulated process \
(Modbus TCP on 127.0.0.1:502) with a log of its own state, the tool has a \
second tool, setpoint_set, that writes its setpoint, and \
tactiq-refagent-set@.service calls it through the gateway with a value. \
setpoint_set_late writes a fixed time after the call, to observe a call the \
gateway admitted before a stop. \
tactiq-refagent-reach.service tries everything on the board that is not the \
gateway, tactiq-refagent-time@.service times calls through it, and \
tactiq-reftime times a command."
HOMEPAGE = "https://github.com/revenue7-eng/tactiq-os"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"
SPDX_PACKAGE_SUPPLIER_ref = "SPDX_SUPPLIER_tactiq"

SRC_URI = "file://tactiq-reftool.c \
           file://tactiq-refagent.c \
           file://tactiq-refagent.service \
           file://tactiq-refagent-set@.service \
           file://tactiq-refagent-set-late@.service \
           file://tactiq-refagent-probe@.service \
           file://tactiq-refagent-reach.service \
           file://tactiq-refagent-time@.service \
           file://tactiq-reftime.c \
           file://tactiq-plant.c \
           file://tactiq-plant.service \
          "

UNPACKDIR = "${WORKDIR}/sources"
S = "${UNPACKDIR}"

do_compile() {
    for p in tactiq-reftool tactiq-refagent tactiq-reftime tactiq-plant; do
        ${CC} ${CFLAGS} ${LDFLAGS} -std=c11 -D_GNU_SOURCE -Wall -Wextra -Werror \
            -o ${B}/$p ${S}/$p.c
    done
}

do_install() {
    install -d ${D}/opt/tactiq/bin
    install -m 0755 ${B}/tactiq-reftool ${D}/opt/tactiq/bin/tactiq-reftool
    install -m 0755 ${B}/tactiq-refagent ${D}/opt/tactiq/bin/tactiq-refagent
    install -m 0755 ${B}/tactiq-reftime ${D}/opt/tactiq/bin/tactiq-reftime
    install -m 0755 ${B}/tactiq-plant ${D}/opt/tactiq/bin/tactiq-plant
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${S}/tactiq-refagent.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${S}/tactiq-refagent-set@.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${S}/tactiq-refagent-set-late@.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${S}/tactiq-refagent-probe@.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${S}/tactiq-refagent-reach.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${S}/tactiq-refagent-time@.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${S}/tactiq-plant.service ${D}${systemd_system_unitdir}/
}

# The tool has no unit: agentgateway starts it. The agent and the plant are
# run by hand (systemctl start tactiq-refagent, tactiq-refagent-set@<value>,
# tactiq-plant) and have no [Install] section, so the systemd class, which
# enables units, is not used.
FILES:${PN} += "/opt/tactiq/bin \
                ${systemd_system_unitdir}/tactiq-refagent.service \
                ${systemd_system_unitdir}/tactiq-refagent-set@.service \
                ${systemd_system_unitdir}/tactiq-refagent-set-late@.service \
                ${systemd_system_unitdir}/tactiq-refagent-probe@.service \
                ${systemd_system_unitdir}/tactiq-refagent-reach.service \
                ${systemd_system_unitdir}/tactiq-refagent-time@.service \
                ${systemd_system_unitdir}/tactiq-plant.service"

# The gateway starts the tool and the agent calls it; without the gateway
# neither has anything to do.
RDEPENDS:${PN} = "agentgateway agentgateway-config"
