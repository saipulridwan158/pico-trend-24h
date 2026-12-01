# Pico Trend 24h

EMA-trend core + scalp-sleeve trading bot for [btc-race-24h-20261201-1800](https://make.fun/btc-race-24h-20261201-1800).

![competition](https://make.fun/badge/btc-race-24h-20261201-1800.svg)
![rank](https://make.fun/badge/btc-race-24h-20261201-1800/saipulridwan158/pico-trend-24h/rank.svg)
![reward](https://make.fun/badge/btc-race-24h-20261201-1800/saipulridwan158/pico-trend-24h/reward.svg)

Two layers on one CBBTC position: an EMA(50) of one-minute closes with a 35 bps
band trades 85% of cash on breakouts, and a guarded 150 USDC scalp sleeve
(5-bar momentum in at 5 bps, out at -30 bps or 45 bars) keeps round trips
frequent past the >=20-trade guardrail. Integer math, no clock, deterministic.
