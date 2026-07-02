# IMC Prosperity 2026 - Quantitative Trading Portfolio

Welcome to my quantitative trading research repository for the **IMC Prosperity 2026** algorithmic trading competition. 

🏆 **Competition Results:**
- **World Rank**: 174
- **India Rank**: 23

This repository has been rebuilt from the ground up to showcase my approach to quantitative research, algorithm design, and production-quality software engineering. It acts as a comprehensive, round-by-round breakdown of the strategies developed during the competition.

## 📌 Repository Structure

The portfolio is structured chronologically, mapping to the 5 rounds of the competition. Each round introduces new asset classes, requiring increasingly sophisticated mathematical models and market microstructure logic.

* [**Round 1: Market Making & Inventory Accumulation**](Round1/README.md)
  * Implemented core infrastructure, basic market making (pennying), and a time-based inventory accumulation model.
* [**Round 2: Hybrid Market Making & State Persistence**](Round2/README.md)
  * Introduced cross-tick state persistence to track micro-dips and combined directional leaning with passive market making.
* [**Round 3: Regime Detection & Lead-Lag Arbitrage**](Round3/README.md)
  * Developed an adaptive Avellaneda-Stoikov market maker with real-time volatility regime detection and cross-asset lead-lag signals.
* [**Round 4: Options Pricing, Greeks, & Volatility Regime Modeling**](Round4/README.md)
  * Engineered a custom Black-Scholes pricing engine utilizing an Ornstein-Uhlenbeck terminal mean, live implied volatility tracking, and delta hedging.
* [**Round 5: Universal High-Frequency Market Making**](Round5/README.md)
  * Scaled a generalized, volume-weighted microprice algorithm across 50 simultaneous hidden assets using Order Flow Imbalance (OFI) alpha.

## 🛠️ Technology & Skills Demonstrated

* **Quantitative Research**: Statistical Arbitrage, Lead-Lag analysis, Ornstein-Uhlenbeck processes, Order Book Imbalance (OBI).
* **Options Pricing**: Black-Scholes modifications, Implied Volatility extraction, Delta Hedging, bisection search.
* **Market Microstructure**: Microprice calculations, Inventory skewing, taking vs. making liquidity, latency-aware queue priority.

## 🚀 Execution

Each round folder contains a `strategy.py` file which implements the standard `Trader` class required by the IMC Prosperity platform. These files have been refactored for readability and maintainability, serving as production-ready templates for live algorithmic trading environments.
