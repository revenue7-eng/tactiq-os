# Published PCR reference for INDEPENDENT_VERIFICATION.md section 5

`pcr-ref.json`: `scripts/mk-pcr-reference.py --require-key dev-fit` on the
`fitImage`, `u-boot.itb` and `idbloader.img` of `tactiq-image-dev` built in
`/home/andrew/pub-build` from published inputs at `c451290`. `3915f5f`, the
revision section 5 names, is the merge of `c451290` with one measurement
record added; the image is the same. The reference built the same way on
the RunPod host of `host-independence-20261212.md` has the same PCR values.
