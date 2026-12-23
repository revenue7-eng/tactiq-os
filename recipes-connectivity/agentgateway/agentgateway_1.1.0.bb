SUMMARY = "agentgateway data plane for in-perimeter MCP/A2A traffic mediation"
DESCRIPTION = "agentgateway Rust data plane, built without the web UI and without \
the Go control-plane. Runs in static local-config mode to mediate MCP traffic \
between local agents and local tools. Does not expose user-facing network services."
HOMEPAGE = "https://github.com/agentgateway/agentgateway"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://LICENSE;md5=3154c08acdebeb3272f2707a68139d01"

PV = "1.1.0"
SRCREV = "d204f9ce1ac785d4b23145cce64c4a34a5c540c9"
SRC_URI = "git://github.com/agentgateway/agentgateway.git;protocol=https;branch=main"

# Build target ships Rust 1.94.x; edition 2024 (needs >= 1.85) is satisfied.
# Upstream rust-toolchain.toml pins 1.96 but is not honoured under bitbake.

inherit cargo systemd useradd

# Vendored crate tree. Three dependencies come from git forks (http-serde,
# schemars, wiremock-rs), and cargo-update-recipe-crates only emits crate://
# entries for packages whose Cargo.lock source contains "crates.io" -- so those
# three cannot be expressed that way and this recipe builds from a vendored
# tree instead.
#
# The tree is a function of SRCREV alone: `cargo vendor --locked` at this
# commit is byte-for-byte reproducible (verified by generating it twice, the
# second time with the cargo registry cache cleared, and comparing with
# diff -r across 727 crates: no differences). scripts/vendor-agentgateway.sh
# regenerates it and checks the result against a recorded hash, so a clean
# machine can produce the same tree rather than needing one copied to it.
CARGO_VENDORING_DIRECTORY ?= "${DL_DIR}/agentgateway-vendor-${PV}"

# Fail early and legibly. Without this the build gets as far as do_compile and
# dies inside cargo with "failed to read root of directory source", which says
# nothing about what to do next.
do_configure[prefuncs] += "agentgateway_check_vendor"
agentgateway_check_vendor() {
    if [ ! -d "${CARGO_VENDORING_DIRECTORY}" ]; then
        bbfatal "vendored crate tree missing: ${CARGO_VENDORING_DIRECTORY}\n\
Generate it with:\n\
\n\
    <tactiq-os>/scripts/vendor-agentgateway.sh ${DL_DIR}\n\
\n\
It is regenerated from SRCREV ${SRCREV} and checked against a recorded\n\
hash; it is not something to be copied between machines by hand."
    fi
}

# Unprivileged system user for the service (no home, no shell).
USERADD_PACKAGES = "${PN}"
# Fixed number: conf/tactiq-service-ids.txt.
USERADD_PARAM:${PN} = "--system --uid 91 --no-create-home --shell /sbin/nologin --gid agentgateway agentgateway"
GROUPADD_PARAM:${PN} = "--system --gid 91 agentgateway"

# The cargo_common class writes the base config (incl. [source.bitbake] ->
# CARGO_VENDORING_DIRECTORY) into ${CARGO_HOME}/config.toml during
# do_configure, including [source.crates-io] -> bitbake. We only need to add
# the three git-fork redirects to that same file, pointing at 'bitbake' too.
do_configure:append() {
    cat >> ${CARGO_HOME}/config.toml << CARGOEOF
[source."git+https://gitlab.com/howardjohn/http-serde?rev=163f20f551c2cf6032254b6dbbe246b91ce727ad"]
git = "https://gitlab.com/howardjohn/http-serde"
rev = "163f20f551c2cf6032254b6dbbe246b91ce727ad"
replace-with = "bitbake"
[source."git+https://github.com/howardjohn/schemars?rev=4364354fa41897a0c2001d891c0a9a38eafedb82"]
git = "https://github.com/howardjohn/schemars"
rev = "4364354fa41897a0c2001d891c0a9a38eafedb82"
replace-with = "bitbake"
[source."git+https://github.com/howardjohn/wiremock-rs?rev=e55f5b96083125fdabc3e62f92790ee15ae3a10d"]
git = "https://github.com/howardjohn/wiremock-rs"
rev = "e55f5b96083125fdabc3e62f92790ee15ae3a10d"
replace-with = "bitbake"
CARGOEOF
}

# TLS provider (aws-lc-rs) is wired via rustls deps, not a cargo feature — the
# project has no tls-* features in v1.1.0. cmake-native builds aws-lc-sys,
# pulled in transitively via aws-lc-rs.
DEPENDS += "cmake-native"

CARGO_BUILD_FLAGS += " --bin agentgateway"

# tokio is pulled with the taskdump feature, which hard-requires
# --cfg tokio_unstable. Upstream sets this in the project .cargo/config.toml,
# but bitbake reads CARGO_HOME, so set it via RUSTFLAGS here.
RUSTFLAGS += "--remap-path-prefix=${WORKDIR}=/usr/src/debug/${PN}/${PV} --cfg tokio_unstable"

# The vendored crates live in DL_DIR, outside WORKDIR, so the remap above does
# not cover them and rustc wrote their absolute path into the binary (panic
# locations). Measured on 2026-12-10: one commit built on two hosts gave
# agentgateway binaries that differ only there, 1593 occurrences of
# /home/andrew/rel-build-rc11/downloads/agentgateway-vendor-1.1.0 against
# /home/builder/pub-build/downloads/agentgateway-vendor-1.1.0; it was the one
# file that differed in the root file system, so PCR 1 differed. Name the
# vendor tree by a fixed path as well.
RUSTFLAGS += "--remap-path-prefix=${CARGO_VENDORING_DIRECTORY}=/usr/src/debug/${PN}/${PV}/vendor"

# ahash takes its hash keys at compile time from const-random, which draws
# them from getrandom on every build unless CONST_RANDOM_SEED is set
# (const-random-macro reads it with option_env!). Measured on 2026-12-10:
# agentgateway built twice on one host differed in the code of
# ahash::random_state::RandomState::from_keys, the two 64-bit constants it
# loads, and so in build-id and the debuglink checksum; nothing else in the
# binary differed. A fixed seed makes the keys a function of the source. They
# are no secret either way: they sit as constants in the published binary.
export CONST_RANDOM_SEED = "agentgateway-${PV}"
export SOURCE_DATE_EPOCH

SYSTEMD_SERVICE:${PN} = "agentgateway.service"
# Enabled (the default) wherever it is installed. Which images carry the tool
# path is decided by IMAGE_INSTALL alone; until v2.1.0-rc14 the gateway was
# installed everywhere and disabled, and so never ran.
# The unit runs it with --file on the config, which sends every call to
# tactiq-stop; agentgateway-config pulls the stop service in.
RDEPENDS:${PN} += "agentgateway-config"
SRC_URI += "file://agentgateway.service"

# One patch to the engine: the extAuthz http check timeout (200 ms, not
# configurable at this revision) is raised to 10 s, because tactiq-stop needs
# about 2.4 s to sign a refusal with the TPM. See the patch for when to drop it.
SRC_URI += "file://0001-ext_authz-http-check-timeout-10s.patch"

do_install:append() {
    install -d ${D}/opt/tactiq/bin
    install -m 0755 ${B}/target/${CARGO_TARGET_SUBDIR}/agentgateway ${D}/opt/tactiq/bin/agentgateway
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/agentgateway.service ${D}${systemd_system_unitdir}/
    rm -rf ${D}${bindir}
}

FILES:${PN} = "/opt/tactiq/bin/agentgateway ${systemd_system_unitdir}/agentgateway.service"
