# Threat model

This document is the consolidated adversary model for TactiQ OS. It
describes what the operating system layer is designed to protect, against
which classes of adversary, and where the trust boundaries are drawn. It
sits alongside `DESIGN_PRINCIPLES.md` (per-domain rationale),
`ATTESTATION.md` (architectural specification of the attestation
framework), `SUPPLY_CHAIN.md` (supply-chain self-assessment),
`SECURITY.md` (vulnerability disclosure policy), and `VERIFY.md`
(consumer verification procedure).

This is a v0.1 document. It is the first consolidated articulation of the
adversary model and it will iterate as the platform matures, as
per-machine bring-up completes, and as community review surfaces gaps.

Last reviewed: 2026-04-25.

## Scope and stance

This threat model describes TactiQ OS as a distribution. It is
hardware-agnostic by design and applies across all supported `MACHINE`
configurations. The architectural model is the same for every target;
what varies between targets is the strength of the hardware primitives
that anchor each part of the model. The per-platform variations are
covered in section 6 and tracked in detail in `docs/machines/` as each
platform completes bring-up.

The model is written from the perspective of an operating system layer
deployed in environments where cloud dependency is not an option:
offline-first runtime, sovereign data control, no reliance on external
PKI or external attestation services. The threat model reflects those
conditions.

This is not a formal threat modeling exercise (STRIDE matrix per asset,
external review by a third-party security firm, compliance mapping to a
specific framework). Those are work that becomes meaningful when the
platform reaches production deployments with concrete customer
requirements. At the current stage the goal is a clear, honest, public
articulation of what TactiQ OS is designed to defend against and what it
is not.

## Assets

TactiQ OS is designed to protect four categories of assets.

**Data on the device.** Captured frames, sensor readings, audit logs,
locally trained or deployed model weights, runtime state, configuration,
cryptographic key material. The principle is that data generated or
stored on the device should remain physically and cryptographically
controlled by the device's legitimate operator, with no leakage path
to external parties absent explicit operator consent.

**Runtime integrity.** The property that the code executing on the
device is the code that was built, signed, and installed through a
verifiable supply chain. This is what the boot-and-runtime-integrity
machinery (read-only rootfs, RAUC A/B signed updates, kernel hardening,
IMA, lockdown, module signing) is designed to enforce.

**Verifiability.** The property that the device can prove its current
state to a remote party with whom it has a pre-established trust
relationship. This is what the attestation framework is designed to
support.

**Sovereign control.** The property that legal and operational control
over the device's data and runtime resides with the operator's
jurisdiction, not with a foreign cloud provider, certificate authority,
or update server. This is a positioning property as much as a technical
one — it constrains design choices (no mandatory cloud connectivity, no
foreign PKI dependencies, no telemetry).

## Adversary classes

Six classes of adversary are considered. For each, capabilities and
current mitigations are described as they exist in the present
codebase. Items not yet implemented are marked explicitly.

### Network attacker

**Capabilities.** Passive observation and active manipulation of
traffic between the device and any remote endpoint it communicates
with — verifier, update server, telemetry consumer (where present).
No physical access to the device. May be on-path or off-path.

**Current mitigations.** mTLS 1.3 is specified as the transport for
agent-to-verifier communication; client and server authentication via
certificates. RAUC update bundles are signature-verified before
installation, so a network attacker who modifies a bundle in flight
cannot cause unauthorized code to run.

**Known gaps at this stage.** The attestation agent currently shipped
is a stub (`recipes-core/tactiq-agent/files/tactiq-agent-stub.sh`); the
mTLS path described in `DESIGN_PRINCIPLES.md` is the design target, not
a running implementation. RAUC refuses a bundle older than the
installed release (`min-bundle-version`), and U-Boot refuses a kernel
FIT below the rollback floor in the TPM (`BOOT_CHAIN.md`
§ Anti-rollback); neither is in a release up to v2.1.0-rc14. Update
bundle delivery channel
authenticity beyond signature verification (e.g. authenticated transport
to a known update endpoint) is per-deployment configuration, not
distro-level enforcement.

### Device-originated writes through permitted services

**Capabilities.** Code running on the device (an agent workload, or an
attacker with code execution inside a confined daemon) uses a network
service the device is legitimately allowed to reach, such as an update
mirror, a package repository or a log collector, as a channel: to move
data out, or to coordinate with other devices through writes the service
accepts. Every individual request can be within policy.

**Designed mitigations.** These are in the unit files, the image recipe
and the SELinux policy source. None of them has yet been observed on a
running production image (see the verification status below).

- The production image installs `agentgateway`, the mediator for agent
  tool calls, together with `tactiq-stop`, which it asks before every
  call. It installs no AI agent and no tool, so nothing on it calls the
  gateway. No process reaches a tool past the gateway (`neverallow` in
  `tactiq_fixes`). The gateway is confined to loopback by systemd
  (`IPAddressAllow=localhost`, `IPAddressDeny=any` in
  `agentgateway.service`); its listener binds `0.0.0.0:49317` by design
  of the engine. Its SELinux domain `agentgateway_t` holds no
  `name_connect` and no DNS resolution; it asks `tactiq-stop` on the
  Unix socket `/run/tactiq-stop-authz.sock`, which systemd creates
  (`tactiq-stop.socket`, mode 0660, group `agentgateway`) and hands to
  the service, so no process can take the address first and answer in
  its place. Among the TactiQ domains only `agentgateway_t` connects to
  it, and none creates or removes the file (assertion 15 in
  `tactiq_fixes`).
- An AI agent's SELinux domain (attribute `tactiq_ai_agent_domain`)
  connects over TCP to the gateway's port only, opens no UDP, raw,
  packet, SCTP or ICMP socket, and changes no file that governs it:
  configuration, the operator's stop release, unit files, the SELinux
  policy, and the executables of the gateway, `tactiq-stop` and the
  tools (assertions 5 to 8 in `tactiq_fixes`, checked when the policy is
  built).
- `tactiq-agent` runs with `IPAddressDeny=any`.
- The production image recipe does not install `curl`, the shipped
  `chrony.conf` names no time source, and the layer ships no
  `systemd-networkd` configuration for Ethernet.

The control is the confinement of processes, not the absence of tools:
the production image still carries `openssl-bin`, whose `s_client`
opens a TLS connection to any host, and BusyBox, whose applet set is the
default configuration and is not pinned by this layer.

**Verification status.** Verified: the unit files and recipes above, by
reading them. Not verified: the binary SELinux policy of a built
production image; the root filesystem of a production image built after the
network posture change (the last production build predates it); whether
any network configuration from upstream packages is active in that root
filesystem, given that `systemd-networkd` and a BusyBox DHCP client are
both installed; and behaviour on hardware for the confined domains other
than the reference AI agent, where a negative test (outbound connection
attempts, expected to be refused with an AVC) is pending. For the
reference AI agent it has run on a development image (Rock 5A,
27.10.2026, recorded in tactiq-os-selinux #34): its attempts to run the
tool, to connect to `tactiq-stop` and to connect to `10.0.0.1:502` were
each refused with an AVC, and through `agentgateway` a call was answered
403 with a stop receipt while stopped and 200 while running. That run
says nothing about a production image: it installs the gateway and
`tactiq-stop`, but neither the reference agent nor the reference tool, so
a refused call cannot be shown on it, only the state of the stop.

**Known gaps at this stage.**

- No image-level packet filter: `iptables` is installed but carries no
  ruleset.
- The mTLS pull path for attestation needs a narrow, explicit network
  exception for `tactiq-agent`. The root filesystem is read-only under
  dm-verity, so the exception cannot be a drop-in written on the device.
  Decided and implemented in the OS (2026-09-30, `tactiq-netperm`): the
  exception comes from a permission file in `/data/site`, and is applied
  at boot by a dedicated oneshot unit ordered before `tactiq-agent`.
  - Content. The file carries the device identifier and the verifier
    IP addresses, nothing else. Host names are not accepted, so the
    exception never has to include a DNS server. The unit refuses a file
    whose device identifier is not this device's.
  - Authorisation. The unit checks a detached signature over the file
    with a dedicated permission key, whose public half ships in the root
    filesystem under dm-verity. The IMA key is not used for this: the
    IMA policy in this image does not restrict which trusted key may
    sign which files, so a key accepted for vault files is also accepted
    for executables, and signing site permissions with it would move the
    code-signing key into field operations.
  - Measurement. The file carries its own SELinux type, outside the
    vault type: vault files are appraised, and appraisal would demand
    an IMA-accepted signature, which is exactly the key this design
    keeps out of field use. The IMA policy measures reads of that type
    into PCR 11 without appraising them, so the permission in force is
    still visible to the verifier through the IMA log.
  - Application. The unit does not copy the file as systemd
    configuration. It validates the addresses and sets one property,
    `IPAddressAllow=`, on `tactiq-agent` at runtime; `IPAddressDeny=any`
    stays in the unit. A missing, unsigned or invalid file leaves the
    agent running without network, and the agent does not depend on the
    unit. Every path that does not apply a permission first clears any
    permission applied earlier in the same boot. A rejected file fails
    the unit, so the attempt is visible; a missing file does not.
  - Verified on a Rock 5A development image with SELinux enforcing
    (2026-09-30): the permission is in force before the agent starts, a
    file altered after signing is rejected and clears an earlier
    permission, a missing file leaves the agent without network, and the
    file and its signature appear in the IMA log in PCR 11 with the
    expected hashes. The signing key in that image is the development
    key in `pki/dev`, public by design; nothing here speaks for a
    production key.
  - Still open. The agent has no network listener yet, and its SELinux
    domain allows outbound connections only, so the inbound mTLS path
    needs agent code and policy before the exception carries traffic.
    Labels on `/data` come from a relabel in development images;
    production depends on the LUKS unlock unit, which does not exist
    yet. The file has no expiry, so a superseded permission for the
    same device stays valid until the permission key is rotated.

### Local non-privileged user

**Capabilities.** Has credentials of an unprivileged user account on
the device. Can run user-level processes, read user-readable files,
attempt local privilege escalation through kernel or setuid binary
exploits.

**Current mitigations.** Read-only rootfs limits persistence of
modifications even after privilege escalation. SELinux confinement
prevents lateral movement between domains. Kernel hardening
(`STACKPROTECTOR_STRONG`, `FORTIFY_SOURCE`, `HARDENED_USERCOPY`,
`SLAB_FREELIST_HARDENED`, `RANDOMIZE_BASE`) raises the cost of kernel
exploitation. Compiler hardening (`relro`, `bind-now`, PIE,
`_FORTIFY_SOURCE=2`) applied across the userspace.

**Known gaps at this stage.** The development image profile retains
`debug-tweaks` in `EXTRA_IMAGE_FEATURES` (explicitly marked "CHANGE IN
PRODUCTION" in the image recipe), which loosens default user posture.
The production profile that removes this is tracked but not yet a
separate published artifact. Kernel module signing is enabled
(`CONFIG_MODULE_SIG=y`) and enforced by `module.sig_enforce=1` on the
signed kernel command line.

### Compromised userspace daemon

**Capabilities.** Code execution within the address space of a
specific daemon, obtained through exploitation of a parsing,
deserialization, or memory-safety vulnerability. Has the privileges and
filesystem access granted to that daemon by SELinux policy.

**Current mitigations.** SELinux type enforcement is the primary
boundary. Each TactiQ daemon (`tactiq_agent`, `tactiq_vault`,
`tactiq_tpm`, `tactiq_rauc`, `tactiq_verifier`, `tactiq_ctl`,
`tactiq_tamper`, `tactiq_fixes`) runs in its own domain with explicit
allow rules; default deny otherwise. Domain transitions enforced by
`init_daemon_domain`. Seccomp filtering available at the syscall
boundary. Audit subsystem captures policy violations.

**Known gaps at this stage.** Per-daemon seccomp profiles are not yet
shipped — the kernel machinery is enabled but per-daemon syscall
filters are deployment-time work. The `meta-tactiq-selinux` policy
repository does not yet ship under the same signed-release regime as
`meta-tactiq` itself, so a consumer cannot today independently verify
that the binary policy on the device traces back to a signed source
tag in the policy repository. Bringing the policy repository under the
same signing, verification, and reproducibility discipline is the
first post-rc3 supply-chain task.

### Local privileged / root user

**Capabilities.** Has unrestricted userspace privileges. Can read and
write any file the kernel permits, load modules (subject to module
signing posture), read kernel memory (subject to lockdown posture),
arbitrary network operations.

**Current mitigations.** Kernel lockdown LSM enabled at boot
(`CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=y`) restricts what root can do
against the kernel. `CONFIG_STRICT_DEVMEM`, `CONFIG_IO_STRICT_DEVMEM`,
`CONFIG_PROC_KCORE=n`, `CONFIG_SECURITY_DMESG_RESTRICT` constrain root
access to kernel internals. `CONFIG_KEXEC=n` prevents kernel
replacement at runtime. SELinux, with `selinux=1 enforcing=1` as the
default policy, applies even to the root user — root is not a SELinux
bypass.

**Known gaps at this stage.** Lockdown runs in confidentiality mode
(`lockdown=confidentiality` on the signed kernel command line), which
also blocks kernel memory reads; until 2026-11-10 it was built in but
enforced nothing (`CONFIG_LOCK_DOWN_KERNEL_FORCE_NONE=y`, no mode on the
command line). Lockdown does not stop a kernel exploit: code running in
the kernel is outside what any LSM enforces. User namespaces and
io_uring, the common ways for an unprivileged process to reach such
code, are removed (`KERNEL_HARDENING.md`). IMA appraisal at the kernel level is
configured (`CONFIG_IMA_APPRAISE=y`, PCR 10). The development image
ships an on-disk policy at `/etc/ima/ima-policy`; it appraises every
executable and mapped library through `BPRM_CHECK` and `MMAP_CHECK`,
which covers `/opt/tactiq/` and the tactiq systemd units without
naming them. That image enforces: its command line carries no
`ima_appraise=`, the kernel default is enforce, and each appraised
access requires a signature, not a digest. Its signer is the public
development key, so this holds the image to its own policy and does
not stop anyone who signs with that key. A production image carries
no appraise rule: up to v2.1.0-rc14 no IMA policy at all, from the next
release a policy that measures only (not yet observed on a board under
the release key).

### Physical attacker

The physical attacker class is split into two subclasses, because
mitigations and threat scope differ substantially.

**Opportunistic physical attacker.** Has temporary or permanent
physical possession of the device — stolen, captured, abandoned. Has
common tooling: SD card readers, USB-UART, JTAG probes if interfaces
are exposed, capacity to read or write eMMC and SD storage. Does not
have access to a chip-level laboratory.

*Mitigations applicable.* Read-only rootfs + signed RAUC means a
modified rootfs written back to storage cannot boot in a verifying
chain (once the verifying chain itself is wired — see below). TPM-sealed
keys, when implemented, prevent extraction of cryptographic material
without the original platform state. SELinux and lockdown still apply
if the attacker can boot the device.

*Known gaps at this stage.* The loader is not anchored in hardware:
RK3588 OTP fuses are not burned, so the boot ROM starts any SPL it
finds in storage without verifying it. From SPL on, the rock5a
reference board has a verifying chain: U-Boot checks the signed FIT
and boots each slot's signed configuration with `bootm`; the kernel
command line, including the dm-verity root hash of the slot's rootfs,
comes from `/chosen` inside that signature; and the stored U-Boot
environment cannot supply `bootargs`, `bootcmd` or `boot_ab`. Three
limits remain for an opportunistic physical attacker who can write
storage:

- Writing the loader area of eMMC defeats the verifying chain: a
  replaced SPL can boot anything.
- The same write defeats measured boot. SPL is the root of the
  measurement chain and is itself unmeasured, so a replaced SPL can
  extend exactly the PCR values that a verifier or a TPM policy
  expects. Sealing keys to PCR values protects against changes to the
  stages after SPL, not against a replaced SPL.
- Writing only a boot partition with an older `fitImage` signed with
  the same key: the bootloader refuses it once the rollback floor in
  the TPM has been raised above its index (`BOOT_CHAIN.md`
  § Anti-rollback). An image at or above the floor still boots, and so
  does any older image on a release that does not carry the floor (up
  to v2.1.0-rc14). The kernel devicetree and kernel digests in PCR 0
  and PCR 8 change, so remote attestation sees such a write either way.

Closing the first two requires fusing the OTP key, so that the SPL
which starts the measurement chain is one the boot ROM has
authenticated. Until then the third is closed only against an attacker
who cannot also write the loader area, because the loader is what
enforces the floor.

**Well-resourced physical attacker.** Has access to chip-level
laboratory: decapsulation, side-channel analysis rigs, fault injection
equipment, focused ion beam. Capable of attacking SoC ROM, RAM, and
cryptographic operations at the silicon level.

*Stance.* TactiQ OS does not claim defense against this class for the
current generation of supported hardware. The reference SoC families
(RK3588 family, MediaTek Genio family, generic ARM64) are commercial
parts without certified physical attack resistance to this level.
Defense at this level is a hardware design problem; it is mentioned
here so that consumers of TactiQ OS understand the bound. For
deployment scenarios where this attacker is in scope, hardware
selection and physical security around the device are the
appropriate mitigations, not OS-layer hardening.

### Supply chain attacker

**Capabilities.** Compromise of any element of the chain that produces
the device's running software: the build host, the developer
workstation, an upstream dependency, the keying material used to sign
release artifacts, the CI identity used to authorize signing
workflows.

**Current mitigations.** SPDX 3.0 SBOM produced per build (wrynose
removed SPDX 2.2; rc2/rc3 shipped SPDX 2.2 with 763 packages, 7,178
files at 100% SHA-256 coverage — rc5 figures pending re-measurement).
CVE scanning via `sbom-cve-check` against the NIST NVD feed every
build. SLSA
v1.0 build-provenance attestation on the tagged source archive for
`v2.1.0-rc3` via `actions/attest-build-provenance` and Sigstore OIDC
keyless signing, generated by a workflow identity rather than a
personal account, recorded on the public Rekor transparency log
(consumer-side status of the attestation file is in
[`VERIFY.md`](VERIFY.md) §5). Per-file content reproducibility verified
at 99.943% byte-identity on `rootfs.ext4` between independent builds.
Kernel pinned to a specific LTS point-release series. Source archiver
retains upstream tarballs.

**Known gaps at this stage.** SLSA L3 on the rootfs image itself
requires a hosted hermetic builder; the current image build is local
(WSL2 + Docker). Two-independent-builds bit-for-bit diff is not yet a
required CI gate. Filesystem-image bit-identity (vs per-file content
identity) requires elimination of remaining non-deterministic sources
in `do_image_ext4`. Release builds since v2.1.0-rc11 use a release
RAUC keyring and a release FIT signing key instead of the in-tree
development root (`pki/dev/root-ca.pem`); the release keys are held
offline, not as CI secrets (`RELEASE_INTEGRITY.md` §2.3). Full roadmap in `SUPPLY_CHAIN.md`.

## Trusted Computing Base

The TCB of TactiQ OS is the set of components whose compromise
invalidates the security guarantees of the platform. It is drawn at
the smallest scope that is consistent with the present
implementation.

**In TCB.**

- SoC boot ROM and any immutable hardware roots of trust on the
  selected platform.
- Bootloader and FIT image (once signed; see boot chain status).
- Kernel image and initramfs (once signed and measured into the TPM;
  see boot chain status).
- TPM (discrete or firmware), with the caveat that the strength of
  the root depends on TPM class — see section 6.
- SELinux binary policy as deployed on the device.
- The release-signing keyring and the workflow identity authorized to
  produce signed releases.
- The RAUC update keyring as deployed on the device.

**Not in TCB.**

- Userland services running under SELinux confinement. They are
  protected, but their compromise is bounded by their domain rather
  than catastrophic to the platform.
- Workload models executing on the NPU or other accelerators. Model
  compromise is an application-layer concern.
- Network endpoints the device communicates with, including update
  servers and verifiers. mTLS provides authenticated and confidential
  channels; the endpoints themselves are out of TCB scope.
- USB-attached peripherals at any time, including during development.
  One USB interface is read on purpose: at boot, tactiq-operator-media
  mounts a FAT drive labelled TQ-OPERATOR read-only and copies at most
  three small files off it (the verifier's nonce, a stop release and its
  signature). Whoever holds such a drive at power-on can keep the agent
  stopped or its attestation down for that boot, and offers the kernel's
  FAT and USB storage code a file system of their choosing; lifting a stop
  still needs the operator's signature.
- The physical environment of the device.

The TCB will shrink as more of the boot chain is brought into a
verified state. It will not grow.

## Attestation declaration vs. measurement boundary

This is called out as a separate item rather than folded into one of
the adversary classes because it is the most consequential current
limitation and a consumer of this document needs to understand it
explicitly.

The attestation agent has the TPM quote the PCRs under a restricted
attestation key (AK), and the quote commits to the envelope
(tactiq-attest DDR-004). An adversary who controls the agent process
can no longer present PCR values of their choosing under that key: the
AK refuses to sign data that imitates a quote, and the verifier refuses
an AK envelope without one.

What is not yet proven to an outside verifier is that the AK lives in a
genuine TPM. That needs the AK registered against the TPM endorsement
key, with the EK certificate chained to the manufacturer. Until then the
verifier trusts the AK as presented at provisioning. This is the
remaining part of the difference between "the agent signs" and "the
system proves what it ran."

A consumer of attestation produced by TactiQ OS today should treat it as
a TPM-quoted statement of platform state under a key whose TPM residence
is asserted by whoever provisioned the device, not proven. After AK
registration against the endorsement key, it can be treated as a
hardware-measured statement of platform state.

This boundary is the central reason why production deployment of
TactiQ OS in trust-critical scenarios is a future state, not a
present one.

The full architectural specification of the attestation framework —
what is signed, freshness, replay defence, verification protocol,
key management, and the implementation roadmap from the current
stub state — is in [`ATTESTATION.md`](ATTESTATION.md).

## Per-platform variations

The architectural threat model above applies uniformly across all
supported `MACHINE` configurations. What varies between platforms is
the strength of the hardware primitives that anchor each part:

- **Class of TPM available.** A discrete TPM 2.0 chip provides a
  hardware-rooted attestation primitive that is independent of the
  main SoC. A firmware TPM (fTPM) implemented in the SoC's secure
  world (TrustZone TEE on ARM, equivalent on x86) provides a
  software-rooted primitive whose strength derives from the TEE's
  isolation guarantees. The threat model parameters are not the same.
- **Hardware-anchored secure boot.** Whether the SoC's boot ROM
  cryptographically verifies the next stage against an OTP-fused
  public key root depends on whether the OTP fuses have been burned
  for that target. Until they are, the chain of trust starts at an
  unverified bootloader.
- **Verified boot chain implementation status.** Whether FIT image
  signing, kernel module signature enforcement, and IMA appraisal
  policy are deployed varies per machine and per release.

The supported machine configurations and their current state along
these axes are tracked in `docs/machines/` as each platform completes
bring-up. At the time of this writing no machine has a functional
validation gate in CI: the workflows run static checks and script
tests only (Yocto recipe lint, shellcheck, YAML and distro config
validation, the RIM generator and reproducibility report tests,
measurement record integrity) and build no image. The SELinux policy
is checked for module structure in the CI of `tactiq-os-selinux` and
compiled only in the image build. Functional evidence is
recorded per run under `measurements/`. The physical Rockchip-family
machines (rock5a, rock5b, rock5t) are in active bring-up phase, with
a discrete TPM 2.0 exercised on the rock5a reference board and the secure boot
anchor not yet activated. The generic-arm64 machine is a
template configuration whose state depends on the target board.

`docs/machines/` is the canonical source for current per-platform
status. This threat model describes the model into which each
platform integrates as it matures.

## What this threat model does not cover

The following are explicitly outside the scope of this v0.1 model.
They may be added in subsequent revisions when implementation, use
cases, or consumer requirements warrant.

**Coercion-resistant operations and operator-side adversary
scenarios.** Duress codes, dead-man switches, cascading data
destruction, scenarios where a legitimate device holder is compelled
to operate it under adversary control. Tracked as future work tied to
specific deployment requirements; not part of the current generic
adversary model.

**Coordinated multi-party collusion.** Scenarios where multiple
nominally-independent actors in the supply chain, deployment, or
verification path act in concert against the platform's intended
beneficiary. This is a governance and contractual problem, not one
that operating-system controls can solve.

**Side-channel and fault injection at the silicon level.** Out of
scope for the current generation of supported hardware (see physical
attacker class). Tracked as a hardware-selection consideration rather
than an OS-layer mitigation target.

**Compliance mapping.** This document does not map adversary classes
or mitigations to NIST 800-53, ISO 27001, IEC 62443, or other
compliance frameworks. Compliance work becomes meaningful when there
is a specific deployment with a specific compliance target; at the
current stage it would be premature.

**Formal verification of the policy or the kernel.** Static analysis
of SELinux policy beyond syntax checks, formal proofs of kernel
properties, or model checking of the attestation protocol are not
part of the current state and are not on the near-term roadmap.

## References

- `DESIGN_PRINCIPLES.md` — per-domain rationale and current state.
- `ATTESTATION.md` — architectural specification of the attestation
  framework.
- `SUPPLY_CHAIN.md` — supply-chain self-assessment and roadmap.
- `SECURITY.md` — vulnerability disclosure policy.
- `VERIFY.md` — consumer verification procedure.
- `docs/release-notes/v2.1.0-rc7.md` — current release notes and known
  limitations.
- `docs/machines/` — per-platform bring-up status (canonical source for
  per-platform state).
