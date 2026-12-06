# What Courant checks, and what it does not

Courant reads an OpenFOAM run (the case directory and the solver's log) and answers `accept`,
`reject` or `insufficient`. This page says what that answer rests on. Every number on it carries
its denominator and comes from Courant's published benchmarks
([RESULTS.md](https://github.com/courantdev/courant/blob/main/RESULTS.md)); every code a verdict
cites is explained by `courant explain CODE` and in the [code reference](CODES.md).

## Three classes of check

| Class | The question | What it needs | Measured reach, on real OpenFOAM v2406 runs |
|---|---|---|---|
| **Invalidity** (no reference) | Did the run fail in a way the physics or the numerics make visible: divergence, residuals that did not converge, a Courant number over its limit, unbounded fields, a boundary flux that does not balance, an impossible setup? | The log and the case | Wrong results accepted: 0 of 23. Good results rejected: 0 of 8. Of 20 runs with the right physics and one wrong input, caught without a specification: 8 of 20 |
| **Conformance** (a task specification) | Is this the problem that was asked? Each value the specification names (boundary values, properties, gravity, time control, geometry scale, and modelling choices if it names them) against the case, and where the deck is not all the solver read, against what ran | A specification locked by its hash (`courant spec init` drafts one from a reference case) | Of the same 20, caught against the specification: 20 of 20. False alarms on untouched tutorials: 0 of 7 |
| **A reference answer** | Does the answer match a trusted one? | A reference solve or an experiment | Not checked. The report says so |

Without a specification Courant decides whether a run is *valid*. With one it decides whether the
run is *the problem that was asked*. It never decides, on its own, whether a valid, conformant run
matches reality.

## Laws, contracts and rules of practice

Every check is one of three kinds, and the kind says where it may decide:

- A **law** holds for any sound run: a crash, a non-finite residual, a flux that does not balance
  on a run that must balance, a steady solve that did not converge. A law decides wherever its
  conditions hold.
- A **contract** is a criterion the case itself wrote: its own `residualControl`, or a value a
  task specification names. A contract decides wherever it is written.
- A **rule of practice** is a threshold measured on Courant's seven certification families (a
  flat residual bar, a Courant-number limit). Outside the kinds of case it was measured on, its
  threshold is not measured.

## The three zones

Each verdict says which zone the run is in, in these words:

- **Zone 1: a kind of case Courant's error rates were measured on.** Every check decides.
- **Zone 2: Courant read the run whole; its kind of case is not one the error rates were measured
  on.** A law or a contract decides as everywhere and can reject. A rule of practice that would
  reject does not reject here: it withholds the accept, and the verdict is `insufficient` with
  `insufficient.practice_unmeasured`, naming each finding, its value and its bar. A run with
  nothing against it is accepted, with its coverage stated.
- **Zone 3: Courant did not read the run whole.** The verdict names the files no check read.

The zone is written by default, with the checks that decided and those that abstained and why
(the verdict's `coverage`); `courant doctor ./my_case` prints it too. On an OpenFOAM version that
is read and not measured (tier 2 or 3, [Supported versions](VERSIONS.md)) no rule of practice
decides, whether the case directory or the solver log alone is given. With `--checks 0.8.0`
(0.8.0's default) the zone is not assessed, every check decides as on the seven families, and the
verdict lists what it did not check.

What deciding applicability changed, on OpenFOAM v2406 tutorials named nowhere in Courant and run
unmodified (no reference answer exists for them, so a non-accept is disagreement with the
settings the tutorial ships, not an error found): of 72 that completed, the published 0.7.1 with
its default did not accept 38 of 72 and rejected 36 of 72; the 0.8 gate that decides
applicability, under its `--checks next` (measured on 0.8.0's development build, 0.7.2.dev0),
did not accept 16 of 72 and rejected 4 of 72. Its pre-registered bar (a non-accept rate under
10%) was refuted, and is published as such. These are not 1.0.0's rates: neither 1.0.0's default
nor its `--checks next`, which holds other checks, was measured on these runs.

The 1.0.0 default was measured on 47 other healthy OpenFOAM v2406 tutorials, run unmodified
with no specification: it rejected 3 of 47 (95% upper bound 17.16%), accepted 16 and found 28
insufficient, so 31 of 47 were not accepted. Its pre-registered bar (an upper bound of rejects
under 10%) is not met, and 1.0.0 is released with this rate stated
([Supported versions](VERSIONS.md)).

## What is never checked

- Discretisation error from a single mesh, and accuracy against an experiment or a reference
  solve. Both are listed under "not checked" on every report.
- Near-wall y+ and the flow regime from a Reynolds number: Courant reads no y+ and derives no
  length scale for a Reynolds number.
- What a specification does not name: a modelling choice the task leaves open (the turbulence
  model, the resolution, the domain), and a specification that is itself wrong.
- Another solver's output (Fluent, STAR-CCM+, SU2): OpenFOAM only, on the versions in
  [Supported versions](VERSIONS.md).

Every verdict carries its own "not checked" list in fixed words, so what one run was not checked
on is on its report.

Courant never edits a case, never runs a solver, and its checks never use the network
([NETWORK.md](NETWORK.md)). A language model never decides a verdict.
