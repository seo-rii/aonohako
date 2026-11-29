"""A branching graph for fully dynamic undirected connectivity.

A cluster is a permanent connected subgraph. Between a parent and child there
are several distinct edges. Removing the last one separates a whole subtree.
"""


class Words:
    def __init__(self, seed):
        self.state = seed

    def draw(self, bound):
        mask = (1 << 64) - 1
        self.state = (self.state + 0x9e3779b97f4a7c15) & mask
        x = self.state
        x = ((x ^ (x >> 30)) * 0xbf58476d1ce4e5b9) & mask
        x = ((x ^ (x >> 27)) * 0x94d049bb133111eb) & mask
        return (x ^ (x >> 31)) % bound

    def shuffle(self, seq):
        for i in range(len(seq) - 1, 0, -1):
            j = self.draw(i + 1)
            seq[i], seq[j] = seq[j], seq[i]


def fixtures():
    groups, width, rounds = 191, 9, 195
    rng = Words(0x94ddaa88266b2387)
    children = [[] for _ in range(groups)]
    parent = [-1]
    for a in range(groups):
        for _ in range(min(2 + rng.draw(3), groups - len(parent))):
            children[a].append(len(parent))
            parent.append(a)

    order, lo, hi = [], [0] * groups, [0] * groups

    def visit(a):
        lo[a] = len(order)
        order.append(a)
        for child in children[a]:
            visit(child)
        hi[a] = len(order)

    visit(0)
    branches = [a for a in range(1, groups) if children[a]]
    disjoint = {a: [b for b in range(1, groups) if hi[b] <= lo[a] or hi[a] <= lo[b]] for a in branches}
    # Keep frequently queried terminals short. Other names are shuffled independently.
    terminals = list(range(1, groups + 1))
    others = list(range(groups + 1, groups * width + 1))
    rng.shuffle(terminals)
    rng.shuffle(others)
    labels = [[terminals[g], *others[g * (width - 1):(g + 1) * (width - 1)]] for g in range(groups)]

    ops, answers = [], []
    bridges = {}
    for g in range(groups):
        for x in range(width):
            ops.append(('+', labels[g][x], labels[g][(x + 1) % width]))
        for a, b in ((0, 3), (2, 6)):
            ops.append(('+', labels[g][a], labels[g][b]))
        if g:
            p = parent[g]
            links = [(labels[p][0], labels[g][5]), (labels[p][3], labels[g][0])]
            if rng.draw(3) == 0:
                links.append((labels[p][1], labels[g][7]))
            rng.shuffle(links)
            bridges[g] = links
            ops.extend(('+', u, v) for u, v in links)
    rng.shuffle(ops)

    cut = set()

    def ask(a, b, *, members=False):
        # In the tree of clusters there is exactly one path between a and b.
        separated = any((lo[c] <= lo[a] < hi[c]) != (lo[c] <= lo[b] < hi[c]) for c in cut)
        answers.append('NO' if separated else 'YES')
        i, j = (rng.draw(width), rng.draw(width)) if members else (0, 0)
        ops.append(('?', labels[a][i], labels[b][j]))

    def witness(child):
        return order[lo[child] + rng.draw(hi[child] - lo[child])]

    for round_id in range(rounds):
        a = branches[rng.draw(len(branches))]
        if round_id % 2 == 0:
            b = order[lo[a] + 1 + rng.draw(hi[a] - lo[a] - 1)]
        else:
            b = disjoint[a][rng.draw(len(disjoint[a]))]
        for child in (a, b):
            for i, (u, v) in enumerate(bridges[child], 1):
                ops.append(('-', v, u))
                if i == len(bridges[child]):
                    cut.add(child)
                ask(parent[child], witness(child))
        for _ in range(4):
            ask(witness(a), witness(b))
            ask(witness(a), witness(a))
            ask(rng.draw(groups), rng.draw(groups))
        ask(0, witness(b), members=True)
        ask(b, b)
        for child in ((a, b) if round_id % 3 else (b, a)):
            for u, v in reversed(bridges[child]):
                ops.append(('+', u, v))
                cut.discard(child)
                ask(parent[child], witness(child))
        for _ in range(8):
            ask(rng.draw(groups), rng.draw(groups))
    stdin = f"{groups * width} {len(ops)}\n" + ''.join(f'{op} {u} {v}\n' for op, u, v in ops)
    return {'dc-tree': dict(stdin=stdin, expected_stdout=''.join(s + '\n' for s in answers))}
