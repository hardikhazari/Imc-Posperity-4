import math
import json
from datamodel import Order, OrderDepth, TradingState
from typing import Dict, List, Tuple, Optional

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
for strike in [*OPTION_STRIKES.keys(), "VEV_6000", "VEV_6500"]:
    POSITION_LIMITS[strike] = 300

FINAL_TIMESTAMP = 1_000_000.0
UNDERLYING_MU = 5250.0
HYDROGEL_MU = 10000.0
UNDERLYING_KAPPA = 12.0
OPTION_KAPPA = 12.0

# Base Quoting Edges
UNDERLYING_EDGE = 12.0
HYDROGEL_EDGE = 12.0
OPTION_EDGE = 9.5
HIGH_GAMMA_EDGE = 1.0
PASSIVE_OPTION_EDGE = 1.0
PASSIVE_VFE_BID_EDGE = 10
PASSIVE_VFE_ASK_EDGE = 5
PASSIVE_HGP_BID_EDGE = 1
PASSIVE_HGP_ASK_EDGE = 12
PASSIVE_SIZE = 10

OPTION_POSITION_PENALTY = 1.0
DELTA_HEDGE_BETA = 0.02
HIGH_GAMMA_OPTIONS = {"VEV_5300", "VEV_5400", "VEV_5500"}

# Informed Flow Suppression
M67_BUYER = "Mark 67"
M49_SELLER = "Mark 49"
SIGNAL_WINDOW = 2000

# IV Regime Detection (V9)
IV_SOURCE = "VEV_5300"
IV_STRIKE = 5300
SPOT_NEAR_MEAN_THRESHOLD = 10.0
N_SAMPLES_TO_LOCK = 50
VOL_FLOOR, VOL_CAP = 130.0, 170.0
OVERRIDE_THRESHOLD = 162.0
OPTION_VOL_DEFAULT = 130.0

# Deep ITM Module (V10)
ITM_STRIKES = (4000, 4500)
ITM_STRUCTURAL_FV = {k: UNDERLYING_MU - k for k in ITM_STRIKES}
ITM_TAKE_EDGE = 1
ITM_INV_SCALE = 19
ITM_PASSIVE_CAP = 150
ITM_PASSIVE_CLIP = 50
ITM_DELTA_WEIGHT = 0.5

# Hydrogel Micro-Take (V11)
MICRO_HGP_BUY_EDGE = 4
MICRO_HGP_SELL_EDGE = None

# Mark 22 Vulnerability Alpha (V53)
MARK22_VULNERABLE_STRIKES = {"VEV_5200", "VEV_5500"}
OPTION_BUY_EDGE_REDUCTION = 1.5
OPTION_BUY_EDGE_FLOOR = 0.5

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
    """Projects the expected price at expiry for a mean-reverting asset."""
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
        if call_fair_with_vol(spot, strike, ts, mid) < market_price: lo = mid
        else: hi = mid
        if hi - lo < 0.1: break
    return (lo + hi) / 2.0

# ============================================================================
# TRADER CLASS
# ============================================================================
class Trader:
    """
    Round 4 Advanced Options Trader
    Features:
    - V9: Conditional IV Regime Detection
    - V10: Deep ITM Modules with Structural Fairness
    - V11: Hydrogel Asymmetric Micro-Take
    - V53: Mark 22 Informed Flow Alpha
    """
    
    def best_mid(self, d: OrderDepth) -> Optional[float]:
        if d is None or not d.buy_orders or not d.sell_orders: return None
        return (max(d.buy_orders) + min(d.sell_orders)) / 2.0

    def sell_available(self, p: str, d: OrderDepth, min_price: float, capacity: int) -> Optional[Order]:
        """Aggregate-sell against bids >= min_price."""
        qty, order_price = 0, None
        for pr in sorted(d.buy_orders, reverse=True):
            if pr < min_price or qty >= capacity: break
            taken = min(d.buy_orders[pr], capacity - qty)
            if taken > 0:
                qty += taken
                order_price = pr
        return Order(p, int(order_price), -int(qty)) if qty > 0 else None

    def buy_available(self, p: str, d: OrderDepth, max_price: float, capacity: int) -> Optional[Order]:
        """Aggregate-buy against asks <= max_price."""
        qty, order_price = 0, None
        for pr in sorted(d.sell_orders):
            if pr > max_price or qty >= capacity: break
            taken = min(-d.sell_orders[pr], capacity - qty)
            if taken > 0:
                qty += taken
                order_price = pr
        return Order(p, int(order_price), int(qty)) if qty > 0 else None

    def add_passive_quotes_split(self, p: str, d: OrderDepth, fair: float, pos: int, lim: int, 
                                 bid_edge: float, ask_edge: float, orders: List[Order], suppress_sell=False) -> int:
        if not d.buy_orders or not d.sell_orders: return pos
        best_bid, best_ask = max(d.buy_orders), min(d.sell_orders)
        
        quote_bid = best_bid + 1
        if quote_bid < best_ask and quote_bid <= fair - bid_edge:
            qty = min(PASSIVE_SIZE, max(0, lim - pos))
            if qty > 0:
                orders.append(Order(p, int(quote_bid), int(qty)))
                pos += qty
                
        if not suppress_sell:
            quote_ask = best_ask - 1
            if quote_ask > best_bid and quote_ask >= fair + ask_edge:
                qty = min(PASSIVE_SIZE, max(0, lim + pos))
                if qty > 0:
                    orders.append(Order(p, int(quote_ask), -int(qty)))
                    pos -= qty
        return pos

    def delta_exposure(self, state: TradingState, spot: float, vol: float) -> float:
        """Calculates total portfolio delta to the underlying asset."""
        exposure = float(state.position.get(UNDERLYING, 0))
        for p, strike in OPTION_STRIKES.items():
            delta = call_delta_with_vol(spot, strike, state.timestamp, vol)
            weight = ITM_DELTA_WEIGHT if strike in ITM_STRIKES else 1.0
            exposure += weight * state.position.get(p, 0) * delta
        return exposure

    def trade_ou_split(self, p: str, d: OrderDepth, pos: int, mean: float, edge: float, 
                       bid_pe: float, ask_pe: float, ts: float, fs: float = 0.0,
                       suppress_sell: bool = False, take_buy_edge: float = None, take_sell_edge: float = None) -> List[Order]:
        """Trades a mean-reverting OU process with optional asymmetric taker edges."""
        spot = self.best_mid(d)
        if spot is None: return []
        
        fair = ou_terminal_mean(spot, mean, UNDERLYING_KAPPA, ts) + fs
        sell_edge = take_sell_edge if take_sell_edge is not None else edge
        buy_edge = take_buy_edge if take_buy_edge is not None else edge
        orders = []
        limit = POSITION_LIMITS[p]

        if not suppress_sell and (limit + pos) > 0:
            order = self.sell_available(p, d, fair + sell_edge, limit + pos)
            if order:
                orders.append(order)
                pos += order.quantity

        if (limit - pos) > 0:
            order = self.buy_available(p, d, fair - buy_edge, limit - pos)
            if order:
                orders.append(order)
                pos += order.quantity

        self.add_passive_quotes_split(p, d, fair, pos, limit, bid_pe, ask_pe, orders, suppress_sell=suppress_sell)
        return orders

    def trade_option(self, p: str, d: OrderDepth, pos: int, spot: float, ts: float, vol: float) -> List[Order]:
        limit = POSITION_LIMITS[p]
        fair = call_fair_with_vol(spot, OPTION_STRIKES[p], ts, vol) - (OPTION_POSITION_PENALTY * pos / limit)
        sell_edge = HIGH_GAMMA_EDGE if p in HIGH_GAMMA_OPTIONS else OPTION_EDGE
        
        # V53: Asymmetric buy edge on vulnerable strikes pushed by Mark 22
        if p in MARK22_VULNERABLE_STRIKES:
            buy_edge = max(OPTION_BUY_EDGE_FLOOR, sell_edge - OPTION_BUY_EDGE_REDUCTION)
        else:
            buy_edge = sell_edge
            
        orders = []
        if spot >= UNDERLYING_MU and (limit + pos) > 0:
            order = self.sell_available(p, d, fair + sell_edge, limit + pos)
            if order:
                orders.append(order)
                pos += order.quantity
                
        if (limit - pos) > 0:
            order = self.buy_available(p, d, fair - buy_edge, limit - pos)
            if order:
                orders.append(order)
                pos += order.quantity
                
        self.add_passive_quotes_split(p, d, fair, pos, limit, PASSIVE_OPTION_EDGE, PASSIVE_OPTION_EDGE, orders)
        return orders

    def trade_itm_option(self, sym: str, depth: OrderDepth, pos: int, strike: int) -> List[Order]:
        """Specialized Deep-ITM Logic (V10). Uses pure structural fair value instead of Black Scholes."""
        if not depth.buy_orders or not depth.sell_orders: return []
        
        fair = ITM_STRUCTURAL_FV[strike]
        limit = POSITION_LIMITS[sym]
        inv_offset = int(abs(pos) / limit * ITM_INV_SCALE)

        if pos < 0:
            buy_thresh, sell_thresh = fair - ITM_TAKE_EDGE - inv_offset, fair + ITM_TAKE_EDGE
        elif pos > 0:
            buy_thresh, sell_thresh = fair - ITM_TAKE_EDGE, fair + ITM_TAKE_EDGE + inv_offset
        else:
            buy_thresh, sell_thresh = fair - ITM_TAKE_EDGE, fair + ITM_TAKE_EDGE

        orders = []
        if (limit + pos) > 0 and max(depth.buy_orders) >= sell_thresh:
            order = self.sell_available(sym, depth, sell_thresh, limit + pos)
            if order:
                orders.append(order)
                pos += order.quantity

        if (limit - pos) > 0 and min(depth.sell_orders) <= buy_thresh:
            order = self.buy_available(sym, depth, buy_thresh, limit - pos)
            if order:
                orders.append(order)
                pos += order.quantity

        if abs(pos) < ITM_PASSIVE_CAP:
            best_bid, best_ask = max(depth.buy_orders), min(depth.sell_orders)
            edge = max(1, (best_ask - best_bid) // 2)
            quote_bid, quote_ask = int(round(fair - edge)), int(round(fair + edge))
            
            if quote_bid <= best_bid: quote_bid = best_bid + 1
            if quote_ask >= best_ask: quote_ask = best_ask - 1
            
            if quote_bid < best_ask and (limit - pos) > 0:
                orders.append(Order(sym, quote_bid, min(ITM_PASSIVE_CLIP, max(0, limit - pos))))
            if quote_ask > best_bid and (limit + pos) > 0:
                orders.append(Order(sym, quote_ask, -min(ITM_PASSIVE_CLIP, max(0, limit + pos))))

        return orders

    def run(self, state: TradingState) -> Tuple[Dict[str, List[Order]], int, str]:
        ss = json.loads(state.traderData) if state.traderData else {}
        result = {}

        # Informed Flow Tracker
        last_ts = ss.get("last_signal_ts", -10**9)
        for t in state.market_trades.get(UNDERLYING, []):
            if (t.buyer == M67_BUYER or t.seller == M49_SELLER) and t.timestamp > last_ts:
                last_ts = t.timestamp
        ss["last_signal_ts"] = last_ts
        signal_active = (state.timestamp - last_ts) <= SIGNAL_WINDOW and last_ts >= 0

        # IV Regime Tracker
        vvf_spot = self.best_mid(state.order_depths.get(UNDERLYING))
        cur_vol = OPTION_VOL_DEFAULT
        
        if not ss.get("vol_locked", False) and vvf_spot and abs(vvf_spot - UNDERLYING_MU) < SPOT_NEAR_MEAN_THRESHOLD:
            opt_mid = self.best_mid(state.order_depths.get(IV_SOURCE))
            if opt_mid:
                iv = implied_vol_bisect(opt_mid, vvf_spot, IV_STRIKE, state.timestamp)
                if iv:
                    samples = ss.get("iv_samples", []) + [iv]
                    ss["iv_samples"] = samples
                    if len(samples) >= N_SAMPLES_TO_LOCK:
                        median_vol = sorted(samples)[len(samples) // 2]
                        if median_vol >= OVERRIDE_THRESHOLD:
                            cur_vol = max(VOL_FLOOR, min(VOL_CAP, median_vol))
                            ss["vol"] = cur_vol
                            ss["vol_locked"] = True
                        ss["iv_samples"] = []
        elif ss.get("vol_locked", False):
            cur_vol = ss["vol"]

        # 1. Trade Underlying
        if UNDERLYING in state.order_depths and vvf_spot:
            fs = -DELTA_HEDGE_BETA * self.delta_exposure(state, vvf_spot, cur_vol)
            orders = self.trade_ou_split(
                UNDERLYING, state.order_depths[UNDERLYING], state.position.get(UNDERLYING, 0),
                UNDERLYING_MU, UNDERLYING_EDGE, PASSIVE_VFE_BID_EDGE, PASSIVE_VFE_ASK_EDGE,
                state.timestamp, fs, suppress_sell=signal_active
            )
            if orders: result[UNDERLYING] = orders

        # 2. Trade Hydrogel (V11)
        if HYDROGEL in state.order_depths:
            orders = self.trade_ou_split(
                HYDROGEL, state.order_depths[HYDROGEL], state.position.get(HYDROGEL, 0),
                HYDROGEL_MU, HYDROGEL_EDGE, PASSIVE_HGP_BID_EDGE, PASSIVE_HGP_ASK_EDGE,
                state.timestamp, take_buy_edge=MICRO_HGP_BUY_EDGE, take_sell_edge=MICRO_HGP_SELL_EDGE
            )
            if orders: result[HYDROGEL] = orders

        # 3. Trade Standard Options
        if vvf_spot:
            for product in OPTION_STRIKES:
                if product not in state.order_depths: continue
                orders = self.trade_option(product, state.order_depths[product], state.position.get(product, 0), vvf_spot, state.timestamp, cur_vol)
                if orders: result[product] = orders

        # 4. Deep ITM Module Override (V10)
        for strike in ITM_STRIKES:
            sym = f"VEV_{strike}"
            result.pop(sym, None)
            if sym in state.order_depths:
                orders = self.trade_itm_option(sym, state.order_depths[sym], state.position.get(sym, 0), strike)
                if orders: result[sym] = orders

        return result, 0, json.dumps(ss)
