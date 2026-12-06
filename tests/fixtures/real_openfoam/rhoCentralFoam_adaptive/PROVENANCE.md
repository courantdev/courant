# rhoCentralFoam, adaptive step (RRD RM-40, arm A)

One of RRD RM-40 arm A's six kept rhoCentralFoam runs: a shipped v2406 tutorial, run by its own
`Allrun`, serial, in RM-40's pinned image
`opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`
(RM-40's runner, `run_case`). Named here by its shape, not its tutorial's name: a 1-D shock
case whose `system/controlDict` sets `adjustTimeStep yes`, laminar, inviscid (`mu 0`), 142 steps
to `End`. Committed for T-READERS-2-REAL (TRD VER-30 part 2: the parser's reading of
centralCourantNo.H's line, checked on a real log).

- `log.rhoCentralFoam.gz`: the kept log's bytes, from RM-40's kept case archive on the cloud box
  (the archive's SHA-256 checked against RM-40's `records.jsonl`), equal to RM-40's
  `logs/<case>/log.rhoCentralFoam.gz`; brought to this machine on 30 Nov 2026 in a tarball
  checked by SHA-256 at both ends; recompressed with `gzip -9 -n`. Decompressed: 57,179 bytes,
  SHA-256 `f70fe5771ef8be244be90650a6322a9711b31d6bdc8f57909e02c6aa0dc464ca`.

The banner's `Case : /tmp/case` is the container's path. A public tutorial; nothing of the
SilentBench hidden split.
