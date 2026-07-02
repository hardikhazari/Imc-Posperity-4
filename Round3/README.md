# Round 3: Regime Detection & Lead-Lag Arbitrage

Round 3 introduced complex interactions between multiple asset classes, pushing us to develop cross-asset lead-lag signals and dynamic, regime-aware market making strategies.

## 1. Objective
To trade **Hydrogel Pack (HGP)** by extracting signals from the **Velvetfruit Extract (VFE)** order book, while avoiding being run over by "informed" institutional market orders.

## 2. Exploratory Data Analysis (EDA)
- **VFE as a Leader**: Time-series cross-correlation analysis demonstrated that VFE micro-price movements preceded HGP movements by several ticks, particularly during low-volatility regimes.
- **Informed Trading**: The dataset contained hidden market events driven by large institutional trades (identified in the `market_trades` feed as distinct sizes, e.g., lot size of 2). These trades almost always signaled a structural shift in the fair value.
- **Regime Volatility**: The market exhibited two distinct phases: high-volatility "Trend" days and low-volatility "Range" days.

## 3. Alpha / Hypothesis
**Regime-Dependent Lead-Lag Arbitrage**
When the market is ranging, sudden jumps in the VFE order book offer a deterministic directional edge on HGP. We aggressively take liquidity to reach the maximum position limit. 

**Adverse Selection Protection via Informed Trade Tracking**
If an institutional trade hits the book at a price exceeding the historical maximum/minimum, and the Order Book Imbalance (OBI) confirms the pressure, we "tag along" with the institutional flow rather than being run over trying to market-make against it.

## 4. Strategy Implementation

The strategy operates sequentially:
1. **Calibration (Regime Detection)**: Calculates rolling volatility over 500 ticks. `Vol > 8` categorizes the market as `TREND`, adjusting quoting behavior drastically.
2. **Directional Taker Logic**:
   - **Signal A (Informed Flow)**: If `trade.quantity == 2` breaks the rolling max/min, we max out our position (`target_pos = +/- LIMIT`) in the direction of the flow.
   - **Signal B (VFE Lag)**: If VFE mid-price shifts by `> 5` ticks and `OBI` confirms, we immediately take maximum position in HGP.
3. **Adaptive Market Making**:
   - Calculates a `fair_value` based on an Exponential Moving Average (EMA).
   - If `TREND`: Implements quadratic inventory penalization. Quotes are kept wide (`edge = 6`) with small sizes (`m_size = 60`) to avoid inventory buildup.
   - If `RANGE`: Implements linear inventory penalization. Quotes are tight (`edge = 4`) and aggressive (`m_size = 120`) to maximize spread capture volume.

## 5. Technical Highlights
- **Dynamic Quoting**: Unlike previous rounds where quotes were static relative to the wall, Round 3 employs a full inventory-dependent reservation price model (similar to Avellaneda-Stoikov).
- **Online Variance Calculation**: Calculates continuous variance over a rolling list maintained in JSON persistence memory without leaking bounds.

## 6. Code Architecture
- The logic flow is cleanly segmented into **State Retrieval**, **Calibration**, **Taker Logic**, **Market Maker Logic**, and **Persistence**. 
- See `strategy.py` for the highly compact, unified single-pass evaluation.
