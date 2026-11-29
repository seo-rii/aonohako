"""Schedule historical and corrected live lower clocks with a shared upper acceptance price."""
from coin_panel import route


def price_for(plan, arm, size, limit):
    # The two live prices in the shared guest are ordered: corrected < historical.
    return "upper" if arm == "baseline" else "lower"


def decision(receipt, price, upper, limit):
    return route(receipt, upper, limit)


def orders(plan, phase):
    proto = plan["protocol"]
    target = proto["target"]
    grid = [(size, solver, limit) for size, data in plan["inputs"].items()
            for solver in proto["solvers"] for limit in data["grid_ms"]]
    focus = [(target, proto["target_solver"], limit) for limit in proto["target_ms"]]
    if set(grid) & set(focus):
        raise ValueError("duplicate trial in grid and targeted panel")
    index = 0
    for rep in range(proto["target_repeats"]):
        cells = grid + focus if rep < proto["grid_repeats"] else focus
        if phase == "repeat":
            cells = list(reversed(cells))
        for size, solver, limit in cells:
            order = ["native", "baseline", "adaptive"]
            if (rep + (phase == "repeat")) % 2:
                order.reverse()
            offset = index % len(order)
            yield [rep, size, solver, limit], order[offset:] + order[:offset]
            index += 1
