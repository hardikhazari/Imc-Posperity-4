# Round 2: Hybrid Market Making & State Persistence

Building upon the infrastructure from Round 1, this round introduced the concept of **Persistent State Tracking** (passing data between ticks) and **Hybrid Market Making**. 

## 1. Objective
To maximize yield on Intarian Pepper Root by combining the intraday trend accumulation (from Round 1) with active market making, while maintaining the steady Osmium market making algorithm.

## 2. Exploratory Data Analysis (EDA)
- **Pepper Root Volatility**: While the overall intraday trend was upward, significant short-term mean-reverting "dips" occurred constantly. Simply buying and holding missed out on capturing yield from these micro-fluctuations.
- **Osmium Consistency**: Osmium continued to behave as a highly liquid, stable pair where continuous quoting was highly profitable.

## 3. Alpha / Hypothesis
**Stateful Accumulation (Pepper)**
By storing the previous tick's `best_ask` in the `traderData` persistence layer, the algorithm can detect local dips in real-time. If `current_ask < prev_ask`, it signifies a micro-dip, triggering a more aggressive accumulation sizing.

**Hybrid Hedging (Pepper)**
Instead of just holding the inventory, we can market make *around* a base inventory layer. If we target a base holding of `75` units, we can quote bids to buy up to `80` (the hard limit), and quote asks to sell down to `75`. This captures the bid-ask spread while maintaining the structural long bias.

## 4. Strategy Implementation

### Osmium Sub-Strategy
Remained a pure 2-Phase Market Maker:
1. **Taking**: Crossing the spread when edge is identified relative to the wall-midpoint.
2. **Making**: Pennying the best bid/ask walls.

### Pepper Hybrid Strategy
Implemented a stateful 2-Phase approach:
1. **Intelligent Accumulation**: Uses the `trader_state` dictionary to compare historical quotes. It buys steadily at the mid-price, but sizes up aggressively by hitting the ask if a price dip is detected.
2. **Hedging (Market Making around Base)**: 
    - Calculates an `effective_position` (current position + recently executed accumulation orders).
    - If `effective_position < 75`, acts purely as a buyer.
    - If `effective_position > 75`, begins placing resting ask limit orders to capture spread and reduce inventory back to the base `75`, locking in intraday trading profits without sacrificing the macro long position.

## 5. Optimization & Technical Highlights
- **Persistence Handling**: Robust JSON serialization/deserialization with exception handling to prevent crashing on malformed competition engine state data.
- **Parameter Tuning**: The base inventory parameter (`PEPPER_ACCUM_BASE = 75`) was chosen to leave exactly 5 lots of room for liquidity provision, optimizing the trade-off between trend-following and spread-capturing.

## 6. Code Architecture
- Added `json.loads(state.traderData)` parsing logic at the beginning of the `run()` loop.
- Decoupled Pepper logic into `_trade_pepper_hybrid`, heavily utilizing `trader_state` as a mutable reference passed by reference to maintain state across the execution cycle.
