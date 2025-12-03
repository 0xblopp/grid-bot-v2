"""
Paradex Paper Trading Bot (Dashboard V13 - OPTIMIZED LAYOUT)
============================================================
Strategies:
1. SOL Grid (Active + Replenish)
2. BTC EMA Cross (Sniper)

UI Update:
- Moved "General Stats" (Equity/PnL) from top header to Left Column (Bottom).
- Increased vertical space for Order Book and History.
"""

import asyncio
import os
import time
from dataclasses import dataclass
from collections import deque
from datetime import datetime

import pandas as pd
import pandas_ta as ta
from rich.live import Live
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.console import Console, Group
from rich.align import Align
from rich import box
from dotenv import load_dotenv

from paradex_py import ParadexSubkey
from paradex_py.environment import PROD

load_dotenv()

# --- CONFIGURATION ---

@dataclass
class GridConfig:
    SYMBOL: str = "SOL-USD-PERP"
    SIZE_MARGIN_BASE: float = 154
    LEVERAGE: int = 35
    SIZE_MULTIPLIER: float = 1.20
    LEVELS: int = 10
    SPACING_PCT: float = 0.1
    REBALANCE_PCT: float = 2

@dataclass
class EmaConfig:
    SYMBOL: str = "BTC-USD-PERP"
    EMA_FAST: int = 9
    EMA_SLOW: int = 21
    SIZE_MARGIN: float = 1000.0
    LEVERAGE: int = 40
    TP_PCT: float = 0.25
    SL_PCT: float = 0.2

# --- MOTEUR PAPER TRADING ---

class PaperOrder:
    def __init__(self, oid, symbol, side, size, price, leverage, type="LIMIT", label="GRID"):
        self.id = oid
        self.symbol = symbol
        self.side = side
        self.size = size
        self.price = price
        self.leverage = leverage
        self.type = type
        self.label = label
        self.timestamp = time.time()
        self.dt_string = datetime.now().strftime("%H:%M:%S")

class PaperExchange:
    def __init__(self, initial_balance=5000.0):
        self.balance = initial_balance
        self.equity = initial_balance
        self.orders = {}
        self.positions = {}
        self.history = []
        self.order_counter = 0
        self.volume_total = 0.0
        self.volume_by_symbol = {}
        self.last_realized_pnl = 0.0

    def submit_order(self, symbol, side, size, price, leverage, type="LIMIT", live_price=0.0, label="GRID"):
        self.order_counter += 1
        oid = f"ord_{self.order_counter}"
        
        if type == "MARKET":
            self._fill_order(oid, symbol, side, size, live_price, leverage, label)
            return oid
            
        order = PaperOrder(oid, symbol, side, size, price, leverage, type, label)
        self.orders[oid] = order
        return oid

    def cancel_all(self, symbol):
        self.orders = {k: v for k, v in self.orders.items() if v.symbol != symbol}

    def process_fills(self, live_data):
        filled_orders = []
        filled_ids = []
        
        for oid, order in self.orders.items():
            price = live_data.get(order.symbol, 0)
            if price == 0: continue

            hit = False
            if order.side == "BUY" and price <= order.price: hit = True
            elif order.side == "SELL" and price >= order.price: hit = True
            
            if hit:
                self._fill_order(oid, order.symbol, order.side, order.size, order.price, order.leverage, order.label)
                filled_ids.append(oid)
                filled_orders.append(order)
        
        for oid in filled_ids:
            del self.orders[oid]
            
        return filled_orders

    def _fill_order(self, oid, symbol, side, size, price, leverage, label):
        pos = self.positions.get(symbol, {'size': 0.0, 'entry': 0.0, 'leverage': leverage})
        
        trade_vol = size * price
        self.volume_total += trade_vol
        self.volume_by_symbol[symbol] = self.volume_by_symbol.get(symbol, 0.0) + trade_vol
        
        qty = size if side == "BUY" else -size
        new_size = pos['size'] + qty
        realized_pnl = 0.0
        
        if pos['size'] == 0:
            pos['entry'] = price
            pos['leverage'] = leverage
        elif (pos['size'] > 0 and qty > 0) or (pos['size'] < 0 and qty < 0):
            total_val = (abs(pos['size']) * pos['entry']) + (abs(qty) * price)
            pos['entry'] = total_val / (abs(pos['size']) + abs(qty))
            pos['leverage'] = leverage 
        elif (pos['size'] > 0 and qty < 0) or (pos['size'] < 0 and qty > 0):
            close_qty = min(abs(pos['size']), abs(qty))
            realized_pnl = (price - pos['entry']) * close_qty if pos['size'] > 0 else (pos['entry'] - price) * close_qty
            self.balance += realized_pnl
            
            if abs(qty) > abs(pos['size']):
                pos['entry'] = price 
                pos['leverage'] = leverage

        margin_used = trade_vol / leverage
        self.history.insert(0, {
            "time": datetime.now().strftime("%H:%M:%S"),
            "symbol": symbol,
            "side": side,
            "price": price,
            "size_usd": trade_vol,   
            "margin": margin_used,   
            "leverage": leverage,
            "pnl": realized_pnl if realized_pnl != 0 else 0.0,
            "label": label
        })
        self.history = self.history[:100]

        pos['size'] = new_size
        if abs(pos['size']) < 0.00001: 
            pos['size'] = 0.0
            pos['entry'] = 0.0
            
        self.positions[symbol] = pos
        self.last_realized_pnl = realized_pnl

    def update_pnl(self, live_data):
        upnl_total = 0.0
        for sym, pos in self.positions.items():
            if pos['size'] == 0: 
                pos['pnl'] = 0
                pos['pnl_pct'] = 0
                continue
            
            price = live_data.get(sym, 0)
            if price == 0: continue
            
            if pos['size'] > 0:
                pos['pnl'] = (price - pos['entry']) * pos['size']
                pos['pnl_pct'] = (price - pos['entry']) / pos['entry'] * 100
            else:
                pos['pnl'] = (pos['entry'] - price) * abs(pos['size'])
                pos['pnl_pct'] = (pos['entry'] - price) / pos['entry'] * 100
            
            upnl_total += pos['pnl']
        self.equity = self.balance + upnl_total

# --- BOT LOGIC ---

class Bot:
    def __init__(self):
        self.exchange = PaperExchange(initial_balance=5000.0)
        self.grid_cfg = GridConfig()
        self.ema_cfg = EmaConfig()
        self.live_prices = {}
        self.sol_history = deque(maxlen=100)
        self.last_candle_time = 0
        self.grid_center = 0.0
        self.grid_active = False
        self.system_logs = deque(maxlen=25)

    def log(self, message):
        t = datetime.now().strftime("%H:%M:%S")
        self.system_logs.appendleft(f"[{t}] {message}")

    async def fetch_data_loop(self):
        l2_key = os.getenv("L2_PRIVATE_KEY")
        l2_addr = os.getenv("L2_ADDRESS")
        if not l2_key:
            return

        client = ParadexSubkey(env=PROD, l2_private_key=l2_key, l2_address=l2_addr)
        
        while True:
            try:
                loop = asyncio.get_event_loop()
                t1 = loop.run_in_executor(None, lambda: client.api_client.fetch_bbo(self.grid_cfg.SYMBOL))
                t2 = loop.run_in_executor(None, lambda: client.api_client.fetch_bbo(self.ema_cfg.SYMBOL))
                
                bbo_grid, bbo_ema = await asyncio.gather(t1, t2)
                
                if bbo_grid:
                    p = (float(bbo_grid['bid']) + float(bbo_grid['ask'])) / 2
                    self.live_prices[self.grid_cfg.SYMBOL] = p
                
                if bbo_ema:
                    p = (float(bbo_ema['bid']) + float(bbo_ema['ask'])) / 2
                    self.live_prices[self.ema_cfg.SYMBOL] = p
                    self._update_ema_candles(p)
                
                filled = self.exchange.process_fills(self.live_prices)
                if filled:
                    self._handle_active_grid(filled)
                    
                self.exchange.update_pnl(self.live_prices)
                
            except Exception:
                pass
            await asyncio.sleep(0.5)

    def _handle_active_grid(self, filled_orders):
        ratio = 1 + (self.grid_cfg.SPACING_PCT / 100)
        
        for order in filled_orders:
            if order.symbol != self.grid_cfg.SYMBOL:
                continue
            
            notional = order.size * order.price
            margin = notional / order.leverage
            
            if order.label == "GRID":
                if order.side == "SELL":
                    tp_price = order.price / ratio
                    self.exchange.submit_order(self.grid_cfg.SYMBOL, "BUY", order.size, tp_price, order.leverage, "LIMIT", label="TP")
                    self.log(f"📉 SHORT Opened @ ${order.price:.2f} | Size: ${notional:.0f} | Margin: ${margin:.0f} -> 🎯 Target: ${tp_price:.2f}")
                    
                elif order.side == "BUY":
                    tp_price = order.price * ratio
                    self.exchange.submit_order(self.grid_cfg.SYMBOL, "SELL", order.size, tp_price, order.leverage, "LIMIT", label="TP")
                    self.log(f"📈 LONG Opened @ ${order.price:.2f} | Size: ${notional:.0f} | Margin: ${margin:.0f} -> 🎯 Target: ${tp_price:.2f}")

            elif order.label == "TP":
                realized = getattr(self.exchange, 'last_realized_pnl', 0.0)
                pnl_msg = f"💵 PnL: +${realized:.2f}" if realized > 0 else "💵 PnL: $0.00"
                
                if order.side == "BUY":
                    new_sell_price = order.price * ratio
                    self.exchange.submit_order(self.grid_cfg.SYMBOL, "SELL", order.size, new_sell_price, order.leverage, "LIMIT", label="GRID")
                    self.log(f"💰 TP SHORT HIT @ ${order.price:.2f} | {pnl_msg} | ♻️ Replenishing...")

                elif order.side == "SELL":
                    new_buy_price = order.price / ratio
                    self.exchange.submit_order(self.grid_cfg.SYMBOL, "BUY", order.size, new_buy_price, order.leverage, "LIMIT", label="GRID")
                    self.log(f"💰 TP LONG HIT @ ${order.price:.2f} | {pnl_msg} | ♻️ Replenishing...")

    def _update_ema_candles(self, price):
        now = time.time()
        current_min = int(now // 60)
        if current_min > self.last_candle_time:
            self.sol_history.append(price)
            self.last_candle_time = current_min
            self._run_ema_strategy()

    def _run_ema_strategy(self):
        if len(self.sol_history) < 25: return
        closes = pd.Series(list(self.sol_history))
        ema_fast = ta.ema(closes, length=self.ema_cfg.EMA_FAST)
        ema_slow = ta.ema(closes, length=self.ema_cfg.EMA_SLOW)
        
        if ema_fast is None or ema_slow is None: return

        curr_fast, curr_slow = ema_fast.iloc[-1], ema_slow.iloc[-1]
        prev_fast, prev_slow = ema_fast.iloc[-2], ema_slow.iloc[-2]
        
        cross_up = prev_fast <= prev_slow and curr_fast > curr_slow
        cross_down = prev_fast >= prev_slow and curr_fast < curr_slow
        
        sym = self.ema_cfg.SYMBOL
        price = self.live_prices.get(sym, 0)
        pos = self.exchange.positions.get(sym, {'size': 0})
        
        if pos['size'] == 0:
            qty = (self.ema_cfg.SIZE_MARGIN * self.ema_cfg.LEVERAGE) / price
            if cross_up: 
                self.exchange.submit_order(sym, "BUY", qty, 0, self.ema_cfg.LEVERAGE, "MARKET", price, label="EMA")
                self.log(f"⚡ EMA CROSS UP! Buying {sym}")
            elif cross_down: 
                self.exchange.submit_order(sym, "SELL", qty, 0, self.ema_cfg.LEVERAGE, "MARKET", price, label="EMA")
                self.log(f"⚡ EMA CROSS DOWN! Selling {sym}")
        
    async def strategy_loop(self):
        while True:
            # EMA Exit
            sym_ema = self.ema_cfg.SYMBOL
            price_ema = self.live_prices.get(sym_ema, 0)
            pos_ema = self.exchange.positions.get(sym_ema, {'size': 0})
            
            if pos_ema['size'] != 0 and price_ema > 0:
                is_long = pos_ema['size'] > 0
                lev_pnl = pos_ema['pnl_pct'] * self.ema_cfg.LEVERAGE
                
                if lev_pnl >= (self.ema_cfg.TP_PCT * 100):
                    self.exchange.submit_order(sym_ema, "SELL" if is_long else "BUY", abs(pos_ema['size']), 0, self.ema_cfg.LEVERAGE, "MARKET", price_ema, label="EMA_TP")
                    self.log(f"🚀 EMA TP HIT! Closing {sym_ema}")
                elif lev_pnl <= -(self.ema_cfg.SL_PCT * 100):
                    self.exchange.submit_order(sym_ema, "SELL" if is_long else "BUY", abs(pos_ema['size']), 0, self.ema_cfg.LEVERAGE, "MARKET", price_ema, label="EMA_SL")
                    self.log(f"🛑 EMA SL HIT! Closing {sym_ema}")

            # Grid Rebalance
            sym_grid = self.grid_cfg.SYMBOL
            price_grid = self.live_prices.get(sym_grid, 0)
            
            if price_grid > 0:
                if not self.grid_active:
                    self._place_grid(price_grid)
                    self.grid_active = True
                    self.grid_center = price_grid
                    self.log(f"🏁 Initial Grid Placed @ ${price_grid:.2f}")
                
                deviation = abs(price_grid - self.grid_center) / self.grid_center * 100
                if deviation > self.grid_cfg.REBALANCE_PCT:
                    self.exchange.cancel_all(sym_grid)
                    pos_grid = self.exchange.positions.get(sym_grid, {'size': 0})
                    if pos_grid['size'] != 0:
                        side = "SELL" if pos_grid['size'] > 0 else "BUY"
                        self.exchange.submit_order(sym_grid, side, abs(pos_grid['size']), 0, self.grid_cfg.LEVERAGE, "MARKET", price_grid, label="REBAL")
                    self._place_grid(price_grid)
                    self.grid_center = price_grid
                    self.log(f"⚠️ Rebalancing Grid... New Center: ${price_grid:.2f}")

            await asyncio.sleep(0.1)

    def _place_grid(self, center):
        ratio_spacing = 1 + (self.grid_cfg.SPACING_PCT / 100)
        
        for i in range(1, self.grid_cfg.LEVELS + 1):
            current_margin = self.grid_cfg.SIZE_MARGIN_BASE * (self.grid_cfg.SIZE_MULTIPLIER ** (i - 1))
            current_notional = current_margin * self.grid_cfg.LEVERAGE
            
            p_sell = center * (ratio_spacing ** i)
            qty_sell = current_notional / p_sell
            self.exchange.submit_order(self.grid_cfg.SYMBOL, "SELL", qty_sell, p_sell, self.grid_cfg.LEVERAGE, "LIMIT", label="GRID")
            
            p_buy = center / (ratio_spacing ** i)
            qty_buy = current_notional / p_buy
            self.exchange.submit_order(self.grid_cfg.SYMBOL, "BUY", qty_buy, p_buy, self.grid_cfg.LEVERAGE, "LIMIT", label="GRID")

    def get_dashboard(self) -> Layout:
        layout = Layout()
        
        # --- NOUVELLE STRUCTURE LAYOUT ---
        # Top = Panneaux principaux (Gauche) + Carnet d'ordres (Droite)
        # Logs = Historique + Logs
        layout.split_column(
            Layout(name="top", ratio=6),
            Layout(name="logs", ratio=4)
        )
        
        # Division horizontale du haut
        layout["top"].split_row(
            Layout(name="left"),
            Layout(name="right")
        )
        
        # Division des logs en bas
        layout["logs"].split_row(Layout(name="sys_logs"), Layout(name="history"))

        # --- DATA POUR L'AFFICHAGE ---
        eq_val = self.exchange.equity
        bal_val = self.exchange.balance
        pnl_total = eq_val - 5000.0
        pnl_color = "green" if pnl_total >= 0 else "red"
        vol_total = self.exchange.volume_total

        # --- COLONNE DE GAUCHE : EMA + GRID + GENERAL STATS ---
        # 1. EMA Panel
        sym_ema = self.ema_cfg.SYMBOL
        p_ema = self.live_prices.get(sym_ema, 0)
        pos_ema = self.exchange.positions.get(sym_ema, {'size': 0})
        vol_ema = self.exchange.volume_by_symbol.get(sym_ema, 0)
        
        ema_text = f"Price: ${p_ema:.2f} | Vol: ${vol_ema:,.0f}\n"
        if pos_ema['size'] != 0:
            side = "LONG" if pos_ema['size'] > 0 else "SHORT"
            u_pnl = pos_ema['pnl']
            c = "green" if u_pnl >= 0 else "red"
            lev = pos_ema.get('leverage', self.ema_cfg.LEVERAGE)
            notional = abs(pos_ema['size']) * p_ema
            margin = notional / lev
            ema_text += f"Pos: {side} | Entry: ${pos_ema['entry']:.2f}\n"
            ema_text += f"Size: ${notional:.0f} | Margin: ${margin:.0f}\n"
            ema_text += f"uPnL: [{c}]${u_pnl:.2f}[/]"
        else:
            ema_text += "Pos: NONE"
        ema_panel = Panel(ema_text, title=f"EMA ({sym_ema})", style="magenta")

        # 2. Grid Panel
        sym_grid = self.grid_cfg.SYMBOL
        p_grid = self.live_prices.get(sym_grid, 0)
        pos_grid = self.exchange.positions.get(sym_grid, {'size': 0})
        vol_grid = self.exchange.volume_by_symbol.get(sym_grid, 0)
        
        grid_text = f"Price: ${p_grid:.2f} | Vol: ${vol_grid:,.0f}\n"
        if pos_grid['size'] != 0:
            u_pnl = pos_grid['pnl']
            c = "green" if u_pnl >= 0 else "red"
            lev = self.grid_cfg.LEVERAGE
            notional = abs(pos_grid['size']) * p_grid
            margin = notional / lev
            grid_text += f"Hold: {pos_grid['size']:.2f} SOL\n"
            grid_text += f"Size: ${notional:.0f} | Margin: ${margin:.0f}\n"
            grid_text += f"uPnL: [{c}]${u_pnl:.2f}[/]\n"
        else:
            grid_text += "Hold: NONE"
        grid_panel = Panel(grid_text, title=f"GRID ({sym_grid})", style="cyan")

        # 3. GENERAL STATS (Anciennement le bandeau)
        stats_text = (
            f"[bold]PARADEX BOT V13[/bold]\n\n"
            f"Equity:  ${eq_val:.2f}\n"
            f"Balance: ${bal_val:.2f}\n"
            f"PnL:     [{pnl_color}]${pnl_total:.2f}[/]\n"
            f"Total Vol: ${vol_total:,.0f}"
        )
        stats_panel = Panel(Align.center(stats_text), style="white on blue", title="GENERAL STATS")
        
        # Empilement des 3 panneaux à gauche
        layout["left"].update(Group(ema_panel, grid_panel, stats_panel))

        # --- COLONNE DE DROITE : GRID ORDERS ---
        orders = [o for o in self.exchange.orders.values() if o.symbol == sym_grid]
        orders.sort(key=lambda x: abs(x.price - p_grid))
        
        ord_table = Table(title=f"Active Grid Orders", box=box.SIMPLE_HEAD, show_lines=False)
        ord_table.add_column("Type"); ord_table.add_column("Side"); ord_table.add_column("Price"); ord_table.add_column("Margin")
        
        for o in orders:
            c = "green" if o.side == "BUY" else "red"
            notional = o.size * o.price
            margin = notional / o.leverage
            type_str = f"[bold yellow]{o.label}[/]" if o.label == "TP" else "GRID"
            ord_table.add_row(type_str, f"[{c}]{o.side}[/]", f"${o.price:.2f}", f"${margin:.0f}")
            
        layout["right"].update(Panel(ord_table))

        # --- BAS : LOGS & HISTORIQUE ---
        log_text = "\n".join(self.system_logs)
        layout["sys_logs"].update(Panel(log_text, title="📢 System Logs", style="yellow"))

        hist_table = Table(title="📜 Trade History", box=box.SIMPLE, expand=True)
        hist_table.add_column("Time", style="dim")
        hist_table.add_column("Side")
        hist_table.add_column("Price")
        hist_table.add_column("Type")
        hist_table.add_column("PnL", justify="right")
        
        for trade in self.exchange.history:
            side_color = "green" if trade['side'] == "BUY" else "red"
            pnl = trade['pnl']
            pnl_str = f"[green]+${pnl:.2f}[/]" if pnl > 0 else (f"[red]-${abs(pnl):.2f}[/]" if pnl < 0 else "-")
            row_style = "bold gold1" if trade.get('label') == "TP" and pnl > 0 else None
            
            hist_table.add_row(
                trade['time'],
                f"[{side_color}]{trade['side']}[/]",
                f"${trade['price']:.2f}",
                f"{trade.get('label', 'UNK')}",
                pnl_str,
                style=row_style
            )
            
        layout["history"].update(Panel(hist_table))
        
        return layout

async def main():
    bot = Bot()
    asyncio.create_task(bot.fetch_data_loop())
    asyncio.create_task(bot.strategy_loop())
    
    print("⏳ Starting Dashboard V13 (New Layout)...")
    await asyncio.sleep(2)
    
    with Live(bot.get_dashboard(), refresh_per_second=4, screen=True) as live:
        while True:
            live.update(bot.get_dashboard())
            await asyncio.sleep(0.2)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass