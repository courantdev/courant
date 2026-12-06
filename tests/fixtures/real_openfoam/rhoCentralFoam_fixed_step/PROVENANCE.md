# rhoCentralFoam, fixed step (RRD RM-40, arm A)

One of RRD RM-40 arm A's six kept rhoCentralFoam runs: a shipped v2406 tutorial, run by its own
`Allrun`, serial, in RM-40's pinned image
`opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`
(RM-40's runner, `run_case`). Named here by its shape, not its tutorial's name (which is also an
RRD RM-43 held-out case's): a 2-D supersonic case at an inlet Mach number of 5 whose
`system/controlDict` sets `adjustTimeStep no`, laminar, inviscid (`mu 0`), 2,000 steps to `End`.
Committed for T-READERS-2-REAL (TRD VER-30 part 2: the parser's reading of centralCourantNo.H's
line, checked on a real log). RM-40's runs are measured, not held out for tuning; nothing is
tuned on it here.

- `log.rhoCentralFoam.gz`: the kept log's bytes, from RM-40's kept case archive on the cloud box
  (the archive's SHA-256 checked against RM-40's `records.jsonl`), equal to RM-40's
  `logs/<case>/log.rhoCentralFoam.gz`; brought to this machine on 30 Nov 2026 in a tarball
  checked by SHA-256 at both ends; recompressed with `gzip -9 -n`. Decompressed: 908,675 bytes,
  SHA-256 `8a5f4fe75681a281b5ad73c736c3cfdf1474b8c4eacf6419b951642c534140cb`.

The banner's `Case : /tmp/case` is the container's path. A public tutorial; nothing of the
SilentBench hidden split.
