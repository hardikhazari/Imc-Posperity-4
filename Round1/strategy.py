import json
import math
from typing import Any, Dict, List, Optional
from datamodel import Listing, Observation, Order, OrderDepth, ProsperityEncoder, Symbol, Trade, TradingState

# =====================================================================
# LOGGER UTILITY
# =====================================================================
class StandardLogger:
    """
    A minimal logger to output structured state and order information
    required by the IMC Prosperity platform visualizer.
    """
    def __init__(self) -> None:
        self.logs = ""

    def print(self, *objects: Any, sep: str = " ", end: str = "\n") -> None:
        self.logs += sep.join(map(str, objects)) + end

    def flush(self, state: TradingState, orders: Dict[Symbol, List[Order]], conversions: int, trader_data: str) -> None:
        # For simplicity in the resume repo, we just print a basic log. 
        # In actual competition, this would be a heavily compressed JSON.
        print(f"[{state.timestamp}] Orders: {orders}")
        print(f"Logs: {self.logs}")
        self.logs = ""

logger = StandardLogger()

# =====================================================================
# UNIFIED TRADER (OSMIUM + PEPPER)
# =====================================================================
class Trader:
    """
    Round 1 Trader.
    Implements a Market Making strategy with pennying for OSMIUM, 
    and a Phase-Based Accumulation strategy for PEPPER.
    """
    def __init__(self):
        # Position Limits
        self.LIMIT_OSMIUM = 80
        self.LIMIT_PEPPER = 100
        
        # Symbols
        self.OSMIUM = "ASH_COATED_OSMIUM"
        self.PEPPER = "INTARIAN_PEPPER_ROOT"
        
        # Timing Configuration
        self.PEPPER_BUY_LIMIT_TIME = 400000  # Phase 1: Accumulate in first 40% of day

    def run(self, state: TradingState) -> tuple[Dict[Symbol, List[Order]], int, str]:
        result = {}
        conversions = 0
        trader_data = ""

        for product, depth in state.order_depths.items():
            orders: List[Order] = []
            pos = state.position.get(product, 0)
            
            # ---------------------------------------------------------
            # OSMIUM: INSTANT MID + PENNYING
            # ---------------------------------------------------------
            if product == self.OSMIUM:
                orders.extend(self._trade_osmium(depth, pos))

            # ---------------------------------------------------------
            # PEPPER: PHASE-BASED ACCUMULATION
            # ---------------------------------------------------------
            elif product == self.PEPPER:
                orders.extend(self._trade_pepper(state.timestamp, depth, pos))

            result[product] = orders

        logger.flush(state, result, conversions, trader_data)
        return result, conversions, trader_data

    def _trade_osmium(self, depth: OrderDepth, current_position: int) -> List[Order]:
        """
        Executes a 2-phase market making strategy for OSMIUM:
        Phase 1: 'Taking' - Cross the spread if favorable.
        Phase 2: 'Making' - Provide liquidity by pennying the best bid/ask.
        """
        orders = []
        
        # Sort order books
        buy_orders = {p: abs(v) for p, v in sorted(depth.buy_orders.items(), reverse=True)}
        sell_orders = {p: abs(v) for p, v in sorted(depth.sell_orders.items())}
        
        bid_wall = min(buy_orders.keys()) if buy_orders else None
        ask_wall = max(sell_orders.keys()) if sell_orders else None
        
        if bid_wall is None or ask_wall is None:
            return orders

        wall_mid = (bid_wall + ask_wall) / 2
        max_buy = self.LIMIT_OSMIUM - current_position
        max_sell = self.LIMIT_OSMIUM + current_position
        
        # --- PHASE 1: TAKING LIQUIDITY ---
        # Hit bids that are too high
        for bp, bv in buy_orders.items():
            if bp >= wall_mid + 1 and max_sell > 0:
                vol = min(bv, max_sell)
                orders.append(Order(self.OSMIUM, bp, -vol))
                max_sell -= vol
            elif bp >= wall_mid and current_position > 0 and max_sell > 0:
                # Unload position if at mid
                vol = min(bv, current_position, max_sell)
                orders.append(Order(self.OSMIUM, bp, -vol))
                max_sell -= vol

        # Lift asks that are too low
        for sp, sv in sell_orders.items():
            if sp <= wall_mid - 1 and max_buy > 0:
                vol = min(sv, max_buy)
                orders.append(Order(self.OSMIUM, sp, vol))
                max_buy -= vol
            elif sp <= wall_mid and current_position < 0 and max_buy > 0:
                # Cover short if at mid
                vol = min(sv, abs(current_position), max_buy)
                orders.append(Order(self.OSMIUM, sp, vol))
                max_buy -= vol
        
        # --- PHASE 2: MAKING LIQUIDITY (PENNYING) ---
        current_bid = int(bid_wall + 1)
        current_ask = int(ask_wall - 1)
        
        # Find best bid price
        for bp, bv in buy_orders.items():
            overbid = bp + 1
            if bv > 1 and overbid < wall_mid:
                current_bid = max(current_bid, overbid)
                break
            elif bp < wall_mid:
                current_bid = max(current_bid, bp)
                break
                
        # Find best ask price
        for sp, sv in sell_orders.items():
            underbid = sp - 1
            if sv > 1 and underbid > wall_mid:
                current_ask = min(current_ask, underbid)
                break
            elif sp > wall_mid:
                current_ask = min(current_ask, sp)
                break
                
        # Submit limit orders
        if max_buy > 0:
            orders.append(Order(self.OSMIUM, current_bid, max_buy))
        if max_sell > 0:
            orders.append(Order(self.OSMIUM, current_ask, -max_sell))
            
        return orders

    def _trade_pepper(self, timestamp: int, depth: OrderDepth, current_position: int) -> List[Order]:
        """
        Executes a time-based accumulation strategy for PEPPER.
        """
        orders = []
        if timestamp < self.PEPPER_BUY_LIMIT_TIME:
            space_to_buy = self.LIMIT_PEPPER - current_position
            if space_to_buy > 0 and len(depth.sell_orders) > 0:
                # Aggressively lift the offer to accumulate inventory
                for ask_price in sorted(depth.sell_orders.keys()):
                    ask_volume = abs(depth.sell_orders[ask_price])
                    buy_volume = min(ask_volume, space_to_buy)
                    
                    if buy_volume > 0:
                        orders.append(Order(self.PEPPER, ask_price, buy_volume))
                        space_to_buy -= buy_volume
                        
                    if space_to_buy <= 0:
                        break
        return orders
