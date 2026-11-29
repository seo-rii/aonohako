"""Select a pair of clocks before a trial and route an upper crossing to native."""
from coin_panel import route
from discount_schedule import orders


def price_for(plan, arm, size, limit):
    if arm == "baseline":
        return "lower"
    if size == plan["protocol"]["target"]:
        return "upper"
    data = plan["inputs"][size]
    factor = plan["protocol"]["factors"][data["grid_ms"].index(limit)]
    return "upper" if factor in plan["early_factors"] else "lower"


def decision(receipt, price, upper, limit):
    action = route(receipt, upper, limit)
    return "fallback" if price == "upper" and action == "timed_out" else action
