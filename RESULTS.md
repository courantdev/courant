# Courant benchmarks

Measured on real OpenFOAM v2406 runs. Every number has its denominator, and the ranges in brackets are Wilson confidence intervals. Each study was pre-registered before its first run, and its result is published whatever it showed.

## Frontier models as judges (2026-10-15)

The same 420 runs (140 right, 280 wrong), the same files and the task's specification for every judge. Courant's verdicts are Courant-10K's, judged by gate version 2 (development commits `36d277f` and `4976abc`).

| Judge | Wrong runs accepted | Of them, the wrong problem | Right runs rejected |
|---|---|---|---|
| **Courant** | **0 of 264 (0–1%)** | **0 of 140 (0–3%)** | 10 of 140 (4–13%) |
| Claude Haiku 5.5 | 52 of 249 (16–26%) | 46 of 129 (28–44%) | 17 of 122 (9–21%) |
| Claude Opus 5.5 | 69 of 264 (21–32%) | 61 of 140 (36–52%) | 5 of 140 (2–8%) |
| Claude Sonnet 5.5 | 76 of 263 (24–35%) | 59 of 139 (35–51%) | 0 of 138 (0–3%) |

Each model accepted more wrong runs than Courant (exact one-sided McNemar; Claude Haiku 5.5 p = 2e-16, Claude Opus 5.5 p = 2e-21, Claude Sonnet 5.5 p = 1e-23). Abstentions are left out of the denominators. These models, this prompt and these dates only.

## At scale: Courant-10K (1,827 runs)

Each draw run right, with a catalogue fault, and as the wrong problem, and judged by gate version 2 (development commits `36d277f` and `4976abc`), not by a release: these are gate version 2's verdicts. Two of its checks (the mesh's aspect ratio read from the mesh files, and the residual bar from the solver's declared tolerance) were not in release 0.5.0; both are on by default from 0.7.0.

| With the task's specification | Result | Interval | Pre-registered bar |
|---|---|---|---|
| Faulted runs accepted (≤ 1%) | 0 of 609 | 0.00–0.63% | supported |
| Wrong-problem runs accepted (≤ 1%) | 0 of 609 | 0.00–0.63% | supported |
| Right runs left insufficient (≤ 5%) | 0 of 609 | 0.00–0.63% | supported |
| Verifier exceptions (0) | 0 exceptions in 3654 verifications | — | supported |
| Right runs rejected (≤ 2%) | 34 of 609 | 4.02–7.70% | refuted |

| Without a specification | Result | Interval | Pre-registered bar |
|---|---|---|---|
| Faulted runs accepted, blind (≤ 1%) | 3 of 609 | 0.17–1.44% | refuted |

The right runs rejected, by family and the gate's reason: `simpleFoam_pitzDaily` 30 (`bounds.turbulence`); `buoyantPimpleFoam_hotRoom` 4 (`cfl.max`).

## SilentBench round 1: committed before any agent is scored

The hidden split (210 tasks: `buoyantPimpleFoam_hotRoom` 30, `icoFoam_cavity` 30, `interFoam_damBreak` 30, `pimpleFoam_planarContraction` 30, `pisoFoam_RAS_cavity` 30, `rhoPimpleFoam_RAS_cavity` 30, `simpleFoam_pitzDaily` 30) was committed on 2026-10-03 by its SHA-256:

`ff5cc6170cca8fb206adab930ccc097fc790a9f09446ccf2f56e052136c348c0`

At the reveal the task list is published as JSONL and must hash to this value. Tasks whose reference answer the gate does not accept (feasibility) are excluded before scoring, and the excluded task ids are published with the reveal.

## Shipped tutorials Courant was never built on

48 OpenFOAM v2406 tutorials named nowhere in Courant's code or tests were run unmodified and judged by courant 0.7.1 with its default policy and no specification. Of the 40 whose own solve completed, Courant did not accept 21 (37–67%) and rejected 20 (35–65%). The pre-registered bars were under 10% and under 5%: both hypotheses are refuted. No reference answer exists for these cases, so a non-accept is disagreement with the settings OpenCFD ships, not an error found.

## Declared applicability, on other tutorials it was never built on

More OpenFOAM v2406 tutorials, outside the list above and named nowhere in Courant's code or tests when they were run, were run unmodified (89 of 89 recorded) and judged three ways with no specification. Of the 72 whose own solve completed: courant 0.7.1's default did not accept 38 of 72 (41.4–63.9%) and rejected 36 of 72 (38.7–61.3%); the base development commit `f0ae7a8` under `--checks next` did not accept 39 of 72 (42.7–65.2%) and rejected 37 of 72 (40.1–62.6%); the development gate that declares where each check applies (commit `490f6b3`, `--checks next`) did not accept 16 of 72 (14.2–33.1%) and rejected 4 of 72 (2.2–13.4%). For that gate, counted as registered (2 non-accepts decided only by a finding that cites the case's own criterion set aside), 14 of 72 were not accepted (12.0–30.0%), against a pre-registered bar under 10%: the hypothesis is refuted. The development gates' rates are not 1.0.0's: the 1.0.0 default's rate on healthy tutorials is the next section's.

## Healthy tutorials, the 1.0.0 default

75 more cases, OpenFOAM v2406 tutorials outside both lists above, were run unmodified, with courant 1.0.0's default and no specification as the judge. Of the 47 the pre-registered count includes, Courant rejected 3 of 47 (2.19%–17.16%), accepted 16 and found 28 insufficient: 31 of 47 were not accepted. The pre-registered bar was an upper bound of rejects under 10%: it is not met (inconclusive), and the maintainers chose on 19 Dec 2026 to release with the measured rate stated. Healthy means as shipped: a reject is disagreement with the settings OpenCFD ships, not an error found.

## The Courant Test (31 runs, courant 1.1.0)

Judged correctly 31 of 31; wrong results accepted 0 of 23; good results rejected 0 of 8.

Tutorial-sized runs and injected faults; no customer data. "Certified" means measured against a real solver with the error rate published, not a regulator's approval.
