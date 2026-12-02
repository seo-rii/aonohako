"""Optional numerical reconstruction of the certificates (SciPy and SymPy)."""
from fractions import Fraction
import json

from scipy.optimize import linprog
import sympy

from bounds import panel, verify


def solve_equations(rows, rhs):
    matrix = sympy.Matrix(rows)
    independent = list(matrix.T.rref()[1])
    solution = matrix[independent, :].inv() * sympy.Matrix([rhs[i] for i in independent])
    return list(map(Fraction, solution))


def solve(matrix):
    cases = list(matrix)
    width = len(matrix[cases[0]])
    constraints, targets, labels = [], [], []
    for case, row in matrix.items():
        for sign in (1, -1):
            constraints.append([sign * x for x in row] + [-1])
            targets.append(sign)
            labels.append((case, sign))
    inputs = dict(c=[0] * width + [1], A_ub=[[float(x) for x in row] for row in constraints],
                  b_ub=targets, bounds=(0, None))
    simplex = linprog(method="highs-ds", **inputs)
    interior = linprog(method="highs-ipm", **inputs)
    if not simplex.success or not interior.success or abs(simplex.fun - interior.fun) > 1e-8:
        raise ValueError("numerical methods disagree")

    features = [j for j in range(width) if simplex.x[j] > 1e-8]
    tight = [i for i, slack in enumerate(simplex.slack) if abs(slack) < 1e-8]
    primal = solve_equations([[constraints[i][j] for j in features + [width]] for i in tight],
                             [targets[i] for i in tight])
    weights = [Fraction(0)] * width
    for j, weight in zip(features, primal[:-1], strict=True):
        weights[j] = weight

    support = [i for i, marginal in enumerate(simplex.ineqlin.marginals) if marginal < -1e-8]
    equations = [[constraints[i][j] for i in support] for j in features] + [[1] * len(support)]
    dual = solve_equations(equations, [0] * len(features) + [1])
    multipliers = [dict(case=labels[i][0], sign=labels[i][1], weight=str(value))
                   for i, value in zip(support, dual, strict=True)]

    pairs = ((min(a / b for a, b in zip(matrix[high], matrix[low], strict=True) if b > 0), high, low)
             for high in cases for low in cases if high != low)
    ratio, high, low = max(pairs)
    cert = dict(weights=list(map(str, weights)), worst_error=str(primal[-1]), dual=multipliers,
                pair=dict(high=high, low=low, minimum_ratio=str(ratio)))
    verify(matrix, cert)
    return cert


if __name__ == "__main__":
    print(json.dumps({name: solve(rows) for name, rows in panel().items()}, indent=2, sort_keys=True))
