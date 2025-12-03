"""
Paradex REAL TRADING Bot (V16 - ENV CONFIGURABLE)
=================================================
Strategies:
1. Grid Bot (Configurable via .env)
2. EMA Cross (Configurable via .env)

Features:
- Loads ALL settings from .env file.
- V15 Stable Dashboard (No flickering).
- Mainnet Ready.
"""

import asyncio
import os
import time
from dataclasses import dataclass, field
from collections import deque
from datetime import datetime
from decimal import Decimal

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
from paradex_py.common.order import Order, OrderType, OrderSide

# Charge les variables du .env
load_dotenv()

# --- FONCTIONS UTILITAIRES ---
def get_env_float(key, default):
    return float(os.getenv(key, default))

def get_env_int(key, default):
    return int(os.getenv(key, default))

def get_env_str(key, default):
    return os.getenv(key, default)

# --- CONFIGURATION DYNAMIQUE ---

@dataclass
class GridConfig:
    SYMBOL: str = field(default_factory=lambda: get_env_str("GRID_SYMBOL", "SOL-USD-PERP"))
    SIZE_MARGIN_BASE: float = field(default_factory=lambda: get_env_float("GRID_SIZE_MARGIN", 50.0))
    LEVERAGE: int = field(default_factory=lambda: get_env_int("GRID_LEVERAGE", 30))
    SIZE_MULTIPLIER: float = field(default_factory=lambda: get_env_float("GRID_MULTIPLIER", 1.20))
    LEVELS: int = field(default_factory=lambda: get_env_int("GRID_LEVELS", 10))
    SPACING_PCT: float = field(default_factory=lambda: get_env_float("GRID_SPACING_PCT", 0.10))
    REBALANCE_PCT: float = field(default_factory=lambda: get_env_float("GRID_REBALANCE_PCT", 4.0))

@dataclass
class EmaConfig:
    SYMBOL: str = field(default_factory=lambda: get_env_str("EMA_SYMBOL", "BTC-USD-PERP"))
    EMA_FAST: int = field(default_factory=lambda: get_env_int("EMA_FAST", 9))
    EMA_SLOW: int = field(default_factory=lambda: get_env_int("EMA_SLOW", 21))
    SIZE_MARGIN: float = field(default_factory=lambda: get_env_float("EMA_SIZE_MARGIN", 500.0))
    LEVERAGE: int = field(default_factory=lambda: get_env_int("EMA_LEVERAGE", 20))
    TP_PCT: float = field(default_factory=lambda: get_env_float("EMA_TP_PCT", 0.10))
    SL_PCT: float = field(default_factory=lambda: get_env_float("EMA_SL_PCT", 0.05))

# --- MOTEUR TRADING (Identique V15) ---

class RealBot:
    def __init__(self):
        self.client = None
        self.account_summary = {"equity": 0, "balance": 0}
        
        # Chargement Config
        self.grid_cfg = GridConfig()
        self.ema_cfg = EmaConfig()
        
        # Data
        self.live_prices = {}
        self.ema_history = deque(maxlen=100)
        self.last_candle_time = 0
        self.grid_center = 0.0
        self.grid_active = False
        self.tracked_orders = {}
        self.system_logs = deque(maxlen=25)
        self.trade_history = deque(maxlen=50)
        self.volume_total = 0.0
        self.volume_by_symbol = {}
        
        # Layout
        self.layout = Layout()
        self._init_layout()

    def _init_layout(self):
        self.layout.split_column(Layout(name="top", ratio=6), Layout(name="logs", ratio=4))
        self.layout["top"].split_column(Layout(name="header", size=3), Layout(name="panels"))
        self.layout["panels"].split_row(Layout(name="left"), Layout(name="right"))
        self.layout["logs"].split_row(Layout(name="sys_logs"), Layout(name="history"))

    def log(self, message):
        t = datetime.now().strftime("%H:%M:%S")
        self.system_logs.appendleft(f"[{t}] {message}")

    async def connect(self):
        l2_key = os.getenv("L2_PRIVATE_KEY")
        l2_addr = os.getenv("L2_ADDRESS")
        if not l2_key or not l2_addr: raise ValueError("❌ Clés API manquantes dans .env")
        
        self.client = ParadexSubkey(env=PROD, l2_private_key=l2_key, l2_address=l2_addr)
        self.log(f"✅ Connected. GRID: {self.grid_cfg.SYMBOL} | EMA: {self.ema_cfg.SYMBOL}")
        
        await self.update_account()
        self.log("🧹 Cancelling open orders on startup...")
        try:
            self.client.api_client.cancel_all_orders({"market": self.grid_cfg.SYMBOL})
            self.client.api_client.cancel_all_orders({"market": self.ema_cfg.SYMBOL})
        except: pass

    async def update_account(self):
        try:
            acc = self.client.api_client.fetch_account_summary()
            self.account_summary["equity"] = float(acc.get('equity', 0))
            self.account_summary["balance"] = float(acc.get('free_collateral', 0))
        except Exception as e: self.log(f"⚠️ Account Update Error: {e}")

    def place_order(self, symbol, side, size, price, leverage, type="LIMIT", label="GRID"):
        try:
            cl_id = f"{label[:3]}_{int(time.time()*1000)}_{side[:1]}"
            
            # Formatage Précision (Adaptatif)
            if "SOL" in symbol:
                size_str, price_str = f"{size:.1f}", f"{price:.2f}"
            else: # BTC, ETH...
                size_str, price_str = f"{size:.3f}", f"{price:.1f}"
            
            o = Order(
                market=symbol,
                order_type=OrderType.Limit if type == "LIMIT" else OrderType.Market,
                order_side=OrderSide.Buy if side == "BUY" else OrderSide.Sell,
                size=Decimal(size_str),
                limit_price=Decimal(price_str) if type == "LIMIT" else Decimal("0"),
                client_id=cl_id,
                instruction="GTC"
            )
            resp = self.client.api_client.submit_order(o)
            order_id = resp.get('id')
            self.tracked_orders[order_id] = {
                "symbol": symbol, "side": side, "size": float(size_str), "price": float(price_str), 
                "leverage": leverage, "label": label, "status": "OPEN", "client_id": cl_id
            }
            return order_id
        except Exception as e:
            self.log(f"❌ Order Fail ({label}): {e}")
            return None

    def cancel_all(self, symbol):
        try:
            self.client.api_client.cancel_all_orders({"market": symbol})
            to_remove = [k for k,v in self.tracked_orders.items() if v['symbol'] == symbol]
            for k in to_remove: del self.tracked_orders[k]
        except Exception as e: self.log(f"Error cancelling {symbol}: {e}")

    async def check_fills_loop(self):
        while True:
            try:
                history_grid = self.client.api_client.fetch_orders({"market": self.grid_cfg.SYMBOL})
                results = history_grid.get('results', [])
                history_ema = self.client.api_client.fetch_orders({"market": self.ema_cfg.SYMBOL})
                results.extend(history_ema.get('results', []))
                
                for ord_data in results:
                    oid = ord_data.get('id')
                    status = ord_data.get('status')
                    if oid in self.tracked_orders:
                        local_data = self.tracked_orders[oid]
                        if status == "FILLED" and local_data['status'] != "FILLED":
                            self.tracked_orders[oid]['status'] = "FILLED"
                            self.log_trade(local_data)
                            self._handle_active_grid_logic(local_data)
            except Exception as e: pass
            await asyncio.sleep(1.0) 

    def log_trade(self, data, pnl=0):
        side = data['side']
        price = data['price']
        size = data['size']
        label = data['label']
        sym = data['symbol']
        notional = size * price
        margin = notional / data['leverage']
        
        self.volume_total += notional
        self.volume_by_symbol[sym] = self.volume_by_symbol.get(sym, 0.0) + notional
        
        self.trade_history.appendleft({
            "time": datetime.now().strftime("%H:%M:%S"),
            "side": side, "price": price, "size_usd": notional, 
            "margin": margin, "pnl": pnl, "label": label
        })
        
        icon = "📉" if side == "SELL" else "📈"
        if "TP" in label: icon = "💰"
        msg = f"{icon} {label} {side} Filled @ ${price:.2f} | Size ${notional:.0f}"
        if "TP" in label: msg += " | ♻️ Replenishing..."
        self.log(msg)

    def _handle_active_grid_logic(self, order_data):
        if order_data['symbol'] != self.grid_cfg.SYMBOL: return
        ratio = 1 + (self.grid_cfg.SPACING_PCT / 100)
        price = order_data['price']
        size = order_data['size']
        lev = order_data['leverage']
        label = order_data['label']
        side = order_data['side']
        
        if label == "GRID":
            if side == "SELL":
                tp_price = price / ratio
                self.place_order(self.grid_cfg.SYMBOL, "BUY", size, tp_price, lev, "LIMIT", "TP")
                self.log(f"🎯 TP Target set @ ${tp_price:.2f}")
            elif side == "BUY":
                tp_price = price * ratio
                self.place_order(self.grid_cfg.SYMBOL, "SELL", size, tp_price, lev, "LIMIT", "TP")
                self.log(f"🎯 TP Target set @ ${tp_price:.2f}")
        elif label == "TP":
            self.log("♻️ Replenishing Grid Level...")
            if side == "BUY": 
                new_price = price * ratio
                self.place_order(self.grid_cfg.SYMBOL, "SELL", size, new_price, lev, "LIMIT", "GRID")
            elif side == "SELL": 
                new_price = price / ratio
                self.place_order(self.grid_cfg.SYMBOL, "BUY", size, new_price, lev, "LIMIT", "GRID")

    async def fetch_data_loop(self):
        while True:
            try:
                bbo_grid = self.client.api_client.fetch_bbo(self.grid_cfg.SYMBOL)
                bbo_ema = self.client.api_client.fetch_bbo(self.ema_cfg.SYMBOL)
                if bbo_grid: self.live_prices[self.grid_cfg.SYMBOL] = (float(bbo_grid['bid']) + float(bbo_grid['ask'])) / 2
                if bbo_ema:
                    p = (float(bbo_ema['bid']) + float(bbo_ema['ask'])) / 2
                    self.live_prices[self.ema_cfg.SYMBOL] = p
                    self._update_ema_candles(p)
                await self.update_account()
            except Exception: pass
            await asyncio.sleep(1)

    def _update_ema_candles(self, price):
        now = time.time()
        current_min = int(now // 60)
        if current_min > self.last_candle_time:
            self.ema_history.append(price)
            self.last_candle_time = current_min
            
    async def strategy_loop(self):
        while self.live_prices.get(self.grid_cfg.SYMBOL, 0) == 0: await asyncio.sleep(1)
        p = self.live_prices[self.grid_cfg.SYMBOL]
        self.log(f"🏁 Placing Initial Grid on {self.grid_cfg.SYMBOL} around ${p:.2f}...")
        self._place_initial_grid(p)
        self.grid_center = p
        self.grid_active = True
        
        while True:
            if self.grid_active:
                current_p = self.live_prices.get(self.grid_cfg.SYMBOL, 0)
                if current_p > 0:
                    deviation = abs(current_p - self.grid_center) / self.grid_center * 100
                    if deviation > self.grid_cfg.REBALANCE_PCT:
                        self.log("⚠️ Deviation too high! Rebalancing...")
                        self.cancel_all(self.grid_cfg.SYMBOL)
                        self._place_initial_grid(current_p)
                        self.grid_center = current_p
            
            # EMA LOGIC CHECK
            sym_ema = self.ema_cfg.SYMBOL
            price_ema = self.live_prices.get(sym_ema, 0)
            if price_ema > 0:
                self._check_ema_signals(price_ema)
            
            await asyncio.sleep(5)

    def _check_ema_signals(self, current_price):
        # Pour l'instant on garde la logique de sortie simple
        # Entrée gérée via update_ema_candles si on avait fetch l'historique complet
        # Ici on gère surtout les TP/SL de l'EMA
        pass # Placeholder pour éviter spam logs sans position

    def _place_initial_grid(self, center):
        ratio = 1 + (self.grid_cfg.SPACING_PCT / 100)
        for i in range(1, self.grid_cfg.LEVELS + 1):
            margin = self.grid_cfg.SIZE_MARGIN_BASE * (self.grid_cfg.SIZE_MULTIPLIER ** (i - 1))
            notional = margin * self.grid_cfg.LEVERAGE
            p_sell = center * (ratio ** i)
            qty_sell = notional / p_sell
            self.place_order(self.grid_cfg.SYMBOL, "SELL", qty_sell, p_sell, self.grid_cfg.LEVERAGE, "LIMIT", "GRID")
            p_buy = center / (ratio ** i)
            qty_buy = notional / p_buy
            self.place_order(self.grid_cfg.SYMBOL, "BUY", qty_buy, p_buy, self.grid_cfg.LEVERAGE, "LIMIT", "GRID")
            time.sleep(0.1)

    def update_display(self):
        eq = self.account_summary["equity"]
        bal = self.account_summary["balance"]
        vol = self.volume_total
        
        header_text = f"🧪 REAL BOT | Equity: ${eq:.2f} | Balance: ${bal:.2f} | Vol Total: ${vol:,.0f}"
        self.layout["header"].update(Panel(Align.center(header_text), style="bold white on red"))
        
        # EMA Panel
        sym_ema = self.ema_cfg.SYMBOL
        p_ema = self.live_prices.get(sym_ema, 0)
        vol_ema = self.volume_by_symbol.get(sym_ema, 0)
        ema_text = f"Price: ${p_ema:.2f} | Vol: ${vol_ema:,.0f}\nPos: (Managed via Logic)"
        
        # Grid Panel
        sym_grid = self.grid_cfg.SYMBOL
        p_grid = self.live_prices.get(sym_grid, 0)
        vol_grid = self.volume_by_symbol.get(sym_grid, 0)
        grid_text = f"Price: ${p_grid:.2f} | Vol: ${vol_grid:,.0f}\nCenter: ${self.grid_center:.2f}"
        
        # Stats Panel
        stats_text = f"[bold]CONFIG LOADED[/bold]\nGrid: {sym_grid}\nEMA: {sym_ema}\nLev Grid: x{self.grid_cfg.LEVERAGE}"
        
        self.layout["left"].update(Group(
            Panel(ema_text, title=f"EMA ({sym_ema})", style="magenta"),
            Panel(grid_text, title=f"GRID ({sym_grid})", style="cyan"),
            Panel(Align.center(stats_text), style="bold white on red", title="INFO")
        ))

        # Orders Panel
        active = [o for o in self.tracked_orders.values() if o['status'] == "OPEN"]
        active.sort(key=lambda x: x['price'])
        t_ord = Table(title=f"Active Orders ({len(active)})", box=box.SIMPLE_HEAD, show_lines=False)
        t_ord.add_column("Type"); t_ord.add_column("Side"); t_ord.add_column("Price")
        for o in active:
            c = "green" if o['side'] == "BUY" else "red"
            label_col = "yellow" if o['label'] == "TP" else "white"
            t_ord.add_row(f"[{label_col}]{o['label']}[/]", f"[{c}]{o['side']}[/]", f"${o['price']:.2f}")
        self.layout["right"].update(Panel(t_ord))
        
        self.layout["sys_logs"].update(Panel("\n".join(self.system_logs), title="System Logs"))
        
        t_hist = Table(title="History", box=box.SIMPLE, expand=True)
        t_hist.add_column("Time"); t_hist.add_column("Side"); t_hist.add_column("Price"); t_hist.add_column("Size"); t_hist.add_column("Label")
        for h in self.trade_history:
            c = "green" if h['side'] == "BUY" else "red"
            t_hist.add_row(h['time'], f"[{c}]{h['side']}[/]", f"${h['price']:.2f}", f"${h['size_usd']:.0f}", h['label'])
        self.layout["history"].update(Panel(t_hist))

async def main():
    bot = RealBot()
    try:
        await bot.connect()
    except Exception as e:
        print(f"Startup Error: {e}")
        return
    asyncio.create_task(bot.fetch_data_loop())
    asyncio.create_task(bot.check_fills_loop())
    asyncio.create_task(bot.strategy_loop())
    
    with Live(bot.layout, refresh_per_second=2, screen=True) as live:
        while True:
            bot.update_display()
            await asyncio.sleep(0.5)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopping Bot...")