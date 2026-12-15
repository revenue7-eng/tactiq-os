# Release evidence re-signed under another operator's root: the L3 check follows the pinned root (2026-12-03)

## Questions

1. Can another operator issue its own signing hierarchy with `gen-pki.sh`,
   under its own names, with the purpose OIDs the verifiers expect?
2. Can it sign the L3 evidence of a release (registration record, RIM,
   evidence list) with that hierarchy, using our own tools?
3. Does `scripts/verify-l3.sh` accept that set when the operator's root is
   pinned, and refuse it when ours is?
4. Does it refuse our published set when the operator's root is pinned?

## Why

Stage 1 of the "own root, own board" track: the verifiers take the root,
the board, the repository and the EK roots as parameters, with our values as
defaults. Its acceptance criterion is a set under a foreign test root that
passes with its own parameters and is refused with ours. The parameters were
in the tree; no run that exercises them was.

## Setup

- No board, no build. Nothing was written to any boot medium.
- Input: the published v2.1.0-rc15 release of `revenue7-eng/tactiq-os`:
  `SHA256SUMS`, `release-root-r2.pem`, `rim-rock5a.json`
  (`bb0bd5247d329d96d63f6823fd609e8b9b7767b3c8c784788494e23a294935dd`),
  `rim-rock5a.json.p7s`, `l3-evidence-rc15.tar.gz`
  (`1462c89c3eb17eec6d9dc3d533705fe95344bb01c26fc5ec5af76239db4f1344`).
  Per `VERIFY-L3-rc15.md`, the evidence comes from the release image on the
  reference board `TACTIQ-BENCH-001`, two cold starts from slot A, 44 quotes.
  Each file matched the release `SHA256SUMS`.
- Tree: `main` at `aaa6f7a`. Tools from that tree: `gen-pki.sh`,
  `scripts/mk-l3-evidence.sh`, `scripts/verify-l3.sh`.
- Machine: Ubuntu 24.04 container, OpenSSL 3.0.13, tpm2-tools 5.6
  (`tpm2_checkquote`), util-linux 2.39.3 (`script`).
- Procedure: `tests/verify-env/test_foreign_root.sh v2.1.0-rc15`. Every step
  is in that file; this record states what it found.

## What the test does

1. `gen-pki.sh prod`, `rim-prod`, `regsigner-prod`, `evsigner-prod` with
   `PKI_ORG="Foreign Root Test"`, `PKI_PREFIX="Foreign OS"`,
   `PKI_HOLDER="Test Operator"`, into a temporary directory. The leaves carry
   the same critical extended key usage values as ours (RIM
   `2.25.209288284150790823604684143005475146259`, Registration
   `2.25.205994972697553183157730487844756597568`, Evidence
   `2.25.303991386130890852620485224389791976682`).
2. From the unpacked release archive: the registration record is re-signed
   with the operator's Registration Signer (`openssl cms -sign -binary
   -noattr -md sha256`, as the record is signed today); `reg-signer.pem` and
   `signing-ca.pem` are replaced by the operator's; the archive is rebuilt by
   `scripts/mk-l3-evidence.sh` with the operator's Evidence Signer. The RIM
   is signed with the operator's RIM Signer. The quotes, `ak.pub`, `ek.der`
   and the Infineon certificates are not changed.
3. The operator's release list is a plain `SHA256SUMS` over the archive, the
   RIM, its signature and the `verify-l3.sh` of the tree. It carries no
   Sigstore signature; `verify-l3.sh` reports that step NOT ESTABLISHED in
   every run, ours included.
4. `verify-l3.sh` runs four times:

## Results

| Case | Set | Root pinned | Exit | PASS / FAIL / NOT ESTABLISHED | FAIL lines |
|---|---|---|---|---|---|
| control (separate run, release copy of the script) | ours | ours | 0 | 170 / 0 / 11 | none |
| 1 | operator's | operator's file and fingerprint | 0 | 170 / 0 / 11 | none |
| 2 | operator's | operator's file, our fingerprint (default) | 1 | 169 / 1 / 11 | root fingerprint |
| 3 | operator's | our file and fingerprint | 1 | 113 / 7 / 51 | evidence list signature and its signer EKU, leaf chain, record CMS and its signer, RIM CMS and its signer EKU |
| 4 | ours | operator's file and fingerprint | 1 | 112 / 8 / 51 | as case 3, plus "this script differs from the verify-l3.sh listed in the release SHA256SUMS" (the tree's script is newer than rc15's) |

The counts above are from the machine in Setup, where `pki.infineon.com`
answered. A second run of the same test on another machine (same OpenSSL
and tpm2-tools versions, tree at `cdf653f`) gave every case one PASS fewer
and one NOT ESTABLISHED more (case 1: 169 / 0 / 12): Infineon did not answer
there, `verify-l3.sh` used the Infineon certificates from the archive and
reported "EK chain independent of the release signer" as NOT ESTABLISHED.
The four expected results were the same on both machines.

Case 1 differs from the control only in the lines naming the root file and
its fingerprint. In case 2 every other check passes because the chain checks
run against the root file given; the fingerprint pin is the one place that
decides whose root it is, as the script's header says.

Check that the test can fail: with the fingerprint comparison in a copy of
`verify-l3.sh` replaced by an unconditional PASS, the test reports case 2 as
`FAIL` (exit 0 where 1 was expected) and exits 1.

## What this does not establish

- The image, the loader and the FIT key are ours. The operator built
  nothing; the board's U-Boot still trusts only our FIT key.
- The RIM and its PCR values were computed by us. The operator signed them;
  it did not recompute them from images of its own
  (`scripts/mk-pcr-reference.py`).
- The operator ran no registration. Its signature over our record is a
  statement it did not check; `verify-l3.sh` already reports the registration
  event as NOT ESTABLISHED.
- No Sigstore signature over the operator's list.

Those need the board: an operator FIT key in the loader, a build, a
reference from its own images, a registration under its own Registration
Signer.
