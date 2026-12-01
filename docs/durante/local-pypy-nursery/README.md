# Local PyPy nursery size and native resource usage

The [paired Cloud Run study](https://github.com/seo-rii/aonohako/pull/276) recorded a large difference in PyPy subset-sum peak memory and minor page faults between placements using identical code and inputs. PyPy selects its default young-generation nursery using detected hardware. The trial measures whether changing nursery size alone on one CPU can reproduce a difference of that magnitude. It does not establish which nursery any preceding cloud process used. [PyPy GC documentation](https://doc.pypy.org/gc_info.html)

## Registered local comparison

Use both extended programs from [the long managed panel](https://github.com/seo-rii/aonohako/pull/272), the original PyPy 3.11.11 / 7.3.19 executable from Debian, and one fixed logical CPU. Disable transparent huge pages for this process and its children. Run both programs using the automatic nursery and fixed sizes of 4, 16, 64, 128 and 256 MiB. Start each measured run as a fresh PyPy process. Use five reproducible mixed-order repetitions per combination, 60 program launches in total. Apply each size to both problems. The study does not change judging or set a time coefficient.

For each setting, query PyPy's startup GC statistics in a separate process on the same CPU. Log startup nursery selections in each measured child with the same two PyPy debug categories. Verify each child's final nursery size against the probe, executable and program digests, stdin and expected stdout, exit status, and wait4 CPU arithmetic. Record CPU time, elapsed time, page faults and peak RSS for each launch. Report medians over all five repetitions.
