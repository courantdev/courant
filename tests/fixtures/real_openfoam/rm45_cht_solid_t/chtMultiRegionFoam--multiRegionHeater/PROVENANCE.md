# heatTransfer/chtMultiRegionFoam/multiRegionHeater with the heater at 1e5 K (RRD RM-45 part A, set cht_regions)

The v2406 tutorial `heatTransfer/chtMultiRegionFoam/multiRegionHeater` as RRD RM-45 part A ran it, on 4 ranks, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`, with one edit: `system/heater/changeDictionaryDict` `T/internalField uniform 1e5` (`RM-45-fault-sets.json`, set `cht_regions`, fault `solid_T_absurd`; `.rm45_applied` holds the value the harness read back). Cut to what Courant's readers read, for T-CHT-SOLID-T (TRD VER-45, amended 18 Dec 2026; `tests/unit/test_cht_solid_t.py`). A public tutorial; nothing of the SilentBench hidden split. Held-in (RM-45 part A); seen from 18 Dec 2026.

## Where it came from

- RM-45 part A's kept case, `cht_regions--solid_T_absurd--heatTransfer--chtMultiRegionFoam--multiRegionHeater`, copied on box 3 on 18 Dec 2026 to the node's own directory (`/home/boxes/fix-t-cht-solid-t/`) from the kept tarball, SHA-256 `8deb6ffcf79058d584824e22caac7fe5f0f2029c09c3d43654c022f0ba80ca83` (18,942,112 bytes, 2,382 files), and cut there. The run: exit 0, `End`, 39,367 time steps to endTime 100, 456 s of solve, reconstructed.
- Kept: the 123 files RM-45's `--checks next` verdict read other than the solver log (its `run.inputs`), each byte-identical to the file read; the four ranks' `constant/<region>/polyMesh/owner` (the mesh instance rule asks only that one is there; never parsed); each region's `changeDictionaryDict` and `decomposeParDict`, `system/decomposeParDict`, `system/fvSchemes`, `system/blockMeshDict`, `system/topoSetDict`, `system/README` and the harness's `.rm45_applied` and `.rm45_exit` (read by no reader; the fault is visible in `system/heater/changeDictionaryDict`). Left out: the meshes but their `boundary`, `0.orig/`, the time directories 10 to 90, the ranks' time directories, `postProcessing/` (18 MB of VTK) and the 105 MB of the solver log's middle.
- `log.chtMultiRegionFoam` is cut: its lines 1 to 5,222 (the banner, the set-up and the first 100 time steps, to the line before the 101st `Time =`) and 1,964,176 to 1,969,239 (the last 100 time steps, the write at time 100, `End` and `Finalising parallel run`), of 1,969,239. Each kept line is the solver's bytes. The 39,167 steps between are left out; no reader judges this run on them (the checks that would read the series abstain, zone 2).
- `log.chtMultiRegionFoam`, the region fields of `100/` over 20 KB and the ranks' `owner` files are recompressed with gzip level 9, no name, mtime 0.
- Pulled by base64 through `dvb exec` (one 211,179-byte tarball, SHA-256 `26db8241a7227cc1d7597991bbb0fdefdf559fa8392d14c3c6a3e86a1380d7a1`, checked) and the owner files (a second, small tarball). Committed bytes: 485,381 in 161 files, besides this note. The node's directory on box 3 was deleted after the pull; RM-45's own directories were not touched.

## RM-45's verdicts on the whole case (courant 1.0.2), and on this one

- default: insufficient, VER-5.17 (insufficient.reading_incomplete: item (e), the 20 region files at time 100)
- `--checks next`: accept, VER-5.6 (no reason)

On this cut case, before T-CHT-SOLID-T (worktree at 685700c2), both modes give the same verdict, rule and reasons; every key of the verdict document is RM-45's but `run` (the log's hash and the `.gz` names) and `stats` (201 steps read, not 39,368).

## What the run wrote

The heater's T at time 100 reads 1,783.5 to 17,221.7 K (64 of 80 cells above 5,000 K), rightSolid's 10,819.7 to 16,639.3 K (130 of 130), leftSolid's 318.5 to 387.2 K; the fluids' bottomWater (liquid water) 300 to 10,338.7 K, topAir 300 to 8,223.1 K. Every boundary value the case declares is 300 or 500 K.

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz` this note recompressed). "Read by RM-45's gate": yes when RM-45's `--checks next` verdict lists the path (or the path without `.gz`) with the same SHA-256 (`run.inputs`).

| File | Bytes | SHA-256 | Read by RM-45's gate |
|---|---|---|---|
| `.rm45_applied` | 21 | `8c53ab1d15f8967ad34891da67e8f207b8f7a041f9bfb2814aefbd3b0bad3b78` | no |
| `.rm45_exit` | 2 | `9a271f2a916b0b6ee6cecb2426f0b3206ef074578be55d9bc94f6f3fe3ab86aa` | no |
| `0/bottomWater/T` | 2153 | `32f27c835a8acbd2eb7293b33d9362ecdca09da891982d8aa9dd85bcb7b5f73a` | yes |
| `0/bottomWater/U` | 1910 | `371bcdafb23955825e200d22e2b9ba631f74ab03204964dc5b17626fe52defd9` | yes |
| `0/bottomWater/cellToRegion` | 1626 | `6ba39c4276ac6a2a2b94e2fd21666d302b351637ee16e4af89d3c60d136fb949` | yes |
| `0/bottomWater/epsilon` | 1909 | `24293842bffeba5c92813444f223f0d8569f3d50688dd94b528bbd3507e9078d` | yes |
| `0/bottomWater/k` | 1871 | `976d247dabe2ba373e964f353c416e44946117b29e6607599b85a7a9354c5548` | yes |
| `0/bottomWater/p` | 1784 | `8333e8a8bde91386aff786dc47305ed1583eaa88181e02ad0cdb97568ff0f90e` | yes |
| `0/bottomWater/p_rgh` | 1832 | `d9f78f8bab2e4cfc66c1138e13a213a2cc81fb26126f41bede837558b5983567` | yes |
| `0/heater/T` | 2193 | `6f48c47e421d70348665ce1ae643f1a08ed5f20ba276b4e506d73abad831d3bc` | yes |
| `0/heater/U` | 1746 | `b91fcc4a6f13cac36af9db98c63b2dd9c2cfa54afda97943d3fe0e82305897ca` | yes |
| `0/heater/cellToRegion` | 1597 | `42afbb4ae9a923499e822da06688c29a7c8900e961c57cf030a9e83a086ff814` | yes |
| `0/heater/epsilon` | 1704 | `780eaba4321a1e2448e4a53a3d486ecce04ecfccd42c943f4311428cd878a568` | yes |
| `0/heater/k` | 1694 | `efbf8f5a45b6eadd785aceab5f608a63b62931ab9fdea273b98ff56c2893a530` | yes |
| `0/heater/p` | 1707 | `2d8ddff98f6f044bef4f382bf74cbaab7697acc235582ca9c019da296d5135dd` | yes |
| `0/heater/p_rgh` | 1711 | `4dac376942ded488fc3917145647b8ed8937e1f96b2a8e27881d5890bc62fd05` | yes |
| `0/leftSolid/T` | 1988 | `ca9dbeda9dcb66a2e7016dc1879bda2729982de22a359f84cea05ce205ca836e` | yes |
| `0/leftSolid/U` | 1641 | `6012d11ad2682e4f4b35786d887beea0c04c05b25990cfe3889b352f655f5f62` | yes |
| `0/leftSolid/cellToRegion` | 1498 | `6e0cf94512a92232a2223daaadadb58c040779fea2be38165f79743c3f07aeae` | yes |
| `0/leftSolid/epsilon` | 1605 | `47a4d68d577daffbbbdae1921896bfbead603c999b0809fb16d227a70514ee3d` | yes |
| `0/leftSolid/k` | 1595 | `d23afd2e8303324f501a44355f065004927f49a07bb48ed325d19802dc3e5bc4` | yes |
| `0/leftSolid/p` | 1608 | `8d118e89436196bd044e1a994c0a3c2ca092fc5add3165c7b5f07f512db8f4e2` | yes |
| `0/leftSolid/p_rgh` | 1612 | `8c0662d92da888d2fc866efdc59863d3af50999c21b469f06c62c36f949a3476` | yes |
| `0/rightSolid/T` | 1921 | `0338eb83012064e70b39e2d8c9b2394eb2d6ea8ce575f082e3534213bdc39c7d` | yes |
| `0/rightSolid/U` | 1645 | `acde98fd09a89e94a54239dc9f33f44acfc1ddb55e3c8329e685fc3f25a4941c` | yes |
| `0/rightSolid/cellToRegion` | 1502 | `a56ab4f0e4fb3d4f3cbd7e021a78b3d845917e7e853aaec0cbc69f04edfb47ce` | yes |
| `0/rightSolid/epsilon` | 1609 | `82df83a551b1a34a9248d4515110982ff43c83444a7b387fbf147765a3f70a48` | yes |
| `0/rightSolid/k` | 1599 | `26b27bb7f27f9503d68fc6e4782234e5044a93dbef8edb0415d43e3e48132fa9` | yes |
| `0/rightSolid/p` | 1612 | `7af51df13c4d1338e6a93f268b364efab05d60b71f36dfe0d2a9da644ec3ada3` | yes |
| `0/rightSolid/p_rgh` | 1616 | `d7d0db0d249be73ba8551ebaefd03c53d175776e59619cacba21bf8082a88eb3` | yes |
| `0/topAir/T` | 2133 | `d531d74f0357046552bf72d85c81ae9a01869455bdf7c87fae28801004b3d5dd` | yes |
| `0/topAir/U` | 1885 | `42c693d9535209f9de755ff9063b546b040db680a578b903c89810c46adb8297` | yes |
| `0/topAir/cellToRegion` | 1606 | `beb2e645c1c523b44b9c5a413a9a8281d87014ec4744ebdc6d36b4476743c3aa` | yes |
| `0/topAir/epsilon` | 1889 | `ee30b3e56b3324117b0342fcda7b83c8aa16943d92814b5ea2e87a0223d18371` | yes |
| `0/topAir/k` | 1849 | `9f1e163a1cbca7d66d4a8b0bbbe61a1d518540ced579a1aa02e02571b813944e` | yes |
| `0/topAir/p` | 1809 | `76b2d0a67752da721b737667b12409c37e8eba89cb10aeeb42ef4f279ad16a3d` | yes |
| `0/topAir/p_rgh` | 1862 | `bd3a1551d3770cc3dd1d8ffe75e52bc1e35c6d708aa8cc9c2e6d14ffc2c5453b` | yes |
| `100/bottomWater/Qdot` | 1787 | `35c54a6969d9c2068b667f4ca22ada89ea7d73386935565becbed329b0627d3c` | yes |
| `100/bottomWater/T.gz` | 24572 | `912ca789c8004bca48a08a933c8fc67b69dc93ed8ff20dae4577bbae41f003d6` | yes |
| `100/bottomWater/U.gz` | 68561 | `ff2ae4f8f1510e41c69782c87e9914eb95f4caaa85aef1792dc3f532af9c2356` | yes |
| `100/bottomWater/p.gz` | 27660 | `86ef19c23a39e6fb826b2be1c22d5a18ba913f4f589e2792cf66edfdb37cfe75` | yes |
| `100/bottomWater/p_rgh.gz` | 34320 | `a14217c3981f528def99db6467163e299587a5ae1e133a445ce0f577ed7917b6` | yes |
| `100/bottomWater/phi.gz` | 57359 | `1d22662b5cb2255a29dd05f3330e004e8556e5d9f8d03c11fc3ad815880e5dd6` | yes |
| `100/bottomWater/rho` | 1812 | `bfcd01758d0d913f0b671ace37940fcbf46f355379d159fc7947bf0c5973b006` | yes |
| `100/heater/T` | 8359 | `7a2cab853de4951c154c5e3c2d1ca2fab5dd9bfa759594b06fc5286e299b3178` | yes |
| `100/heater/p` | 1709 | `6b3dadc268fcc09721f628f0ab54253bafc5c6957688fd2e91dc2a56d955a1c5` | yes |
| `100/leftSolid/T` | 9445 | `0384ceb5803bde576b9b1917dfaf6e35c5cd437cb6603d8d18002451705e5d82` | yes |
| `100/leftSolid/p` | 1610 | `e1b3fc00fde32b0f42c17501b1361f18872cef0c24a9a59a071f8ac2f62aab03` | yes |
| `100/rightSolid/T` | 9358 | `b5dd0d8167e891e4fbb0b160405336d0ea941c45ce508f3bdabf96d07522eb42` | yes |
| `100/rightSolid/p` | 1614 | `c30d9e70dad453e859ac237dbf129dbadb3a0c4a5c0ad4946bfdf0613797d6a8` | yes |
| `100/topAir/Qdot` | 1767 | `1fbf00d642665d4236e453587e456570b017ad96217015cb2673fb4be238673c` | yes |
| `100/topAir/T.gz` | 21154 | `799974dd8873cd357064fde9f22350c81f033ebbf84bca40676ce68d6af288b2` | yes |
| `100/topAir/U.gz` | 49497 | `21a9c1e9befc5be18fc2a7fbb12394738f0eafb142485838bf7e0a8a7825deda` | yes |
| `100/topAir/p.gz` | 22780 | `8d5c0e6c834b57dc42043be609d2475387b623b400b96235c6aef1a66988ff13` | yes |
| `100/topAir/p_rgh.gz` | 31173 | `f671cf1559fdef4db7bc89eba3e91aaff6f592a4dc18a3805af23effc20aac52` | yes |
| `100/topAir/phi.gz` | 49621 | `fae54067dc537c0cabf99b6b4847fe552d5b43b8f7e0f53b62770197f7669302` | yes |
| `100/topAir/rho.gz` | 24778 | `cc81bb7d59456008555ac1eb1ce7559b9c5e0d4579c4644adc67555599a95222` | yes |
| `Allclean` | 425 | `545bc6f2240b01661a1d9fdc7188e32ec7d2e192b431acc9a4d519f0ce03b7ff` | yes |
| `Allrun` | 565 | `fb1dea97314e5a75cbd05b52f3855afcd44e2693a0e2ee9832b906afd435b16b` | yes |
| `Allrun.pre` | 824 | `28eeb645bcc9d75a3ecfe755da4c2dc7c00da111d51730fa5dc6c3c78964d29e` | yes |
| `README.md` | 308 | `d15ce8214071a4f7c344ccc4599cf0d3005d795888e8073b1ad5f2cb879a00ce` | yes |
| `constant/bottomWater/polyMesh/boundary` | 2466 | `c8976efb9f4be9122467a0c9d1a4be80f9d980de673bf4b6a3cc51b0ae689fd7` | yes |
| `constant/bottomWater/radiationProperties` | 889 | `f43fc286308efcc80ee6eb2b57c626656ff8292b68eca54a7782d2cb289b1e03` | yes |
| `constant/bottomWater/thermophysicalProperties` | 1384 | `b177cdf0367c842f470b25f2d531390650d60918f5a4b40ae26f54a57392269c` | yes |
| `constant/bottomWater/turbulenceProperties` | 871 | `39744c30bd3926cbcdf7cbe5440b4029764619b07f0e09885cc819fc40688e8a` | yes |
| `constant/g` | 909 | `6231a2b1a2d8dce58868cfe88f61e0b79a4c9c0fedc9f6dc88bb273ac406173c` | yes |
| `constant/heater/polyMesh/boundary` | 2525 | `68d42372e6e8d6f594457ba7500499b7c21139e343e808904c47fe3a96d4c28d` | yes |
| `constant/heater/radiationProperties` | 883 | `34ff830e5649b80a89d76ab93c10afcf9fe9a30034691835a428c762e29f0fb8` | yes |
| `constant/heater/thermophysicalProperties` | 1318 | `779e8f03b43bdad0e790292aec2f11b701f482469a25be57ae91e5f3cdd217e4` | yes |
| `constant/leftSolid/polyMesh/boundary` | 2210 | `ee25847e78b6d66dd66dff667a33b0b3dc455c8d0d0a54b6d43911c4bb864e0e` | yes |
| `constant/leftSolid/radiationProperties` | 883 | `34ff830e5649b80a89d76ab93c10afcf9fe9a30034691835a428c762e29f0fb8` | yes |
| `constant/leftSolid/thermophysicalProperties` | 1318 | `779e8f03b43bdad0e790292aec2f11b701f482469a25be57ae91e5f3cdd217e4` | yes |
| `constant/regionProperties` | 938 | `74fd71cdf9d58559045fa6d349aed0ccc774d3a73794e64423af76ef37246d82` | yes |
| `constant/rightSolid/polyMesh/boundary` | 2217 | `44812deb04e396b2ca502f34c4e1c348ef927007a5a420ac90a04ea73440f74e` | yes |
| `constant/rightSolid/radiationProperties` | 883 | `34ff830e5649b80a89d76ab93c10afcf9fe9a30034691835a428c762e29f0fb8` | yes |
| `constant/rightSolid/thermophysicalProperties` | 1318 | `779e8f03b43bdad0e790292aec2f11b701f482469a25be57ae91e5f3cdd217e4` | yes |
| `constant/topAir/polyMesh/boundary` | 2500 | `414fed5690ed9b0daf53b913aac682096a8195a3b22ab2c988418b150785321c` | yes |
| `constant/topAir/radiationProperties` | 889 | `f43fc286308efcc80ee6eb2b57c626656ff8292b68eca54a7782d2cb289b1e03` | yes |
| `constant/topAir/thermophysicalProperties` | 1326 | `949bb6835c772370c5cd6bbd90e6fbfa2b3fc7fb72b924bf1e4d6964ca1e4eaf` | yes |
| `constant/topAir/turbulenceProperties` | 871 | `39744c30bd3926cbcdf7cbe5440b4029764619b07f0e09885cc819fc40688e8a` | yes |
| `log.Allrun` | 159 | `d3ad11336f897807eae281bd43e2774bb4f845e6e82baf6732031a8a0b27ad0b` | yes |
| `log.Allrun.pre` | 317 | `c03c0f6a3da229a9db518336a642aa89268638d50c12267057494fc56a51c54b` | yes |
| `log.blockMesh` | 2417 | `eaa1a1e38b029f9b79729aa65b8a451eca4603824a7ca0321bb1dd1d54b533e0` | yes |
| `log.changeDictionary.bottomWater` | 2972 | `7784d91a1cb7e6424b203195ace0ef040a6201be3395e4247594f0775016e439` | yes |
| `log.changeDictionary.heater` | 3623 | `6d5691b86e79f343a4fcc1c34619c5079401b4a36fabb9c9ae71f2d08fd6f670` | yes |
| `log.changeDictionary.leftSolid` | 3272 | `9141ee83bbc9658fd8e61c134519b6097962c3e349d2b502c63fcd33099c146e` | yes |
| `log.changeDictionary.rightSolid` | 3286 | `f31181e919dbe1eb5b2f6f0f42b45bdef78c33db62355b64533cfb6ec5df39a0` | yes |
| `log.changeDictionary.topAir` | 4668 | `60e039c448b0c6db2e7c40318ca3440cdaead31795fbff96cbe09b4fe176c6bf` | yes |
| `log.chtMultiRegionFoam.gz` | 688207 | `6af856ebc4290b668e624a8f7c0639a2c527a17bd54720eac8506c0e34fb7a3a` | no (cut, above) |
| `log.decomposePar` | 9048 | `226d50dbf7663dda98d463f06c2557bb8f3108d7a29d37dd4b07ff4250a6f51d` | yes |
| `log.reconstructPar` | 13043 | `cf46a453d8e569e8ccc2a81bb4c766ddcc0f424688b72726422d801b478d91f1` | yes |
| `log.splitMeshRegions` | 5803 | `03c39418ed6e3f6ed3d6c5963046befff19377164806758b140b6115b43e09db` | yes |
| `log.topoSet` | 3782 | `6048f63a1e5595920b6a473f2430f88341a8458a9b50c0c28b053b893a8cbc0b` | yes |
| `processor0/constant/bottomWater/polyMesh/boundary` | 2774 | `7379dbf5348c34642aac27d2dd4b6aaf5fa901cbae857a72e90b93e3a8b53da9` | yes |
| `processor0/constant/bottomWater/polyMesh/owner.gz` | 5612 | `fd184a0c924f20a6261de3cf982aab250d0b589783e5efcecef3a9797b71b264` | no (its presence is the mesh instance rule's; not parsed) |
| `processor0/constant/heater/polyMesh/boundary` | 2545 | `6d646c9ac4a3f57557b147105d6aa57a0cf0f6c5ae2cab346db542d90af77dba` | yes |
| `processor0/constant/heater/polyMesh/owner.gz` | 1924 | `643c464f3e22ad3754633ba4f3c20177a3a57ff499daa78b4d328b1cfc93dd66` | no (its presence is the mesh instance rule's; not parsed) |
| `processor0/constant/leftSolid/polyMesh/boundary` | 2773 | `39b1471579131550fa06460b52d4f4cd46f2de1894fdf8310205748fbb612e88` | yes |
| `processor0/constant/leftSolid/polyMesh/owner.gz` | 1372 | `59fc111c5c88df3f28a6fb9551fd04a9fa1c5827744f007d790d727578d7a881` | no (its presence is the mesh instance rule's; not parsed) |
| `processor0/constant/rightSolid/polyMesh/boundary` | 2781 | `dbce938e9421495c45aa512411503461a6b22d205ec2e15dd3d5ffe3f715e420` | yes |
| `processor0/constant/rightSolid/polyMesh/owner.gz` | 1373 | `1cea61cf647d46d6be89e71a22229a64a602dc7384c41299aaf6a485425e66b7` | no (its presence is the mesh instance rule's; not parsed) |
| `processor0/constant/topAir/polyMesh/boundary` | 3057 | `ad27070d788ada9cf7c8e4907e40374650f6726cafe9eba4f25d0179ff663829` | yes |
| `processor0/constant/topAir/polyMesh/owner.gz` | 4770 | `a661ef2eb1068e61d828f6f8c3ace60dcc1acbf7c424b8fd19f0999dab3aab66` | no (its presence is the mesh instance rule's; not parsed) |
| `processor1/constant/bottomWater/polyMesh/boundary` | 3057 | `4c5c0c6096f8f94a1b6cf56a8c4cef37cfe61eee84c7f5ee99a496af50278a76` | yes |
| `processor1/constant/bottomWater/polyMesh/owner.gz` | 5652 | `58044ca7befe9b4316da051a70ee29fa2f589a5cc57c1f5479143c5798cad01d` | no (its presence is the mesh instance rule's; not parsed) |
| `processor1/constant/heater/polyMesh/boundary` | 2527 | `51bc1624750ec324be6f3a67d8a08f2beec62b33a5edb0861774a66611aa741f` | yes |
| `processor1/constant/heater/polyMesh/owner.gz` | 986 | `26677a56be31462a1530229d13fe75e48dcb459a05d00a09ef6d576012d04b4f` | no (its presence is the mesh instance rule's; not parsed) |
| `processor1/constant/leftSolid/polyMesh/boundary` | 3054 | `e43e9810a67aabf27c0258e8cd57c6497640f007cd2b0bbc3ecea2d4b4c1b66f` | yes |
| `processor1/constant/leftSolid/polyMesh/owner.gz` | 1383 | `61ca858340747612f1f287cd1f98c8e7c2d50643c85ae4151519c35830105b3b` | no (its presence is the mesh instance rule's; not parsed) |
| `processor1/constant/rightSolid/polyMesh/boundary` | 3062 | `74472e3033014bdb229f1fc100ba9d98c5fec2b42e7cf29a9276d195ea7b42a3` | yes |
| `processor1/constant/rightSolid/polyMesh/owner.gz` | 1384 | `fa175840a2952119d0eb5f7bc8dd38ead5fd6443f5eda6d3025268c145b1913a` | no (its presence is the mesh instance rule's; not parsed) |
| `processor1/constant/topAir/polyMesh/boundary` | 2776 | `81b921f4061c085b31983c972c1a0f9fea75e11734eab66bcf1a6b5837aaa748` | yes |
| `processor1/constant/topAir/polyMesh/owner.gz` | 4767 | `8277afcb401039126b48d10338f2e9afd4a29a480d99f9eb52120b343ceb9ce4` | no (its presence is the mesh instance rule's; not parsed) |
| `processor2/constant/bottomWater/polyMesh/boundary` | 2774 | `08e393b6c2b9abe835b2488ee813177a4e4e35e4bfde16ba0583bac14159cec0` | yes |
| `processor2/constant/bottomWater/polyMesh/owner.gz` | 5612 | `b797ea9ff5199ca329dbaf136fd9a52c0c14f42bb1206d3a51d96013fc43d0aa` | no (its presence is the mesh instance rule's; not parsed) |
| `processor2/constant/heater/polyMesh/boundary` | 2527 | `51bc1624750ec324be6f3a67d8a08f2beec62b33a5edb0861774a66611aa741f` | yes |
| `processor2/constant/heater/polyMesh/owner.gz` | 986 | `26677a56be31462a1530229d13fe75e48dcb459a05d00a09ef6d576012d04b4f` | no (its presence is the mesh instance rule's; not parsed) |
| `processor2/constant/leftSolid/polyMesh/boundary` | 3054 | `33c75e862a7c9961b4b2343bf5ea12e08f6727e266650f142f8638b7fde1af1a` | yes |
| `processor2/constant/leftSolid/polyMesh/owner.gz` | 1371 | `e27dc10f2a395be9a6dc2791ee7f917dd3c919a911ef26edead18cea8ade2b1c` | no (its presence is the mesh instance rule's; not parsed) |
| `processor2/constant/rightSolid/polyMesh/boundary` | 3062 | `33e9e7b719c55a815d9b1c6b58b3060324fe9b24ae81cc72c4e2d63767c3cb7c` | yes |
| `processor2/constant/rightSolid/polyMesh/owner.gz` | 1372 | `da1a378558044a561a6edb4e03a662fca6d29ee384d5ce97b9441790f79b5fa1` | no (its presence is the mesh instance rule's; not parsed) |
| `processor2/constant/topAir/polyMesh/boundary` | 3057 | `6dda501aaed3643755a0dc56ce2a61bc43ad2c3ce044f4a2d8129a1359c67f68` | yes |
| `processor2/constant/topAir/polyMesh/owner.gz` | 4767 | `da6d68c68d5920883b37a103202b4cc8595ca0277612a38c9971e54692616e9d` | no (its presence is the mesh instance rule's; not parsed) |
| `processor3/constant/bottomWater/polyMesh/boundary` | 3057 | `71c6e32e9788e111caae6c6ffb09853f2069d89c8fbe55356bc045439583bea7` | yes |
| `processor3/constant/bottomWater/polyMesh/owner.gz` | 5658 | `2e6171b22581be64303907714426a70ebf37fe9c1efa764602a859ac03f62ccb` | no (its presence is the mesh instance rule's; not parsed) |
| `processor3/constant/heater/polyMesh/boundary` | 2527 | `51bc1624750ec324be6f3a67d8a08f2beec62b33a5edb0861774a66611aa741f` | yes |
| `processor3/constant/heater/polyMesh/owner.gz` | 986 | `26677a56be31462a1530229d13fe75e48dcb459a05d00a09ef6d576012d04b4f` | no (its presence is the mesh instance rule's; not parsed) |
| `processor3/constant/leftSolid/polyMesh/boundary` | 2773 | `d8269f63a00583a3300743e3220f9dfcc1e008d48b27ae7bd9d29c3e272bb76a` | yes |
| `processor3/constant/leftSolid/polyMesh/owner.gz` | 1383 | `49de89d3362612d11ed1c7fcd1f962201d116c941bbdf5badaced5ba6399cad4` | no (its presence is the mesh instance rule's; not parsed) |
| `processor3/constant/rightSolid/polyMesh/boundary` | 2781 | `064b15824ff2cdd066a6e1743276dbfb5cb0ce0a3d9603bcd6140e9f5b845c4a` | yes |
| `processor3/constant/rightSolid/polyMesh/owner.gz` | 1384 | `04070319186d60631abdb1fad5a793862c0f31db0b30ea9fd5f4cd5bbfc7ac96` | no (its presence is the mesh instance rule's; not parsed) |
| `processor3/constant/topAir/polyMesh/boundary` | 2774 | `dcb142fc6f8e6a3ea385bf56f3028a2620b6f828f4af64fdfb225295f7f9784a` | yes |
| `processor3/constant/topAir/polyMesh/owner.gz` | 4770 | `f68de8b18777702634b534481d3f16ad4534ef8d4eb5535667adf977db6e6475` | no (its presence is the mesh instance rule's; not parsed) |
| `system/README` | 123 | `12c16190f5f9a98f9dc94155bf3967462a961c6f7c32d671c9c1d4c3d26616f5` | no |
| `system/blockMeshDict` | 1762 | `06ac2536e1a38a45c9f5c462a6d82f91c2b4a170757cba3054b58f058d352c5a` | no |
| `system/bottomWater/changeDictionaryDict` | 3403 | `2d25f756abe94b9f7231850c596f9461b9072aad00461e99ccb0b71beda8685b` | no |
| `system/bottomWater/decomposeParDict` | 1255 | `e00d70e16e3e7fe86fa76f62f7685fce8a756192218803a554f2edb06d850b90` | no |
| `system/bottomWater/fvSchemes` | 1467 | `583343e82bbf38e5d637498a76001b393fb8ecee5592ed25e40f05c37ca2e3f5` | yes |
| `system/bottomWater/fvSolution` | 1820 | `e968fc15ead5924b2234acec0c4991341e07fb726ecb41dd26fe26430ea3f89a` | yes |
| `system/controlDict` | 1339 | `8e106ec39eb8bd14ddefc4aa3e1ad1aca5342c62f6dfdc152c3fed4c960cf865` | yes |
| `system/decomposeParDict` | 1255 | `e00d70e16e3e7fe86fa76f62f7685fce8a756192218803a554f2edb06d850b90` | no |
| `system/fvSchemes` | 950 | `3c31e618b064a92214baf5ab51de6bfb67ab967188c72e0c238ef656465fb8fa` | no |
| `system/fvSolution` | 871 | `f5574e188c914085c063c93ba31addc8926fdfa4e0df4c0d17802d03014939f0` | yes |
| `system/heater/changeDictionaryDict` | 1927 | `32df0c2ec2a6daf615eddfa8e9cb4dd82c5c636505a95622fc6f165ce92e123a` | no |
| `system/heater/decomposeParDict` | 1255 | `e00d70e16e3e7fe86fa76f62f7685fce8a756192218803a554f2edb06d850b90` | no |
| `system/heater/fvSchemes` | 1174 | `b93c71b22f41ef9502ff4e1a2cba2e31c0e882d7880628f243634a51a32331ee` | yes |
| `system/heater/fvSolution` | 1128 | `c8056aa3b735b144922584f4fc87a90925826c6fee66f3bf232f3d4678e67195` | yes |
| `system/leftSolid/changeDictionaryDict` | 1701 | `6392965dfa335e7a59dfc6428419a8f90fc63dfa89e378f10e35e77b32a75594` | no |
| `system/leftSolid/decomposeParDict` | 1255 | `e00d70e16e3e7fe86fa76f62f7685fce8a756192218803a554f2edb06d850b90` | no |
| `system/leftSolid/fvSchemes` | 1174 | `b93c71b22f41ef9502ff4e1a2cba2e31c0e882d7880628f243634a51a32331ee` | yes |
| `system/leftSolid/fvSolution` | 1128 | `c8056aa3b735b144922584f4fc87a90925826c6fee66f3bf232f3d4678e67195` | yes |
| `system/rightSolid/changeDictionaryDict` | 1389 | `a98cca7db0bf24696f756a4c40abd682684f3b5beb14cb2d63042c1dc6d821fa` | no |
| `system/rightSolid/decomposeParDict` | 1255 | `e00d70e16e3e7fe86fa76f62f7685fce8a756192218803a554f2edb06d850b90` | no |
| `system/rightSolid/fvSchemes` | 1174 | `b93c71b22f41ef9502ff4e1a2cba2e31c0e882d7880628f243634a51a32331ee` | yes |
| `system/rightSolid/fvSolution` | 1128 | `c8056aa3b735b144922584f4fc87a90925826c6fee66f3bf232f3d4678e67195` | yes |
| `system/topAir/changeDictionaryDict` | 3601 | `7a27f4f9f0f94a6edfff1a52981c06eff5e61c572159d584bed895d882723136` | no |
| `system/topAir/decomposeParDict` | 1255 | `e00d70e16e3e7fe86fa76f62f7685fce8a756192218803a554f2edb06d850b90` | no |
| `system/topAir/fvSchemes` | 1467 | `583343e82bbf38e5d637498a76001b393fb8ecee5592ed25e40f05c37ca2e3f5` | yes |
| `system/topAir/fvSolution` | 1820 | `e968fc15ead5924b2234acec0c4991341e07fb726ecb41dd26fe26430ea3f89a` | yes |
| `system/topoSetDict` | 3309 | `46f8e65a153fa3147a0dcc622f90c045706a9741dcb25ded08775e6d4a5f6bd0` | no |
| `system/vtkWrite` | 1112 | `61484c1becc8bb90fae53107b70397555a532cd23ef745246a5702c9f915a050` | yes |
