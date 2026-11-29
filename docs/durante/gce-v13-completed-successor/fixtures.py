"""Held-out successor graph with five components, new labels and independent queries."""


def words(seed):
    # SplitMix64 with explicit wraparound, independent of Python's random module.
    mask = (1 << 64) - 1
    while True:
        seed = (seed + 0x9e3779b97f4a7c15) & mask
        z = seed
        z = ((z ^ (z >> 30)) * 0xbf58476d1ce4e5b9) & mask
        z = ((z ^ (z >> 27)) * 0x94d049bb133111eb) & mask
        yield z ^ (z >> 31)


def cases():
    n, q = 131071, 3072
    # Each component has a tail followed by a cycle. Component and tail lengths
    # differ from both discovery graphs. Labels and queries have separate seeds.
    stops = [12347, 38863, 70331, 108919, n]
    labels = list(range(n))
    label_words = words(0x5baed731)
    for i in range(n - 1, 0, -1):
        j = next(label_words) % (i + 1)
        labels[i], labels[j] = labels[j], labels[i]
    destinations = [0] * n
    components = []
    lo = 0
    for stop, divisor in zip(stops, (2, 5, 3, 7, 4)):
        entry = lo + (stop - lo) // divisor
        for vertex in range(lo, stop - 1):
            destinations[labels[vertex]] = labels[vertex + 1] + 1
        destinations[labels[stop - 1]] = labels[entry] + 1
        components.append((stop, entry))
        lo = stop

    query_words = words(0xd04c3a89df)
    questions, answers = [], []
    for i in range(q):
        vertex, k = next(query_words) % n, next(query_words) % 8192
        if i < len(stops):
            vertex, k = stops[i] - 1, (0, 1, 127, 128, 8191)[i]
        stop, entry = next(c for c in components if vertex < c[0])
        end = vertex + k
        if end >= stop:
            end = entry + (end - stop) % (stop - entry)
        questions.append(f"{labels[vertex] + 1} {k}\n")
        answers.append(f"{labels[end] + 1}\n")
    stdin = f"{n} {q}\n" + " ".join(map(str, destinations)) + "\n" + "".join(questions)
    return {"holdout": dict(stdin=stdin, expected_stdout="".join(answers), limits_ms=[96])}
