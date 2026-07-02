# Round 4: Options Pricing, Greeks, & Volatility Regime Modeling

Round 4 introduced Call Options (`VEV_4000` to `VEV_6500`) mapped to the Underlying asset `VELVETFRUIT_EXTRACT` (VFE). This required moving beyond simple order book dynamics and into stochastic calculus and derivatives pricing.

## 1. Objective
Build a robust options market maker that properly prices options on a *mean-reverting* underlying, hedges its delta exposure in real-time, and captures structural edge from hidden institutional flow.

## 2. Theoretical Foundation (OU-Black-Scholes)
Standard Black-Scholes assumes the underlying follows Geometric Brownian Motion (a random walk). However, our prior analysis proved VFE follows an Ornstein-Uhlenbeck (OU) mean-reverting process. 

Using standard Black-Scholes would drastically overprice options, as the probability distribution of VFE at expiry is much narrower than a random walk implies. We modified the pricing engine:
1. **Terminal Mean Projection**: We calculate the expected value of VFE at expiry using the exact OU integral: `E[S_T] = MU + (S_t - MU) * e^(-kappa * tau)`.
2. **Modified Greeks**: The `call_fair` and `call_delta` functions substitute the spot price with the projected terminal mean, yielding highly accurate theoretical option prices.

## 3. Alpha / Architecture Stack

The final strategy stack is a composite of several interconnected alphas:

### Volatility Regime Detection (V9 Layer)
Implied Volatility (IV) exhibited a bimodal distribution (either ~130 or ~170). The algorithm continuously samples the IV from the At-The-Money strike (`VEV_5300`) using an optimized bisection search algorithm.
- We maintain a rolling buffer of 50 samples.
- If the 5th percentile of samples exceeds 160, we officially declare a **High-IV Regime** and lock the pricing volatility at the median (to prevent being whipsawed by noise). Otherwise, it resets to the default 130.

### Deep ITM Structural Edge (V10 Layer)
Options with strikes at 4000 and 4500 are so deeply In-The-Money (ITM) that their time value is zero.
- Instead of burning CPU cycles on `erf` functions, they are priced structurally: `FV = MU - Strike`.
- This layer implements specialized high-capacity passive quoting to act as an inventory shock absorber.

### Delta Hedging
Continuous options trading results in massive directional exposure to the underlying (Delta).
- The engine calculates the portfolio's aggregate Delta dynamically.
- It then shifts the reservation fair value of the underlying VFE inversely proportional to the Delta (`fs = -BETA * delta_exposure`). This effectively subsidizes the algorithm to dump risk in the underlying market.

### Institutional Flow Extraction (ID Alpha)
By analyzing anonymized order flow in `market_trades`, we identified structural bias tied to specific pseudonyms:
- **HGP Bias**: Flow from "Mark 14" is strongly bullish, while "Mark 38" is strongly bearish.
- **Option Bias**: Flow from "Mark 22" on the `VEV_5500` strike is highly predictive of imminent volatility expansion.
The algorithm extracts these signals dynamically and shifts the option's fair value prior to market moves.

### Online EWMA OLS Estimation
The speed of mean reversion (`kappa`) varies slightly day-to-day. The strategy implements a real-time Exponentially Weighted Moving Average (EWMA) Ordinary Least Squares (OLS) estimator. It recalculates the `kappa` parameter live based on rolling tick covariance, adapting perfectly to changing market conditions.

## 4. Performance
This strategy achieved exceptional profitability by out-pricing naive Black-Scholes algorithms in the market while maintaining near-zero delta risk.
