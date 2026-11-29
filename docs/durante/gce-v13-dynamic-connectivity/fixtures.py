"""Undirected dynamic connectivity on rings of vertices joined by switchable links.

The first line contains n q. Vertices are numbered 1..n. Each of the following
q lines is '+ u v' (insert an absent edge), '- u v' (remove a present edge), or
'? u v' (print YES iff u and v are currently connected). The graph starts empty.
"""


class Words:
    def __init__(self, seed):
        self.state = seed

    def draw(self, bound):
        x = self.state
        x ^= (x << 13) & 0xffffffff
        x ^= x >> 17
        x ^= (x << 5) & 0xffffffff
        self.state = x
        return x % bound


def stream(columns, rows, width, rounds, seed):
    rng = Words(seed)
    vertices = columns * rows * width
    ops, answers = [], []

    def vertex(col, row, offset):
        return (col * rows + row) * width + offset

    # Every island remains a cycle, and permanent rungs join the rows of a column.
    for col in range(columns):
        for row in range(rows):
            for x in range(width):
                ops.append(('+', vertex(col, row, x), vertex(col, row, (x + 1) % width)))
        if rows == 2:
            for x in (0, width // 2):
                ops.append(('+', vertex(col, 0, x), vertex(col, 1, x + 1)))

    links = []
    for col in range(columns - 1):
        seam = [(vertex(col, row, x), vertex(col + 1, row, (x + 1) % width))
                for row in range(rows) for x in (0, width // 2)]
        links.append(seam)
        ops.extend(('+', u, v) for u, v in seam)

    width_per_column = rows * width
    for turn in range(rounds):
        first = rng.draw(columns - 1)
        selected = [first]
        if rows == 2:
            second = rng.draw(columns - 2)
            selected.append(second + (second >= first))
        order = [(seam, edge) for edge in range(2 * rows) for seam in selected]
        cuts = set()

        def ask(u, v):
            a, b = sorted((u // width_per_column, v // width_per_column))
            answers.append('NO' if any(a <= s < b for s in cuts) else 'YES')
            ops.append(('?', u, v))

        for seam, i in order:
            u, v = links[seam][i]
            ops.append(('-', v, u))
            if i == len(links[seam]) - 1:
                cuts.add(seam)
            # Exercise partial cuts, including a seam with just one remaining edge.
            ask(u, v)
        for _ in range(6 if rows == 1 else 5):
            ask(rng.draw(vertices), rng.draw(vertices))
        ask(rng.draw(width_per_column), vertices - 1 - rng.draw(width_per_column))
        if turn % 16 == 0:
            v = rng.draw(vertices)
            ask(v, v)
        for seam, i in reversed(order):
            u, v = links[seam][i]
            ops.append(('+', u, v))
            cuts.discard(seam)
            ask(u, v)
        for _ in range(3):
            ask(rng.draw(vertices), rng.draw(vertices))
    return vertices, ops, answers


def fixture(vertices, ops, answers, permutation_seed=None):
    names = list(range(1, vertices + 1))
    if permutation_seed is not None:
        rng = Words(permutation_seed)
        for i in range(vertices - 1, 0, -1):
            j = rng.draw(i + 1)
            names[i], names[j] = names[j], names[i]
    stdin = f'{vertices} {len(ops)}\n' + ''.join(f'{op} {names[u]} {names[v]}\n' for op, u, v in ops)
    return dict(stdin=stdin, expected_stdout=''.join(a + '\n' for a in answers))


def fixtures():
    ordered = stream(columns=224, rows=1, width=10, rounds=284, seed=0x6d66f318)
    braided = stream(columns=112, rows=2, width=8, rounds=149, seed=0xa908d39a)
    return {'dc-ordered': fixture(*ordered), 'dc-shuffled': fixture(*ordered, permutation_seed=0x5b3f8102),
            'dc-braided': fixture(*braided, permutation_seed=0x9072f2a5)}
