# Does changing the page policy change these timings on one CPU?

On a pinned AMD EPYC 7B12 with the host policy set to `always`, disabling transparent huge pages more than doubled CPU time for Erlang subset-sum. The same change moved the Node subset-sum median by less than 1%. All 56 fresh processes returned the registered output and had zero major faults. These are local measurements of the original sealed runtime and program bytes. [Native results](local.json)

| Submission | CPU median, default → disabled | Kernel CPU, default → disabled | Minor faults, default → disabled |
| --- | ---: | ---: | ---: |
| Erlang subset-sum | 475.88 → 1,103.17 ms | 205.62 → 715.41 ms | 7,435 → 238,867 |
| Node subset-sum | 817.18 → 824.95 ms | 606.06 → 624.63 ms | 180,049 → 180,048 |
| Erlang Euler trail | 2,615.15 → 3,151.69 ms | 211.56 → 570.38 ms | 16,540 → 162,831 |
| Node Euler trail | 1,126.90 → 1,207.01 ms | 187.78 → 228.56 ms | 37,798 → 61,634 |

## Protocol frozen before measurement

The longer Cloud Run trial measured substantially different kernel CPU times for Erlang and Node on the extended subset sum. A controlled local experiment can test whether allocating transparent huge pages affects these programs' native time and fault counts. It cannot establish which page policy either cloud platform used in the original trial.

Run the sealed Erlang and Node binaries from the original runtime bundle with the extended subset-sum and Euler inputs and registered outputs. On one pinned logical CPU compare the inherited system policy with disabling transparent huge pages for the launched process using Linux prctl. The launcher sets and reads the bit before each run. The setting propagates across fork and exec. Keep all host-wide kernel settings fixed. [Linux kernel documentation](https://kernel.org/doc/html/latest/admin-guide/mm/transhuge.html)

For each of seven repetitions, order the four cases by the SHA-256 of the repetition and case name. Alternate which policy runs first within a pair, using repetition and position parity. Every launch is a fresh runtime. Record child user and system CPU, minor and major faults, peak RSS, wall time, runtime and output hashes, and the requested page policy. Report every run and each policy median. A timing change here is a property of this host and workload. The pinned GCE reference and the acceptance criterion for the common clock stay those of the [long-input study](../cloud-run-long-clock/).
