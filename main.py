"""Crowd-confirmed launch sniper with layered exits (pump.fun replay).

Lessons from the dev window that shape this bot:

* Execution is the tax. An order decided on one batch fills two slots later,
  and in a launch frenzy the price can be a third higher by then, on top of
  the 1.25% fee each side. Chasing momentum, averaging into strength early,
  and dip-buying fallen coins all lost money in local grading, mostly to
  that fill slippage and to selling size back into a thin curve.
* What survived was extreme selectivity at launch: real reserves arriving
  within about half a minute, buy-side flow dominating, price still at its
  young peak, the creator not selling, and -- the decisive filter -- a real
  crowd of distinct buyers, not one bundle wallet. A creator or ticker that
  already produced a strong coin earlier in the window earns a lower crowd
  threshold.
* Rejected orders are free, so entries carry tight slippage limits and are
  retried on the next batch while the signal holds; a fill only happens at
  close to the price that justified it.

Sizing stays small (the harness caps each batch at 1% of real reserves, and
the first buy takes that cap). Pyramiding is allowed only into a proven
winner -- well green, on a deep curve, near its peak -- because earlier adds
consistently turned small losses into large ones. Exits are layered: the
creator selling ends the trade, a hard stop and trailing stop cut reversals,
a grid of partial take-profits banks gains into strength, and dead or stale
coins are recycled so the five position slots keep working. A breadth guard
makes small quick round trips on active coins only if launch entries are not
on pace for the 20-coin round-trip bar inside a 6-hour window. A
mean-reversion scalp sleeve is included but disabled: it lost money on every
dev slice, so it stays off.

Everything is deterministic: decisions depend only on the batch stream, ties
break on the mint string, and no clock, network or randomness is used.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Time is measured in slots. The dev window runs at roughly 4.7 slots/second,
# so 280 slots is about a minute and a 6-hour window is about 100k slots.
MIN = 280

P = {
    # launch entry: real reserves arrive almost immediately, sells have not,
    # and a crowd (not one bundle wallet) is doing the buying
    "entry_max_age": 160,         # slots since creation (~34 seconds)
    "entry_min_real": 2.0,        # SOL of real reserves already in
    "entry_max_real": 20.0,
    "entry_min_share": 0.85,      # buy SOL / gross SOL since creation
    "entry_max_dip": 0.06,        # price vs its (very young) peak
    "entry_min_buyers": 25,       # distinct buyers in the flow window
    "first_buy": 0.50,            # SOL, still bounded by the 1% cap
    # pyramiding only into a proven winner on a deep curve: adding early
    # chases the launch spike and sells back into a thin curve at a loss
    "target_pos": 1.50,           # SOL of cost per coin at full size
    "add_gap": 60,                # slots between adds
    "add_max_age": 240 * MIN,
    "add_min_share": 0.55,        # buy share over the flow window
    "add_max_dip": 0.08,          # only add near the peak, never average down
    "add_min_gain": 0.80,         # only add once the position is well green
    "add_min_real": 20.0,         # and the curve is deep enough to exit into
    "add_max_above_avg": 3.00,    # stop adding far above average cost
    "flow_win": 2 * MIN,
    "cash_reserve_frac": 0.03,
    # exits: the first buy is small, so let winners run; recycle dead coins
    "hard_stop": 0.15,
    "trail_arm": 0.20,
    "trail_dist": 0.08,
    "tp_levels": tuple((0.10 * i, 0.20) for i in range(1, 15)),
    "flow_exit_share": 0.0,       # disabled: flow exits sold the bottom
    "flow_exit_dd": 0.06,
    "dead_slots": 20 * MIN,       # no trades for this long -> recycle slot
    "dead_max_gain": 0.10,
    "stale_slots": 180 * MIN,
    "stale_max_gain": 0.20,
    "max_hold": 100000 * MIN,
    # breadth guard (20 round trips of >= 0.01 SOL inside the window)
    "breadth_target": 24,
    "breadth_buy": 0.02,
    "breadth_hold": 2 * MIN,
    "entry_slippage_bps": 300,
    "add_slippage_bps": 600,
    "exit_slippage_bps": 800,
    "stop_slippage_bps": 10000,
    # scalp sleeve: mean-reversion cycles on deep, established curves
    "scalp_enabled": 0,
    "scalp_min_real": 25.0,
    "scalp_max_real": 75.0,
    "scalp_min_age": 20 * MIN,
    "scalp_dip_min": 0.06,        # below the 10-minute peak
    "scalp_dip_max": 0.20,
    "scalp_min_share": 0.45,      # buy share over the flow window
    "scalp_min_buyers": 5,
    "scalp_buy": 0.40,            # SOL, bounded by the 1% cap
    "scalp_tp": 0.05,
    "scalp_sl": 0.06,
    "scalp_max_hold": 12 * MIN,
    "scalp_cooldown": 3 * MIN,
    # a creator (or ticker) that already produced a coin reaching 30 SOL of
    # real reserves in this window earns a lower crowd threshold
    "smart_min_buyers": 12,
    "smart_real": 30.0,
}


class Coin:
    __slots__ = (
        "mint", "created", "creator", "creator_net", "creator_sold",
        "flow", "peak", "trades", "entries", "buy_total", "sell_total",
        "last_trade", "hist", "scalp_until", "symbol",
    )

    def __init__(self, mint, slot):
        self.mint = mint
        self.created = slot
        self.creator = None
        self.creator_net = 0.0
        self.creator_sold = False
        self.flow = deque()   # (slot, signed_sol, user), pruned to flow window
        self.peak = 0.0
        self.trades = 0
        self.entries = 0
        self.buy_total = 0.0
        self.sell_total = 0.0
        self.last_trade = slot
        self.hist = deque()   # (slot, price), pruned to ~12 minutes
        self.scalp_until = -1
        self.symbol = None


class Position:
    __slots__ = (
        "mint", "first_slot", "last_buy_slot", "peak", "tp_done", "breadth",
        "bought_lamports", "sold", "entry_real", "scalp",
    )

    def __init__(self, mint, slot, breadth, entry_real=0.0, scalp=False):
        self.mint = mint
        self.first_slot = slot
        self.last_buy_slot = slot
        self.peak = 0.0
        self.tp_done = 0
        self.breadth = breadth
        self.entry_real = entry_real
        self.scalp = scalp
        self.bought_lamports = 0
        self.sold = False


coins = {}
positions = {}          # mint -> Position (our view; reconciled with state)
round_tripped = set()   # mints with a completed >= 0.01 SOL round trip
first_slot = None
smart_creators = set()  # creators whose coin reached smart_real reserves
smart_symbols = set()   # tickers that did the same


def price_of(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def flow_stats(coin):
    buy = sell = 0.0
    buyers = set()
    for _s, signed, user in coin.flow:
        if signed >= 0:
            buy += signed
            buyers.add(user)
        else:
            sell -= signed
    return buy, sell, len(buyers)


def observe(state, batch):
    slot = batch["slot"]
    touched = []
    for e in batch["events"]:
        mint = e["mint"]
        coin = coins.get(mint)
        if coin is None:
            coin = coins[mint] = Coin(mint, e["slot"])
        kind = e["event"]
        if kind == "CreateEvent":
            coin.created = e["slot"]
            coin.creator = e.get("creator")
            coin.symbol = (e.get("symbol") or "").strip().lower() or None
        elif kind == "TradeEvent":
            curve = state.curves.get(mint)
            if curve is None:
                continue
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0) / SOL
            coin.flow.append((e["slot"], amount if e["is_buy"] else -amount,
                              e.get("user")))
            if e["is_buy"]:
                coin.buy_total += amount
            else:
                coin.sell_total += amount
            if coin.creator is not None and e.get("user") == coin.creator:
                if e["is_buy"]:
                    coin.creator_net += amount
                else:
                    coin.creator_net -= amount
                    coin.creator_sold = True
            coin.trades += 1
            coin.last_trade = e["slot"]
            p = price_of(curve)
            if p > coin.peak:
                coin.peak = p
            coin.hist.append((e["slot"], p))
            if curve.real_quote_reserves / SOL >= P["smart_real"]:
                if coin.creator is not None:
                    smart_creators.add(coin.creator)
                if coin.symbol is not None:
                    smart_symbols.add(coin.symbol)
            touched.append(mint)
    for f in batch["fills"]:
        pos = positions.get(f["mint"])
        if pos is None:
            continue
        if f["side"] == "buy" and f.get("status") == "filled":
            pos.bought_lamports += int(f.get("quote_lamports") or 0)
        if f["side"] == "sell" and f.get("status") == "filled":
            pos.sold = True
        if (f["side"] == "buy" and f.get("status") == "rejected"
                and pos.bought_lamports == 0 and f["mint"] not in state.positions):
            # a rejected order costs nothing: forget the attempt so the
            # entry can be retried next batch while the signal still holds
            positions.pop(f["mint"], None)
            coin = coins.get(f["mint"])
            if coin is not None and coin.entries > 0:
                coin.entries -= 1
    horizon = slot - P["flow_win"]
    hist_horizon = slot - 12 * MIN
    for mint in set(touched):
        flow = coins[mint].flow
        while flow and flow[0][0] < horizon:
            flow.popleft()
        hist = coins[mint].hist
        while hist and hist[0][0] < hist_horizon:
            hist.popleft()
    return touched


def reconcile(state, slot):
    """Drop Position records the account no longer holds (and with no buy in
    flight); credit the round trip when it clears the 0.01 SOL bar."""
    pending_buys = {p.order["mint"] for p in state.pending.values()
                    if p.order["side"] == "buy"}
    for mint in list(positions):
        if mint in state.positions or mint in pending_buys:
            continue
        pos = positions.pop(mint)
        if pos.bought_lamports >= SOL // 100 and pos.sold:
            round_tripped.add(mint)
        if pos.scalp:
            coin = coins.get(mint)
            if coin is not None:
                coin.scalp_until = slot + P["scalp_cooldown"]


def equity_lamports(state):
    total = state.cash
    for mint, holding in state.positions.items():
        curve = state.curves.get(mint)
        if curve is not None:
            total += int(holding.token_amount * price_of(curve))
    return total


def exit_orders(state, slot, orders, budget):
    for mint in sorted(positions):
        if len(orders) >= budget:
            break
        holding = state.positions.get(mint)
        curve = state.curves.get(mint)
        if holding is None or curve is None or curve.complete:
            continue
        pos = positions[mint]
        coin = coins.get(mint)
        price = price_of(curve)
        if price <= 0 or holding.token_amount <= 0:
            continue
        if price > pos.peak:
            pos.peak = price
        avg = holding.cost_lamports / holding.token_amount
        gain = price / avg - 1.0 if avg > 0 else 0.0
        peak_gain = pos.peak / avg - 1.0 if avg > 0 else 0.0
        held = slot - pos.first_slot

        sell_frac = 0.0
        slip = P["exit_slippage_bps"]
        if pos.breadth:
            if held >= P["breadth_hold"] or gain >= 0.05 or gain <= -0.05:
                sell_frac = 1.0
        elif pos.scalp:
            if gain >= P["scalp_tp"]:
                sell_frac = 1.0
            elif gain <= -P["scalp_sl"] or held >= P["scalp_max_hold"]:
                sell_frac = 1.0
                slip = P["stop_slippage_bps"]
        elif coin is not None and coin.creator_sold:
            sell_frac = 1.0
            slip = P["stop_slippage_bps"]
        elif gain <= -P["hard_stop"]:
            sell_frac = 1.0
            slip = P["stop_slippage_bps"]
        elif peak_gain >= P["trail_arm"] and price <= pos.peak * (1.0 - P["trail_dist"]):
            sell_frac = 1.0
        elif held >= P["max_hold"]:
            sell_frac = 1.0
        elif (coin is not None and slot - coin.last_trade >= P["dead_slots"]
                and gain < P["dead_max_gain"]):
            sell_frac = 1.0
        elif (pos.entry_real > 0
                and curve.real_quote_reserves / SOL < pos.entry_real * 0.30
                and gain < 0.0):
            sell_frac = 1.0
        elif held >= P["stale_slots"] and gain < P["stale_max_gain"]:
            sell_frac = 1.0
        elif coin is not None and pos.peak > 0 and price <= pos.peak * (1.0 - P["flow_exit_dd"]):
            buy, sell, _buyers = flow_stats(coin)
            if buy + sell > 0 and buy / (buy + sell) < P["flow_exit_share"]:
                sell_frac = 1.0
        if sell_frac == 0.0 and not pos.breadth and not pos.scalp:
            while pos.tp_done < len(P["tp_levels"]) and gain >= P["tp_levels"][pos.tp_done][0]:
                sell_frac = P["tp_levels"][pos.tp_done][1]
                pos.tp_done += 1
                break
        if sell_frac <= 0.0:
            continue
        amount = int(holding.token_amount * sell_frac)
        if amount <= 0:
            continue
        orders.append({
            "side": "sell", "mint": mint, "token_amount": amount,
            "max_slippage_bps": slip,
        })


def add_orders(state, slot, orders, budget, free_cash):
    """Re-buy the size cap each batch while the launch keeps proving itself."""
    equity = equity_lamports(state)
    for mint in sorted(positions):
        if len(orders) >= budget or free_cash <= 0:
            break
        pos = positions[mint]
        if pos.breadth or pos.scalp or slot - pos.last_buy_slot < P["add_gap"]:
            continue
        holding = state.positions.get(mint)
        curve = state.curves.get(mint)
        coin = coins.get(mint)
        if curve is None or curve.complete or coin is None:
            continue
        if coin.creator_sold or slot - coin.created > P["add_max_age"]:
            continue
        if curve.real_quote_reserves / SOL < P["add_min_real"]:
            continue
        cost = holding.cost_lamports if holding else 0
        # cost still in flight counts toward the target, so a pipelined
        # burst of adds cannot overshoot it before fills land
        inflight = sum(int(p.order["quote_lamports"]) for p in state.pending.values()
                       if p.order["side"] == "buy" and p.order["mint"] == mint)
        target = min(int(P["target_pos"] * SOL), equity // 4)
        if cost + inflight >= target:
            continue
        price = price_of(curve)
        if price <= 0 or coin.peak <= 0 or price < coin.peak * (1.0 - P["add_max_dip"]):
            continue
        if holding and holding.token_amount > 0:
            avg = holding.cost_lamports / holding.token_amount
            if avg > 0:
                gain = price / avg - 1.0
                if gain < P["add_min_gain"] or gain > P["add_max_above_avg"]:
                    continue
        buy, sell, _buyers = flow_stats(coin)
        if buy + sell <= 0 or buy / (buy + sell) < P["add_min_share"]:
            continue
        cap = state.max_buy_lamports(mint)
        amount = min(cap, target - cost - inflight, free_cash)
        if amount < SOL // 500:  # 0.002 SOL floor; smaller adds waste the tx fee
            continue
        orders.append({
            "side": "buy", "mint": mint, "quote_lamports": int(amount),
            "max_slippage_bps": P["add_slippage_bps"],
        })
        pos.last_buy_slot = slot
        free_cash -= amount + state.tx_fee_lamports()
    return free_cash


def entry_score(state, slot, mint):
    """Score a launch entry, or None if the coin does not qualify."""
    coin = coins.get(mint)
    curve = state.curves.get(mint)
    if coin is None or curve is None or curve.complete:
        return None
    if mint in positions or coin.entries >= 1 or coin.creator_sold:
        return None
    if slot - coin.created > P["entry_max_age"]:
        return None
    real = curve.real_quote_reserves / SOL
    if real < P["entry_min_real"] or real > P["entry_max_real"]:
        return None
    gross = coin.buy_total + coin.sell_total
    if gross <= 0 or coin.buy_total / gross < P["entry_min_share"]:
        return None
    _buy, _sell, buyers = flow_stats(coin)
    smart = (coin.creator in smart_creators
             or (coin.symbol is not None and coin.symbol in smart_symbols))
    min_buyers = P["smart_min_buyers"] if smart else P["entry_min_buyers"]
    if buyers < min_buyers:
        return None
    price = price_of(curve)
    if price <= 0 or coin.peak <= 0 or price < coin.peak * (1.0 - P["entry_max_dip"]):
        return None
    # stronger initial demand first; a creator with real money in is a plus
    return min(real, 12.0) + min(max(coin.creator_net, 0.0), 3.0)


def scalp_score(state, slot, mint):
    """Score a mean-reversion scalp on a deep curve, or None."""
    if not P["scalp_enabled"]:
        return None
    coin = coins.get(mint)
    curve = state.curves.get(mint)
    if coin is None or curve is None or curve.complete:
        return None
    if mint in positions or slot < coin.scalp_until or coin.creator_sold:
        return None
    if slot - coin.created < P["scalp_min_age"]:
        return None
    real = curve.real_quote_reserves / SOL
    if real < P["scalp_min_real"] or real > P["scalp_max_real"]:
        return None
    price = price_of(curve)
    if price <= 0 or not coin.hist:
        return None
    peak10 = max(p for _s, p in coin.hist)
    if peak10 <= 0:
        return None
    dip = 1.0 - price / peak10
    if dip < P["scalp_dip_min"] or dip > P["scalp_dip_max"]:
        return None
    buy, sell, buyers = flow_stats(coin)
    if buy + sell <= 0 or buyers < P["scalp_min_buyers"]:
        return None
    if buy / (buy + sell) < P["scalp_min_share"]:
        return None
    return dip * 100.0 + min(buyers, 30) * 0.1


def breadth_needed(slot):
    done = len(round_tripped) + len(positions)
    if done >= P["breadth_target"]:
        return False
    elapsed = slot - (first_slot or slot)
    if elapsed < 12000:
        return False
    return done < P["breadth_target"] * elapsed / 85000.0


def on_batch(state, batch):
    global first_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    touched = observe(state, batch)
    reconcile(state, slot)

    caps = state.hello["caps"]
    budget = caps["max_orders_per_batch"]
    orders = []

    exit_orders(state, slot, orders, budget)
    reserve = int(equity_lamports(state) * P["cash_reserve_frac"])
    free_cash = state.free_cash_lamports() - reserve
    free_cash = add_orders(state, slot, orders, budget, free_cash)

    committed = max(state.committed_position_count(), len(positions))
    scored = []
    seen = set()
    for mint in touched:
        if mint in seen:
            continue
        seen.add(mint)
        s = entry_score(state, slot, mint)
        if s is not None:
            scored.append((-s, mint))
    scored.sort()

    tx = state.tx_fee_lamports()
    for _neg, mint in scored:
        if len(orders) >= budget or committed >= caps["max_open_positions"]:
            break
        cap = state.max_buy_lamports(mint)
        amount = min(cap, int(P["first_buy"] * SOL), free_cash)
        if amount < SOL // 100:  # must clear the 0.01 SOL round-trip bar
            continue
        orders.append({
            "side": "buy", "mint": mint, "quote_lamports": int(amount),
            "max_slippage_bps": P["entry_slippage_bps"],
        })
        coins[mint].entries += 1
        entry_real = state.curves[mint].real_quote_reserves / SOL
        positions[mint] = Position(mint, slot, breadth=False,
                                   entry_real=entry_real)
        free_cash -= amount + tx
        committed += 1

    # scalp sleeve entries, best dip first, while a slot is free
    if committed < caps["max_open_positions"] and len(orders) < budget:
        scalps = []
        for mint in seen:
            s = scalp_score(state, slot, mint)
            if s is not None:
                scalps.append((-s, mint))
        scalps.sort()
        for _neg, mint in scalps:
            if len(orders) >= budget or committed >= caps["max_open_positions"]:
                break
            cap = state.max_buy_lamports(mint)
            amount = min(cap, int(P["scalp_buy"] * SOL), free_cash)
            if amount < SOL // 100:
                continue
            orders.append({
                "side": "buy", "mint": mint, "quote_lamports": int(amount),
                "max_slippage_bps": P["entry_slippage_bps"],
            })
            entry_real = state.curves[mint].real_quote_reserves / SOL
            positions[mint] = Position(mint, slot, breadth=False,
                                       entry_real=entry_real, scalp=True)
            free_cash -= amount + tx
            committed += 1

    if (len(orders) < budget and committed < caps["max_open_positions"]
            and breadth_needed(slot)):
        best = None
        for mint in sorted(seen):
            if mint in positions:
                continue
            curve = state.curves.get(mint)
            coin = coins.get(mint)
            if curve is None or curve.complete or coin is None:
                continue
            if curve.real_quote_reserves / SOL < 1.2 or coin.trades < 10:
                continue
            buy, sell, buyers = flow_stats(coin)
            if buyers < 4 or buy <= sell:
                continue
            cand = (-buyers, mint)
            if best is None or cand < best:
                best = cand
        if best is not None:
            mint = best[1]
            cap = state.max_buy_lamports(mint)
            amount = min(cap, int(P["breadth_buy"] * SOL), free_cash)
            if amount >= SOL // 100:
                orders.append({
                    "side": "buy", "mint": mint, "quote_lamports": int(amount),
                    "max_slippage_bps": 1500,
                })
                positions[mint] = Position(mint, slot, breadth=True)
                coins[mint].entries += 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
