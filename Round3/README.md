# Round 3: Hybrid Market Making & Options Pricing (Smile Fits)

Round 3 required a massive scaling of complexity, managing both underlying assets (`HYDROGEL_PACK`, `VELVETFRUIT_EXTRACT`) and a full chain of Call Options (`VEV_4000` to `VEV_6500`). 

## 1. Objective
Develop a hybrid "Sleeve" architecture where different algorithms (Market Makers, Takers, and Options Pricers) are run simultaneously, overlapping and overriding each other to extract edge from different market microstructures.

## 2. Architecture: The 4 Sleeves

The `Trader` is built using a composable overlay architecture:

### Sleeve A: Base Market Making
For the underlying assets, we deploy a standard 3-phase (Take, Clear, Make) Market Maker.
- **HGP (Hydrogel)** uses a `Wall-Mid` fair value calculation. It looks deep into the book to find the largest liquidity walls, providing stability against micro-noise.
- **VFE (Velvetfruit)** uses a `Volume-Adjusted Mid Price (VAMP)`. This microprice leans away from large resting orders to avoid adverse selection.

### Sleeve B: ITM Options Taker
Deep In-The-Money (ITM) options (`VEV_4000` to `VEV_5300`) exhibit strong directional correlation with the underlying VFE. 
- We maintain a very slow Exponential Moving Average (EMA).
- We do *not* provide passive liquidity here. Instead, we aggressively cross the spread whenever the market price deviates significantly from our EMA (Dynamic Edge = `max(14, spread * 1.5)`).

### Sleeve C: OTM Options Volatility Smile
Out-of-The-Money (OTM) options (`VEV_5400`, `VEV_5500`) require proper stochastic pricing.
1. We extract the Implied Volatility (IV) for all strikes using a custom Bisection Search algorithm on our Black-Scholes pricing function.
2. We fit a quadratic "Volatility Smile" curve (`y = ax^2 + bx + c`) across the chain using Gaussian Elimination Least Squares.
3. We then price the OTM options using this fitted volatility. If the market drifts 3.5 standard deviations away from our fitted price, we aggressively take liquidity.

### Sleeve D: HGP Trend Fade Overlay
To protect our HGP market maker from toxic trend-following flow, we calculate a MACD-style divergence (Fast 50-tick EMA vs Slow 500-tick EMA).
- If the divergence exceeds a 15-tick threshold, the market is overextended.
- We suspend passive quoting and aggressively FADE the trend (selling into pumps, buying into dumps) targeting a 150 inventory position.

## 3. Technical Highlights
- **Custom Black-Scholes**: Engineered a lightweight, zero-dependency theoretical options pricer.
- **Matrix Math in pure Python**: Implemented a 3x3 Gaussian elimination solver from scratch to fit the volatility smile dynamically.
- **Overlay Priority**: Executed serially, the Trend Fade overlay can override the Base Market Maker's passive orders with aggressive directional bets.
