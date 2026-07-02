# Round 4: Advanced Options Pricing & Asymmetric Alpha

Round 4 introduced Call Options (`VEV_4000` to `VEV_6500`) mapped to the Underlying asset `VELVETFRUIT_EXTRACT` (VFE). Our algorithm evolved from a generic volatility pricer to an advanced, multi-module asymmetric quoting engine that systematically preys on predictive order flow.

## 1. Objective
Build an options market maker that not only prices correctly via stochastic calculus and delta-hedging but also weaponizes asymmetric quoting to take advantage of specific informed-flow vulnerabilities in the market.

## 2. Theoretical Foundation (OU-Black-Scholes)
Standard Black-Scholes assumes the underlying follows Geometric Brownian Motion (a random walk). However, our prior analysis proved VFE follows an Ornstein-Uhlenbeck (OU) mean-reverting process. 

Using standard Black-Scholes would drastically overprice options, as the probability distribution of VFE at expiry is much narrower than a random walk implies. We modified the pricing engine:
1. **Terminal Mean Projection**: We calculate the expected value of VFE at expiry using the exact OU integral: `E[S_T] = MU + (S_t - MU) * e^(-kappa * tau)`.
2. **Modified Greeks**: The `call_fair` and `call_delta` functions substitute the spot price with the projected terminal mean, yielding highly accurate theoretical option prices.

## 3. Alpha Stack Architecture

The final "V60" architecture is a composite of highly specialized overlay modules:

### V9: Conditional IV Regime Detection
Implied Volatility (IV) exhibited a bimodal distribution. The algorithm continuously samples the IV from the At-The-Money strike (`VEV_5300`) using an optimized bisection search algorithm.
- If the median of the last 50 samples exceeds a `162.0` threshold, we lock in a High-IV regime to avoid being whipsawed by noise.
- Otherwise, we remain in a default Low-IV regime.

### V10: Deep ITM Structural Edge
Options with strikes at 4000 and 4500 are so deeply In-The-Money (ITM) that their time value is zero.
- Instead of burning CPU cycles on `erf` functions, they are priced purely structurally: `FV = MU - Strike`.
- This module overrides the Black-Scholes engine and implements specialized high-capacity passive quoting to act as an inventory shock absorber.

### V11: Hydrogel Asymmetric Micro-Take
Statistical backtesting proved a strong upward drift bias in `HYDROGEL_PACK` (HGP) during certain regimes. We implemented asymmetric taker edges:
- **Buy Edge**: Compressed to an aggressive 4 ticks.
- **Sell Edge**: Relaxed to a passive 12 ticks.
This allowed the algorithm to systematically accumulate long positions on micro-dips without accidentally shorting the asset too early.

### V53: Mark 22 Vulnerability Alpha
By analyzing anonymized order flow in `market_trades`, we identified a structural vulnerability tied to the pseudonym "Mark 22".
- Mark 22 is a heavy Out-of-The-Money (OTM) seller pressing market prices artificially below theoretical fair value on the `VEV_5200` and `VEV_5500` strikes.
- The algorithm aggressively reduces its buy edge by `1.5` ticks exclusively on these strikes to absorb Mark 22's toxic selling flow, knowing it will snap back to our theoretical fair value.

### M49/M67 Informed Flow Suppression
If the system detects heavy trading from "Mark 67" or "Mark 49", it triggers an emergency suppression mode, temporarily halting passive sell quotes on the underlying asset to prevent being run over by an institutional sweep.

## 4. Performance
By layering asymmetric alphas (V11, V53) over a mechanically sound delta-hedged stochastic pricing model (V9, V10), this strategy was capable of generating ~$350K+ PnL per day.
