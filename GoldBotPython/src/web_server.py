"""
FastAPI web server for GoldBotPython.

Provides REST endpoints for remote monitoring and control.
Runs in a background daemon thread (uvicorn) alongside the PyQt5 UI.

Endpoints (GET – no auth, POST – password required):
  GET  /             – serve index.html
  GET  /status       – price, balance, equity, daily_pnl, spread,
                       bot_running, mt5_connected, positions, signal_scores
  GET  /trades       – last 20 closed trades
  GET  /chart        – last 100 candles
  GET  /strategy_visual – M5 candles + full indicators + strategy status
  GET  /config       – current configuration
  POST /start        – password check → start bot
  POST /stop         – password check → stop bot
  POST /close_all    – password check → close all positions
  POST /config       – password check → save config
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

def sanitize(obj):
    """Recursively replace NaN/Infinity float values with 0.0 for JSON safety."""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [sanitize(i) for i in obj]
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return 0.0
        return obj
    return obj


try:
    from fastapi import FastAPI, HTTPException, Request, Query
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse, JSONResponse
    import uvicorn
    WEB_AVAILABLE = True
except ImportError:
    WEB_AVAILABLE = False

from .bot_state import BotState
from .logger import setup_logger

log = setup_logger("WebServer")

_WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
_CONFIG_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "config.json"))


def _read_config_file() -> Dict[str, Any]:
    """Read config.json from disk and return whole payload."""
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def _write_config_file(cfg: Dict[str, Any]) -> None:
    """Persist config.json to disk."""
    with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)



# ──────────────────────────────────────────────────────────────────────────────
# Password helper
# ──────────────────────────────────────────────────────────────────────────────

def _get_web_password(bot_state: BotState) -> str:
    """Read web.password from the current config snapshot."""
    try:
        cfg = bot_state.get_config()
        return str(cfg.get("web", {}).get("password", ""))
    except Exception:
        return ""


def _check_password(provided: str, expected: str) -> bool:
    if not expected:
        return True  # no password configured → allow
    return provided == expected


# ──────────────────────────────────────────────────────────────────────────────
# FastAPI application factory
# ──────────────────────────────────────────────────────────────────────────────

_DEFAULT_SCORES = {"H1": 0, "M15": 0, "M5": 0, "M1": 0}

_VALID_TF = {"M1", "M5", "M15", "M30", "H1"}

# ── Extended status cache (TTL config'den okunur: system.web_cache_ttl_seconds) ──
_ext_cache: Dict[str, Any] = {"data": {}, "ts": 0.0}
_ext_cache_lock = threading.Lock()
_EXT_TTL = 5.0  # default; start_web_server() tarafından config'den override edilir


def _resolve_symbol(bot_state: BotState) -> str:
    """Return the configured trading symbol, falling back to GOLD."""
    try:
        cfg = bot_state.get_config()
        return str(cfg.get("trading", {}).get("symbol", "GOLD") or "GOLD")
    except Exception:
        return "GOLD"


def _compute_ext_status_sync(bot_state, db, mt5_connector) -> Dict[str, Any]:
    """Compute Trendbox-only extended status from MT5 (called in executor). Cached for 5 s."""
    result: Dict[str, Any] = {
        "atr_status": "NORMAL",
        "atr_current": None,
        "atr_average": None,
        "session_active": False,
        "cooldown_active": False,
        "signal_history": [],
    }
    try:
        import MetaTrader5 as _mt5e
        import pandas as _pde

        # ── ATR status (M5) — Trendbox volatilite filtresi ───────────────────
        try:
            _sym = _resolve_symbol(bot_state)
            _mt5e.symbol_select(_sym, True)
            _m5r = _mt5e.copy_rates_from_pos(_sym, _mt5e.TIMEFRAME_M5, 0, 50)
            if _m5r is not None and len(_m5r) >= 20:
                _dfm5 = _pde.DataFrame(_m5r)
                _c5 = _dfm5["close"]; _h5 = _dfm5["high"]; _l5 = _dfm5["low"]
                _tr5 = _pde.concat(
                    [_h5 - _l5, (_h5 - _c5.shift(1)).abs(), (_l5 - _c5.shift(1)).abs()],
                    axis=1,
                ).max(axis=1)
                _atr5    = _tr5.ewm(alpha=1/14, adjust=False).mean()
                _cur_atr = float(_atr5.iloc[-1])
                _avg_atr = float(_atr5.iloc[-20:].mean())
                result["atr_current"] = _cur_atr
                result["atr_average"] = _avg_atr
                try:
                    _cfg = bot_state.get_config()
                    _vf  = _cfg.get("strategy", {}).get("volatility_filter", {})
                    _max_m = float(_vf.get("atr_max_multiplier", 2.0))
                    _min_m = float(_vf.get("atr_min_multiplier", 0.5))
                except Exception:
                    _max_m, _min_m = 2.0, 0.5
                if _cur_atr > _avg_atr * _max_m:
                    result["atr_status"] = "HIGH"
                elif _cur_atr < _avg_atr * _min_m:
                    result["atr_status"] = "LOW"
                else:
                    result["atr_status"] = "NORMAL"
        except Exception:
            pass

    except Exception:
        pass

    # ── Session active ─────────────────────────────────────────────────────────
    try:
        from datetime import datetime as _dt
        _now = _dt.utcnow()
        _hm  = _now.hour * 60 + _now.minute
        _cfg2 = bot_state.get_config()
        _filt = _cfg2.get("filters", {})

        def _to_min(s):
            try:
                _p = str(s).split(":")
                return int(_p[0]) * 60 + int(_p[1])
            except Exception:
                return -1

        _lon_s = _to_min(_filt.get("london_start", "08:00"))
        _lon_e = _to_min(_filt.get("london_end",   "09:00"))
        _ny_s  = _to_min(_filt.get("ny_start",     "13:00"))
        _ny_e  = _to_min(_filt.get("ny_end",        "14:00"))
        result["session_active"] = (_lon_s <= _hm <= _lon_e) or (_ny_s <= _hm <= _ny_e)
    except Exception:
        pass

    # ── Cooldown active ────────────────────────────────────────────────────────
    try:
        _sig     = bot_state.get_signal()
        _last_ts = _sig.get("timestamp") or _sig.get("time")
        _ts_val  = 0.0
        if _last_ts is not None:
            _cfg3  = bot_state.get_config()
            _cd    = float(_cfg3.get("strategy", {}).get("cooldown_seconds", 30))
            if isinstance(_last_ts, (int, float)):
                _ts_val = float(_last_ts)
            else:
                _s = str(_last_ts)
                try:
                    # ISO-8601 (datetime.isoformat())
                    _ts_val = datetime.fromisoformat(_s.replace("Z", "+00:00")).timestamp()
                except ValueError:
                    try:
                        _ts_val = float(_s)
                    except ValueError:
                        _ts_val = 0.0
            result["cooldown_active"] = (time.time() - _ts_val) < _cd if _ts_val > 0 else False
    except Exception:
        result["cooldown_active"] = False

    # ── Signal history ─────────────────────────────────────────────────────────
    try:
        _sigs = db.get_recent_signals(limit=10)
        for _s in _sigs:
            result["signal_history"].append({
                "time":      _s.get("timestamp", ""),
                "direction": _s.get("direction", ""),
                "score":     float(_s.get("strength", 0) or 0),
                "executed":  bool(_s.get("traded", 0)),
                "reason":    "" if _s.get("traded", 0) else str(_s.get("active_signals", "") or ""),
            })
    except Exception:
        pass

    return result


def _add_indicators(candles: list, ema_period: int = 34,
                    atr_mult: float = 1.6, rsi_period: int = 14) -> list:
    """Attach Trendbox indicators to each candle: EMA(34), ATR channel, RSI(14)."""
    n = len(candles)
    if n == 0:
        return candles

    closes = [float(c.get("close", 0) or 0) for c in candles]
    highs  = [float(c.get("high",  0) or 0) for c in candles]
    lows   = [float(c.get("low",   0) or 0) for c in candles]

    # EMA(34)
    k = 2.0 / (ema_period + 1)
    ema34, val = [], None
    for v in closes:
        val = v if val is None else v * k + val * (1 - k)
        ema34.append(val)

    # ATR(14) — Wilder EMA of True Range
    atr_k = 1.0 / 14
    atr_vals = [None] * n
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i]  - closes[i - 1]),
        )
        if atr_vals[i - 1] is None:
            atr_vals[i] = tr
        else:
            atr_vals[i] = tr * atr_k + atr_vals[i - 1] * (1 - atr_k)

    # ATR kanalı
    atr_upper = [
        (ema34[i] + atr_vals[i] * atr_mult) if atr_vals[i] is not None else None
        for i in range(n)
    ]
    atr_lower = [
        (ema34[i] - atr_vals[i] * atr_mult) if atr_vals[i] is not None else None
        for i in range(n)
    ]

    # RSI(14) — Wilder smoothing
    rsi = [None] * n
    if n > rsi_period:
        gains  = [max(closes[i] - closes[i - 1], 0) for i in range(1, n)]
        losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, n)]
        ag = sum(gains[:rsi_period])  / rsi_period
        al = sum(losses[:rsi_period]) / rsi_period
        for i in range(rsi_period, n):
            ag = (ag * (rsi_period - 1) + gains[i - 1])  / rsi_period
            al = (al * (rsi_period - 1) + losses[i - 1]) / rsi_period
            rsi[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)

    result = []
    for i, c in enumerate(candles):
        item = dict(c)
        item["ema34"]     = ema34[i]
        item["atr_upper"] = atr_upper[i]
        item["atr_lower"] = atr_lower[i]
        item["rsi"]       = rsi[i]
        item["atr"]       = atr_vals[i]
        result.append(item)
    return result


def create_app(bot_state: BotState, db, mt5_connector=None) -> "FastAPI":
    """Create and configure the FastAPI application."""

    app = FastAPI(
        title="GoldBotPython Web Interface",
        docs_url=None,
        redoc_url=None,
    )

    # CORS – open to all browsers
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── GET / ─────────────────────────────────────────────────────────────────

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index():
        try:
            html_path = os.path.join(_WEB_DIR, "index.html")
            if os.path.exists(html_path):
                with open(html_path, "r", encoding="utf-8") as f:
                    return HTMLResponse(f.read())
            return HTMLResponse("<h1>GoldBot – index.html bulunamadı</h1>", status_code=404)
        except Exception as exc:
            log.error(f"GET / error: {exc}")
            return HTMLResponse("<h1>Sunucu hatası</h1>", status_code=500)

    # ── GET /status ───────────────────────────────────────────────────────────

    @app.get("/status")
    async def get_status():
        try:
            st = bot_state.get_status()
            signal = bot_state.get_signal()
            loop = asyncio.get_running_loop()
            sym = _resolve_symbol(bot_state)

            # Positions: her istek geldiğinde MT5'ten taze veri çek
            try:
                import MetaTrader5 as _mt5_status
                def _fetch_positions_status():
                    pos_list = _mt5_status.positions_get(symbol=sym)
                    if pos_list is None:
                        return []
                    return [p._asdict() for p in pos_list]
                positions = await loop.run_in_executor(None, _fetch_positions_status)
            except Exception as _pos_exc:
                log.warning(f"MT5 positions fetch error: {_pos_exc}")
                positions = []

            # Fetch margin / free_margin from MT5 account info
            margin = float(st.get("margin", 0) or 0)
            free_margin = float(st.get("free_margin", 0) or 0)
            if mt5_connector is not None and mt5_connector.is_connected:
                try:
                    import MetaTrader5 as _mt5_acc
                    def _get_account_info():
                        info = _mt5_acc.account_info()
                        if info:
                            return float(info.margin or 0), float(info.margin_free or 0)
                        return 0.0, 0.0
                    margin, free_margin = await loop.run_in_executor(None, _get_account_info)
                except Exception as _acc_exc:
                    log.warning(f"MT5 account_info fetch error: {_acc_exc}")

            # Normalise signal scores – strategy may use different key names
            raw_scores = (
                signal.get("signal_scores")
                or signal.get("timeframe_scores")
                or signal.get("scores")
                or {}
            )
            # Always return all four keys with a 0 default so the UI never
            # receives an empty object.
            scores = {**_DEFAULT_SCORES, **{k: v for k, v in raw_scores.items()
                                             if k in _DEFAULT_SCORES}}

            # ── Extended indicators (cached 5 s, thread-safe) ──────────────
            now_ts = time.time()
            with _ext_cache_lock:
                _cache_stale = (
                    now_ts - _ext_cache["ts"] >= _EXT_TTL
                    or not _ext_cache["data"]
                )
                _cached_ext = _ext_cache.get("data", {})
            if _cache_stale:
                try:
                    ext = await loop.run_in_executor(
                        None,
                        lambda: _compute_ext_status_sync(bot_state, db, mt5_connector)
                    )
                    with _ext_cache_lock:
                        _ext_cache["data"] = ext
                        _ext_cache["ts"]   = now_ts
                except Exception as _ext_exc:
                    log.warning(f"Extended status compute error: {_ext_exc}")
                    ext = _cached_ext
            else:
                ext = _cached_ext

            return sanitize({
                "price":                st.get("current_price", 0),
                "current_price":        st.get("current_price", 0),
                "balance":              st.get("balance", 0),
                "equity":               st.get("equity", 0),
                "daily_pnl":            st.get("daily_pnl", 0),
                "spread":               st.get("spread", 0),
                "bot_running":          st.get("is_running", False),
                "mt5_connected":        st.get("is_connected", False),
                "is_running":           st.get("is_running", False),
                "is_connected":         st.get("is_connected", False),
                "running":              st.get("is_running", False),
                "positions":            positions,
                "open_positions":       positions,
                "open_positions_count": len(positions),
                "margin":               margin,
                "free_margin":          free_margin,
                "signal_scores":        scores,
                "timeframe_scores":     scores,
                "last_signal":          signal,
                # Trendbox — ATR volatilite durumu
                "atr_status":           ext.get("atr_status", "NORMAL"),
                "atr_current":          ext.get("atr_current"),
                "atr_average":          ext.get("atr_average"),
                "session_active":       ext.get("session_active", False),
                "cooldown_active":      ext.get("cooldown_active", False),
                "signal_history":       ext.get("signal_history", []),
            })
        except Exception as exc:
            log.error(f"GET /status error: {exc}")
            return {
                "price": 0, "current_price": 0, "balance": 0, "equity": 0,
                "daily_pnl": 0, "spread": 0, "bot_running": False,
                "mt5_connected": False, "is_running": False, "is_connected": False,
                "running": False, "positions": [], "open_positions": [],
                "open_positions_count": 0, "margin": 0, "free_margin": 0,
                "signal_scores": dict(_DEFAULT_SCORES),
                "timeframe_scores": dict(_DEFAULT_SCORES), "last_signal": {},
                "atr_status": "NORMAL", "atr_current": None, "atr_average": None,
                "session_active": False, "cooldown_active": False, "signal_history": [],
            }

    # ── GET /positions ────────────────────────────────────────────────────────

    @app.get("/positions")
    async def get_positions():
        try:
            # Her istek geldiğinde MT5'ten taze veri çek
            import MetaTrader5 as _mt5_pos
            loop = asyncio.get_running_loop()
            sym = _resolve_symbol(bot_state)
            def _fetch_positions():
                try:
                    pos_list = _mt5_pos.positions_get(symbol=sym)
                    if pos_list is None:
                        return []
                    result = []
                    for p in pos_list:
                        result.append({
                            "ticket":     p.ticket,
                            "type":       p.type,
                            "volume":     p.volume,
                            "price_open": p.price_open,
                            "sl":         p.sl,
                            "tp":         p.tp,
                            "profit":     p.profit,
                            "symbol":     p.symbol,
                            "comment":    p.comment,
                        })
                    return result
                except Exception:
                    return []
            positions = await loop.run_in_executor(None, _fetch_positions)
            return sanitize(positions)
        except Exception as exc:
            log.error(f"GET /positions error: {exc}")
            return []

    # ── GET /trades ───────────────────────────────────────────────────────────

    @app.get("/trades")
    async def get_trades():
        try:
            # Sync recent MT5 deal history into DB so results are up-to-date
            if mt5_connector is not None and mt5_connector.is_connected:
                try:
                    loop = asyncio.get_running_loop()
                    deals = await loop.run_in_executor(
                        None, mt5_connector.get_deal_history
                    )
                    if deals:
                        await loop.run_in_executor(
                            None, lambda: db.sync_mt5_deals(deals)
                        )
                except Exception as _sync_exc:
                    log.warning(f"MT5 deal sync error: {_sync_exc}")
            trades = db.get_trades(limit=20)
            return sanitize(trades)
        except Exception as exc:
            log.error(f"GET /trades error: {exc}")
            return []

    # ── GET /chart ────────────────────────────────────────────────────────────

    @app.get('/chart')
    async def get_chart(tf: str = 'M5'):
        """Dominant Strategy - Trendbox: EMA(34), ATR kanalı, RSI(14)."""
        try:
            import MetaTrader5 as mt5
            import pandas as pd
            timeframes = {
                'M1': mt5.TIMEFRAME_M1,
                'M5': mt5.TIMEFRAME_M5,
                'M15': mt5.TIMEFRAME_M15,
                'M30': mt5.TIMEFRAME_M30,
                'H1': mt5.TIMEFRAME_H1,
            }
            tf_val = timeframes.get(tf, mt5.TIMEFRAME_M5)
            sym = _resolve_symbol(bot_state)
            mt5.symbol_select(sym, True)
            rates = mt5.copy_rates_from_pos(sym, tf_val, 0, 200)
            if rates is None or len(rates) == 0:
                return {'candles': [], 'error': 'Veri yok'}
            df = pd.DataFrame(rates)
            df['time'] = df['time'].astype(int)

            # Trendbox bileşenleri
            df['ema34'] = df['close'].ewm(span=34, adjust=False).mean()
            prev_c = df['close'].shift(1)
            tr = pd.concat([
                df['high'] - df['low'],
                (df['high'] - prev_c).abs(),
                (df['low']  - prev_c).abs(),
            ], axis=1).max(axis=1)
            df['atr'] = tr.ewm(alpha=1/14, adjust=False).mean()
            df['atr_upper'] = df['ema34'] + df['atr'] * 1.6
            df['atr_lower'] = df['ema34'] - df['atr'] * 1.6
            delta = df['close'].diff()
            gain  = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
            loss  = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
            df['rsi'] = 100 - (100 / (1 + gain / loss.replace(0, 1e-9)))

            df = df.fillna(0)
            cols = ['time', 'open', 'high', 'low', 'close', 'tick_volume',
                    'ema34', 'atr_upper', 'atr_lower', 'rsi', 'atr']
            candles = df[cols].to_dict('records')
            return {'candles': candles, 'error': None}
        except Exception as e:
            return {'candles': [], 'error': str(e)}

    # ── GET /strategy_visual ─────────────────────────────────────────────────

    @app.get("/strategy_visual")
    async def get_strategy_visual():
        try:
            import MetaTrader5 as _mt5v
            import pandas as _pd
            import numpy as _np

            loop = asyncio.get_running_loop()

            sym = _resolve_symbol(bot_state)

            def _compute():
                """Dominant Strategy - TRENDBOX: EMA(34) + ATR kanalı + RSI(14)."""
                out = {
                    "candles":         [],
                    "strategy_status": {},
                    "open_positions":  [],
                    "signal_history":  [],
                    "avg_atr":         0.0,
                    "error":           None,
                }

                # ── 1. M5 candles + Trendbox indikatörleri ───────────────────
                try:
                    _mt5v.symbol_select(sym, True)
                    rates_m5 = _mt5v.copy_rates_from_pos(sym, _mt5v.TIMEFRAME_M5, 0, 150)
                    df_m5 = _pd.DataFrame(rates_m5) if rates_m5 is not None and len(rates_m5) > 0 else _pd.DataFrame()
                except Exception as _e:
                    df_m5 = _pd.DataFrame()
                    out["error"] = f"M5 fetch error: {_e}"

                if len(df_m5) > 0:
                    try:
                        df_m5["time"] = df_m5["time"].astype(int)
                        c = df_m5["close"]
                        h = df_m5["high"]
                        l = df_m5["low"]

                        # EMA(34) — Trendbox trend temeli
                        ema34_s = c.ewm(span=34, adjust=False).mean()

                        # ATR(14) + kanallar
                        _prev_c = c.shift(1)
                        _tr     = _pd.concat([
                            h - l,
                            (h - _prev_c).abs(),
                            (l - _prev_c).abs(),
                        ], axis=1).max(axis=1)
                        atr_s       = _tr.ewm(alpha=1/14, adjust=False).mean()
                        atr_upper_s = ema34_s + atr_s * 1.6
                        atr_lower_s = ema34_s - atr_s * 1.6

                        avg_atr = float(atr_s.iloc[-20:].mean()) if len(atr_s) >= 20 else float(atr_s.mean())
                        out["avg_atr"] = avg_atr

                        # RSI(14) — momentum
                        _delta = c.diff()
                        _gain  = _delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
                        _loss  = (-_delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
                        rsi_s  = 100 - (100 / (1 + _gain / _loss.replace(0, _np.nan)))

                        _nn    = len(df_m5)
                        _start = max(0, _nn - 100)
                        candles = []
                        for _i in range(_start, _nn):
                            _row = df_m5.iloc[_i]
                            candles.append({
                                "time":       int(_row["time"]),
                                "open":       float(_row["open"]),
                                "high":       float(_row["high"]),
                                "low":        float(_row["low"]),
                                "close":      float(_row["close"]),
                                "volume":     int(_row.get("tick_volume", _row.get("real_volume", 0))),
                                "ema34":      float(ema34_s.iloc[_i]),
                                "atr_upper":  None if _pd.isna(atr_upper_s.iloc[_i]) else float(atr_upper_s.iloc[_i]),
                                "atr_lower":  None if _pd.isna(atr_lower_s.iloc[_i]) else float(atr_lower_s.iloc[_i]),
                                "rsi":        None if _pd.isna(rsi_s.iloc[_i])       else float(rsi_s.iloc[_i]),
                                "atr":        float(atr_s.iloc[_i]),
                            })
                        out["candles"] = candles

                    except Exception as _e:
                        out["error"] = f"M5 indicator error: {_e}"

                # ── 2. ATR volatilite durumu ───────────────────────────────────
                atr_status = "NORMAL"
                try:
                    if out["candles"] and out["avg_atr"] > 0:
                        _cur_atr = out["candles"][-1]["atr"]
                        _avg     = out["avg_atr"]
                        try:
                            _vf_cfg = bot_state.get_config().get("strategy", {}).get("volatility_filter", {}) or {}
                            _max_m  = float(_vf_cfg.get("atr_max_multiplier", 2.0))
                            _min_m  = float(_vf_cfg.get("atr_min_multiplier", 0.5))
                        except Exception:
                            _max_m, _min_m = 2.0, 0.5
                        if _cur_atr > _avg * _max_m:
                            atr_status = "HIGH"
                        elif _cur_atr < _avg * _min_m:
                            atr_status = "LOW"
                except Exception:
                    pass

                # ── 3. Trendbox sinyal skoru ───────────────────────────────────
                current_score = 0.0
                signal_dir    = "NONE"
                try:
                    _last_sig = bot_state.get_signal()
                    if _last_sig:
                        _raw_sc = (
                            _last_sig.get("signal_scores")
                            or _last_sig.get("timeframe_scores")
                            or _last_sig.get("scores")
                            or {}
                        )
                        current_score = float(sum(_raw_sc.values())) if _raw_sc else float(_last_sig.get("strength", 0) or 0)
                        _sd = _last_sig.get("direction") or _last_sig.get("signal")
                        signal_dir = _sd if _sd in ("BUY", "SELL") else "NONE"
                except Exception:
                    pass

                out["strategy_status"] = {
                    "atr_status":    atr_status,
                    "current_score": current_score,
                    "signal":        signal_dir,
                }

                # ── 4. Open positions ──────────────────────────────────────────
                try:
                    _pos_list = _mt5v.positions_get(symbol=sym)
                    if _pos_list:
                        for _p in _pos_list:
                            out["open_positions"].append({
                                "ticket":      int(_p.ticket),
                                "direction":   "BUY" if _p.type == 0 else "SELL",
                                "entry_price": float(_p.price_open),
                                "sl":          float(_p.sl),
                                "tp":          float(_p.tp),
                                "profit":      float(_p.profit),
                            })
                except Exception:
                    pass

                # ── 5. Signal history (son 10) ─────────────────────────────────
                try:
                    _sigs = db.get_recent_signals(limit=10)
                    for _s in _sigs:
                        out["signal_history"].append({
                            "time":      _s.get("timestamp", ""),
                            "direction": _s.get("direction", ""),
                            "score":     float(_s.get("strength", 0) or 0),
                            "executed":  bool(_s.get("traded", 0)),
                            "reason":    "" if _s.get("traded", 0) else str(_s.get("active_signals", "") or ""),
                        })
                except Exception:
                    pass

                return out

            data = await loop.run_in_executor(None, _compute)
            return sanitize(data)

        except Exception as exc:
            log.error(f"GET /strategy_visual error: {exc}")
            return {
                "candles": [], "strategy_status": {}, "open_positions": [],
                "signal_history": [], "avg_atr": 0.0, "error": str(exc),
            }

    # ── GET /config ───────────────────────────────────────────────────────────

    @app.get("/config")
    async def get_config():
        try:
            return _read_config_file()
        except Exception as exc:
            log.error(f"GET /config error: {exc}")
            return JSONResponse({"detail": str(exc)}, status_code=500)

    # ── POST /start ───────────────────────────────────────────────────────────

    @app.post("/start")
    async def bot_start(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            pwd = str(body.get("password", ""))
            expected = _get_web_password(bot_state)
            if not _check_password(pwd, expected):
                return JSONResponse({"detail": "Yanlış şifre"}, status_code=401)
            fn = bot_state.get_start_bot_fn()
            if fn:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(None, fn)
                await asyncio.sleep(0.5)   # let state propagate
                st = bot_state.get_status()
                return sanitize({"status": "ok", "message": "Bot başlatıldı", **st})
            return JSONResponse({"detail": "Bot kontrol edilemiyor"}, status_code=503)
        except Exception as exc:
            log.error(f"POST /start error: {exc}")
            return JSONResponse({"detail": str(exc)}, status_code=500)

    # ── POST /stop ────────────────────────────────────────────────────────────

    @app.post("/stop")
    async def bot_stop(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            pwd = str(body.get("password", ""))
            expected = _get_web_password(bot_state)
            if not _check_password(pwd, expected):
                return JSONResponse({"detail": "Yanlış şifre"}, status_code=401)
            fn = bot_state.get_stop_bot_fn()
            if fn:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(None, fn)
                await asyncio.sleep(0.5)   # let state propagate
                st = bot_state.get_status()
                return sanitize({"status": "ok", "message": "Bot durduruldu", **st})
            return JSONResponse({"detail": "Bot kontrol edilemiyor"}, status_code=503)
        except Exception as exc:
            log.error(f"POST /stop error: {exc}")
            return JSONResponse({"detail": str(exc)}, status_code=500)

    # ── POST /close_all ───────────────────────────────────────────────────────

    @app.post("/close_all")
    async def bot_close_all(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            pwd = str(body.get("password", ""))
            expected = _get_web_password(bot_state)
            if not _check_password(pwd, expected):
                return JSONResponse({"detail": "Yanlış şifre"}, status_code=401)
            fn = bot_state.get_close_all_fn()
            if fn:
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(None, fn)
                return {"status": "ok", "message": "Tüm pozisyonlar kapatılıyor"}
            return JSONResponse({"detail": "Bot kontrol edilemiyor"}, status_code=503)
        except Exception as exc:
            log.error(f"POST /close_all error: {exc}")
            return JSONResponse({"detail": str(exc)}, status_code=500)

    # ── POST /config ──────────────────────────────────────────────────────────

    @app.post("/config")
    async def save_config(request: Request):
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"detail": "Geçersiz JSON"}, status_code=400)

        if not isinstance(body, dict):
            return JSONResponse({"detail": "Geçersiz payload"}, status_code=422)

        try:
            pwd = str(body.get("password", ""))
            current_cfg = _read_config_file()
            expected = str(current_cfg.get("web", {}).get("password", ""))
            if not _check_password(pwd, expected):
                return JSONResponse({"detail": "Yanlış şifre"}, status_code=401)

            new_cfg = {k: v for k, v in body.items() if k != "password"}
            if not isinstance(new_cfg, dict):
                return JSONResponse({"detail": "Geçersiz config verisi"}, status_code=422)

            _write_config_file(new_cfg)

            bot_state.update_config(new_cfg)
            bot_state.set_config_updated()

            reload_fn = bot_state.get_reload_config_fn()
            if reload_fn:
                try:
                    reload_fn(new_cfg)
                except TypeError:
                    reload_fn()

            return {"status": "ok", "message": "Ayarlar kaydedildi"}
        except Exception as exc:
            log.error(f"POST /config error: {exc}")
            return JSONResponse({"detail": str(exc)}, status_code=500)

    return app


# ──────────────────────────────────────────────────────────────────────────────
# Server lifecycle
# ──────────────────────────────────────────────────────────────────────────────

_server_thread: Optional[threading.Thread] = None
_uvicorn_server: Optional[Any] = None


def start_web_server(config: dict, db, mt5_connector=None) -> bool:
    """Start uvicorn in a daemon thread. Returns True if started."""
    global _server_thread, _uvicorn_server, _EXT_TTL

    # Cache TTL'yi config'den oku
    _EXT_TTL = float(config.get("system", {}).get("web_cache_ttl_seconds", 5.0))

    if not WEB_AVAILABLE:
        log.warning(
            "Web server devre dışı: fastapi/uvicorn yüklü değil. "
            "Yüklemek için: pip install fastapi uvicorn"
        )
        return False

    web_cfg = config.get("web", {})
    if not web_cfg.get("enabled", False):
        log.info("Web arayüzü devre dışı (config.json: web.enabled=false)")
        return False

    port = int(web_cfg.get("port", 8080))

    bot_state = BotState.get()
    bot_state.update_config(config)

    app = create_app(bot_state=bot_state, db=db, mt5_connector=mt5_connector)

    uv_config = uvicorn.Config(
        app=app,
        host="0.0.0.0",
        port=port,
        log_level="warning",
        loop="asyncio",
    )
    _uvicorn_server = uvicorn.Server(uv_config)

    def _run():
        asyncio.run(_uvicorn_server.serve())

    _server_thread = threading.Thread(target=_run, daemon=True, name="WebServer")
    _server_thread.start()
    log.info(f"Web arayüzü başlatıldı → http://0.0.0.0:{port}")
    return True


def stop_web_server():
    """Request graceful shutdown of uvicorn."""
    global _uvicorn_server
    if _uvicorn_server is not None:
        _uvicorn_server.should_exit = True
        log.info("Web server durdurma isteği gönderildi.")
