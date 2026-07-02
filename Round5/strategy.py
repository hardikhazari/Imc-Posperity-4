from datamodel import OrderDepth, TradingState, Order
from typing import Dict, List, Tuple, Any
import json
import math

class StandardLogger:
    def __init__(self) -> None:
        self.logs = ""

    def flush(self, state: TradingState, orders: dict, conversions: int, trader_data: str):
        # Minified logger for standard output
        print(f"[{state.timestamp}] O: {orders}")

logger = StandardLogger()

# =====================================================================
# ROUND 5 TRADER: UNIVERSAL HIGH-FREQUENCY MARKET MAKER
# =====================================================================
class Trader:
    """
    Ultimate HFT Market Maker scalable to all 50 Round 5 assets.
    Position limit: 10 per asset.
    
    Core logic per product:
    1. Compute volume-weighted microprice.
    2. Apply linear inventory skew.
    3. Compute adaptive half-spread dynamically.
    4. Taker Logic: Sweep resting orders if they breach fair value.
    5. Maker Logic: Quote residuals with OFI (Order Flow Imbalance) lean.
    """
    
    LIMIT = 10
    
    # 50 Assets Array
    ASSETS = [
        "GALAXY_SOUNDS_DARK_MATTER", "GALAXY_SOUNDS_BLACK_HOLES", "GALAXY_SOUNDS_PLANETARY_RINGS", 
        "GALAXY_SOUNDS_SOLAR_WINDS", "GALAXY_SOUNDS_SOLAR_FLAMES",
        "SLEEP_POD_SUEDE", "SLEEP_POD_LAMB_WOOL", "SLEEP_POD_POLYESTER", "SLEEP_POD_NYLON", "SLEEP_POD_COTTON",
        "MICROCHIP_CIRCLE", "MICROCHIP_OVAL", "MICROCHIP_SQUARE", "MICROCHIP_RECTANGLE", "MICROCHIP_TRIANGLE",
        "PEBBLES_XS", "PEBBLES_S", "PEBBLES_M", "PEBBLES_L", "PEBBLES_XL",
        "ROBOT_VACUUMING", "ROBOT_MOPPING", "ROBOT_DISHES", "ROBOT_LAUNDRY", "ROBOT_IRONING",
        "UV_VISOR_YELLOW", "UV_VISOR_AMBER", "UV_VISOR_ORANGE", "UV_VISOR_RED", "UV_VISOR_MAGENTA",
        "TRANSLATOR_SPACE_GRAY", "TRANSLATOR_ASTRO_BLACK", "TRANSLATOR_ECLIPSE_CHARCOAL", 
        "TRANSLATOR_GRAPHITE_MIST", "TRANSLATOR_VOID_BLUE",
        "PANEL_1X2", "PANEL_2X2", "PANEL_1X4", "PANEL_2X4", "PANEL_4X4",
        "OXYGEN_SHAKE_MORNING_BREATH", "OXYGEN_SHAKE_EVENING_BREATH", "OXYGEN_SHAKE_MINT", 
        "OXYGEN_SHAKE_CHOCOLATE", "OXYGEN_SHAKE_GARLIC",
        "SNACKPACK_CHOCOLATE", "SNACKPACK_VANILLA", "SNACKPACK_PISTACHIO", 
        "SNACKPACK_STRAWBERRY", "SNACKPACK_RASPBERRY",
    ]
    
    def _make_orders(self, sym: str, state: TradingState) -> List[Order]:
        depth = state.order_depths.get(sym)
        if not depth or not depth.buy_orders or not depth.sell_orders:
            return []
        
        best_bid = max(depth.buy_orders.keys())
        best_ask = min(depth.sell_orders.keys())
        book_spread = best_ask - best_bid
        if book_spread <= 0:
            return []
        
        pos = state.position.get(sym, 0)
        
        # 1. Microprice (Volume-weighted fair value estimation)
        bid_vol = depth.buy_orders[best_bid]
        ask_vol = abs(depth.sell_orders[best_ask])
        total_top = bid_vol + ask_vol
        
        if total_top > 0:
            microprice = (best_bid * ask_vol + best_ask * bid_vol) / total_top
        else:
            microprice = (best_bid + best_ask) / 2.0
        
        # 2. Order Flow Imbalance (OFI) from the full order book depth
        full_bid_vol = sum(depth.buy_orders.values())
        full_ask_vol = abs(sum(depth.sell_orders.values()))
        full_total = full_bid_vol + full_ask_vol
        ofi = (full_bid_vol - full_ask_vol) / full_total if full_total > 0 else 0
        
        # 3. Inventory Skew (Linear push to mean-revert inventory)
        inv_skew = 4.0 * pos / self.LIMIT  # Shift up to 4 ticks at max position
        fair = microprice - inv_skew
        
        # 4. Adaptive half-spread calculation
        min_half = 2
        half = max(min_half, book_spread / 4.0)
        
        our_bid = math.floor(fair - half)
        our_ask = math.ceil(fair + half)
        if our_ask <= our_bid:
            our_ask = our_bid + 1
        
        orders = []
        buy_capacity = self.LIMIT - pos
        sell_capacity = self.LIMIT + pos
        
        # 5. Taker Logic (Take-the-cross)
        ask_taken = 0
        if buy_capacity > 0:
            for price in sorted(depth.sell_orders.keys()):
                if price > fair:
                    break
                avail = abs(depth.sell_orders[price])
                qty = min(avail, buy_capacity - ask_taken)
                if qty > 0:
                    orders.append(Order(sym, price, qty))
                    ask_taken += qty
                if ask_taken >= buy_capacity:
                    break
        
        bid_taken = 0
        if sell_capacity > 0:
            for price in sorted(depth.buy_orders.keys(), reverse=True):
                if price < fair:
                    break
                avail = depth.buy_orders[price]
                qty = min(avail, sell_capacity - bid_taken)
                if qty > 0:
                    orders.append(Order(sym, price, -qty))
                    bid_taken += qty
                if bid_taken >= sell_capacity:
                    break
        
        # 6. Maker Logic (Passive quoting with OFI lean)
        remaining_buy = buy_capacity - ask_taken
        remaining_sell = sell_capacity - bid_taken
        
        if ofi > 0:
            # Net buy pressure: Lean Long (size up bids, size down asks)
            buy_size = min(remaining_buy, self.LIMIT)
            sell_size = min(remaining_sell, max(1, pos))
        elif ofi < 0:
            # Net sell pressure: Lean Short (size down bids, size up asks)
            buy_size = min(remaining_buy, max(1, -pos))
            sell_size = min(remaining_sell, self.LIMIT)
        else:
            # Neutral: Symmetric sizes
            buy_size = min(remaining_buy, 5)
            sell_size = min(remaining_sell, 5)
        
        if buy_size > 0:
            orders.append(Order(sym, our_bid, buy_size))
        if sell_size > 0:
            orders.append(Order(sym, our_ask, -sell_size))
        
        return orders
    
    def run(self, state: TradingState) -> Tuple[Dict[str, List[Order]], int, str]:
        all_orders: Dict[str, List[Order]] = {}
        
        for sym in self.ASSETS:
            if sym in state.order_depths:
                sym_orders = self._make_orders(sym, state)
                if sym_orders:
                    all_orders[sym] = sym_orders
        
        logger.flush(state, all_orders, 0, "")
        return all_orders, 0, ""
