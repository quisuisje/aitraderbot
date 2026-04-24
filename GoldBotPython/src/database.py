"""
SQLite database module for GoldBotPython.

Tables:
- trades       : Completed trade records
- signals      : Historical signals
- daily_stats  : Daily performance summary
"""
from __future__ import annotations

import sqlite3
import os
from datetime import datetime, date
from typing import List, Dict, Any, Optional

from .logger import setup_logger

log = setup_logger("Database")

DB_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "goldbot.db")


class Database:
    """Thread-safe (via new connection per call) SQLite wrapper."""

    def __init__(self, db_path: str = DB_FILE, config: dict | None = None):
        self.db_path = os.path.abspath(db_path)
        self._connection_timeout = int(
            (config or {}).get("system", {}).get("db_connection_timeout", 10)
        )
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        """Open a new SQLite connection with retry on lock/disk errors."""
        retries = 3
        last_exc = None
        for attempt in range(retries):
            try:
                conn = sqlite3.connect(self.db_path, timeout=self._connection_timeout)
                conn.row_factory = sqlite3.Row
                return conn
            except sqlite3.OperationalError as exc:
                last_exc = exc
                if attempt < retries - 1:
                    import time
                    time.sleep(0.2 * (attempt + 1))
        log.error(f"DB bağlantı hatası ({retries} deneme): {last_exc}")
        raise last_exc

    def _init_db(self):
        """Create tables if they don't exist."""
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS trades (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket          INTEGER UNIQUE,
                    symbol          TEXT,
                    direction       TEXT,
                    open_time       TEXT,
                    close_time      TEXT,
                    open_price      REAL,
                    close_price     REAL,
                    lots            REAL,
                    sl              REAL,
                    tp              REAL,
                    profit          REAL,
                    swap            REAL,
                    commission      REAL,
                    net_profit      REAL,
                    active_signals  TEXT,
                    signal_strength REAL,
                    comment         TEXT,
                    source          TEXT DEFAULT 'bot'
                );

                CREATE TABLE IF NOT EXISTS signals (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp       TEXT,
                    symbol          TEXT,
                    direction       TEXT,
                    strength        REAL,
                    active_signals  TEXT,
                    entry_price     REAL,
                    sl_price        REAL,
                    tp_price        REAL,
                    atr             REAL,
                    traded          INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS daily_stats (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    date            TEXT UNIQUE,
                    start_balance   REAL,
                    end_balance     REAL,
                    total_trades    INTEGER,
                    winning_trades  INTEGER,
                    losing_trades   INTEGER,
                    gross_profit    REAL,
                    gross_loss      REAL,
                    net_profit      REAL,
                    max_drawdown    REAL
                );

                CREATE INDEX IF NOT EXISTS idx_trades_open_time
                    ON trades (open_time);
                CREATE INDEX IF NOT EXISTS idx_trades_ticket
                    ON trades (ticket);
                CREATE INDEX IF NOT EXISTS idx_signals_timestamp
                    ON signals (timestamp);
            """)
        # Migration: add 'source' column if missing (existing databases)
        try:
            with self._connect() as conn:
                cols = [row[1] for row in conn.execute("PRAGMA table_info(trades)").fetchall()]
                if "source" not in cols:
                    conn.execute("ALTER TABLE trades ADD COLUMN source TEXT DEFAULT 'bot'")
                    log.info("DB migration: 'source' column added to trades table.")
        except Exception as exc:
            log.warning(f"DB migration check error: {exc}")

        log.debug(f"Database initialised: {self.db_path}")

    # ------------------------------------------------------------------
    # Trade records
    # ------------------------------------------------------------------

    def insert_trade(self, trade: Dict[str, Any]) -> int:
        """Insert a closed trade. Returns rowid."""
        sql = """
            INSERT OR REPLACE INTO trades
            (ticket, symbol, direction, open_time, close_time,
             open_price, close_price, lots, sl, tp, profit, swap,
             commission, net_profit, active_signals, signal_strength, comment, source)
            VALUES
            (:ticket, :symbol, :direction, :open_time, :close_time,
             :open_price, :close_price, :lots, :sl, :tp, :profit, :swap,
             :commission, :net_profit, :active_signals, :signal_strength, :comment,
             :source)
        """
        if "source" not in trade:
            trade = dict(trade, source="bot")
        try:
            with self._connect() as conn:
                cur = conn.execute(sql, trade)
                return cur.lastrowid
        except Exception as exc:
            log.error(f"insert_trade error: {exc}")
            return -1

    def upsert_trade_open(self, trade: Dict[str, Any]) -> int:
        """
        Insert a trade record when a position opens.
        close_time, close_price, profit, net_profit will be 0/empty until closed.
        Uses INSERT OR IGNORE to avoid overwriting existing records.
        Returns rowid.
        """
        sql = """
            INSERT OR IGNORE INTO trades
            (ticket, symbol, direction, open_time, close_time,
             open_price, close_price, lots, sl, tp, profit, swap,
             commission, net_profit, active_signals, signal_strength, comment, source)
            VALUES
            (:ticket, :symbol, :direction, :open_time, '',
             :open_price, 0.0, :lots, :sl, :tp, 0.0, 0.0,
             0.0, 0.0, :active_signals, :signal_strength, :comment, :source)
        """
        if "source" not in trade:
            trade = dict(trade, source="bot")
        try:
            with self._connect() as conn:
                cur = conn.execute(sql, trade)
                rowid = cur.lastrowid
                log.debug(f"upsert_trade_open: ticket={trade.get('ticket')} rowid={rowid}")
                return rowid
        except Exception as exc:
            log.error(f"upsert_trade_open error: {exc}")
            return -1

    def close_trade(self, ticket: int, close_data: Dict[str, Any]) -> bool:
        """
        Update an existing trade record with close information.
        close_data keys: close_time, close_price, profit, swap, commission,
                         net_profit, comment
        Returns True on success.
        """
        sql = """
            UPDATE trades
            SET close_time=:close_time, close_price=:close_price,
                profit=:profit, swap=:swap, commission=:commission,
                net_profit=:net_profit, comment=:comment
            WHERE ticket=:ticket
        """
        params = dict(close_data)
        params["ticket"] = ticket
        try:
            with self._connect() as conn:
                conn.execute(sql, params)
            log.debug(f"close_trade: ticket={ticket} net_profit={close_data.get('net_profit', 0):.2f}")
            return True
        except Exception as exc:
            log.error(f"close_trade error: {exc}")
            return False

    def get_trades(self, limit: int = 200,
                   from_date: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return most recent *limit* closed trades (with close_price set)."""
        sql = "SELECT * FROM trades WHERE close_price > 0"
        params: list = []
        if from_date:
            sql += " AND open_time >= ?"
            params.append(from_date)
        sql += " ORDER BY open_time DESC LIMIT ?"
        params.append(limit)
        try:
            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            log.error(f"get_trades error: {exc}")
            return []

    def get_daily_trades(self, day: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return trades for *day* (YYYY-MM-DD, defaults to today)."""
        day = day or date.today().isoformat()
        sql = "SELECT * FROM trades WHERE open_time LIKE ? ORDER BY open_time"
        try:
            with self._connect() as conn:
                rows = conn.execute(sql, (f"{day}%",)).fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            log.error(f"get_daily_trades error: {exc}")
            return []

    # ------------------------------------------------------------------
    # Signal log
    # ------------------------------------------------------------------

    def log_signal(self, signal: Dict[str, Any]) -> int:
        """Save a strategy signal."""
        sql = """
            INSERT INTO signals
            (timestamp, symbol, direction, strength, active_signals,
             entry_price, sl_price, tp_price, atr, traded)
            VALUES
            (:timestamp, :symbol, :direction, :strength, :active_signals,
             :entry_price, :sl_price, :tp_price, :atr, :traded)
        """
        try:
            with self._connect() as conn:
                cur = conn.execute(sql, signal)
                return cur.lastrowid
        except Exception as exc:
            log.error(f"log_signal error: {exc}")
            return -1

    def get_recent_signals(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Return last *limit* signals."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM signals ORDER BY timestamp DESC LIMIT ?",
                    (limit,)
                ).fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            log.error(f"get_recent_signals error: {exc}")
            return []

    # ------------------------------------------------------------------
    # Statistics helpers
    # ------------------------------------------------------------------

    def upsert_daily_stats(self, stats: Dict[str, Any]):
        """Insert or update daily stats."""
        sql = """
            INSERT OR REPLACE INTO daily_stats
            (date, start_balance, end_balance, total_trades, winning_trades,
             losing_trades, gross_profit, gross_loss, net_profit, max_drawdown)
            VALUES
            (:date, :start_balance, :end_balance, :total_trades, :winning_trades,
             :losing_trades, :gross_profit, :gross_loss, :net_profit, :max_drawdown)
        """
        try:
            with self._connect() as conn:
                conn.execute(sql, stats)
        except Exception as exc:
            log.error(f"upsert_daily_stats error: {exc}")

    def get_performance_stats(self) -> Dict[str, Any]:
        """
        Compute aggregate performance metrics from the trades table.

        Returns dict with: total_trades, win_rate, profit_factor,
        max_drawdown, gross_profit, gross_loss, net_profit, sharpe_ratio
        Only counts trades that have been closed (close_price > 0).
        """
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT net_profit FROM trades WHERE close_price > 0 ORDER BY open_time"
                ).fetchall()
        except Exception as exc:
            log.error(f"get_performance_stats DB error: {exc}")
            rows = []

        profits = [r["net_profit"] for r in rows]
        total = len(profits)
        if total == 0:
            return {
                "total_trades": 0, "win_rate": 0.0,
                "profit_factor": 0.0, "max_drawdown": 0.0,
                "gross_profit": 0.0, "gross_loss": 0.0,
                "net_profit": 0.0, "sharpe_ratio": 0.0,
            }

        wins = [p for p in profits if p > 0]
        losses = [p for p in profits if p < 0]
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        net_profit = sum(profits)
        win_rate = len(wins) / total * 100 if total else 0.0
        # JSON does not support Infinity; cap when there are no losing trades.
        if gross_loss > 0:
            profit_factor = gross_profit / gross_loss
        else:
            profit_factor = 999.99 if gross_profit > 0 else 0.0

        # Equity curve for drawdown and Sharpe
        equity = 0.0
        peak = 0.0
        max_dd = 0.0
        returns = []
        for p in profits:
            equity += p
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak * 100 if peak > 0 else 0
            max_dd = max(max_dd, dd)
            returns.append(p)

        import numpy as np
        sharpe = 0.0
        if len(returns) > 1:
            arr = np.array(returns)
            std = arr.std()
            if std > 0:
                sharpe = (arr.mean() / std) * (252 ** 0.5)

        return {
            "total_trades": total,
            "win_rate": round(win_rate, 2),
            "profit_factor": round(profit_factor, 2),
            "max_drawdown": round(max_dd, 2),
            "gross_profit": round(gross_profit, 2),
            "gross_loss": round(gross_loss, 2),
            "net_profit": round(net_profit, 2),
            "sharpe_ratio": round(sharpe, 2),
        }

    def get_equity_curve(self, days: int = 90) -> List[Dict[str, Any]]:
        """Return (open_time, cumulative_net_profit) pairs for closed trades."""
        sql = """
            SELECT open_time, net_profit FROM trades
            WHERE close_price > 0
            ORDER BY open_time
        """
        try:
            with self._connect() as conn:
                rows = conn.execute(sql).fetchall()
        except Exception as exc:
            log.error(f"get_equity_curve error: {exc}")
            return []
        cumulative = 0.0
        result = []
        for r in rows:
            np_val = r["net_profit"]
            if np_val is None:
                continue
            try:
                cumulative += float(np_val)
            except (TypeError, ValueError):
                continue
            result.append({"time": r["open_time"], "equity": round(cumulative, 2)})
        return result

    def get_daily_pnl(self, days: int = 30) -> List[Dict[str, Any]]:
        """Return daily PnL aggregation for closed trades (last *days* days)."""
        sql = """
            SELECT substr(close_time, 1, 10) AS day,
                   SUM(net_profit) AS pnl,
                   COUNT(*) AS trades
            FROM trades
            WHERE close_price > 0 AND close_time != '' AND close_time IS NOT NULL
            GROUP BY day
            ORDER BY day DESC
            LIMIT ?
        """
        try:
            with self._connect() as conn:
                rows = conn.execute(sql, (days,)).fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            log.error(f"get_daily_pnl error: {exc}")
            return []

    def sync_mt5_deals(self, deals: List[Dict[str, Any]], bot_magic: int = 20240101) -> int:
        """
        Sync a list of MT5 deal dicts into the trades table.
        Deals with magic == bot_magic → source='bot', else source='manual'.
        Only inserts/replaces closed deals (entry+exit matched).
        Returns number of records upserted.
        """
        # Group deals by position_id to match open+close pairs
        from collections import defaultdict
        by_pos: Dict[int, list] = defaultdict(list)
        for d in deals:
            pid = d.get("position_id", 0) or d.get("ticket", 0)
            by_pos[pid].append(d)

        upserted = 0
        for pid, pos_deals in by_pos.items():
            # Separate entry (IN) and exit (OUT) deals
            # deal_entry: 0=IN (open), 1=OUT (close), 2=INOUT
            entries = [d for d in pos_deals if d.get("entry", -1) in (0, 2)]
            exits   = [d for d in pos_deals if d.get("entry", -1) in (1, 2)]
            if not entries:
                continue
            entry = entries[0]
            direction = "BUY" if entry.get("type", 0) == 0 else "SELL"
            magic = entry.get("magic", 0) or 0
            source = "bot" if int(magic) == int(bot_magic) else "manual"
            open_ts = entry.get("time", 0) or 0
            open_time = datetime.fromtimestamp(open_ts).strftime("%Y-%m-%d %H:%M:%S") if open_ts else ""
            open_price = float(entry.get("price", 0) or 0)
            lots = float(entry.get("volume", 0) or 0)
            symbol = str(entry.get("symbol", "XAUUSD") or "XAUUSD")
            ticket = int(pid)

            if exits:
                ex = exits[-1]
                close_ts = ex.get("time", 0) or 0
                close_time = datetime.fromtimestamp(close_ts).strftime("%Y-%m-%d %H:%M:%S") if close_ts else ""
                close_price = float(ex.get("price", 0) or 0)
                profit = sum(float(d.get("profit", 0) or 0) for d in pos_deals)
                swap   = sum(float(d.get("swap",   0) or 0) for d in pos_deals)
                commission = sum(float(d.get("commission", 0) or 0) for d in pos_deals)
                net_profit = profit + swap + commission
                comment = str(ex.get("comment", "") or "")
                trade = {
                    "ticket": ticket, "symbol": symbol, "direction": direction,
                    "open_time": open_time, "close_time": close_time,
                    "open_price": open_price, "close_price": close_price,
                    "lots": lots, "sl": 0.0, "tp": 0.0,
                    "profit": profit, "swap": swap, "commission": commission,
                    "net_profit": net_profit,
                    "active_signals": "", "signal_strength": 0.0,
                    "comment": comment, "source": source,
                }
                self.insert_trade(trade)
            else:
                # Open position (no exit yet): upsert_trade_open
                trade = {
                    "ticket": ticket, "symbol": symbol, "direction": direction,
                    "open_time": open_time, "open_price": open_price,
                    "lots": lots, "sl": 0.0, "tp": 0.0,
                    "active_signals": "", "signal_strength": 0.0,
                    "comment": str(entry.get("comment", "") or ""),
                    "source": source,
                }
                self.upsert_trade_open(trade)
            upserted += 1

        log.debug(f"sync_mt5_deals: {upserted} positions processed from {len(deals)} deals.")
        return upserted

    def get_best_worst_hours(self) -> Dict[str, Any]:
        """Return best and worst trading hours based on closed trades."""
        sql = """
            SELECT
                CAST(substr(open_time, 12, 2) AS INTEGER) AS hour,
                COUNT(*) AS trades,
                SUM(net_profit) AS total_pnl,
                AVG(net_profit) AS avg_pnl,
                SUM(CASE WHEN net_profit > 0 THEN 1 ELSE 0 END) AS wins
            FROM trades
            WHERE close_price > 0
            GROUP BY hour
            ORDER BY avg_pnl DESC
        """
        try:
            with self._connect() as conn:
                rows = conn.execute(sql).fetchall()
            data = [dict(r) for r in rows]
            best  = data[0]  if data else {}
            worst = data[-1] if len(data) > 1 else {}
            return {"by_hour": data, "best_hour": best, "worst_hour": worst}
        except Exception as exc:
            log.error(f"get_best_worst_hours error: {exc}")
            return {"by_hour": [], "best_hour": {}, "worst_hour": {}}
