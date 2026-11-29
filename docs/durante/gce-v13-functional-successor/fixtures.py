"""Isomorphic successor graphs with exact answers computed from the unlabelled walks."""


def words(seed):
    """Generate a portable xorshift32 word stream."""
    state = seed
    while True:
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        yield state


def cases():
    n, q = 131071, 3072
    breaks = [i * n // 4 for i in range(5)]
    targets = []
    spans = []
    for part, (lo, stop) in enumerate(zip(breaks, breaks[1:])):
        # Close each path to a cycle. Its tail uses 0, 1/4, 1/2 or 3/4 of the nodes.
        entry = lo + (stop - lo) * part // 4
        targets.extend(range(lo + 1, stop))
        targets.append(entry)
        spans.append((lo, stop, entry))

    sequence = words(0x88b316a7)
    queries = [(next(sequence) % n, next(sequence) % 8192) for _ in range(q)]
    queries[:4] = [(0, 0), (n - 1, 8191), (breaks[2] - 1, 1), (breaks[2], 8191)]
    answers = []
    for vertex, steps in queries:
        stop, entry = next((stop, entry) for lo, stop, entry in spans if lo <= vertex < stop)
        before_wrap = stop - vertex
        answers.append(vertex + steps if steps < before_wrap else entry + (steps - before_wrap) % (stop - entry))

    identity = list(range(n))
    perm = identity.copy()
    shuffle = words(0xc566b129)
    for i in range(n - 1, 0, -1):
        j = next(shuffle) % (i + 1)
        perm[i], perm[j] = perm[j], perm[i]

    result = {}
    for key, labels in (("linear", identity), ("permuted", perm)):
        edges = [0] * n
        for vertex, target in enumerate(targets):
            edges[labels[vertex]] = labels[target] + 1
        stdin = f"{n} {q}\n" + " ".join(map(str, edges)) + "\n"
        stdin += "".join(f"{labels[v] + 1} {k}\n" for v, k in queries)
        stdout = "".join(f"{labels[v] + 1}\n" for v in answers)
        result[key] = dict(stdin=stdin, expected_stdout=stdout, limits_ms=[24, 48, 96])
    return result
