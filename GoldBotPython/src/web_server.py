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

            # Positions: prefer live MT5 data, fall back to bot_state cache
            if mt5_connector is not None and mt5_connector.is_connected:
                try:
                    loop = asyncio.get_running_loop()
                    positions = await loop.run_in_executor(
                        None, mt5_connector.get_open_positions
                    )
                except Exception as _pos_exc:
                    log.warning(f"MT5 positions fetch error: {_pos_exc}")
                    positions = bot_state.get_positions()
            else:
                positions = bot_state.get_positions()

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
            }

    # ── GET /positions ────────────────────────────────────────────────────────

    @app.get("/positions")
    async def get_positions():
        try:
            if mt5_connector is not None and mt5_connector.is_connected:
                try:
                    import MetaTrader5 as _mt5_pos
                    loop = asyncio.get_running_loop()
                    def _fetch_positions():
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
                    positions = await loop.run_in_executor(None, _fetch_positions)
                    return sanitize(positions)
                except Exception as _pos_exc:
                    log.warning(f"MT5 positions_get error: {_pos_exc}")
            return sanitize(bot_state.get_positions())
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

    # ── GET /config ───────────────────────────────────────────────────────────

    @app.get("/config")
    async def get_config():
        try:
            return bot_state.get_config()
        except Exception as exc:
            log.error(f"GET /config error: {exc}")
            return {}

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

    _REQUIRED_CONFIG_SECTIONS = {"mt5", "trading", "strategy", "risk"}

    @app.post("/config")
    async def save_config(request: Request):
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"detail": "Geçersiz JSON"}, status_code=400)
        try:
            pwd = str(body.get("password", ""))
            expected = _get_web_password(bot_state)
            if not _check_password(pwd, expected):
                return JSONResponse({"detail": "Yanlış şifre"}, status_code=401)

            # Strip password from the config payload before saving
            new_cfg = {k: v for k, v in body.items() if k != "password"}

            # Validate required sections
            missing = _REQUIRED_CONFIG_SECTIONS - new_cfg.keys()
            if missing:
                return JSONResponse(
                    {"detail": f"Config eksik bölümler: {', '.join(sorted(missing))}"},
                    status_code=422,
                )
            for section in _REQUIRED_CONFIG_SECTIONS:
                if not isinstance(new_cfg.get(section), dict):
                    return JSONResponse(
                        {"detail": f"Config bölümü geçersiz tip: '{section}' bir dict olmalı"},
                        status_code=422,
                    )

            save_fn = bot_state.get_save_config_fn()
            if save_fn:
                save_fn(new_cfg)
                bot_state.update_config(new_cfg)
                bot_state.set_config_updated()
                return {"status": "ok", "message": "Ayarlar kaydedildi"}
            return JSONResponse({"detail": "Ayar kaydı kullanılamıyor"}, status_code=503)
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
    global _server_thread, _uvicorn_server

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
