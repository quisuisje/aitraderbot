"""
AITraderBot GUI — Tema ve Ayar Şeması
Tüm renk paleti ve .env ayar şeması burada tanımlanır.
"""
from __future__ import annotations

# ─────────────────────────────── Renk Paleti ───────────────────────────────
C = {
    "bg":      "#0a1222",
    "bg2":     "#121f38",
    "bg3":     "#0f1930",
    "card":    "#111d35",
    "accent":  "#2d6fff",
    "accent2": "#5aa9ff",
    "text":    "#ecf2ff",
    "muted":   "#a8bddc",
    "border":  "#2b4468",
    "green":   "#2ecc71",
    "red":     "#e74c3c",
    "yellow":  "#f0c419",
    "orange":  "#e67e22",
    "dark":    "#050e1a",
}

# ─────────────────────────── Ayar Şeması (.env) ────────────────────────────
# (env_key, label, type, default)
# type: "str", "int", "float", "bool", "pass"
SETTINGS_SECTIONS: dict[str, list[tuple[str, str, str, str]]] = {
    "MT5 Baglantisi": [
        ("MT5_TERMINAL_PATH", "Terminal Yolu",  "str",  r"C:\Program Files\MetaTrader 5\terminal64.exe"),
        ("MT5_LOGIN",         "Hesap Numarasi", "int",  "12345678"),
        ("MT5_PASSWORD",      "Sifre",          "pass", ""),
        ("MT5_SERVER",        "Broker Sunucusu","str",  "XMGlobal-MT5 2"),
    ],
    "Bot Calisma Ayarlari": [
        ("BOT_SYMBOL",       "Sembol",              "str",  "GOLD"),
        ("BOT_TIMEFRAME",    "Ana Timeframe",       "str",  "M15"),
        ("BOT_MAGIC_NUMBER", "Magic Number",        "int",  "20260414"),
        ("BOT_LOOP_SECONDS", "Dongu Suresi (sn)",   "int",  "5"),
        ("BOT_DRY_RUN",      "Dry Run (Simulasyon)","bool", "true"),
    ],
    "Indikator Ayarlari": [
        ("IND_EMA_PERIOD",          "EMA Periyodu",    "int", "50"),
        ("IND_EMA_TIMEFRAME",       "EMA Timeframe",   "str", "M15"),
        ("IND_STRUCTURE_LOOKBACK",  "HH/LL Lookback",  "int", "20"),
        ("IND_STRUCTURE_TIMEFRAME", "HH/LL Timeframe", "str", "M5"),
        ("IND_VOLUME_TIMEFRAMES",   "Hacim TF Listesi","str", "M1,M5,M15"),
    ],
    "Lot Yonetimi": [
        ("LOT_ATR_PERIOD",    "ATR Periyodu",  "int",   "14"),
        ("LOT_ATR_TIMEFRAME", "ATR Timeframe", "str",   "M15"),
        ("LOT_RISK_FRACTION", "Risk Orani",    "float", "0.003"),
    ],
    "Zamanli Kurallar": [
        ("TIMED_MAX_MINUTES", "Maks Tutma Suresi (dk)", "int",   "5"),
        ("TIMED_TP_RATIO",    "TP Kapatma Orani",       "float", "0.10"),
    ],
    "Risk Kontrolleri": [
        ("RISK_MAX_SPREAD_POINTS", "Maks Spread (puan)",  "int",   "30"),
        ("RISK_MAX_OPEN_TRADES",   "Maks Acik Islem",     "int",   "1"),
        ("RISK_MAX_DAILY_LOSS",    "Gunluk Kayip Limiti", "float", "0"),
    ],
    "Web Arayuzu": [
        ("WEB_HOST",       "Sunucu Adresi", "str", "0.0.0.0"),
        ("WEB_PORT",       "Port",          "int", "8085"),
        ("WEB_PUBLIC_URL", "Genel URL",     "str", "http://localhost:8085"),
    ],
}


def all_settings() -> list[tuple[str, str, str, str]]:
    """Tum ayar item'larini duz liste olarak dondurur."""
    items: list[tuple[str, str, str, str]] = []
    for section in SETTINGS_SECTIONS.values():
        items.extend(section)
    return items


def default_values() -> dict[str, str]:
    """Varsayilan degerler sozlugu."""
    return {key: default for key, _, _, default in all_settings()}
