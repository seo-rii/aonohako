"""Choose the live price before execution and interpret that price's receipt."""

from verdict import route


def price_for(plan, arm, size, limit):
    index = plan["inputs"][size]["limits_ms"].index(limit)
    if arm == "adaptive" and plan["protocol"]["factors"][index] in plan["early_factors"]:
        return "upper"
    return "lower"


def decision(receipt, price, upper, limit):
    action = route(receipt, upper, limit)
    if action == "timed_out" and price == "upper":
        return "fallback"
    return action


def orders(plan, phase):
    from panel import schedule
    for index, (cell, _) in enumerate(schedule(plan, phase)):
        labels = ["native", "baseline", "adaptive"]
        if (cell[0] + (phase == "repeat")) % 2:
            labels.reverse()
        offset = index % len(labels)
        yield cell, labels[offset:] + labels[:offset]
