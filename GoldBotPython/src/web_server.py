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
_EXT_TTL = 5.0  # default; start_web_server() tarafından config'den override edilir


def _compute_ext_status_sync(bot_state, db, mt5_connector) -> Dict[str, Any]:
    """Compute extended indicators from MT5 (called in executor). Cached for 5 s."""
    result: Dict[str, Any] = {
        "supertrend_direction": "NONE",
        "ema200": None,
        "h1_ema50": None,
        "m15_structure": "NONE",
        "atr_status": "NORMAL",
        "atr_current": None,
        "atr_average": None,
        "liquidity_sweep": {"detected": False, "direction": None, "level": None},
        "session_active": False,
        "cooldown_active": False,
        "signal_history": [],
    }
    try:
        import MetaTrader5 as _mt5e
        import pandas as _pde
        import numpy as _npe

        # ── H1 trend / supertrend / EMA ───────────────────────────────────────
        try:
            _mt5e.symbol_select("GOLD", True)
            _h1r = _mt5e.copy_rates_from_pos("GOLD", _mt5e.TIMEFRAME_H1, 0, 250)
            if _h1r is not None and len(_h1r) >= 50:
                _dfh1 = _pde.DataFrame(_h1r)
                _c = _dfh1["close"]
                _h = _dfh1["high"]
                _l = _dfh1["low"]
                _ema50  = float(_c.ewm(span=50, adjust=False).mean().iloc[-1])
                _ema200 = float(_c.ewm(span=200, adjust=False).mean().iloc[-1]) if len(_dfh1) >= 200 else None
                result["h1_ema50"] = _ema50
                result["ema200"]   = _ema200

                # Supertrend (10, 3.0)
                _prev_c = _c.shift(1)
                _tr = _pde.concat([_h - _l, (_h - _prev_c).abs(), (_l - _prev_c).abs()], axis=1).max(axis=1)
                _atr_st   = _tr.ewm(alpha=1/10, adjust=False).mean()
                _hl2      = (_h + _l) / 2
                _raw_up   = _hl2 + 3.0 * _atr_st
                _raw_dn   = _hl2 - 3.0 * _atr_st
                _nn       = len(_dfh1)
                _up_b     = list(_raw_up)
                _dn_b     = list(_raw_dn)
                _st_dir   = ["BUY"] * _nn
                for _i in range(1, _nn):
                    _up_b[_i] = _raw_up.iloc[_i] if _raw_up.iloc[_i] < _up_b[_i-1] or _c.iloc[_i-1] > _up_b[_i-1] else _up_b[_i-1]
                    _dn_b[_i] = _raw_dn.iloc[_i] if _raw_dn.iloc[_i] > _dn_b[_i-1] or _c.iloc[_i-1] < _dn_b[_i-1] else _dn_b[_i-1]
                    _prev = _st_dir[_i-1]
                    if _prev == "SELL" and _c.iloc[_i] > _up_b[_i]:   _st_dir[_i] = "BUY"
                    elif _prev == "BUY" and _c.iloc[_i] < _dn_b[_i]:  _st_dir[_i] = "SELL"
                    else:                                                _st_dir[_i] = _prev
                result["supertrend_direction"] = _st_dir[-1]
        except Exception:
            pass

        # ── M15 swing structure ───────────────────────────────────────────────
        try:
            _m15r = _mt5e.copy_rates_from_pos("GOLD", _mt5e.TIMEFRAME_M15, 0, 100)
            if _m15r is not None and len(_m15r) >= 14:
                _dfm15 = _pde.DataFrame(_m15r)
                _hv = _dfm15["high"].values
                _lv = _dfm15["low"].values
                _nm = len(_hv)
                _sh, _sl = [], []
                for _i in range(1, _nm - 1):
                    if _hv[_i] > _hv[_i-1] and _hv[_i] > _hv[_i+1]:
                        _sh.append(_hv[_i])
                    if _lv[_i] < _lv[_i-1] and _lv[_i] < _lv[_i+1]:
                        _sl.append(_lv[_i])
                if len(_sh) >= 2 and len(_sl) >= 2:
                    if _sh[-1] > _sh[-2] and _sl[-1] > _sl[-2]:
                        result["m15_structure"] = "HH_HL"
                    elif _sh[-1] < _sh[-2] and _sl[-1] < _sl[-2]:
                        result["m15_structure"] = "LH_LL"
        except Exception:
            pass

        # ── ATR status (M5) ───────────────────────────────────────────────────
        try:
            _m5r = _mt5e.copy_rates_from_pos("GOLD", _mt5e.TIMEFRAME_M5, 0, 50)
            if _m5r is not None and len(_m5r) >= 20:
                _dfm5 = _pde.DataFrame(_m5r)
                _c5 = _dfm5["close"]; _h5 = _dfm5["high"]; _l5 = _dfm5["low"]
                _tr5 = _pde.concat([_h5-_l5, (_h5-_c5.shift(1)).abs(), (_l5-_c5.shift(1)).abs()], axis=1).max(axis=1)
                _atr5 = _tr5.ewm(alpha=1/14, adjust=False).mean()
                _cur_atr = float(_atr5.iloc[-1])
                _avg_atr = float(_atr5.iloc[-20:].mean())
                result["atr_current"] = _cur_atr
                result["atr_average"] = _avg_atr
                # Read ATR multipliers from config
                try:
                    _cfg = bot_state.get_config()
                    _vf = _cfg.get("strategy", {}).get("volatility_filter", {})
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

        # ── Liquidity sweep ───────────────────────────────────────────────────
        try:
            if _m5r is not None and len(_m5r) >= 3:
                _dfm5b = _pde.DataFrame(_m5r)
                _d1r = _mt5e.copy_rates_from_pos("GOLD", _mt5e.TIMEFRAME_D1, 0, 5)
                _h4r = _mt5e.copy_rates_from_pos("GOLD", _mt5e.TIMEFRAME_H4, 0, 5)
                _dfd1 = _pde.DataFrame(_d1r) if _d1r is not None and len(_d1r) >= 2 else _pde.DataFrame()
                _dfh4 = _pde.DataFrame(_h4r) if _h4r is not None and len(_h4r) >= 2 else _pde.DataFrame()
                _pdh = float(_dfd1["high"].iloc[-2]) if len(_dfd1) >= 2 else None
                _pdl = float(_dfd1["low"].iloc[-2])  if len(_dfd1) >= 2 else None
                _phh = float(_dfh4["high"].iloc[-2]) if len(_dfh4) >= 2 else None
                _phl = float(_dfh4["low"].iloc[-2])  if len(_dfh4) >= 2 else None
                _last3 = _dfm5b.tail(3)
                _cur_close = float(_dfm5b["close"].iloc[-1])
                _sw_low   = float(_last3["low"].min())
                _sw_high  = float(_last3["high"].max())
                _sweep = {"detected": False, "direction": None, "level": None}
                for _lvl in [_pdl, _phl]:
                    if _lvl is not None and not _npe.isnan(_lvl):
                        if _sw_low < _lvl and _cur_close > _lvl:
                            _sweep = {"detected": True, "direction": "BULL", "level": _lvl}
                            break
                if not _sweep["detected"]:
                    for _lvl in [_pdh, _phh]:
                        if _lvl is not None and not _npe.isnan(_lvl):
                            if _sw_high > _lvl and _cur_close < _lvl:
                                _sweep = {"detected": True, "direction": "BEAR", "level": _lvl}
                                break
                result["liquidity_sweep"] = _sweep
        except Exception:
            pass

    except Exception:
        pass

    # ── Session active ─────────────────────────────────────────────────────────
    try:
        from datetime import datetime as _dt
        _now = _dt.utcnow()
        _h = _now.hour; _m = _now.minute
        _hm = _h * 60 + _m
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
        _sig = bot_state.get_signal()
        _last_ts = _sig.get("timestamp") or _sig.get("time")
        if _last_ts:
            _cfg3 = bot_state.get_config()
            _cd = float(_cfg3.get("strategy", {}).get("cooldown_seconds", 30))
            import re as _re
            _ts_val = float(_re.sub(r"[^0-9.]", "", str(_last_ts)[:10])) if _last_ts else 0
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


def _add_indicators(candles: list) -> list:
    """Calculate and attach EMA9/21/50, BB(20,2), RSI(14), MACD(12,26,9) to each candle."""
    n = len(candles)
    if n == 0:
        return candles

    closes = [float(c.get("close", 0) or 0) for c in candles]

    def ema(data, period):
        k = 2.0 / (period + 1)
        result, val = [], None
        for v in data:
            val = v if val is None else v * k + val * (1 - k)
            result.append(val)
        return result

    ema9  = ema(closes, 9)
    ema21 = ema(closes, 21)
    ema50 = ema(closes, 50)

    # Bollinger Bands (20, 2)
    bb_period = 20
    bb_upper = [None] * n
    bb_mid   = [None] * n
    bb_lower = [None] * n
    for i in range(bb_period - 1, n):
        w = closes[i - bb_period + 1:i + 1]
        mid = sum(w) / bb_period
        std = (sum((x - mid) ** 2 for x in w) / bb_period) ** 0.5
        bb_mid[i]   = mid
        bb_upper[i] = mid + 2 * std
        bb_lower[i] = mid - 2 * std

    # RSI (14)
    rsi_period = 14
    rsi = [None] * n
    if n > rsi_period:
        gains  = [max(closes[i] - closes[i-1], 0) for i in range(1, n)]
        losses = [max(closes[i-1] - closes[i], 0) for i in range(1, n)]
        ag = sum(gains[:rsi_period])  / rsi_period
        al = sum(losses[:rsi_period]) / rsi_period
        for i in range(rsi_period, n):
            ag = (ag * (rsi_period - 1) + gains[i - 1])  / rsi_period
            al = (al * (rsi_period - 1) + losses[i - 1]) / rsi_period
            rsi[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)

    # MACD (12, 26, 9)
    ema12  = ema(closes, 12)
    ema26  = ema(closes, 26)
    macd_line   = [a - b for a, b in zip(ema12, ema26)]
    signal_line = ema(macd_line, 9)
    macd_hist   = [a - b for a, b in zip(macd_line, signal_line)]

    result = []
    for i, c in enumerate(candles):
        item = dict(c)
        item["ema9"]        = ema9[i]
        item["ema21"]       = ema21[i]
        item["ema50"]       = ema50[i]
        item["bb_upper"]    = bb_upper[i]
        item["bb_mid"]      = bb_mid[i]
        item["bb_lower"]    = bb_lower[i]
        item["rsi"]         = rsi[i]
        item["macd"]        = macd_line[i]
        item["macd_signal"] = signal_line[i]
        item["macd_hist"]   = macd_hist[i]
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

            # Positions: her istek geldiğinde MT5'ten taze veri çek
            try:
                import MetaTrader5 as _mt5_status
                loop = asyncio.get_running_loop()
                def _fetch_positions_status():
                    pos_list = _mt5_status.positions_get(symbol='GOLD')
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
                    loop = asyncio.get_running_loop()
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

            # ── Extended indicators (cached 5 s) ──────────────────────────
            now_ts = time.time()
            if now_ts - _ext_cache["ts"] >= _EXT_TTL or not _ext_cache["data"]:
                try:
                    ext = await loop.run_in_executor(
                        None,
                        lambda: _compute_ext_status_sync(bot_state, db, mt5_connector)
                    )
                    _ext_cache["data"] = ext
                    _ext_cache["ts"]   = now_ts
                except Exception as _ext_exc:
                    log.warning(f"Extended status compute error: {_ext_exc}")
                    ext = _ext_cache.get("data", {})
            else:
                ext = _ext_cache["data"]

            return sanitize({
                "price":               st.get("current_price", 0),
                "current_price":       st.get("current_price", 0),
                "balance":             st.get("balance", 0),
                "equity":              st.get("equity", 0),
                "daily_pnl":           st.get("daily_pnl", 0),
                "spread":              st.get("spread", 0),
                "bot_running":         st.get("is_running", False),
                "mt5_connected":       st.get("is_connected", False),
                # backward-compat aliases
                "is_running":          st.get("is_running", False),
                "is_connected":        st.get("is_connected", False),
                "running":             st.get("is_running", False),
                "positions":           positions,
                "open_positions":      positions,
                "open_positions_count": len(positions),
                "margin":              margin,
                "free_margin":         free_margin,
                "signal_scores":       scores,
                "timeframe_scores":    scores,
                "last_signal":         signal,
                # Extended indicators
                "supertrend_direction": ext.get("supertrend_direction", "NONE"),
                "ema200":               ext.get("ema200"),
                "h1_ema50":             ext.get("h1_ema50"),
                "m15_structure":        ext.get("m15_structure", "NONE"),
                "atr_status":           ext.get("atr_status", "NORMAL"),
                "atr_current":          ext.get("atr_current"),
                "atr_average":          ext.get("atr_average"),
                "liquidity_sweep":      ext.get("liquidity_sweep", {"detected": False, "direction": None, "level": None}),
                "session_active":       ext.get("session_active", False),
                "cooldown_active":      ext.get("cooldown_active", False),
                "signal_history":       ext.get("signal_history", []),
                # Peak / Bottom detection (strategy analyze_slow tarafından güncellenir)
                "potential_top":        st.get("potential_top",    False),
                "potential_bottom":     st.get("potential_bottom", False),
                "trend_box":            st.get("trend_box",        "RANGE"),
                "hma_direction":        st.get("hma_direction",    "NONE"),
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
                "supertrend_direction": "NONE", "ema200": None, "h1_ema50": None,
                "m15_structure": "NONE", "atr_status": "NORMAL",
                "atr_current": None, "atr_average": None,
                "liquidity_sweep": {"detected": False, "direction": None, "level": None},
                "session_active": False, "cooldown_active": False, "signal_history": [],
                "potential_top": False, "potential_bottom": False,
                "trend_box": "RANGE", "hma_direction": "NONE",
            }

    # ── GET /positions ────────────────────────────────────────────────────────

    @app.get("/positions")
    async def get_positions():
        try:
            # Her istek geldiğinde MT5'ten taze veri çek
            import MetaTrader5 as _mt5_pos
            loop = asyncio.get_running_loop()
            def _fetch_positions():
                try:
                    pos_list = _mt5_pos.positions_get(symbol='GOLD')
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
        try:
            import MetaTrader5 as mt5
            import pandas as pd
            timeframes = {
                'M1': mt5.TIMEFRAME_M1,
                'M5': mt5.TIMEFRAME_M5,
                'M15': mt5.TIMEFRAME_M15,
                'M30': mt5.TIMEFRAME_M30,
                'H1': mt5.TIMEFRAME_H1
            }
            tf_val = timeframes.get(tf, mt5.TIMEFRAME_M5)
            mt5.symbol_select('GOLD', True)
            rates = mt5.copy_rates_from_pos('GOLD', tf_val, 0, 200)
            if rates is None or len(rates) == 0:
                return {'candles': [], 'error': 'Veri yok'}
            df = pd.DataFrame(rates)
            df['time'] = df['time'].astype(int)
            df['ema9'] = df['close'].ewm(span=9).mean()
            df['ema21'] = df['close'].ewm(span=21).mean()
            df['ema50'] = df['close'].ewm(span=50).mean()
            df['bb_mid'] = df['close'].rolling(20).mean()
            std = df['close'].rolling(20).std()
            df['bb_upper'] = df['bb_mid'] + 2*std
            df['bb_lower'] = df['bb_mid'] - 2*std
            delta = df['close'].diff()
            gain = delta.clip(lower=0).rolling(14).mean()
            loss = (-delta.clip(upper=0)).rolling(14).mean()
            rs = gain / loss.replace(0, 0.0001)
            df['rsi'] = 100 - (100/(1+rs))
            ema12 = df['close'].ewm(span=12).mean()
            ema26 = df['close'].ewm(span=26).mean()
            df['macd'] = ema12 - ema26
            df['macd_signal'] = df['macd'].ewm(span=9).mean()
            df['macd_hist'] = df['macd'] - df['macd_signal']
            df = df.fillna(0)
            cols = ['time','open','high','low','close','tick_volume','ema9','ema21','ema50','bb_upper','bb_mid','bb_lower','rsi','macd','macd_signal','macd_hist']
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

            def _compute():
                out = {
                    "candles":          [],
                    "strategy_status":  {},
                    "open_positions":   [],
                    "signal_history":   [],
                    "avg_atr":          0.0,
                    "error":            None,
                }

                # ── 1. M5 candles + all indicators ───────────────────────────
                try:
                    _mt5v.symbol_select("GOLD", True)
                    rates_m5 = _mt5v.copy_rates_from_pos("GOLD", _mt5v.TIMEFRAME_M5, 0, 150)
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

                        # EMAs
                        ema9_s   = c.ewm(span=9,   adjust=False).mean()
                        ema21_s  = c.ewm(span=21,  adjust=False).mean()
                        ema50_s  = c.ewm(span=50,  adjust=False).mean()
                        ema200_s = c.ewm(span=200, adjust=False).mean()

                        # Bollinger Bands (20, 2)
                        bb_mid_s   = c.rolling(20).mean()
                        bb_std_s   = c.rolling(20).std()
                        bb_upper_s = bb_mid_s + 2 * bb_std_s
                        bb_lower_s = bb_mid_s - 2 * bb_std_s

                        # RSI (14)
                        _delta = c.diff()
                        _gain  = _delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
                        _loss  = (-_delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
                        _rs    = _gain / _loss.replace(0, _np.nan)
                        rsi_s  = 100 - (100 / (1 + _rs))

                        # MACD (12, 26, 9)
                        ema12_s     = c.ewm(span=12, adjust=False).mean()
                        ema26_s     = c.ewm(span=26, adjust=False).mean()
                        macd_line_s = ema12_s - ema26_s
                        macd_sig_s  = macd_line_s.ewm(span=9, adjust=False).mean()
                        macd_hist_s = macd_line_s - macd_sig_s

                        # ATR (14)
                        _prev_c = c.shift(1)
                        _tr = _pd.concat([
                            h - l,
                            (h - _prev_c).abs(),
                            (l - _prev_c).abs()
                        ], axis=1).max(axis=1)
                        atr_s = _tr.ewm(alpha=1/14, adjust=False).mean()
                        avg_atr = float(atr_s.iloc[-20:].mean()) if len(atr_s) >= 20 else float(atr_s.mean())
                        out["avg_atr"] = avg_atr

                        # Supertrend (10, 3.0) — compute direction + band value
                        _atr_st     = _tr.ewm(alpha=1/10, adjust=False).mean()
                        _hl2        = (h + l) / 2
                        _raw_upper  = _hl2 + 3.0 * _atr_st
                        _raw_lower  = _hl2 - 3.0 * _atr_st

                        _nn = len(df_m5)
                        _upper = list(_raw_upper)
                        _lower = list(_raw_lower)
                        _st_dir = ["BUY"] * _nn
                        _st_val = [0.0] * _nn

                        for _i in range(1, _nn):
                            _upper[_i] = (
                                _raw_upper.iloc[_i]
                                if _raw_upper.iloc[_i] < _upper[_i - 1] or c.iloc[_i - 1] > _upper[_i - 1]
                                else _upper[_i - 1]
                            )
                            _lower[_i] = (
                                _raw_lower.iloc[_i]
                                if _raw_lower.iloc[_i] > _lower[_i - 1] or c.iloc[_i - 1] < _lower[_i - 1]
                                else _lower[_i - 1]
                            )
                            _prev_dir = _st_dir[_i - 1]
                            if _prev_dir == "SELL" and c.iloc[_i] > _upper[_i]:
                                _st_dir[_i] = "BUY"
                            elif _prev_dir == "BUY" and c.iloc[_i] < _lower[_i]:
                                _st_dir[_i] = "SELL"
                            else:
                                _st_dir[_i] = _prev_dir
                            _st_val[_i] = _lower[_i] if _st_dir[_i] == "BUY" else _upper[_i]

                        _start = max(0, _nn - 100)
                        candles = []
                        for _i in range(_start, _nn):
                            _row = df_m5.iloc[_i]
                            candles.append({
                                "time":             int(_row["time"]),
                                "open":             float(_row["open"]),
                                "high":             float(_row["high"]),
                                "low":              float(_row["low"]),
                                "close":            float(_row["close"]),
                                "volume":           int(_row.get("tick_volume", _row.get("real_volume", 0))),
                                "ema9":             float(ema9_s.iloc[_i]),
                                "ema21":            float(ema21_s.iloc[_i]),
                                "ema50":            float(ema50_s.iloc[_i]),
                                "ema200":           float(ema200_s.iloc[_i]),
                                "bb_upper":         None if _pd.isna(bb_upper_s.iloc[_i]) else float(bb_upper_s.iloc[_i]),
                                "bb_mid":           None if _pd.isna(bb_mid_s.iloc[_i])   else float(bb_mid_s.iloc[_i]),
                                "bb_lower":         None if _pd.isna(bb_lower_s.iloc[_i]) else float(bb_lower_s.iloc[_i]),
                                "rsi":              None if _pd.isna(rsi_s.iloc[_i])      else float(rsi_s.iloc[_i]),
                                "macd":             float(macd_line_s.iloc[_i]),
                                "macd_signal":      float(macd_sig_s.iloc[_i]),
                                "macd_hist":        float(macd_hist_s.iloc[_i]),
                                "atr":              float(atr_s.iloc[_i]),
                                "supertrend_dir":   _st_dir[_i],
                                "supertrend_val":   _st_val[_i],
                            })
                        out["candles"] = candles

                    except Exception as _e:
                        out["error"] = f"M5 indicator error: {_e}"

                # ── 2. H1 trend status ────────────────────────────────────────
                h1_trend = "NONE"
                h1_ema50 = None
                h1_ema200 = None
                h1_supertrend_dir = "NONE"
                try:
                    rates_h1 = _mt5v.copy_rates_from_pos("GOLD", _mt5v.TIMEFRAME_H1, 0, 250)
                    df_h1 = _pd.DataFrame(rates_h1) if rates_h1 is not None and len(rates_h1) > 0 else _pd.DataFrame()
                    if len(df_h1) >= 210:
                        _h1c = df_h1["close"]
                        _h1h = df_h1["high"]
                        _h1l = df_h1["low"]
                        h1_ema50  = float(_h1c.ewm(span=50,  adjust=False).mean().iloc[-1])
                        h1_ema200 = float(_h1c.ewm(span=200, adjust=False).mean().iloc[-1])

                        _h1_prev_c = _h1c.shift(1)
                        _h1_tr = _pd.concat([
                            _h1h - _h1l,
                            (_h1h - _h1_prev_c).abs(),
                            (_h1l - _h1_prev_c).abs()
                        ], axis=1).max(axis=1)
                        _h1_atr_st    = _h1_tr.ewm(alpha=1/10, adjust=False).mean()
                        _h1_hl2       = (_h1h + _h1l) / 2
                        _h1_raw_upper = _h1_hl2 + 3.0 * _h1_atr_st
                        _h1_raw_lower = _h1_hl2 - 3.0 * _h1_atr_st

                        _h1n     = len(df_h1)
                        _h1_upper = list(_h1_raw_upper)
                        _h1_lower = list(_h1_raw_lower)
                        _h1_st    = ["BUY"] * _h1n
                        for _i in range(1, _h1n):
                            _h1_upper[_i] = (
                                _h1_raw_upper.iloc[_i]
                                if _h1_raw_upper.iloc[_i] < _h1_upper[_i - 1] or _h1c.iloc[_i - 1] > _h1_upper[_i - 1]
                                else _h1_upper[_i - 1]
                            )
                            _h1_lower[_i] = (
                                _h1_raw_lower.iloc[_i]
                                if _h1_raw_lower.iloc[_i] > _h1_lower[_i - 1] or _h1c.iloc[_i - 1] < _h1_lower[_i - 1]
                                else _h1_lower[_i - 1]
                            )
                            _h1_prev = _h1_st[_i - 1]
                            if _h1_prev == "SELL" and _h1c.iloc[_i] > _h1_upper[_i]:
                                _h1_st[_i] = "BUY"
                            elif _h1_prev == "BUY" and _h1c.iloc[_i] < _h1_lower[_i]:
                                _h1_st[_i] = "SELL"
                            else:
                                _h1_st[_i] = _h1_prev

                        h1_supertrend_dir = _h1_st[-1]
                        _price = float(_h1c.iloc[-1])
                        _above50  = _price > h1_ema50
                        _above200 = _price > h1_ema200
                        _st_buy   = h1_supertrend_dir == "BUY"
                        _buy_sc   = sum([_above50, _above200, _st_buy])
                        _sell_sc  = sum([not _above50, not _above200, not _st_buy])
                        if _buy_sc >= 2:
                            h1_trend = "BUY"
                        elif _sell_sc >= 2:
                            h1_trend = "SELL"
                        else:
                            h1_trend = "NONE"
                except Exception:
                    pass

                # ── 3. M15 swing structure ─────────────────────────────────────
                m15_structure   = "NONE"
                m15_swing_highs = []
                m15_swing_lows  = []
                try:
                    rates_m15 = _mt5v.copy_rates_from_pos("GOLD", _mt5v.TIMEFRAME_M15, 0, 100)
                    df_m15 = _pd.DataFrame(rates_m15) if rates_m15 is not None and len(rates_m15) > 0 else _pd.DataFrame()
                    if len(df_m15) >= 14:
                        _hm15 = df_m15["high"].values
                        _lm15 = df_m15["low"].values
                        _tm15 = df_m15["time"].values.astype(int)
                        _nm15 = len(_hm15)
                        _sh_list, _sl_list = [], []
                        for _i in range(1, _nm15 - 1):
                            if _hm15[_i] > _hm15[_i - 1] and _hm15[_i] > _hm15[_i + 1]:
                                _sh_list.append({"price": float(_hm15[_i]), "time": int(_tm15[_i])})
                            if _lm15[_i] < _lm15[_i - 1] and _lm15[_i] < _lm15[_i + 1]:
                                _sl_list.append({"price": float(_lm15[_i]), "time": int(_tm15[_i])})
                        m15_swing_highs = _sh_list[-3:] if _sh_list else []
                        m15_swing_lows  = _sl_list[-3:] if _sl_list else []
                        if len(_sh_list) >= 2 and len(_sl_list) >= 2:
                            _lsh, _psh = _sh_list[-1]["price"], _sh_list[-2]["price"]
                            _lsl, _psl = _sl_list[-1]["price"], _sl_list[-2]["price"]
                            if _lsh > _psh and _lsl > _psl:
                                m15_structure = "HH_HL"
                            elif _lsh < _psh and _lsl < _psl:
                                m15_structure = "LH_LL"
                except Exception:
                    pass

                # ── 4. ATR status ──────────────────────────────────────────────
                atr_status = "NORMAL"
                try:
                    if out["candles"] and out["avg_atr"] > 0:
                        _cur_atr = out["candles"][-1]["atr"]
                        _avg     = out["avg_atr"]
                        if _cur_atr > _avg * 2.0:
                            atr_status = "HIGH"
                        elif _cur_atr < _avg * 0.5:
                            atr_status = "LOW"
                except Exception:
                    pass

                # ── 5. Liquidity sweep ─────────────────────────────────────────
                liquidity_sweep = {"detected": False, "direction": None, "level": None}
                try:
                    if len(df_m5) >= 3:
                        try:
                            _rd1 = _mt5v.copy_rates_from_pos("GOLD", _mt5v.TIMEFRAME_D1, 0, 5)
                            _df_d1 = _pd.DataFrame(_rd1) if _rd1 is not None and len(_rd1) > 0 else _pd.DataFrame()
                        except Exception:
                            _df_d1 = _pd.DataFrame()
                        try:
                            _rh4 = _mt5v.copy_rates_from_pos("GOLD", _mt5v.TIMEFRAME_H4, 0, 5)
                            _df_h4 = _pd.DataFrame(_rh4) if _rh4 is not None and len(_rh4) > 0 else _pd.DataFrame()
                        except Exception:
                            _df_h4 = _pd.DataFrame()

                        _prev_d_high = float(_df_d1["high"].iloc[-2]) if len(_df_d1) >= 2 else None
                        _prev_d_low  = float(_df_d1["low"].iloc[-2])  if len(_df_d1) >= 2 else None
                        _prev_h_high = float(_df_h4["high"].iloc[-2]) if len(_df_h4) >= 2 else None
                        _prev_h_low  = float(_df_h4["low"].iloc[-2])  if len(_df_h4) >= 2 else None

                        _last3       = df_m5.tail(3)
                        _cur_close   = float(df_m5["close"].iloc[-1])
                        _sweep_low   = float(_last3["low"].min())
                        _sweep_high  = float(_last3["high"].max())

                        for _lvl in [_prev_d_low, _prev_h_low]:
                            if _lvl is not None and not _np.isnan(_lvl):
                                if _sweep_low < _lvl and _cur_close > _lvl:
                                    liquidity_sweep = {"detected": True, "direction": "BULL", "level": _lvl}
                                    break
                        if not liquidity_sweep["detected"]:
                            for _lvl in [_prev_d_high, _prev_h_high]:
                                if _lvl is not None and not _np.isnan(_lvl):
                                    if _sweep_high > _lvl and _cur_close < _lvl:
                                        liquidity_sweep = {"detected": True, "direction": "BEAR", "level": _lvl}
                                        break
                except Exception:
                    pass

                # ── 6. Current score & signal ──────────────────────────────────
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
                    "h1_trend":          h1_trend,
                    "h1_ema50":          h1_ema50,
                    "h1_ema200":         h1_ema200,
                    "h1_supertrend_dir": h1_supertrend_dir,
                    "m15_structure":     m15_structure,
                    "m15_swing_highs":   m15_swing_highs,
                    "m15_swing_lows":    m15_swing_lows,
                    "atr_status":        atr_status,
                    "liquidity_sweep":   liquidity_sweep,
                    "current_score":     current_score,
                    "signal":            signal_dir,
                }

                # ── 7. Open positions ──────────────────────────────────────────
                try:
                    _pos_list = _mt5v.positions_get(symbol="GOLD")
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

                # ── 8. Signal history (last 10) ────────────────────────────────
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
