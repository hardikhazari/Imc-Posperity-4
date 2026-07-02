import json
import math
from statistics import NormalDist
from typing import Dict, List, Tuple
from datamodel import Order, OrderDepth, TradingState

# Mathematical distribution helper for Black-Scholes pricing
STANDARD_NORMAL = NormalDist()

def calculate_black_scholes_call(spot_price: float, strike_price: float, time_to_expiry: float, implied_volatility: float) -> float:
    """Calculates the theoretical fair value of a Call Option using Black-Scholes."""
    if time_to_expiry <= 0 or implied_volatility <= 0 or spot_price <= 0:
        return max(spot_price - strike_price, 0.0)
    try:
        d1 = (math.log(spot_price / strike_price) + 0.5 * implied_volatility * implied_volatility * time_to_expiry) / (implied_volatility * math.sqrt(time_to_expiry))
        d2 = d1 - implied_volatility * math.sqrt(time_to_expiry)
        return spot_price * STANDARD_NORMAL.cdf(d1) - strike_price * STANDARD_NORMAL.cdf(d2)
    except Exception:
        return max(spot_price - strike_price, 0.0)

def extract_implied_volatility(market_price: float, spot_price: float, strike_price: float, time_to_expiry: float) -> float:
    """Uses a bisection search to find the Implied Volatility that matches the market price."""
    intrinsic_value = max(spot_price - strike_price, 0)
    if market_price <= intrinsic_value + 1e-4 or market_price >= spot_price - 1e-4 or time_to_expiry <= 0:
        return None
    
    low, high = 1e-4, 3.0
    for _ in range(50):
        mid = 0.5 * (low + high)
        if calculate_black_scholes_call(spot_price, strike_price, time_to_expiry, mid) - market_price > 0:
            high = mid
        else:
            low = mid
    return 0.5 * (low + high)

# =====================================================================
# ROUND 3 HYBRID TRADER
# =====================================================================
class Trader:
    """
    Round 3 Hybrid Strategy combining:
    1. Base Market Making for HGP (Wall-Mid) and VFE (Volume-Weighted Mid).
    2. Aggressive Taker Strategy for ITM Options (EMA-based).
    3. Volatility Smile Curve Fitting for OTM Options.
    4. Trend-Fade Overlay for HGP using MACD-style EMA divergence.
    """
    
    def __init__(self):
        self.state_data = {}
        
        # Strategy Parameters
        self.ITM_OPTION_STRIKES = [4000, 4500, 5000, 5100, 5200, 5300]
        self.OTM_OPTION_STRIKES = [5400, 5500]
        self.SMILE_FIT_STRIKES = [5000, 5100, 5200, 5300, 5400, 5500]
        
        self.POSITION_LIMITS = {'HYDROGEL_PACK': 200, 'VELVETFRUIT_EXTRACT': 200}
        for strike in [4000, 4500, 5000, 5100, 5200, 5300, 5400, 5500, 6000, 6500]:
            self.POSITION_LIMITS[f'VEV_{strike}'] = 300
            
        self.OPTION_EMA_ALPHA = 0.0003
        self.OPTION_TAKE_EDGE = 14.0
        self.OPTION_TAKE_SIZE = 30
        self.OPTION_INV_SKEW = 0.005

    def get_best_prices(self, depth: OrderDepth) -> Tuple[float, float]:
        best_bid = max(depth.buy_orders.keys()) if depth.buy_orders else None
        best_ask = min(depth.sell_orders.keys()) if depth.sell_orders else None
        return best_bid, best_ask

    def get_wall_midprice(self, depth: OrderDepth) -> float:
        """Calculates a stable midprice using the deepest liquidity walls."""
        bids = sorted(depth.buy_orders.keys()) if depth.buy_orders else []
        asks = sorted(depth.sell_orders.keys()) if depth.sell_orders else []
        if not bids or not asks:
            return None
        return (bids[0] + asks[-1]) / 2.0

    def get_volume_adjusted_midprice(self, depth: OrderDepth) -> float:
        """Calculates a volume-weighted microprice to lean away from large orders."""
        best_bid, best_ask = self.get_best_prices(depth)
        if best_bid is None or best_ask is None:
            return None
        bid_vol = depth.buy_orders[best_bid]
        ask_vol = abs(depth.sell_orders[best_ask])
        if bid_vol + ask_vol == 0:
            return (best_bid + best_ask) / 2.0
        return (best_bid * ask_vol + best_ask * bid_vol) / (bid_vol + ask_vol)

    def solve_3x3_system(self, matrix_A: List[List[float]], vector_B: List[float]) -> List[float]:
        """Gaussian elimination solver used for fitting the quadratic volatility smile."""
        M = [row[:] + [vector_B[i]] for i, row in enumerate(matrix_A)]
        for i in range(3):
            max_row = max(range(i, 3), key=lambda r: abs(M[r][i]))
            M[i], M[max_row] = M[max_row], M[i]
            pivot = M[i][i]
            if abs(pivot) < 1e-12:
                raise ValueError("Singular matrix")
            for r in range(i + 1, 3):
                factor = M[r][i] / pivot
                for c in range(i, 4):
                    M[r][c] -= factor * M[i][c]
        x = [0] * 3
        for i in range(2, -1, -1):
            x[i] = (M[i][3] - sum(M[i][c] * x[c] for c in range(i + 1, 3))) / M[i][i]
        return x

    def execute_base_market_making(self, symbol: str, depth: OrderDepth, position: int, state_key: str,
                                   alpha: float = 0.2, take_width: int = 1, clear_width: int = 2, 
                                   max_size: int = 50, use_wall: bool = False) -> List[Order]:
        """Core market making algorithm consisting of Take, Clear, and Make phases."""
        orders = []
        limit = self.POSITION_LIMITS[symbol]
        
        # Calculate theoretical fair value
        valuation = self.get_wall_midprice(depth) if use_wall else self.get_volume_adjusted_midprice(depth)
        if valuation is None: return orders

        prev_fv = self.state_data.get(state_key)
        fair_value = valuation if prev_fv is None else prev_fv + alpha * (valuation - prev_fv)
        self.state_data[state_key] = fair_value

        best_bid, best_ask = self.get_best_prices(depth)
        buy_capacity = limit - position
        sell_capacity = limit + position

        # PHASE 1: TAKE LIQUIDITY
        for price in sorted(depth.sell_orders.keys()):
            if price <= fair_value - take_width and buy_capacity > 0:
                vol = min(-depth.sell_orders[price], buy_capacity)
                if vol > 0:
                    orders.append(Order(symbol, price, vol))
                    buy_capacity -= vol
                    
        for price in sorted(depth.buy_orders.keys(), reverse=True):
            if price >= fair_value + take_width and sell_capacity > 0:
                vol = min(depth.buy_orders[price], sell_capacity)
                if vol > 0:
                    orders.append(Order(symbol, price, -vol))
                    sell_capacity -= vol

        # PHASE 2: CLEAR INVENTORY
        projected_position = position + sum(o.quantity for o in orders)
        if projected_position > 0:
            clear_price = int(round(fair_value + clear_width))
            if clear_price in depth.buy_orders and sell_capacity > 0:
                vol2 = min(depth.buy_orders[clear_price], projected_position, sell_capacity)
                if vol2 > 0:
                    orders.append(Order(symbol, clear_price, -vol2))
                    sell_capacity -= vol2
        elif projected_position < 0:
            clear_price = int(round(fair_value - clear_width))
            if clear_price in depth.sell_orders and buy_capacity > 0:
                vol2 = min(-depth.sell_orders[clear_price], -projected_position, buy_capacity)
                if vol2 > 0:
                    orders.append(Order(symbol, clear_price, vol2))
                    buy_capacity -= vol2

        # PHASE 3: MAKE LIQUIDITY (PASSIVE QUOTING)
        if best_bid is not None and best_ask is not None:
            spread = best_ask - best_bid
            edge = max(1, spread // 2)
            quote_bid = int(round(fair_value - edge))
            quote_ask = int(round(fair_value + edge))
            
            # Pennying logic
            if quote_bid <= best_bid: quote_bid = best_bid + 1
            if quote_ask >= best_ask: quote_ask = best_ask - 1
            
            if quote_bid < quote_ask:
                if buy_capacity > 0: orders.append(Order(symbol, quote_bid, min(max_size, buy_capacity)))
                if sell_capacity > 0: orders.append(Order(symbol, quote_ask, -min(max_size, sell_capacity)))
                
        return orders

    def execute_itm_options_taker(self, symbol: str, depth: OrderDepth, position: int, active_orders: Dict[str, List[Order]]):
        """Aggressively takes liquidity on ITM options using a slow EMA fair value."""
        best_bid, best_ask = self.get_best_prices(depth)
        if best_bid is None or best_ask is None: return

        mid_price = (best_bid + best_ask) / 2
        spread = best_ask - best_bid

        state_key = f'opt_ema_{symbol}'
        prev_ema = self.state_data.get(state_key)
        raw_fair_value = mid_price if prev_ema is None else prev_ema
        
        # Apply inventory skew
        adjusted_fair_value = raw_fair_value - self.OPTION_INV_SKEW * position
        dynamic_take_edge = max(self.OPTION_TAKE_EDGE, spread * 1.5)

        limit = self.POSITION_LIMITS[symbol]
        buy_capacity = limit - position
        sell_capacity = limit + position

        if best_ask <= adjusted_fair_value - dynamic_take_edge:
            qty = min(self.OPTION_TAKE_SIZE, -depth.sell_orders[best_ask], buy_capacity)
            if qty > 0: active_orders.setdefault(symbol, []).append(Order(symbol, best_ask, qty))
            
        elif best_bid >= adjusted_fair_value + dynamic_take_edge:
            qty = min(self.OPTION_TAKE_SIZE, depth.buy_orders[best_bid], sell_capacity)
            if qty > 0: active_orders.setdefault(symbol, []).append(Order(symbol, best_bid, -qty))

        # Update Exponential Moving Average
        self.state_data[state_key] = raw_fair_value + self.OPTION_EMA_ALPHA * (mid_price - raw_fair_value)

    def execute_otm_smile_sleeve(self, state: TradingState, active_orders: Dict[str, List[Order]]):
        """Fits a quadratic volatility smile across options chain to price OTM options."""
        time_to_expiry = max(0.01, 5 - state.timestamp / 1_000_000)
        
        if 'VELVETFRUIT_EXTRACT' not in state.order_depths: return
        underlying_bid, underlying_ask = self.get_best_prices(state.order_depths['VELVETFRUIT_EXTRACT'])
        if underlying_bid is None or underlying_ask is None: return
        spot_price = (underlying_bid + underlying_ask) / 2

        # Step 1: Extract implied volatilities across the chain
        implied_vols = {}
        for strike in self.SMILE_FIT_STRIKES:
            symbol = f'VEV_{strike}'
            if symbol not in state.order_depths: continue
            
            best_bid, best_ask = self.get_best_prices(state.order_depths[symbol])
            if best_bid is None or best_ask is None: continue
            
            option_mid = (best_bid + best_ask) / 2
            iv = extract_implied_volatility(option_mid, spot_price, strike, time_to_expiry)
            if iv is None: continue
            
            moneyness = math.log(strike / spot_price) / math.sqrt(time_to_expiry)
            implied_vols[strike] = (moneyness, iv, option_mid)
            
        if len(implied_vols) < 4: return

        # Step 2: Fit quadratic curve (y = ax^2 + bx + c) using Least Squares
        m_vals = [x[0] for x in implied_vols.values()]
        v_vals = [x[1] for x in implied_vols.values()]
        n = len(m_vals)
        
        sum_m, sum_m2, sum_m3, sum_m4 = sum(m_vals), sum(m**2 for m in m_vals), sum(m**3 for m in m_vals), sum(m**4 for m in m_vals)
        sum_v = sum(v_vals)
        sum_mv = sum(m * v for m, v in zip(m_vals, v_vals))
        sum_m2v = sum(m * m * v for m, v in zip(m_vals, v_vals))
        
        try:
            a_coef, b_coef, c_coef = self.solve_3x3_system(
                [[sum_m4, sum_m3, sum_m2], [sum_m3, sum_m2, sum_m], [sum_m2, sum_m, n]],
                [sum_m2v, sum_mv, sum_v]
            )
        except Exception:
            return

        # Step 3: Price OTM strikes and market make based on fitted volatility
        WARMUP_TICKS = 200
        EMA_ALPHA = 2.0 / (300 + 1)

        for strike in self.OTM_OPTION_STRIKES:
            if strike not in implied_vols: continue
            symbol = f'VEV_{strike}'
            moneyness, iv, option_mid = implied_vols[strike]
            
            fitted_iv = a_coef * moneyness**2 + b_coef * moneyness + c_coef
            theo_call = calculate_black_scholes_call(spot_price, strike, time_to_expiry, fitted_iv)
            pricing_error = option_mid - theo_call

            # Track systematic bias and variance
            bias_key, var_key, count_key = f'bias_{strike}', f'var_{strike}', f'cnt_{strike}'
            
            prev_bias = self.state_data.get(bias_key, 0.0)
            current_bias = prev_bias + EMA_ALPHA * (pricing_error - prev_bias)
            self.state_data[bias_key] = current_bias
            
            deviation = pricing_error - current_bias
            prev_var = self.state_data.get(var_key, 1.0)
            current_var = prev_var + EMA_ALPHA * (deviation**2 - prev_var)
            self.state_data[var_key] = current_var
            
            ticks_observed = self.state_data.get(count_key, 0) + 1
            self.state_data[count_key] = ticks_observed
            
            if ticks_observed < WARMUP_TICKS: continue

            # Execution
            adjusted_fair_value = theo_call + current_bias
            std_dev = math.sqrt(max(current_var, 1e-6))
            
            depth = state.order_depths[symbol]
            best_bid, best_ask = self.get_best_prices(depth)
            if best_bid is None or best_ask is None: continue
            
            position = state.position.get(symbol, 0)
            limit = self.POSITION_LIMITS[symbol]

            # Passive Quoting
            edge = max(1, int(round(std_dev * 1.5)))
            quote_bid, quote_ask = int(round(adjusted_fair_value - edge)), int(round(adjusted_fair_value + edge))
            
            if quote_bid > best_bid: quote_bid = best_bid + 1 if best_bid + 1 < quote_ask else best_bid
            if quote_ask < best_ask: quote_ask = best_ask - 1 if best_ask - 1 > quote_bid else best_ask
            if quote_bid >= adjusted_fair_value: quote_bid = int(math.floor(adjusted_fair_value - 1))
            if quote_ask <= adjusted_fair_value: quote_ask = int(math.ceil(adjusted_fair_value + 1))

            buy_capacity, sell_capacity = limit - position, limit + position
            if quote_bid < quote_ask and quote_bid > 0:
                if buy_capacity > 0: active_orders.setdefault(symbol, []).append(Order(symbol, quote_bid, min(10, buy_capacity)))
                if sell_capacity > 0: active_orders.setdefault(symbol, []).append(Order(symbol, quote_ask, -min(10, sell_capacity)))

            # Aggressive Taking on 3.5 Sigma deviations
            z_score = (option_mid - adjusted_fair_value) / std_dev
            if abs(z_score) > 3.5:
                if z_score > 0 and sell_capacity > 0:
                    qty = min(5, sell_capacity, depth.buy_orders.get(best_bid, 0))
                    if qty > 0: active_orders.setdefault(symbol, []).append(Order(symbol, best_bid, -qty))
                elif z_score < 0 and buy_capacity > 0:
                    qty = min(5, buy_capacity, -depth.sell_orders.get(best_ask, 0))
                    if qty > 0: active_orders.setdefault(symbol, []).append(Order(symbol, best_ask, qty))

    def execute_hgp_fade_overlay(self, state: TradingState, active_orders: Dict[str, List[Order]]):
        """Fades MACD-style fast/slow EMA divergence on HYDROGEL_PACK."""
        symbol = 'HYDROGEL_PACK'
        if symbol not in state.order_depths: return
        
        depth = state.order_depths[symbol]
        best_bid, best_ask = self.get_best_prices(depth)
        if best_bid is None or best_ask is None: return
        mid_price = (best_bid + best_ask) / 2

        # Slow EMA (500 periods)
        prev_slow = self.state_data.get('hgp_slow_ema')
        slow_alpha = 2.0 / (500 + 1)
        slow_ema = mid_price if prev_slow is None else prev_slow + slow_alpha * (mid_price - prev_slow)
        self.state_data['hgp_slow_ema'] = slow_ema

        # Fast EMA (50 periods)
        prev_fast = self.state_data.get('hgp_fast_ema')
        fast_alpha = 2.0 / (50 + 1)
        fast_ema = mid_price if prev_fast is None else prev_fast + fast_alpha * (mid_price - prev_fast)
        self.state_data['hgp_fast_ema'] = fast_ema

        ticks = self.state_data.get('hgp_macd_ticks', 0) + 1
        self.state_data['hgp_macd_ticks'] = ticks
        if ticks < 500: return

        divergence = fast_ema - slow_ema
        DIVERGENCE_THRESHOLD = 15
        
        if abs(divergence) < DIVERGENCE_THRESHOLD: return

        position = state.position.get(symbol, 0)
        limit = self.POSITION_LIMITS[symbol]
        FADE_TARGET_SIZE = 150

        if divergence > DIVERGENCE_THRESHOLD:  # Price extended up -> Fade Short
            if position > -FADE_TARGET_SIZE:
                qty_needed = position - (-FADE_TARGET_SIZE)
                sell_capacity = limit + position
                qty_to_trade = min(qty_needed, sell_capacity, depth.buy_orders.get(best_bid, 0))
                if qty_to_trade > 0: active_orders.setdefault(symbol, []).append(Order(symbol, best_bid, -qty_to_trade))
                
        elif divergence < -DIVERGENCE_THRESHOLD:  # Price extended down -> Fade Long
            if position < FADE_TARGET_SIZE:
                qty_needed = FADE_TARGET_SIZE - position
                buy_capacity = limit - position
                qty_to_trade = min(qty_needed, buy_capacity, -depth.sell_orders.get(best_ask, 0))
                if qty_to_trade > 0: active_orders.setdefault(symbol, []).append(Order(symbol, best_ask, qty_to_trade))

    def run(self, state: TradingState):
        if state.traderData:
            try: self.state_data = json.loads(state.traderData)
            except Exception: self.state_data = {}
        else:
            self.state_data = {}

        result = {}

        # 1. Base Market Making for HGP
        if 'HYDROGEL_PACK' in state.order_depths:
            pos = state.position.get('HYDROGEL_PACK', 0)
            result['HYDROGEL_PACK'] = self.execute_base_market_making(
                'HYDROGEL_PACK', state.order_depths['HYDROGEL_PACK'], pos, 
                state_key='hgp_base_fv', max_size=50, take_width=2, use_wall=True
            )

        # 2. Base Market Making for VFE
        if 'VELVETFRUIT_EXTRACT' in state.order_depths:
            pos = state.position.get('VELVETFRUIT_EXTRACT', 0)
            result['VELVETFRUIT_EXTRACT'] = self.execute_base_market_making(
                'VELVETFRUIT_EXTRACT', state.order_depths['VELVETFRUIT_EXTRACT'], pos, 
                state_key='vfe_base_fv', max_size=50
            )

        # 3. ITM Options Taker Logic
        for strike in self.ITM_OPTION_STRIKES:
            symbol = f'VEV_{strike}'
            if symbol in state.order_depths:
                self.execute_itm_options_taker(symbol, state.order_depths[symbol], state.position.get(symbol, 0), result)

        # 4. OTM Options Volatility Smile
        self.execute_otm_smile_sleeve(state, result)

        # 5. Trend Fade Overlay for HGP
        self.execute_hgp_fade_overlay(state, result)

        return result, 0, json.dumps(self.state_data)
