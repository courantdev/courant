# Supported OpenFOAM versions

Of the OpenFOAM forks and versions Courant reads in a run, it accepts a run only on one its error
rates were measured on. On any other version it reads, it still judges the run and still rejects
what it finds wrong, but it withholds an accept: the verdict is `insufficient`, with the code
`insufficient.unsupported_version`, naming the version it read and the versions that are
measured. Its next action never tells you to change your OpenFOAM version: it says what was
checked and where to ask for the version to be measured (with `--checks 0.8.0`, 0.8.0's default,
it says to review the result by hand or re-run the case on a measured version). A run whose
version Courant could not read is another case ([Not read](#what-each-tier-means)).

## The table

The table below is generated from the package's own supported-versions table (the same one
`courant doctor` prints), never typed. A version moves to tier 1 only when its fixtures are
committed, its certification matrix on its own pinned image accepts no faulted run and rejects
no healthy one, its healthy-run bar is met, and its kinds of case are in the measured envelope.
There is one exception, which the release rules name in advance: where the healthy-run bar was
missed, it may be released with the measured rate stated. Its row then says the bar is not met,
gives the measured result with its bound, and states that choice. No version is added by hand.

<!-- versions:begin -->
| Tier | OpenFOAM | What Courant answers | Fixtures | Matrix | Healthy run |
|---|---|---|---|---|---|
| 1 | OpenFOAM v2312 (ESI) | a measured OpenFOAM version: the gate's error rates were measured on it | 13 runs (7 healthy, 6 faulted) | pass, 2026-12-20, `sha256:097e45046a74` | met (RRD RM-21 version 2), figures in `courant/data/versions.json` |
| 1 | OpenFOAM v2406 (ESI) | a measured OpenFOAM version: the gate's error rates were measured on it | 12 runs (6 healthy, 6 faulted) | pass, 2026-12-20, `sha256:dd5aa20630a5` | INCONCLUSIVE (RRD RM-43) (measured at courant 1.0.0, not on this build's courant tree): 3 of 47 rejected, upper bound 17.16%; bar B2 not met; the maintainers chose to release with the measured rate stated (19 Dec 2026) |
| 1 | OpenFOAM v2412 (ESI) | a measured OpenFOAM version: the gate's error rates were measured on it | 13 runs (7 healthy, 6 faulted) | pass, 2026-12-20, `sha256:1ba02114b1c0` | met (RRD RM-21 version 2), figures in `courant/data/versions.json` |
| 1 | OpenFOAM v2506 (ESI) | a measured OpenFOAM version: the gate's error rates were measured on it | 13 runs (7 healthy, 6 faulted) | pass, 2026-12-20, `sha256:1578f5ded8bc` | met (RRD RM-21 version 2), figures in `courant/data/versions.json` |
| 1 | OpenFOAM v2512 (ESI) | a measured OpenFOAM version: the gate's error rates were measured on it | 13 runs (7 healthy, 6 faulted) | pass, 2026-12-20, `sha256:33fb575aa998` | met (RRD RM-21 version 2), figures in `courant/data/versions.json` |
| 1 | OpenFOAM v2606 (ESI) | a measured OpenFOAM version: the gate's error rates were measured on it | 13 runs (7 healthy, 6 faulted) | pass, 2026-12-20, `sha256:4229997e74de` | met (RRD RM-21 version 2), figures in `courant/data/versions.json` |
| 2 | OpenFOAM v2212 (ESI) | read and not measured: an accept is withheld (insufficient, VER-5.10) | none committed | none committed | none read |
| 2 | OpenFOAM v2306 (ESI) | read and not measured: an accept is withheld (insufficient, VER-5.10) | none committed | none committed | none read |
| 2 | OpenFOAM 9 (Foundation) | read and not measured: an accept is withheld (insufficient, VER-5.10) | none committed | none committed | none read |
| 2 | OpenFOAM 10 (Foundation) | read and not measured: an accept is withheld (insufficient, VER-5.10) | 12 runs (6 healthy, 6 faulted) | none committed | none read |
| 2 | OpenFOAM 11 (Foundation) | read and not measured: an accept is withheld (insufficient, VER-5.10) | none committed | none committed | none read |
| 2 | OpenFOAM 12 (Foundation) | read and not measured: an accept is withheld (insufficient, VER-5.10) | none committed | none committed | none read |
| 2 | OpenFOAM 13 (Foundation) | read and not measured: an accept is withheld (insufficient, VER-5.10) | none committed | none committed | none read |
| 2 | OpenFOAM 14 (Foundation) | read and not measured: an accept is withheld (insufficient, VER-5.10) | 12 runs (6 healthy, 6 faulted) | none committed | none read |
| 3 | every other version read: another fork (foam-extend, a vendor's), an older release, a `dev` build | not supported: an accept is withheld, and the verdict says the version is not supported | | | |
| none | the fork or the version could not be read | the fork or the version was not read | | | |
<!-- versions:end -->

OpenFOAM v2312 (ESI), OpenFOAM v2412 (ESI) and OpenFOAM v2506 (ESI) are tier 1 from 1.1.0,
beside OpenFOAM v2406 (ESI), OpenFOAM v2512 (ESI) and OpenFOAM v2606 (ESI). Each of the six
passed its certification matrix on its own pinned image. The five other than v2406 met the
healthy-run check of RRD RM-21 version 2, a version-transfer check on cases Courant was built on
and not an unseen-case rate; v2406's healthy-run bar is stated in its row. OpenFOAM v2212 (ESI)
and OpenFOAM v2306 (ESI) are read and not measured in 1.1.0, as are the Foundation versions in
tier 2 in the table above: a run on them is judged, and an accept is withheld. Sources:
`courant/data/versions.json` and `research/notes/release-1.1.0/tier-moves.json`.

## What each tier means

- **Tier 1, measured.** `accept`, `reject` or `insufficient`, with the error rates `courant verify
  --about` prints for that version.
- **Tier 2, read and not measured.** The run is judged on its own evidence. A run the checks
  find wrong (a crash, a blow-up, a non-finite residual, or a value that does not conform to a
  task specification you gave) is still a `reject`. Otherwise the verdict is `insufficient`,
  because no error rate of the gate is measured on that version (the reason
  `insufficient.unsupported_version`). The rules of practice (a Courant-number limit, a flat
  residual bar) decide nothing here, whether you give the case directory or the solver log alone;
  what they found is listed, and caps nothing. `courant gate --json` counts these runs apart
  (`insufficient_tier2`), and so does the Action (`insufficient-tier2`), so a CI job can tell "not
  measured, nothing found" from "nothing to judge": a tier 2 run insufficient for another reason (a
  log cut short, no residuals, a void specification) has nothing to judge and is counted in
  `insufficient`. With `--checks 0.8.0` they are counted with every other `insufficient`.
- **Tier 3, not supported.** An older release or a `dev` build of a fork Courant reads is judged
  as tier 2 and never accepted. A log whose banner names a fork whose log Courant does not read
  (foam-extend, a vendor's) is not read at all: it is `insufficient`
  (`insufficient.unrecognised_log`) whatever it shows, a crash included. The verdict says the
  version is not supported (with `--checks 0.8.0`, that it is not measured, and such a log is
  judged as 0.8.0 judged it).
- **Not read.** Where neither the solver log's banner nor a file the run wrote names the fork and
  version, the verdict says so under "not checked", and an accept on such a run is withheld too
  (`insufficient.unread_version`). With `--checks 0.8.0` such a run is judged as in 0.8.0, and
  can be accepted.

A patched or distribution build that prints the same banner version is that version. Where a log
holds more than one banner (a restart on another installation), the solver section that was
judged decides, and the verdict names each banner and the one that decided; with `--checks 0.8.0`
the first banner at the head of the log decides.

## On your machine

```bash
courant doctor                 # the table your installation carries
courant doctor ./my_case       # the fork and version read in this case, its tier and zone
```

`courant doctor` opens no network connection of its own. Given a case, it reads it as
`courant verify` does and prints the fork and version read, the tier, and the zone
([what is checked](CHECKS.md)).

To ask for a version to be measured, open an issue at https://github.com/courantdev/courant/issues
with the version and, if you can, one healthy run of it.
