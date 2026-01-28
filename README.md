# AI Trader Bot (MT5)

This repository contains a Python-based MetaTrader 5 trading bot scaffold for GOLD (XAUUSD) on XMGlobal accounts. It is designed to run on a Windows-based VDS with MT5 installed.

> ⚠️ **Important:** Trading is risky and no strategy can guarantee a fixed win rate. This scaffold focuses on structure, observability, and configurability rather than promises of performance.

## Features
- MT5 connectivity with symbol configuration.
- Indicator toggles: Fair Value Gap (FVG), Stochastic, Bollinger Bands, Volume.
- Strategy engine with rule toggles.
- Rich terminal dashboard for live status.
- Structured logging to file for analysis.

## Quick start
1. Install Python 3.11 on your Windows VDS.
2. Install requirements:
   ```bash
   pip install -r requirements.txt
   ```
3. Copy and edit config:
   ```bash
   copy config.example.yaml config.yaml
   ```
4. Run:
   ```bash
   python -m aitraderbot
   ```

## Notes
- MT5 must be installed and logged in to the XMGlobal account on the same machine.
- This scaffold does **not** auto-train or self-improve. Use the logging output to evaluate and iterate.
