# Local PyPy nursery size and native resource usage

The [paired Cloud Run study](https://github.com/seo-rii/aonohako/pull/276) recorded a large difference in PyPy subset-sum peak memory and minor page faults between placements using identical code and inputs. PyPy selects its default young-generation nursery using detected hardware. The trial measures whether changing nursery size alone on one CPU can reproduce a difference of that magnitude. It does not establish which nursery any preceding cloud process used. [PyPy GC documentation](https://doc.pypy.org/gc_info.html)

## Results

Increasing the fixed nursery from 4 to 256 MiB on one pinned AMD EPYC 7B12 reproduced the tenfold subset-sum memory difference. Median peak RSS grew from 95,040 to 977,116 KiB (10.28×) and minor faults from 14,723 to 235,260 (15.98×). Median CPU rose from 538 to 855 ms. Euler trail used the same settings and inputs across trials. Its corresponding ratios were 2.42× for peak RSS, 1.80× for faults and 1.03× for CPU. All 60 program launches returned the registered output. [Per-launch measurements and GC probes](evidence.json)

| Nursery | Subset CPU ms | Minor faults | Peak KiB | Euler CPU ms | Minor faults | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Auto (4 MiB) | 500.775 | 14,731 | 95,200 | 738.698 | 88,251 | 278,508 |
| 4 MiB | 538.380 | 14,723 | 95,040 | 962.136 | 88,242 | 278,388 |
| 16 MiB | 624.060 | 41,170 | 200,820 | 937.998 | 93,883 | 315,092 |
| 64 MiB | 858.941 | 151,754 | 643,028 | 788.903 | 109,367 | 344,508 |
| 128 MiB | 1,133.735 | 206,218 | 861,048 | 827.866 | 126,298 | 540,880 |
| 256 MiB | 855.086 | 235,260 | 977,116 | 991.487 | 159,122 | 672,828 |

The two 6985P-C Cloud Run placements with THP disabled recorded 976,292 and 976,536 KiB on this same subset-sum program, with 235,299 and 235,307 minor faults. The pinned GCE process recorded 94,128 KiB and 14,482 faults. A single local knob produced both resource signatures within 2%. The earlier receipts omit the nursery setting, so the cause of those particular remote results remains unverified. This study supplies no clock-accuracy score. [Remote observations](https://github.com/seo-rii/aonohako/blob/948110862f4df9bad6e580d5c887a2d38bb91e8a/docs/durante/cloud-run-page-clock/results.json)

This host's PyPy startup trace reported 524,288 bytes of detected cache and selected a 4 MiB nursery automatically. Explicit 4 MiB and automatic selection produced nearly identical memory and fault counts. Their Euler CPU medians differed by 30.2% across five repetitions, and subset CPU peaked at 128 MiB. The local fault and RSS measurements give clearer evidence for the mechanism than the CPU ratios. The pinned release inspects the Linux cache report on x86 and uses its 4 MiB fallback on a small reported cache. [PyPy 7.3.19 cache selection](https://github.com/pypy/pypy/blob/release-pypy3.11-v7.3.19/rpython/memory/gc/env.py)

## Registered local comparison

Use both extended programs from [the long managed panel](https://github.com/seo-rii/aonohako/pull/272), the original PyPy 3.11.11 / 7.3.19 executable from Debian, and one fixed logical CPU. Disable transparent huge pages for this process and its children. Run both programs using the automatic nursery and fixed sizes of 4, 16, 64, 128 and 256 MiB. Start each measured run as a fresh PyPy process. Use five reproducible mixed-order repetitions per combination, 60 program launches in total. Apply each size to both problems. The study does not change judging or set a time coefficient.

For each setting, query PyPy's startup GC statistics in a separate process on the same CPU. Log startup nursery selections in each measured child with the same two PyPy debug categories. Verify each child's final nursery size against the probe, executable and program digests, stdin and expected stdout, exit status, and wait4 CPU arithmetic. Record CPU time, elapsed time, page faults and peak RSS for each launch. Report medians over all five repetitions.

## Reproduction

The comparison was [registered before collection](https://github.com/seo-rii/aonohako/commit/6b22265). Work from a checkout containing the [long managed input generator](https://github.com/seo-rii/aonohako/blob/40bacec0b60d7942ba8b69f4de0b00d3abb60c28/docs/durante/long-managed-algorithms/long_cases.py). Run the following from the repository root on Linux with the registered Debian PyPy and an available CPU. Replaying evidence requires only Python 3.10 or later.

```sh
python3 -B docs/durante/long-managed-algorithms/long_cases.py --export /tmp/nursery-panel
cd docs/durante/local-pypy-nursery
python3 -B study.py collect --cpu 1 --panel /tmp/nursery-panel --pypy /usr/bin/pypy3.11 --out /tmp/nursery-run.json
python3 -B study.py replay /tmp/nursery-run.json
python3 -B study.py replay
python3 -B -m unittest test_study
```

The published trial used PyPy from Debian packages `pypy3` and `pypy3-lib` at version `7.3.19+dfsg-2`, with `libc6` from `2.41-12+deb13u5`. The PyPy executable matched the Cloud Run and GCE binary. The compact host layout used the packages extracted by `dpkg-deb -x` to a temporary root. To reproduce that layout add `--loader ROOT/usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2 --library-path ROOT/usr/lib/x86_64-linux-gnu --python-home ROOT/usr` and pass the PyPy executable under the same root. The probe records the mapped loader, glibc and libpypy digests. Remote receipts identify the PyPy launcher and version, but do not record those three library hashes. [Debian PyPy packages](https://deb.debian.org/debian/pool/main/p/pypy3/)
