# A wrong verdict, a bug, a security problem: reaching Courant

Reaching Courant needs no account. `courant verify --about` and the footer of the HTML report
(`courant verify --html`) print these same routes.

## A wrong verdict

A verdict you believe is wrong (a run accepted that should not be, or a sound run rejected) is the
report Courant most needs. Open an issue at https://github.com/courantdev/courant/issues or write
to hello@courant.dev, and attach:

- the evidence pack: `courant verify ./my_case --pack evidence` writes it;
- the output of `courant version`.

```bash
courant verify ./my_case --pack evidence
courant version
```

The pack holds `verdict.json` (the verdict), `report.md` (its report), `inputs.manifest` (each
input's path, size and SHA-256) and, when the verdict was judged against a task specification
(`--spec`), `spec.json`, that specification byte for byte. It holds no case file: no mesh, field
or log. Anyone with the case can re-derive the pack (`courant verify --check-pack evidence --root
./my_case`), so we can check the verdict against the run if you share the run later.

If file names, patch names or the run id are your own words, a support bundle with them replaced
says the same without them:

```bash
courant doctor --bundle support.json --verdict evidence/verdict.json --pseudonymise
```

A folder of runs: `courant precheck DIR` writes one archive of evidence packs and a summary, with
no log, mesh or field file, to send instead of the cases ([Quickstart](QUICKSTART.md)).

## A bug or a question

Open an issue at https://github.com/courantdev/courant/issues. Apart from usage counts (off with
`COURANT_TELEMETRY=0`, [NETWORK.md](NETWORK.md)), Courant sends nothing of yours by itself: what
you send is what you attach.

## A security problem

Report it privately, through GitHub's private vulnerability reporting on
github.com/courantdev/courant (Security, then "Report a vulnerability"), or to hello@courant.dev,
not in a public issue. A verdict a crafted input can turn to `accept`, a command that reads
outside the directories it was given or opens a connection that is not its purpose, and a release
whose signature check can be bypassed all count
([SECURITY.md](https://github.com/courantdev/courant/blob/main/SECURITY.md)).

## Paid help

Paid help on your own cases: write to hello@courant.dev. Courant itself has no account and no
checkout; it sends only usage counts, off on request ([NETWORK.md](NETWORK.md)), and the gate is
the same whoever runs it.
