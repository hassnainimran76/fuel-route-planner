"""
Cheapest refuelling plan along a fixed route (the classic "gas station problem").

Step 1, strict minimum cost (greedy, optimal when any amount can be bought):
  * If a cheaper station is reachable on a full tank, buy only enough fuel to
    reach the first such station, then go there.
  * Otherwise, if the destination is reachable on a full tank, buy only enough
    to finish.
  * Otherwise fill the tank here and go to the cheapest station in range.

Step 2, optional "practical" clean-up: the strict plan often contains tiny
top-ups (1-2 gallons) at a station that is a few cents cheaper. A purchase
smaller than `min_stop_gallons` is moved to the previous or next stop when the
tank allows it (whichever costs less), removing that stop. The cost difference
is reported so the trade-off is visible.

Fuel is tracked in "miles of range"; gallons = miles / mpg. The vehicle starts
at the origin with `start_range` miles of fuel (default: a full tank) and the
origin is not a fuel station.
"""
from dataclasses import dataclass, field


class NoFeasiblePlan(RuntimeError):
    pass


@dataclass
class Purchase:
    index: int           # index into the stations list
    miles_of_fuel: float = 0.0

    def gallons(self, mpg):
        return self.miles_of_fuel / mpg


@dataclass
class Plan:
    purchases: list = field(default_factory=list)   # [Purchase], ordered along the route
    total_cost: float = 0.0
    total_gallons: float = 0.0


EPS = 1e-6


def _greedy(stations, total_miles, max_range, start_range):
    n = len(stations)
    pos = 0.0
    fuel = start_range
    cur = -1                      # -1 = at origin (cannot buy fuel there)
    cur_price = float("inf")
    bought = {}                   # station index -> miles of fuel bought

    def buy(amount):
        if amount > EPS:
            bought[cur] = bought.get(cur, 0.0) + amount

    guard = 0
    while total_miles - pos > fuel + EPS:
        guard += 1
        if guard > 4 * n + 10:
            raise NoFeasiblePlan("Planner did not converge.")

        can_reach = max_range if cur >= 0 else fuel
        ahead = [j for j in range(cur + 1, n)
                 if pos - EPS <= stations[j].mile <= pos + can_reach + EPS]
        if not ahead and cur >= 0 and total_miles - pos <= max_range + EPS:
            # last station before the destination: buy what is needed to finish
            buy(total_miles - pos - fuel)
            break
        if not ahead:
            raise NoFeasiblePlan(
                f"No fuel station within {can_reach:.0f} miles after mile {pos:.0f}; "
                f"try a larger corridor or a different route."
            )

        cheaper = next((j for j in ahead if stations[j].price < cur_price - EPS), None)
        if cheaper is not None:
            need = stations[cheaper].mile - pos
            if fuel < need:
                buy(need - fuel)
                fuel = need
            nxt = cheaper
        elif total_miles - pos <= max_range + EPS:
            buy(total_miles - pos - fuel)
            break
        else:
            buy(max_range - fuel)
            fuel = max_range
            best = min(stations[j].price for j in ahead)
            nxt = max((j for j in ahead if stations[j].price <= best + EPS),
                      key=lambda j: stations[j].mile)

        fuel -= stations[nxt].mile - pos
        pos = stations[nxt].mile
        cur = nxt
        cur_price = stations[nxt].price

    return [[i, bought[i]] for i in sorted(bought)]


def _merge_small(stations, purchases, max_range, start_range, min_miles):
    """Move purchases smaller than min_miles (of range) into a neighbouring stop."""
    changed = True
    while changed:
        changed = False
        # fuel level after each purchase, and on arrival at each purchase stop
        after, arrive = [], []
        level, last_mile = start_range, 0.0
        for idx, amt in purchases:
            level -= stations[idx].mile - last_mile
            arrive.append(level)
            level += amt
            after.append(level)
            last_mile = stations[idx].mile

        order = sorted(range(len(purchases)), key=lambda k: purchases[k][1])
        for k in order:
            idx_k, amt_k = purchases[k]
            if amt_k >= min_miles:
                break
            price_k = stations[idx_k].price
            options = []
            if k > 0 and after[k - 1] + amt_k <= max_range + EPS:
                options.append((stations[purchases[k - 1][0]].price - price_k, k - 1))
            if k + 1 < len(purchases) and arrive[k + 1] - amt_k >= -EPS:
                options.append((stations[purchases[k + 1][0]].price - price_k, k + 1))
            if not options:
                continue
            _, target = min(options)
            purchases[target][1] += amt_k
            del purchases[k]
            changed = True
            break
    return purchases


def plan_fuel(stations, total_miles, max_range, mpg, start_range=None, min_stop_gallons=0.0):
    """
    stations: list sorted by .mile with .mile and .price (USD/gal).
    min_stop_gallons: 0 = strict minimum-cost plan; >0 = merge smaller top-ups into
        neighbouring stops when the tank allows.
    Raises NoFeasiblePlan if a gap between stations is longer than the range.
    """
    if start_range is None:
        start_range = max_range
    start_range = max(0.0, min(start_range, max_range))
    stations = [s for s in stations if -EPS <= s.mile <= total_miles + EPS]

    purchases = _greedy(stations, total_miles, max_range, start_range)
    if min_stop_gallons > 0:
        purchases = _merge_small(stations, purchases, max_range, start_range, min_stop_gallons * mpg)

    plan = Plan()
    for idx, miles_of_fuel in purchases:
        p = Purchase(idx, miles_of_fuel)
        plan.purchases.append(p)
        g = p.gallons(mpg)
        plan.total_gallons += g
        plan.total_cost += g * stations[idx].price
    plan.stations = stations
    return plan
