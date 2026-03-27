# GoldBotPython — XAUUSD Scalping Bot

A fully-featured, Python-based algorithmic trading bot for **GOLD (XAUUSD)** built on the official MetaTrader 5 Python API and a PyQt5 desktop interface.

---

## Features

### Strategy
| Indicator | Signal Logic |
|-----------|-------------|
| **Bollinger Bands** (20, 2σ) | Squeeze detection, breakout confirmation |
| **EMA 9 / 21 / 50** | Golden/death cross with trend filter |
| **RSI (14)** | Overbought (>65) / Oversold (<35) + divergence |
| **MACD (12/26/9)** | Signal-line crossover |
| **Stochastic (14/3/3)** | Oversold/overbought cross |
| **ATR (14)** | Dynamic SL × 1.5 · TP × 3.0 |
| **Volume Spike** | >1.5× 20-bar average |
| **Candlestick Patterns** | Pin Bar, Engulfing, Doji |

**Entry Rule:** minimum **3 indicators** must fire in the same direction simultaneously.
**H1 Trend Filter:** trades are only placed in the direction of the H1 EMA-50 trend.

### Risk Management
- **1% account risk** per trade (ATR-based position sizing)
- **Max 3 open positions** at any time
- **Daily loss limit:** bot halts at −3% daily P&L
- **Drawdown protection:** bot halts at −5% equity drawdown
- **Trailing stop** (ATR × 1.0)
- **Breakeven:** SL moved to entry when price reaches 50% of TP distance
- **Partial close:** 50% of position closed at 50% of TP

---

## Requirements

- **Windows 10/11** (MetaTrader5 package is Windows-only)
- **Python 3.11** (64-bit)
- A running **MetaTrader 5** terminal with a live or demo account
- `pip install -r requirements.txt`

---

## Installation

### 1. Clone / download the project

```bash
git clone <repo-url>
cd GoldBotPython
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv venv
venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

> **Note:** `MetaTrader5` requires the MT5 terminal to be installed on the same machine.

### 4. Configure the bot

Edit `config.json` in the project root, or use the **Settings** tab in the UI:

```json
{
  "mt5": {
    "login": 123456,
    "password": "your_password",
    "server": "BrokerName-Demo"
  }
}
```

### 5. Run the bot

```bash
python main.py
```

---

## Building a Standalone .exe

Make sure PyInstaller is installed (`pip install pyinstaller`), then run:

```bat
build.bat
```

The compiled binary will be at `dist\GoldBotPython.exe`.
Copy the executable to any Windows machine with MT5 installed — no Python needed.

---

## Project Structure

```
GoldBotPython/
├── main.py                  # Entry point
├── config.json              # User configuration (auto-saved from UI)
├── requirements.txt
├── build.bat                # PyInstaller build script
├── README.md
├── logs/                    # Rotating log files (auto-created)
├── data/                    # SQLite database (auto-created)
│   └── goldbot.db
└── src/
    ├── __init__.py
    ├── logger.py            # Coloured console + rotating file logger
    ├── mt5_connector.py     # All MetaTrader 5 I/O
    ├── strategy.py          # Technical analysis & signal engine
    ├── risk_manager.py      # Position sizing, daily limits, BE, trailing
    ├── trade_manager.py     # QThread trading loop
    ├── database.py          # SQLite persistence
    └── ui/
        ├── __init__.py
        ├── styles.py        # Dark QSS theme
        ├── main_window.py   # Root QMainWindow
        ├── dashboard_widget.py  # Live price, positions, signal panel
        ├── settings_widget.py   # All configurable parameters
        └── log_widget.py        # Log console, history, stats, charts
```

---

## UI Overview

### Dashboard Tab
- **GOLD live price** in large font (blinks on each update)
- Account balance / equity / margin / free margin
- Daily P&L (green/red)
- **Bot Start / Stop / Emergency Close** buttons
- **Signal panel:** colour-coded badges for each active indicator + strength progress bar
- MT5 connection indicator

### Settings Tab
Organised into sub-tabs:
- **MT5 Connection** – login, password, server, timeout
- **Trading** – lot mode (fixed / risk-based), risk %, max positions, magic number
- **Strategy** – BB, EMA, RSI, MACD, Stochastic, ATR parameters + signal threshold
- **Risk Management** – daily loss %, drawdown %, trailing stop, breakeven, partial close
- **Filters** – London / New York session, news blackout window

All settings are written to `config.json` on save.

### Log & Analysis Tab
- **Live Log** – real-time coloured log console (green = profit, red = loss)
- **Trade History** – full closed-trade table with P&L colouring
- **Statistics** – win rate, profit factor, max drawdown, Sharpe ratio, gross/net P&L
- **Charts** – equity curve + daily P&L bar chart (requires `matplotlib`)

---

## Configuration Reference (`config.json`)

| Key path | Default | Description |
|----------|---------|-------------|
| `mt5.login` | `0` | MT5 account number |
| `mt5.password` | `""` | MT5 password |
| `mt5.server` | `""` | Broker server name |
| `trading.lot_mode` | `"risk"` | `"risk"` (ATR-based) or `"fixed"` |
| `trading.risk_percent` | `1.0` | Risk per trade as % of balance |
| `trading.max_open_positions` | `3` | Hard cap on simultaneous trades |
| `strategy.min_signals_required` | `3` | Minimum concurrent indicator signals to trade |
| `strategy.atr.sl_multiplier` | `1.5` | ATR × this = stop-loss distance |
| `strategy.atr.tp_multiplier` | `3.0` | ATR × this = take-profit distance |
| `risk.daily_loss_limit_percent` | `3.0` | Bot halts when daily loss reaches this % |
| `risk.drawdown_protection_percent` | `5.0` | Bot halts when equity drawdown reaches this % |
| `risk.trailing_stop_enabled` | `true` | Enable trailing stop |
| `risk.breakeven_enabled` | `true` | Enable breakeven |
| `risk.partial_close_enabled` | `true` | Enable partial close at 50% TP |

---

## Disclaimer

> **This software is for educational and research purposes only.**
> Trading foreign exchange and CFDs carries significant risk of loss.
> Past performance is not indicative of future results.
> Always test on a **demo account** before using real funds.
> The authors accept no responsibility for financial losses incurred.

---

## License

MIT License – see `LICENSE` file for details.
