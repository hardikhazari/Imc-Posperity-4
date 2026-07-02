import json
import math
from typing import Any, Dict, List, Optional
from datamodel import Listing, Observation, Order, OrderDepth, ProsperityEncoder, Symbol, Trade, TradingState

# =====================================================================
# LOGGER UTILITY
# =====================================================================
class StandardLogger:
    def __init__(self) -> None:
        self.logs = ""

    def print(self, *objects: Any, sep: str = " ", end: str = "\n") -> None:
        self.logs += sep.join(map(str, objects)) + end

    def flush(self, state: TradingState, orders: Dict[Symbol, List[Order]], conversions: int, trader_data: str) -> None:
        print(f"[{state.timestamp}] Orders: {orders}")
        print(f"State Data: {trader_data}")
        self.logs = ""

logger = StandardLogger()

# =====================================================================
# ROUND 2 TRADER: PERSISTENCE & HYBRID MARKET MAKING
# =====================================================================
class Trader:
    """
    Round 2 Trader.
    Introduces persistent state across ticks to track local dips.
    - OSMIUM: Pure Market Making
    - PEPPER: Hybrid approach (Accumulation + Market Making around base inventory)
    """
    def __init__(self):
        # Limits
        self.LIMIT_OSMIUM = 80
        self.LIMIT_PEPPER = 80
        
        # Strategy Parameters
        self.PEPPER_ACCUM_BASE = 75  # Target base inventory for Pepper
        
        # Symbols
        self.OSMIUM = "ASH_COATED_OSMIUM"
        self.PEPPER = "INTARIAN_PEPPER_ROOT"

    def run(self, state: TradingState) -> tuple[Dict[str, List[Order]], int, str]:
        result = {}
        conversions = 0
        
        # Parse persistent state data
        try:
            trader_state = json.loads(state.traderData)
            if not isinstance(trader_state, dict):
                trader_state = {}
        except (json.JSONDecodeError, TypeError, ValueError):
            trader_state = {}

        for product, depth in state.order_depths.items():
            if product not in [self.OSMIUM, self.PEPPER]:
                continue
                
            orders: List[Order] = []
            pos = state.position.get(product, 0)
            
            # Common order book parsing
            buy_orders = {p: abs(v) for p, v in sorted(depth.buy_orders.items(), reverse=True)}
            sell_orders = {p: abs(v) for p, v in sorted(depth.sell_orders.items())}
            
            bid_wall = min(buy_orders.keys()) if buy_orders else None
            ask_wall = max(sell_orders.keys()) if sell_orders else None
            
            if bid_wall is None or ask_wall is None:
                continue

            wall_mid = (bid_wall + ask_wall) / 2

            # ---------------------------------------------------------
            # PEPPER: ACCUMULATION + HEDGING
            # ---------------------------------------------------------
            if product == self.PEPPER:
                orders.extend(self._trade_pepper_hybrid(
                    depth, pos, buy_orders, sell_orders, bid_wall, ask_wall, wall_mid, trader_state
                ))

            # ---------------------------------------------------------
            # OSMIUM: PURE MARKET MAKING
            # ---------------------------------------------------------
            elif product == self.OSMIUM:
                orders.extend(self._trade_osmium(
                    pos, buy_orders, sell_orders, bid_wall, ask_wall, wall_mid
                ))

            result[product] = orders

        # Serialize state for next tick
        trader_state_str = json.dumps(trader_state)
        logger.flush(state, result, conversions, trader_state_str)
        
        return result, conversions, trader_state_str

    def _trade_pepper_hybrid(self, depth: OrderDepth, pos: int, 
                             buy_orders: Dict[int, int], sell_orders: Dict[int, int], 
                             bid_wall: int, ask_wall: int, wall_mid: float, trader_state: Dict) -> List[Order]:
        orders = []
        
        # 1. Base Accumulation (Buying Local Dips)
        space_to_accumulate = self.PEPPER_ACCUM_BASE - pos
        best_bid = max(depth.buy_orders.keys()) if depth.buy_orders else None
        best_ask = min(depth.sell_orders.keys()) if depth.sell_orders else None
        
        if space_to_accumulate > 0 and best_bid and best_ask:
            mid_price = int(round((best_bid + best_ask) / 2))
            prev_ask = trader_state.get("prev_pepper_ask", None)
            
            if prev_ask is None:
                vol = min(10, space_to_accumulate)
                orders.append(Order(self.PEPPER, mid_price, vol))
                space_to_accumulate -= vol
            else:
                if best_ask < prev_ask:
                    # Exploit Local Dip
                    vol_mid = min(10, space_to_accumulate)
                    if vol_mid > 0:
                        orders.append(Order(self.PEPPER, mid_price, vol_mid))
                        space_to_accumulate -= vol_mid
                    
                    vol_ask = min(10, space_to_accumulate)
                    if vol_ask > 0:
                        orders.append(Order(self.PEPPER, best_ask, vol_ask))
                        space_to_accumulate -= vol_ask
                else:
                    # Normal Accumulation
                    vol = min(10, space_to_accumulate)
                    if vol > 0:
                        orders.append(Order(self.PEPPER, mid_price, vol))
                        space_to_accumulate -= vol
            
            trader_state["prev_pepper_ask"] = best_ask

        # 2. Hedging (Market Making around the effective position)
        curr_vol = sum(o.quantity for o in orders if o.quantity > 0)
        eff_pos = pos + curr_vol
        max_buy = max(0, self.LIMIT_PEPPER - eff_pos)
        max_sell = max(0, eff_pos - self.PEPPER_ACCUM_BASE)
        
        # Taking liquidity if favorable
        for bp, bv in buy_orders.items():
            if bp >= wall_mid + 1 and max_sell > 0:
                vol = min(bv, max_sell)
                orders.append(Order(self.PEPPER, bp, -vol))
                max_sell -= vol
        for sp, sv in sell_orders.items():
            if sp <= wall_mid - 1 and max_buy > 0:
                vol = min(sv, max_buy)
                orders.append(Order(self.PEPPER, sp, vol))
                max_buy -= vol
        
        # Making liquidity (Pennying)
        cur_bid = int(bid_wall + 1)
        cur_ask = int(ask_wall - 1)
        
        for bp, bv in buy_orders.items():
            if bv > 1 and bp + 1 < wall_mid: 
                cur_bid = max(cur_bid, bp + 1)
                break
            elif bp < wall_mid: 
                cur_bid = max(cur_bid, bp)
                break
                
        for sp, sv in sell_orders.items():
            if sv > 1 and sp - 1 > wall_mid: 
                cur_ask = min(cur_ask, sp - 1)
                break
            elif sp > wall_mid: 
                cur_ask = min(cur_ask, sp)
                break
            
        if max_buy > 0 and cur_bid < wall_mid: 
            orders.append(Order(self.PEPPER, cur_bid, max_buy))
        if max_sell > 0 and cur_ask > wall_mid: 
            orders.append(Order(self.PEPPER, cur_ask, -max_sell))

        return orders

    def _trade_osmium(self, pos: int, buy_orders: Dict[int, int], sell_orders: Dict[int, int], 
                      bid_wall: int, ask_wall: int, wall_mid: float) -> List[Order]:
        orders = []
        max_buy = self.LIMIT_OSMIUM - pos
        max_sell = self.LIMIT_OSMIUM + pos
        
        # Phase 1: Taking
        for bp, bv in buy_orders.items():
            if bp >= wall_mid + 1 and max_sell > 0:
                vol = min(bv, max_sell)
                orders.append(Order(self.OSMIUM, bp, -vol))
                max_sell -= vol
            elif bp >= wall_mid and pos > 0 and max_sell > 0:
                vol = min(bv, pos, max_sell)
                orders.append(Order(self.OSMIUM, bp, -vol))
                max_sell -= vol

        for sp, sv in sell_orders.items():
            if sp <= wall_mid - 1 and max_buy > 0:
                vol = min(sv, max_buy)
                orders.append(Order(self.OSMIUM, sp, vol))
                max_buy -= vol
            elif sp <= wall_mid and pos < 0 and max_buy > 0:
                vol = min(sv, abs(pos), max_buy)
                orders.append(Order(self.OSMIUM, sp, vol))
                max_buy -= vol
        
        # Phase 2: Making
        current_bid = int(bid_wall + 1)
        current_ask = int(ask_wall - 1)
        
        for bp, bv in buy_orders.items():
            overbid = bp + 1
            if bv > 1 and overbid < wall_mid:
                current_bid = max(current_bid, overbid)
                break
            elif bp < wall_mid:
                current_bid = max(current_bid, bp)
                break
                
        for sp, sv in sell_orders.items():
            underbid = sp - 1
            if sv > 1 and underbid > wall_mid:
                current_ask = min(current_ask, underbid)
                break
            elif sp > wall_mid:
                current_ask = min(current_ask, sp)
                break
                
        if max_buy > 0:
            orders.append(Order(self.OSMIUM, current_bid, max_buy))
        if max_sell > 0:
            orders.append(Order(self.OSMIUM, current_ask, -max_sell))
            
        return orders
