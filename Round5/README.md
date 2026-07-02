# Round 5: Universal High-Frequency Market Making

Round 5 presented a unique challenge: scale operations to 50 distinct, hidden assets. Instead of handwriting bespoke models for each asset (as done in Rounds 1-4), we developed a fully generalized, high-frequency quantitative market making engine.

## 1. Objective
Design an algorithmic blueprint capable of trading *any* asset profitably without a priori knowledge of its statistical properties. The algorithm must be completely data-driven, reacting to order book geometry in real-time.

## 2. Theoretical Foundation
The strategy eschews historical training in favor of order book microstructure analysis. The core belief is that the limit order book itself contains all necessary information to predict short-term price vectors:
1. **Microprice over Midprice**: The simple mid-price ignores the size of resting orders. By volume-weighting the top-of-book, we derive a highly accurate "microprice" that naturally leans away from large resting limit orders.
2. **Order Flow Imbalance (OFI)**: The imbalance between the total resting volume of buyers versus sellers acts as a leading indicator of short-term momentum. 

## 3. Alpha / Architecture Stack

The algorithm executes the following sequence for every asset on every tick:

### A. Volume-Weighted Microprice
Calculated dynamically from the `best_bid` and `best_ask` volumes. If a massive bid wall appears, the microprice skews upwards, giving us a more accurate theoretical fair value.

### B. Inventory Skew (Mean Reversion)
Inventory is penalized linearly. If we hold a long position, we manually deduct ticks from the computed microprice. This "skewed fair value" simultaneously makes our bid less attractive and our ask more attractive, forcing the market to take our inventory and mean-revert our position to zero.

### C. Adaptive Volatility Spreads
The algorithm doesn't use hardcoded spreads. It calculates an adaptive half-spread by dividing the current `book_spread` by 4. As the market becomes volatile and the book spread widens, our quotes automatically widen to demand a higher premium for providing liquidity.

### D. Liquidity Taker Logic (Sweep)
Before providing liquidity, the algorithm checks if there is edge to be taken. If resting limit orders in the book breach our heavily-penalized skewed fair value, we immediately sweep those orders, locking in instantaneous edge.

### E. OFI Lean (Asymmetric Quoting)
When placing passive maker quotes, the algorithm sizes them asymmetrically based on Order Flow Imbalance.
- If **OFI > 0** (Buy Pressure): We size our bids to the absolute maximum (`LIMIT`), and reduce our asks to just cover our existing long inventory.
- If **OFI < 0** (Sell Pressure): We size our asks to the maximum, and drastically reduce our bid sizes.

## 4. Scalability & Performance
This generalized approach proved extremely resilient. By abstracting the logic into five core microstructure principles, the single `Trader` loop easily scaled to all 50 assets concurrently. The strategy successfully extracted edge regardless of whether the specific asset was mean-reverting, trending, highly liquid, or severely illiquid.
