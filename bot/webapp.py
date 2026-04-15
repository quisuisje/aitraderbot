from __future__ import annotations

from pathlib import Path

import MetaTrader5 as mt5
from dotenv import set_key
from flask import Flask, jsonify, render_template_string, request

from bot.config import BotConfig, load_config
from bot.execution import ExecutionService
from bot.indicators import StrategyIndicator, VolumeIndicator
from bot.mt5_client import MT5Client
from bot.risk_manager import RiskManager

app = Flask(__name__)
ENV_PATH = Path(".env")


def _tf_to_mt5(tf: str) -> int:
    mapping = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }
    return mapping.get(tf.upper(), mt5.TIMEFRAME_M15)


def _save_settings(cfg: BotConfig) -> None:
    ENV_PATH.touch(exist_ok=True)
    updates = {
        "BOT_SYMBOL": cfg.symbol,
        "BOT_TIMEFRAME": cfg.timeframe,
        "BOT_LOOP_SECONDS": str(cfg.loop_seconds),
        "BOT_DRY_RUN": "true" if cfg.dry_run else "false",
        "IND_VOLUME_TIMEFRAMES": ",".join(cfg.volume_timeframes),
        "IND_EMA_PERIOD": str(cfg.ema_period),
        "IND_EMA_TIMEFRAME": cfg.ema_timeframe,
        "IND_STRUCTURE_LOOKBACK": str(cfg.structure_lookback),
        "IND_STRUCTURE_TIMEFRAME": cfg.structure_timeframe,
        "LOT_ATR_PERIOD": str(cfg.lot_atr_period),
        "LOT_ATR_TIMEFRAME": cfg.lot_atr_timeframe,
        "LOT_RISK_FRACTION": str(cfg.lot_risk_fraction),
        "TIMED_MAX_MINUTES": str(cfg.timed_max_minutes),
        "TIMED_TP_RATIO": str(cfg.timed_tp_ratio),
        "RISK_MAX_SPREAD_POINTS": str(cfg.max_spread_points),
        "RISK_MAX_OPEN_TRADES": str(cfg.max_open_trades),
    }
    for k, v in updates.items():
        set_key(str(ENV_PATH), k, v)


def _positions(symbol: str, magic: int) -> list[dict]:
    items = mt5.positions_get(symbol=symbol)
    if not items:
        return []

    rows = []
    for p in items:
        if getattr(p, "magic", 0) != magic:
            continue
        rows.append(
            {
                "ticket": p.ticket,
                "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                "volume": p.volume,
                "open": p.price_open,
                "sl": p.sl,
                "tp": p.tp,
                "profit": p.profit,
                "open_time": int(p.time),
            }
        )
    return rows


def _candles(symbol: str, timeframe: str, count: int = 220) -> list[dict]:
    rates = mt5.copy_rates_from_pos(symbol, _tf_to_mt5(timeframe), 0, count)
    if rates is None:
        return []
    return [
        {
            "time": int(r["time"]),
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
        }
        for r in rates
    ]


def _snapshot() -> dict:
    cfg = load_config()
    mt5_client = MT5Client(cfg)
    try:
        mt5_client.connect()
    except Exception as exc:
        return {"connected": False, "error": str(exc)}

    try:
        risk = RiskManager(cfg, mt5_client)
        execution = ExecutionService(cfg)
        volume = VolumeIndicator(mt5_client, cfg.volume_timeframes)
        strategy = StrategyIndicator(mt5_client, cfg)

        risk_ok = risk.can_trade()
        volumes = volume.read(cfg.symbol)
        stg = strategy.read(cfg.symbol)
        suggested_lot = execution.suggest_lot(cfg.symbol)

        return {
            "connected": True,
            "settings": {
                "symbol": cfg.symbol,
                "timeframe": cfg.timeframe,
                "loop_seconds": cfg.loop_seconds,
                "dry_run": cfg.dry_run,
                "volume_timeframes": cfg.volume_timeframes,
                "ema_period": cfg.ema_period,
                "ema_timeframe": cfg.ema_timeframe,
                "structure_lookback": cfg.structure_lookback,
                "structure_timeframe": cfg.structure_timeframe,
                "lot_atr_period": cfg.lot_atr_period,
                "lot_atr_timeframe": cfg.lot_atr_timeframe,
                "lot_risk_fraction": cfg.lot_risk_fraction,
                "timed_max_minutes": cfg.timed_max_minutes,
                "timed_tp_ratio": cfg.timed_tp_ratio,
                "max_spread_points": cfg.max_spread_points,
                "max_open_trades": cfg.max_open_trades,
            },
            "status": {
                "risk_ok": risk_ok,
                "suggested_lot": suggested_lot,
                "volume": [{"timeframe": v.timeframe, "tick_volume": v.tick_volume} for v in volumes],
                "strategy": {
                    "ema50_timeframe": stg.ema50_timeframe,
                    "ema50": stg.ema50,
                    "structure_timeframe": stg.structure_timeframe,
                    "hh": stg.hh,
                    "ll": stg.ll,
                }
                if stg
                else None,
                "positions": _positions(cfg.symbol, cfg.magic_number),
            },
            "chart": _candles(cfg.symbol, cfg.ema_timeframe),
        }
    except Exception as exc:
        return {"connected": False, "error": str(exc)}
    finally:
        mt5_client.shutdown()


@app.get("/api/status")
def api_status():
    return jsonify(_snapshot())


def _parse_bool(value, default: bool) -> bool:
    """Parse boolean from JSON payload — handles both native bool and string values."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return default


@app.post("/api/settings")
def api_settings():
    payload = request.get_json(force=True) or {}
    cfg = load_config()

    try:
        updated = BotConfig(
            mt5_terminal_path=cfg.mt5_terminal_path,
            mt5_login=cfg.mt5_login,
            mt5_password=cfg.mt5_password,
            mt5_server=cfg.mt5_server,
            symbol=str(payload.get("symbol", cfg.symbol)).upper(),
            timeframe=str(payload.get("timeframe", cfg.timeframe)).upper(),
            magic_number=cfg.magic_number,
            loop_seconds=int(payload.get("loop_seconds") or cfg.loop_seconds),
            dry_run=_parse_bool(payload.get("dry_run"), cfg.dry_run),
            max_spread_points=int(payload.get("max_spread_points") or cfg.max_spread_points),
            max_open_trades=int(payload.get("max_open_trades") or cfg.max_open_trades),
            max_daily_loss=cfg.max_daily_loss,
            volume_timeframes=[
                x.strip().upper()
                for x in str(payload.get("volume_timeframes") or ",".join(cfg.volume_timeframes)).split(",")
                if x.strip()
            ],
            ema_period=int(payload.get("ema_period") or cfg.ema_period),
            ema_timeframe=str(payload.get("ema_timeframe") or cfg.ema_timeframe).upper(),
            structure_lookback=int(payload.get("structure_lookback") or cfg.structure_lookback),
            structure_timeframe=str(payload.get("structure_timeframe") or cfg.structure_timeframe).upper(),
            lot_atr_period=int(payload.get("lot_atr_period") or cfg.lot_atr_period),
            lot_atr_timeframe=str(payload.get("lot_atr_timeframe") or cfg.lot_atr_timeframe).upper(),
            lot_risk_fraction=float(payload.get("lot_risk_fraction") or cfg.lot_risk_fraction),
            timed_max_minutes=int(payload.get("timed_max_minutes") or cfg.timed_max_minutes),
            timed_tp_ratio=float(payload.get("timed_tp_ratio") or cfg.timed_tp_ratio),
            web_host=cfg.web_host,
            web_port=cfg.web_port,
            web_public_url=cfg.web_public_url,
        )
    except (ValueError, TypeError) as exc:
        return jsonify({"ok": False, "error": f"Invalid setting value: {exc}"}), 400

    _save_settings(updated)
    return jsonify({"ok": True})


@app.get("/")
def index():
    cfg = load_config()
    return render_template_string(
        HTML_PAGE,
        public_url=cfg.web_public_url,
        web_port=cfg.web_port,
        web_host=cfg.web_host,
    )


HTML_PAGE = """
<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>TraderBot Pro Web Console</title>
  <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
  <style>
    :root { --bg:#0a1222; --card:#121f38; --line:#2b4468; --txt:#ecf2ff; --muted:#a8bddc; --acc:#5aa9ff; }
    body { margin:0; font-family:Inter,Segoe UI,Arial,sans-serif; background:linear-gradient(135deg,#070e1b,#111f39); color:var(--txt); }
    .container { max-width:1400px; margin:24px auto; padding:0 16px; }
    .top { display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; }
    .brand h1 { margin:0; font-size:28px; }
    .brand p { margin:4px 0 0; color:var(--muted); }
    .badge { border:1px solid var(--line); background:#0e1930; padding:8px 12px; border-radius:12px; color:#8fc4ff; font-weight:600; }
    .grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px; margin:14px 0; }
    .card { background:rgba(18,31,56,.85); border:1px solid var(--line); border-radius:14px; padding:12px; box-shadow:0 8px 30px rgba(0,0,0,.25); }
    .k { color:var(--muted); font-size:12px; }
    .v { font-size:28px; font-weight:700; }
    .layout { display:grid; grid-template-columns:minmax(0,2fr) minmax(320px,1fr); gap:12px; }
    .panel-title { margin:0 0 10px; font-size:16px; }
    #chart { height:560px; }
    .settings { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; }
    input,select { width:100%; padding:9px; border-radius:10px; border:1px solid #34527c; background:#0f1d34; color:#e8f2ff; }
    button { background:linear-gradient(135deg,#2d6fff,#518fff); color:white; border:none; padding:11px 14px; border-radius:10px; font-weight:700; cursor:pointer; }
    table { width:100%; border-collapse:collapse; }
    th,td { border-bottom:1px solid #2a4468; padding:8px; text-align:left; font-size:13px; }
    .muted { color:var(--muted); font-size:12px; }
    @media (max-width: 1100px) {
      .grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
      .layout { grid-template-columns:1fr; }
      .settings { grid-template-columns:repeat(2,minmax(0,1fr)); }
      #chart { height:460px; }
    }
    @media (max-width: 680px) {
      .grid, .settings { grid-template-columns:1fr; }
      .brand h1 { font-size:22px; }
      #chart { height:380px; }
    }
  </style>
</head>
<body>
<div class="container">
  <div class="top">
    <div class="brand">
      <h1>TraderBot Professional Web Console</h1>
      <p>Tüm bot ayarları, canlı durum, karar akışı ve grafikler tek panelde.</p>
    </div>
    <div class="badge">URL: {{ public_url }}</div>
  </div>

  <div class="grid">
    <div class="card"><div class="k">Bağlantı</div><div class="v" id="mConn">-</div></div>
    <div class="card"><div class="k">Risk Durumu</div><div class="v" id="mRisk">-</div></div>
    <div class="card"><div class="k">Dinamik Lot</div><div class="v" id="mLot">-</div></div>
    <div class="card"><div class="k">Açık Pozisyon</div><div class="v" id="mPos">-</div></div>
  </div>

  <div class="layout">
    <div class="card">
      <h3 class="panel-title">📈 Canlı Grafik + EMA/HH/LL</h3>
      <div id="chart"></div>
    </div>
    <div class="card">
      <h3 class="panel-title">🧠 Bot Durum Özeti</h3>
      <pre id="summary" style="white-space:pre-wrap;max-height:525px;overflow:auto;"></pre>
    </div>
  </div>

  <div class="card" style="margin-top:12px;">
    <h3 class="panel-title">⚙️ Ayarlar</h3>
    <div class="settings">
      <input id="symbol" placeholder="Symbol" />
      <input id="timeframe" placeholder="Bot timeframe" />
      <input id="loop_seconds" type="number" placeholder="Loop seconds" />

      <input id="ema_period" type="number" placeholder="EMA period" />
      <input id="ema_timeframe" placeholder="EMA timeframe" />
      <input id="structure_lookback" type="number" placeholder="HH/LL lookback" />

      <input id="structure_timeframe" placeholder="HH/LL timeframe" />
      <input id="volume_timeframes" placeholder="Volume timeframes" />
      <input id="lot_atr_period" type="number" placeholder="ATR period" />

      <input id="lot_atr_timeframe" placeholder="ATR timeframe" />
      <input id="lot_risk_fraction" type="number" step="0.0001" placeholder="Lot risk fraction" />
      <input id="timed_max_minutes" type="number" placeholder="Max minutes" />

      <input id="timed_tp_ratio" type="number" step="0.01" placeholder="TP ratio" />
      <input id="max_spread_points" type="number" placeholder="Max spread" />
      <input id="max_open_trades" type="number" placeholder="Max open trades" />
    </div>
    <div style="margin-top:10px; display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
      <label style="display:flex;align-items:center;gap:6px;color:var(--muted);font-size:13px;">
        <input id="dry_run" type="checkbox" /> Dry Run (Simülasyon)
      </label>
      <button onclick="saveSettings()">Ayarları Kaydet (.env)</button>
      <span id="saveMsg" class="muted"></span>
      <span class="muted">Host: {{ web_host }} | Port: {{ web_port }}</span>
    </div>
  </div>

  <div class="card" style="margin-top:12px;">
    <h3 class="panel-title">📌 Açık Pozisyonlar</h3>
    <table id="posTable">
      <thead><tr><th>Ticket</th><th>Tip</th><th>Lot</th><th>Open</th><th>SL</th><th>TP</th><th>Profit</th></tr></thead>
      <tbody></tbody>
    </table>
  </div>
</div>

<script>
function computeEMA(closes, period) {
  const k = 2 / (period + 1);
  const result = new Array(closes.length).fill(null);
  let emaVal = null;
  for (let i = 0; i < closes.length; i++) {
    if (i < period - 1) continue;
    if (i === period - 1) {
      let sum = 0;
      for (let j = 0; j < period; j++) sum += closes[j];
      emaVal = sum / period;
    } else {
      emaVal = closes[i] * k + emaVal * (1 - k);
    }
    result[i] = emaVal;
  }
  return result;
}

async function refreshData() {
  try {
    const res = await fetch('/api/status');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();

    if (!data.connected) {
      document.getElementById('mConn').innerText = 'BAĞLI DEĞİL';
      document.getElementById('mRisk').innerText = '-';
      document.getElementById('mLot').innerText = '-';
      document.getElementById('mPos').innerText = '-';
      document.getElementById('summary').textContent = data.error || 'MT5 bağlantı hatası';
      Plotly.purge('chart');
      return;
    }

    document.getElementById('mConn').innerText = 'AKTİF';
    document.getElementById('mRisk').innerText = data.status.risk_ok ? 'UYGUN' : 'ENGELLİ';
    document.getElementById('mLot').innerText = Number(data.status.suggested_lot).toFixed(2);
    document.getElementById('mPos').innerText = data.status.positions.length;

    const s = data.settings;
    Object.keys(s).forEach(k => {
      const el = document.getElementById(k);
      if (!el) return;
      if (el.type === 'checkbox') { el.checked = Boolean(s[k]); }
      else { el.value = Array.isArray(s[k]) ? s[k].join(',') : s[k]; }
    });

    document.getElementById('summary').textContent = JSON.stringify(data.status, null, 2);

    const rows = data.status.positions.map(p =>
      `<tr><td>${p.ticket}</td><td>${p.type}</td><td>${p.volume}</td><td>${p.open}</td><td>${p.sl}</td><td>${p.tp}</td><td>${p.profit}</td></tr>`
    ).join('');
    document.querySelector('#posTable tbody').innerHTML = rows || '<tr><td colspan="7">Pozisyon yok</td></tr>';

    const candles = [...(data.chart || [])].reverse();
    if (candles.length === 0) {
      document.getElementById('summary').textContent += '\n\nUyarı: Grafik verisi alınamadı.';
      Plotly.purge('chart');
      return;
    }
    const x = candles.map(c => new Date(c.time * 1000));
    const open = candles.map(c => c.open);
    const high = candles.map(c => c.high);
    const low  = candles.map(c => c.low);
    const close = candles.map(c => c.close);

    const emaPeriod = Number(s.ema_period || 50);
    const ema = computeEMA(close, emaPeriod);

    const hhLookback = Number(s.structure_lookback || 20);
    const rangeHigh = high.slice(-hhLookback);
    const rangeLow = low.slice(-hhLookback);
    const hh = rangeHigh.length ? Math.max(...rangeHigh) : null;
    const ll = rangeLow.length ? Math.min(...rangeLow) : null;

    Plotly.react('chart', [
      {type:'candlestick', x, open, high, low, close, name:'Price'},
      {type:'scatter', x, y:ema, mode:'lines', name:`EMA${emaPeriod}`, line:{color:'#f0c419'}}
    ], {
      template:'plotly_dark',
      paper_bgcolor:'rgba(0,0,0,0)',
      plot_bgcolor:'rgba(0,0,0,0)',
      margin:{l:25,r:20,t:20,b:30},
      shapes:[
        ...(hh === null ? [] : [{type:'line', xref:'paper', x0:0, x1:1, y0:hh, y1:hh, line:{color:'#2ecc71', dash:'dash'}}]),
        ...(ll === null ? [] : [{type:'line', xref:'paper', x0:0, x1:1, y0:ll, y1:ll, line:{color:'#e74c3c', dash:'dash'}}])
      ]
    }, {responsive:true});
  } catch (err) {
    document.getElementById('mConn').innerText = 'HATA';
    document.getElementById('summary').textContent = 'Veri alınamadı: ' + err.message;
  }
}

async function saveSettings() {
  const msgEl = document.getElementById('saveMsg');
  msgEl.textContent = 'Kaydediliyor…';
  try {
    const payload = {};
    [
      'symbol','timeframe','loop_seconds','ema_period','ema_timeframe','structure_lookback','structure_timeframe',
      'volume_timeframes','lot_atr_period','lot_atr_timeframe','lot_risk_fraction','timed_max_minutes',
      'timed_tp_ratio','max_spread_points','max_open_trades'
    ].forEach(id => { const v = document.getElementById(id).value; if (v !== '') payload[id] = v; });
    payload['dry_run'] = document.getElementById('dry_run').checked;

    const res = await fetch('/api/settings', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
    });
    const out = await res.json();
    if (out.ok) {
      msgEl.textContent = 'Kaydedildi.';
      refreshData();
    } else {
      msgEl.textContent = 'Hata: ' + (out.error || 'Kaydetme başarısız.');
    }
  } catch (err) {
    msgEl.textContent = 'Ağ hatası: ' + err.message;
  }
  setTimeout(() => { msgEl.textContent = ''; }, 4000);
}

refreshData();
setInterval(refreshData, 5000);
</script>
</body>
</html>
"""


def run() -> None:
    cfg = load_config()
    app.run(host=cfg.web_host, port=cfg.web_port, debug=False)


if __name__ == "__main__":
    run()
