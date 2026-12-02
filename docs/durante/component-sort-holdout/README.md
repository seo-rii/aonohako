# Sorting and upper-bound queries on the common Cloud Run clock

This prospective test uses one component-target-v2 price for Java 21, Erlang JIT, PyPy and Node. Each unchanged Durante submission sorts 300,000 signed integers and reports the upper-bound rank of each of 300,000 queries. The deterministic input contains 6,233,203 bytes. The complete answer contains 1,988,945 bytes and fits the existing 2 MiB capture budget. The four submissions come from Durante commit 6362c6ef6aada323044b6c6e91839e9e494ecc2f and use its original generator and oracle.

Compile each source once on the first enrolled Cloud Run worker. Execute each artifact three times on each of the first five workers using the existing 24 boot controls, a 6,000 ms verdict limit and a 12,000 ms watchdog. Compare the public SDK result to the median of seven ordinary executions of the identical artifact on CPU 1 of an SMT-disabled AMD Milan Compute Engine VM. Qualification requires all four results to fall within ±30%. The case order, SDK commits, common prices, inputs and expected outputs are fixed in registration.json before collecting any execution data.

To reproduce the sealed archive, run the following command from this directory.

    python3 prepare.py /path/to/durante targets.tar.gz
