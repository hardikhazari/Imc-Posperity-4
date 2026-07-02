import json
import math
from datamodel import Order, OrderDepth, TradingState, Trade, ProsperityEncoder
from typing import Any, Dict, List, Optional

class StandardLogger:
    def __init__(self) -> None:
        self.logs = ""

    def flush(self, state: TradingState, orders: dict, conversions: int, trader_data: str) -> None:
        print(f"[{state.timestamp}] Orders: {orders}")
        print(f"State Data: {trader_data}")
        self.logs = ""

logger = StandardLogger()

# =====================================================================
# ROUND 3 TRADER: REGIME DETECTION & LEAD-LAG ARBITRAGE
# =====================================================================
class Trader:
    """
    Round 3 Trader.
    Trades HYDROGEL_PACK using VELVETFRUIT_EXTRACT as a lead indicator.
    Features real-time regime detection (Trend vs Range) to adjust inventory risk dynamically.
    """
    def __init__(self):
        self.SYMBOL = "HYDROGEL_PACK"
        self.LEAD = "VELVETFRUIT_EXTRACT"
        self.LIMIT = 200
        self.FAIR_ANCHOR = 10000
        
    def run(self, state: TradingState):
        result = {}
        data = {}
        if state.traderData:
            try: 
                data = json.loads(state.traderData)
            except: 
                data = {}

        # 1. State Retrieval
        g_max, g_min = data.get('g_max', -1), data.get('g_min', 1e9)
        ema = data.get('ema', self.FAIR_ANCHOR)
        rp_500 = data.get('rp_500', [])
        vfe_prev = data.get('vfe_prev', -1)
        day_mode = data.get('day_mode', None)
        
        depth = state.order_depths.get(self.SYMBOL)
        vfe_depth = state.order_depths.get(self.LEAD)
        pos = state.position.get(self.SYMBOL, 0)
        orders = []

        if depth and depth.buy_orders and depth.sell_orders:
            best_bid = max(depth.buy_orders.keys())
            best_ask = min(depth.sell_orders.keys())
            mid = (best_bid + best_ask) / 2
            
            # Update Exponential Moving Average and Fair Value
            ema = 0.08 * mid + 0.92 * ema
            fair = 0.5 * ema + 0.5 * self.FAIR_ANCHOR
            
            # Rolling Price History for Volatility
            rp_500.append(mid)
            if len(rp_500) > 500: 
                rp_500.pop(0)
            
            # ---------------------------------------------------------
            # REGIME DETECTION (Trend vs Range)
            # ---------------------------------------------------------
            if day_mode is None and len(rp_500) >= 500:
                mean_rp = sum(rp_500) / 500
                vol = math.sqrt(sum((x - mean_rp)**2 for x in rp_500) / 500)
                # Vol > 8 indicates a Trend regime
                day_mode = "TREND" if vol > 8.0 else "RANGE"

            r_max, r_min = max(rp_500), min(rp_500) if rp_500 else (1e9, -1)
            
            # Order Book Imbalance (OBI)
            total_buy_vol = sum(depth.buy_orders.values())
            total_sell_vol = sum(abs(v) for v in depth.sell_orders.values())
            obi = total_buy_vol / (total_buy_vol + total_sell_vol) if (total_buy_vol + total_sell_vol) > 0 else 0.5

            # ---------------------------------------------------------
            # TAKER LOGIC (Directional Signals)
            # ---------------------------------------------------------
            target_pos = None
            
            # Signal A: Informed Trade Detection
            market_trades = state.market_trades.get(self.SYMBOL, [])
            for trade in market_trades:
                if trade.price > g_max: g_max = trade.price
                if trade.price < g_min: g_min = trade.price
                
                # Assume trade size 2 is an "informed" institutional trade
                if trade.quantity == 2:
                    if (trade.price >= max(g_max, r_max)) and obi < 0.4: 
                        target_pos = -self.LIMIT
                    elif (trade.price <= min(g_min, r_min)) and obi > 0.6: 
                        target_pos = self.LIMIT

            # Signal B: VFE Lead-Lag Arbitrage (Only valid in Range mode)
            if target_pos is None and day_mode == "RANGE" and vfe_depth and vfe_depth.buy_orders and vfe_depth.sell_orders:
                vfe_mid = (max(vfe_depth.buy_orders.keys()) + min(vfe_depth.sell_orders.keys())) / 2
                if vfe_prev != -1:
                    vfe_move = vfe_mid - vfe_prev
                    # VFE spiked -> HGP will follow
                    if vfe_move >= 5.0 and obi > 0.65: 
                        target_pos = self.LIMIT
                    # VFE dumped -> HGP will follow
                    elif vfe_move <= -5.0 and obi < 0.35: 
                        target_pos = -self.LIMIT
                vfe_prev = vfe_mid

            # Execute Taker Orders to reach target position instantly
            if target_pos is not None:
                if target_pos > pos: 
                    orders.append(Order(self.SYMBOL, best_ask + 3, target_pos - pos))
                    pos = target_pos
                elif target_pos < pos: 
                    orders.append(Order(self.SYMBOL, best_bid - 3, target_pos - pos))
                    pos = target_pos

            # ---------------------------------------------------------
            # MARKET MAKER LOGIC (Dynamic Quoting)
            # ---------------------------------------------------------
            res_price = fair
            
            if day_mode == "TREND" or day_mode is None:
                # Wide quotes, heavy inventory penalization
                if pos > 150: res_price = fair + 10
                elif pos < -150: res_price = fair - 10
                
                res_price -= (pos / self.LIMIT) ** 2 * (6 if pos > 0 else -6)
                q_edge, m_size = 6, 60
            else:
                # Range Mode: Tight quotes, linear penalization
                res_price -= (pos / self.LIMIT) * 12
                q_edge, m_size = 4, 120
            
            buy_cap = self.LIMIT - pos
            if buy_cap > 0: 
                orders.append(Order(self.SYMBOL, int(math.floor(res_price - q_edge)), min(buy_cap, m_size)))
                
            sell_cap = self.LIMIT + pos
            if sell_cap > 0: 
                orders.append(Order(self.SYMBOL, int(math.ceil(res_price + q_edge)), -min(sell_cap, m_size)))

        # 4. Persistence Update
        data.update({
            'g_max': g_max, 
            'g_min': g_min, 
            'ema': ema, 
            'rp_500': rp_500, 
            'vfe_prev': vfe_prev, 
            'day_mode': day_mode
        })
        
        trader_data = json.dumps(data)
        if orders: 
            result[self.SYMBOL] = orders
            
        logger.flush(state, result, 0, trader_data)
        return result, 0, trader_data
