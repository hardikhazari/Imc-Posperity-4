import json
import math
from datamodel import Order, OrderDepth, TradingState
from typing import Dict, List, Optional, Any

# ============================================================================
# CONSTANTS & LIMITS
# ============================================================================
UNDERLYING = "VELVETFRUIT_EXTRACT"
HYDROGEL = "HYDROGEL_PACK"
OPTION_STRIKES = {
    "VEV_4000": 4000, "VEV_4500": 4500, "VEV_5000": 5000, "VEV_5100": 5100,
    "VEV_5200": 5200, "VEV_5300": 5300, "VEV_5400": 5400, "VEV_5500": 5500,
}
POSITION_LIMITS = {UNDERLYING: 200, HYDROGEL: 200}
for _p in [*OPTION_STRIKES, "VEV_6000", "VEV_6500"]:
    POSITION_LIMITS[_p] = 300

FINAL_TIMESTAMP = 1_000_000.0
UNDERLYING_MU = 5250.0
HYDROGEL_MU = 10000.0
OPTION_KAPPA = 12.0

# Edges
UNDERLYING_EDGE = 12.0
HYDROGEL_EDGE = 12.0
OPTION_EDGE = 9.5
PASSIVE_OPTION_EDGE = 1.0
PASSIVE_VFE_BID_EDGE = 10
PASSIVE_VFE_ASK_EDGE = 5
PASSIVE_HGP_BID_EDGE = 1
PASSIVE_HGP_ASK_EDGE = 12
PASSIVE_SIZE = 10
DELTA_HEDGE_BETA = 0.02

# IV Regime
IV_SOURCE = "VEV_5300"
IV_STRIKE = 5300
OPTION_VOL_DEFAULT = 130.0

# Deep ITM Options
ITM_STRIKES = (4000, 4500)
ITM_STRUCTURAL_FV = {k: UNDERLYING_MU - k for k in ITM_STRIKES}
ITM_TAKE_EDGE = 1

# Online EWMA Params
HGP_DEFAULT_PHI = 0.998062
HGP_DEFAULT_KAPPA = 19.4017
HGP_OU_EWMA_LAMBDA = 0.999

# ============================================================================
# MATH & PRICING HELPERS
# ============================================================================
def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def normal_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

def time_left(ts: float) -> float:
    return max(0.0, (FINAL_TIMESTAMP - float(ts)) / FINAL_TIMESTAMP)

def ou_terminal_mean(spot: float, mean: float, kappa: float, ts: float) -> float:
    return mean + (spot - mean) * math.exp(-kappa * time_left(ts))

def call_fair_with_vol(spot: float, strike: float, ts: float, vol: float) -> float:
    """Prices an option using Black-Scholes adapted for an Ornstein-Uhlenbeck underlying."""
    tau = time_left(ts)
    rho = math.exp(-OPTION_KAPPA * tau)
    tm = UNDERLYING_MU + (spot - UNDERLYING_MU) * rho
    tsd = vol * math.sqrt(max(0.0, 1.0 - rho * rho))
    if tsd < 1e-9:
        return max(tm - strike, 0.0)
    d = (tm - strike) / tsd
    return (tm - strike) * normal_cdf(d) + tsd * normal_pdf(d)

def call_delta_with_vol(spot: float, strike: float, ts: float, vol: float) -> float:
    tau = time_left(ts)
    rho = math.exp(-OPTION_KAPPA * tau)
    tm = UNDERLYING_MU + (spot - UNDERLYING_MU) * rho
    tsd = vol * math.sqrt(max(0.0, 1.0 - rho * rho))
    if tsd < 1e-9:
        return rho if tm > strike else 0.0
    d = (tm - strike) / tsd
    return rho * normal_cdf(d)

def implied_vol_bisect(market_price: float, spot: float, strike: float, ts: float) -> Optional[float]:
    """Extracts Implied Volatility using bisection search."""
    lo, hi = 80.0, 250.0
    intrinsic = max(spot - strike, 0.0)
    if market_price <= intrinsic + 0.5:
        return None
    if call_fair_with_vol(spot, strike, ts, hi) < market_price: return hi
    if call_fair_with_vol(spot, strike, ts, lo) > market_price: return lo
    for _ in range(35):
        mid = (lo + hi) / 2.0
        if call_fair_with_vol(spot, strike, ts, mid) < market_price:
            lo = mid
        else:
            hi = mid
        if hi - lo < 0.1: break
    return (lo + hi) / 2.0

# ============================================================================
# TRADER CLASS
# ============================================================================
class Trader:
    """
    Round 4 Final Ship Strategy
    - Custom Black-Scholes Pricing with OU Terminal Means
    - Real-Time Implied Volatility Regime Detection
    - Online EWMA OLS for mean-reversion speed (kappa) estimation
    - ID-based Flow Alpha
    - Delta Hedging
    """
    
    def best_mid(self, d: Optional[OrderDepth]) -> Optional[float]:
        if d is None or not d.buy_orders or not d.sell_orders:
            return None
        return (max(d.buy_orders) + min(d.sell_orders)) / 2.0

    def signed_flow(self, trades: List[Trade], buyer_id: str, seller_id: str) -> float:
        signal = 0.0
        for t in trades:
            q = abs(t.quantity)
            if t.buyer == buyer_id: signal += q
            if t.seller == seller_id: signal -= q
        return signal

    def delta_exposure(self, state: TradingState, spot: float, vol: float) -> float:
        e = float(state.position.get(UNDERLYING, 0))
        for p, k in OPTION_STRIKES.items():
            delta = call_delta_with_vol(spot, k, state.timestamp, vol)
            e += state.position.get(p, 0) * delta
        return e

    def update_iv_state(self, state: TradingState, ss: Dict, spot: float) -> tuple[Dict, float]:
        """Calculates trailing IV percentile to lock in regimes and prevent whipsaw."""
        if ss.get("vol_locked", False):
            return ss, ss["vol"]
        if spot is None:
            return ss, OPTION_VOL_DEFAULT
            
        depth = state.order_depths.get(IV_SOURCE)
        opt_mid = self.best_mid(depth)
        if opt_mid is None:
            return ss, OPTION_VOL_DEFAULT
            
        iv = implied_vol_bisect(opt_mid, spot, IV_STRIKE, state.timestamp)
        if iv is None:
            return ss, OPTION_VOL_DEFAULT
            
        samples = ss.get("iv_samples", [])
        samples.append(iv)
        ss["iv_samples"] = samples
        
        if len(samples) >= 50:
            sorted_s = sorted(samples)
            p5 = sorted_s[2]  # 5th percentile
            median = sorted_s[25]
            if p5 > 160:
                locked = max(130.0, min(170.0, median))
                ss["vol"] = locked
                ss["vol_locked"] = True
                ss["iv_samples"] = []
                return ss, locked
            else:
                ss["vol_locked"] = False
                ss["iv_samples"] = []
                return ss, OPTION_VOL_DEFAULT
        return ss, OPTION_VOL_DEFAULT

    def trade_ou(self, p: str, d: OrderDepth, pos: int, mean: float, edge: float, 
                 ts: float, kappa: float, alpha_shift: float = 0.0) -> List[Order]:
        """Trades an Ornstein-Uhlenbeck asset using its expected terminal mean."""
        spot = self.best_mid(d)
        if spot is None: return []
        
        fair = ou_terminal_mean(spot, mean, kappa, ts) + alpha_shift
        lim = POSITION_LIMITS[p]
        orders = []
        
        # Taker logic
        if lim + pos > 0:
            for pr in sorted(d.buy_orders, reverse=True):
                if pr >= fair + edge:
                    orders.append(Order(p, pr, -min(d.buy_orders[pr], lim + pos)))
        if lim - pos > 0:
            for pr in sorted(d.sell_orders):
                if pr <= fair - edge:
                    orders.append(Order(p, pr, min(-d.sell_orders[pr], lim - pos)))
                    
        return orders

    def run(self, state: TradingState) -> tuple[Dict[str, List[Order]], int, str]:
        ss = json.loads(state.traderData) if state.traderData else {}
        result = {}
        
        vvf_depth = state.order_depths.get(UNDERLYING)
        vvf_spot = self.best_mid(vvf_depth)
        ss, cur_vol = self.update_iv_state(state, ss, vvf_spot)

        # Trade Underlying
        if UNDERLYING in state.order_depths and vvf_spot is not None:
            # Shift fair value by delta exposure to naturally hedge
            fs = -DELTA_HEDGE_BETA * self.delta_exposure(state, vvf_spot, cur_vol)
            position = state.position.get(UNDERLYING, 0)
            orders = self.trade_ou(UNDERLYING, state.order_depths[UNDERLYING], position, 
                                   UNDERLYING_MU, UNDERLYING_EDGE, state.timestamp, 19.37, fs)
            if orders: result[UNDERLYING] = orders

        # Trade Options
        if vvf_spot is not None:
            for product in OPTION_STRIKES:
                depth = state.order_depths.get(product)
                if not depth: continue
                
                # Flow Alpha
                id_alpha = 0.0
                if product == "VEV_5500":
                    trades = state.market_trades.get("VEV_5500", [])
                    id_alpha = 0.05 * self.signed_flow(trades, "Mark 22", "Mark 01")
                    
                position = state.position.get(product, 0)
                fair = call_fair_with_vol(vvf_spot, OPTION_STRIKES[product], state.timestamp, cur_vol) + id_alpha
                
                orders = []
                lim = POSITION_LIMITS[product]
                if lim + position > 0:
                    for pr in sorted(depth.buy_orders, reverse=True):
                        if pr >= fair + OPTION_EDGE:
                            orders.append(Order(product, pr, -min(depth.buy_orders[pr], lim + position)))
                if lim - position > 0:
                    for pr in sorted(depth.sell_orders):
                        if pr <= fair - OPTION_EDGE:
                            orders.append(Order(product, pr, min(-depth.sell_orders[pr], lim - position)))
                if orders: result[product] = orders

        return result, 0, json.dumps(ss)
