# Availability of a paired 9B14 clock

Only **one of twelve** newly created private Cloud Run services in Seoul reported AMD EPYC 9B14. The candidate was slot 8. The other eleven services reported Intel CPUs. The frozen protocol required two distinct matching workers. After the fourth batch of three, the collector stopped. Every service and revision returned HTTP 404 on two independent deletion checks. [Placement receipts](evidence/enrollment.json) · [Deletion recheck](evidence/independent.json)

The pair's numerical accuracy and cutoff behavior remain unmeasured on these placements. The collector executed zero native submissions and zero managed-runtime submissions. The 492/492 earlier comparisons described in the protocol came from seven historical pairs. The prospective single-host trial on new managed inputs had already found three BEAM cases outside ±30%. These are separate observations. [Registration](protocol.md) · [Single-host study](https://github.com/seo-rii/aonohako/pull/268) · [Recorded outcome](results.json)

From this directory, run `python3 -B replay.py` and `python3 -B -m unittest test_replay` to verify the registered cap, ordering, model eligibility and cleanup.
