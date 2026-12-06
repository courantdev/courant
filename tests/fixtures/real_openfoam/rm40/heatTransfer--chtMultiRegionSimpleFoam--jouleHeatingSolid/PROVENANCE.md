# heatTransfer/chtMultiRegionSimpleFoam/jouleHeatingSolid (RRD RM-40, arm A)

The v2406 tutorial `heatTransfer/chtMultiRegionSimpleFoam/jouleHeatingSolid` as RRD RM-40 ran it: its own `Allrun`, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` (RM-40's header: `image` and `image_id`), `--cpus 2`, a 2700 s cap, `--network none` (`scripts/rm40.py` `run_case`, `scripts/rm39.py` `docker_argv` and `container_script`). Cut to what Courant's readers read, for T-GATE-READERS-1 (TRD VER-30, `tests/unit/test_rm40_reader_gaps.py`). A public tutorial; nothing of the SilentBench hidden split.

## Where it came from

- RM-40's kept logs (`log.<application>`, the utilities' logs, `log.Allrun`): the box's `/home/boxes/courant-product/build/rm40/logs/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/`, fetched on 28 Nov 2026 in one tarball, SHA-256 `408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa`, and checked against the box's copies. Each is the kept file's bytes, recompressed.
- The case: RM-40's kept case directory on the box, `/home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case` (12 MB), packed on the box on 28 Nov 2026 with `tar -czf` of `0 20000 system constant/g constant/regionProperties constant/solid/thermophysicalProperties constant/solid/polyMesh/boundary log.Allrun log.blockMesh.solid log.chtMultiRegionSimpleFoam .rm40_exit` (tarball SHA-256 `6701f697b437ad50cc9384f266b8f9f70e18431adbaa4d554eed9676f1b3d962`, 613,355 bytes, checked after the copy). The logs in the case are byte-identical to the kept logs.
- Cut: the judged time directory `20000/` (its `solid/` fields and `uniform/`), `0/`, `system/`, `constant/` without the region mesh's `faces`, `points`, `owner` and `neighbour` (1.6 MB); left out also `19950/` (the time before), `0.orig/`, `postProcessing/` (a line sample, 3.2 MB), and the tutorial's scripts.

## RM-40's verdicts on the whole case

From RM-40's own verdict documents (`verify.<column>.stdout.gz`, kept beside the logs; not committed here):

- `release` (0.7.1, the default): accept, VER-5.6 (no reason)
- `base` (0.7.2.dev0, --checks next): accept, VER-5.6 (no reason)
- `measuring` (0.7.2.dev0 at e2cadc49, --checks next): insufficient, VER-5.17 (insufficient.reading_incomplete)

## Notes

- RM-40's gate read no file under `20000/solid/` (its `run.inputs`): the gap P-REGION-FIELDS closes.

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz`; every `.gz` here was written with gzip level 9, no name, mtime 0). "Read by RM-40's gate": yes when RM-40's `verify.base.stdout.gz` lists the path with the same SHA-256 (`run.inputs`), blank when it does not list the path.

| File | Bytes | SHA-256 | Source | Read by RM-40's gate |
|---|---|---|---|---|
| `.rm40_exit` | 2 | `4355a46b19d348dc2f57c046f8ef63d4538ebb936000f3c9ee954a27460dd865` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/.rm40_exit |  |
| `0/solid/T.gz` | 1287 | `3e82cc07043cf8f5fe54d7add60b007bdcbe3cd112f7aea9b216b5e136d65e10` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/0/solid/T | yes |
| `0/solid/jouleHeatingSource:V.gz` | 1304 | `510b483ee7747b4e98f9ff3121cf3b7b82ee1be0fa0f7e391fc49105dde6577f` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/0/solid/jouleHeatingSource:V | yes |
| `0/solid/jouleHeatingSource:sigma.gz` | 1251 | `9ade4b7554a5fc645815e364da1ecdd92874e45719cfd3f0c198882236a5ec18` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/0/solid/jouleHeatingSource:sigma | yes |
| `0/solid/p.gz` | 1076 | `15227a00a4e2dcf6acffa26326d40deba695872ce0f65ccee83d5d62464f7d8f` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/0/solid/p | yes |
| `20000/solid/T.gz` | 80094 | `3972047df6679768fa31e652376a4c95efcea1cc1a19b7c85ab14082cfac2fe6` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/20000/solid/T |  |
| `20000/solid/jouleHeatingSource:V.gz` | 71397 | `b1382f28525046a2c290a21c433cc35309d61da67101815b1fcf96a54b093003` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/20000/solid/jouleHeatingSource:V |  |
| `20000/solid/jouleHeatingSource:sigma.gz` | 1312 | `d6f92aa03639350561845e370374f84b78d2f90574aa9f9d3cec36e471f529f2` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/20000/solid/jouleHeatingSource:sigma |  |
| `20000/solid/p.gz` | 1441 | `b993c073025bc04495058ec99c03f1b17a84cc95047463038261c2f8cb957b07` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/20000/solid/p |  |
| `20000/uniform/functionObjects/functionObjectProperties` | 2850 | `03cccbb5a66bd5078e3635f1eb44d66aee2b271830ea3638321c5d67a6a972f3` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/20000/uniform/functionObjects/functionObjectProperties |  |
| `20000/uniform/time` | 1018 | `6b08470b136b38216a75e96483822830203348281ff2ebfa7119810f9c380df6` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/20000/uniform/time |  |
| `constant/g` | 909 | `6231a2b1a2d8dce58868cfe88f61e0b79a4c9c0fedc9f6dc88bb273ac406173c` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/constant/g | yes |
| `constant/regionProperties` | 890 | `212647113ed31a14295e4fb7264875407a2448e7f6a83bbc0e70aa44f31fad19` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/constant/regionProperties | yes |
| `constant/solid/polyMesh/boundary` | 1534 | `3e8d64e6429ff8665f3f14911e4883584857bd5ce697568788e82914e17953c2` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/constant/solid/polyMesh/boundary | yes |
| `constant/solid/thermophysicalProperties` | 1320 | `f6f66d642ab42552ad39b88efcd2b94c5cbf1df0b342616c93fa248d0167328c` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/constant/solid/thermophysicalProperties | yes |
| `log.Allrun.gz` | 163 | `6a1961aa5eaf6604a9ece35616b77a09e6cf9ca693dc01a89a125ea84b7f36dc` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/log.Allrun.gz | yes |
| `log.blockMesh.solid.gz` | 2417 | `95b882dd465fdf146475c439b36bd329cefc3cc23e3d9b78c8902e3f185231de` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/log.blockMesh.solid.gz | yes |
| `log.chtMultiRegionSimpleFoam.gz` | 6669385 | `c6857ac7c68216c4ad8322d304e27fa19e98afe88f80de60fb0c941f3e4c10d9` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/log.chtMultiRegionSimpleFoam | yes |
| `system/controlDict` | 1794 | `e09149288bd10dcaa600c1fc018e4a70c9ef9bc76b602e90c99c5fbf312b82a2` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/controlDict | yes |
| `system/decomposeParDict` | 889 | `bd3aeef4b17763a85b251a1feb9f44eceac49aa173089c52cb539e94e0f1dd71` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/decomposeParDict |  |
| `system/fvSolution` | 847 | `699e76d1f5b59b9460cf8abacf7a977188fb3395f3a5e030293d5f04aa1fc231` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/fvSolution | yes |
| `system/solid/blockMeshDict` | 1672 | `2cb803dafe808945e2e3aee47e97899445465753a7b053efeb8148a4e5d09af0` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/solid/blockMeshDict |  |
| `system/solid/decomposeParDict` | 889 | `bd3aeef4b17763a85b251a1feb9f44eceac49aa173089c52cb539e94e0f1dd71` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/solid/decomposeParDict |  |
| `system/solid/fvOptions` | 1244 | `f0bc68e7b00cc98da198756f6c743b5d50c2a34408e9debad75f880ae6324059` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/solid/fvOptions |  |
| `system/solid/fvSchemes` | 1242 | `8be252cc7fcd94740c1eb10c96d565c86c453885043e6a08e671b72fdc87c9a3` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/solid/fvSchemes | yes |
| `system/solid/fvSolution` | 1263 | `58d7f1a48faf76ed7e8863bf22601bffd54ca18ef87478d4680af806c88c21ae` | box /home/boxes/rm40-detail/heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid/case/system/solid/fvSolution | yes |
