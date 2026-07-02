# Round 1: Market Making & Inventory Accumulation

This round introduced the core trading infrastructure and basic market making algorithms. Our objective was to establish reliable quoting logic and exploit structural market inefficiencies.

## 1. Objective & Asset Classes
The traded instruments were **Ash-Coated Osmium** and **Intarian Pepper Root**.
- **Osmium**: A high-volume, mean-reverting asset suitable for market making.
- **Pepper Root**: Demonstrated a distinct intraday trend, appreciating significantly towards the end of the trading day.

## 2. Exploratory Data Analysis (EDA)
Analysis of the order book dynamics revealed:
- **Osmium Spread Dynamics**: The spread often widened artificially. A "pennying" strategy (improving the best bid/offer by 1 tick) showed high probability of execution and subsequent mean reversion.
- **Pepper Time-Series**: Time-series analysis showed a consistent upward drift in the latter half of the day.

## 3. Alpha / Hypothesis
**Osmium (Statistical Arbitrage & Market Making)**
By maintaining continuous quotes just inside the spread (pennying), we capture the bid-ask spread. Additionally, we cross the spread ("taking liquidity") whenever extreme orders deviate from the short-term fair value (calculated as the mid-price of the walls).

**Pepper (Temporal Arbitrage)**
Given the intraday upward drift, we hypothesized that rapidly accumulating inventory early in the day and holding it through the afternoon would yield maximum capital appreciation.

## 4. Strategy Implementation
The codebase employs a unified `Trader` architecture processing updates per symbol:

### Osmium Sub-Strategy
Implemented a two-phase execution:
1. **Taking Phase**: Calculates the theoretical mid-price. If resting limit orders cross our theoretical mid-price by a significant margin, we hit those orders.
2. **Making Phase**: We read the order book to find the "walls" (thick liquidity). We place our limit orders exactly 1 tick better than the existing walls to ensure priority queue position while maximizing the spread captured.

### Pepper Sub-Strategy
- **Time-Bounded Aggression**: The algorithm aggressively lifts the offer to accumulate the maximum allowed position (`LIMIT_PEPPER = 100`) strictly before timestamp `400,000` (40% of the trading day).
- **Holding Phase**: After timestamp `400,000`, the algorithm ceases buying and simply holds the inventory to capture the late-day drift.

## 5. Optimization
- We optimized the "pennying" threshold for Osmium through local grid search, verifying the fill rates against historical tick data.
- The temporal threshold for Pepper (`timestamp < 400,000`) was empirically determined by analyzing the inflection point of the average daily price curve.

## 6. Code Architecture
The code (see `strategy.py`) was refactored for production quality:
- **Decoupled Logic**: Each asset class has its own dedicated execution method (`_trade_osmium`, `_trade_pepper`).
- **Safety First**: Hardcoded position limits prevent inventory breaches, ensuring compliance with risk constraints.
- **Telemetry**: A highly efficient JSON logger compresses order book states for offline PnL reconstruction and visualizer debugging.
