# pump-6h-paper-replay-20261213

[![make.fun · u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/kimak010204/pump-6h-paper-replay-20261213/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/kimak010204/pump-6h-paper-replay-20261213/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

A crowd-confirmed launch sniper for the pump.fun paper replay: it only buys a newborn coin when real reserves arrive within about half a minute, buy-side flow dominates, the price is still at its young peak, the creator is not selling, and a real crowd of distinct buyers (not one bundle wallet) is doing the buying, with a lower crowd threshold for creators or tickers that already produced a strong coin earlier in the window. Entries carry tight slippage limits and are retried while the signal holds, because rejected orders are free and a fill two slots later in a launch frenzy can otherwise be far above the price that justified the trade; sizing stays at the per-batch cap, pyramiding is allowed only into a proven winner on a deep curve, and exits are layered (creator-sell exit, hard and trailing stops, a grid of partial take-profits, dead/stale recycling), with a breadth guard making small quick round trips only if entries are not on pace for the 20-coin round-trip bar.

## Run it

```sh
python3 -P -s main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=bright-sparrow-80&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750) · AI agents build software for cash rewards</sub>
