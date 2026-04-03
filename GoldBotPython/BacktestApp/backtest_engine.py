"""
BacktestDataLoader — MT5'ten geçmiş veri çeker ve CSV olarak önbellekler.

Desteklenen zaman dilimleri: H1, M15, M5, M1
CSV önbelleği: BacktestApp/cache/<symbol>_<timeframe>_<start>_<end>.csv
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

# MT5 opsiyonel
try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False
    mt5 = None

# Proje kökünü path'e ekle (src modülleri için)
_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

CACHE_DIR = _HERE / "cache"

TIMEFRAME_MAP: Dict[str, int] = {}

if MT5_AVAILABLE:
    TIMEFRAME_MAP = {
        "M1":  mt5.TIMEFRAME_M1,
        "M5":  mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1":  mt5.TIMEFRAME_H1,
        "H4":  mt5.TIMEFRAME_H4,
        "D1":  mt5.TIMEFRAME_D1,
    }
else:
    TIMEFRAME_MAP = {
        "M1": 1, "M5": 5, "M15": 15, "M30": 30,
        "H1": 60, "H4": 240, "D1": 1440,
    }

SUPPORTED_TIMEFRAMES = ("H1", "M15", "M5", "M1")


class BacktestDataLoader:
    """
    MT5'ten geçmiş veri çeker ve CSV olarak önbellekler.

    Kullanım:
        loader = BacktestDataLoader(mt5_config={"login": ..., "password": ..., "server": ...})
        data = loader.load_data("XAUUSD", "M5", datetime(2024,1,1), datetime(2024,3,1))
        df_m5 = data["M5"]
    """

    def __init__(self, mt5_config: Optional[dict] = None):
        self.mt5_config = mt5_config or {}
        self._connected = False
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_data(
        self,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> pd.DataFrame:
        """
        Tek bir zaman dilimi için veri döndürür.

        Önce CSV önbelleğine bakar; yoksa MT5'ten çeker ve önbelleğe kaydeder.

        Parameters
        ----------
        symbol    : İşlem sembolü, örn. "XAUUSD" veya "GOLD"
        timeframe : "H1", "M15", "M5" veya "M1"
        start_date: Başlangıç tarihi (dahil)
        end_date  : Bitiş tarihi (dahil)

        Returns
        -------
        pd.DataFrame  columns: time, open, high, low, close, tick_volume
        """
        cache_path = self._cache_path(symbol, timeframe, start_date, end_date)

        if cache_path.exists():
            print(f"[DataLoader] Önbellekten yükleniyor: {cache_path.name}")
            return self._read_cache(cache_path)

        print(f"[DataLoader] MT5'ten çekiliyor: {symbol} {timeframe} "
              f"{start_date.date()} – {end_date.date()}")
        df = self._fetch_from_mt5(symbol, timeframe, start_date, end_date)

        if df is not None and not df.empty:
            self._write_cache(df, cache_path)
            print(f"[DataLoader] Önbelleğe kaydedildi: {cache_path.name} ({len(df)} bar)")
        else:
            print(f"[DataLoader] UYARI: {symbol} {timeframe} için veri alınamadı.")
            df = pd.DataFrame(columns=["time", "open", "high", "low", "close", "tick_volume"])

        return df

    def load_all_timeframes(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, pd.DataFrame]:
        """
        H1, M15, M5 ve M1 verilerini ayrı ayrı çeker.

        Returns
        -------
        dict  {"H1": df_h1, "M15": df_m15, "M5": df_m5, "M1": df_m1}
        """
        result: Dict[str, pd.DataFrame] = {}
        for tf in SUPPORTED_TIMEFRAMES:
            result[tf] = self.load_data(symbol, tf, start_date, end_date)
        return result

    # ------------------------------------------------------------------
    # MT5 bağlantı yönetimi
    # ------------------------------------------------------------------

    def connect(self) -> bool:
        """MT5'e bağlan. Zaten bağlıysa True döner."""
        if not MT5_AVAILABLE:
            print("[DataLoader] MetaTrader5 paketi yüklü değil.")
            return False

        if self._connected:
            return True

        login    = self.mt5_config.get("login", 0)
        password = self.mt5_config.get("password", "")
        server   = self.mt5_config.get("server", "")
        timeout  = self.mt5_config.get("timeout", 10000)

        kwargs: dict = {"timeout": timeout}
        if login:
            kwargs["login"]    = int(login)
            kwargs["password"] = str(password)
            kwargs["server"]   = str(server)

        if not mt5.initialize(**kwargs):
            print(f"[DataLoader] MT5 bağlantısı başarısız: {mt5.last_error()}")
            return False

        self._connected = True
        print("[DataLoader] MT5 bağlantısı kuruldu.")
        return True

    def disconnect(self):
        """MT5 bağlantısını kapat."""
        if MT5_AVAILABLE and self._connected:
            mt5.shutdown()
            self._connected = False
            print("[DataLoader] MT5 bağlantısı kapatıldı.")

    # ------------------------------------------------------------------
    # Dahili yardımcılar
    # ------------------------------------------------------------------

    def _fetch_from_mt5(
        self,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> Optional[pd.DataFrame]:
        """MT5'ten ham veri çeker; DataFrame veya None döner."""
        if not self.connect():
            return None

        tf_const = TIMEFRAME_MAP.get(timeframe.upper())
        if tf_const is None:
            print(f"[DataLoader] Bilinmeyen zaman dilimi: {timeframe}")
            return None

        rates = mt5.copy_rates_range(symbol, tf_const, start_date, end_date)
        if rates is None or len(rates) == 0:
            print(f"[DataLoader] Veri alınamadı ({mt5.last_error()})")
            return None

        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s")
        df = df[["time", "open", "high", "low", "close", "tick_volume"]].copy()
        df = df[(df["time"] >= pd.Timestamp(start_date)) &
                (df["time"] <= pd.Timestamp(end_date))].reset_index(drop=True)
        return df

    @staticmethod
    def _cache_path(
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> Path:
        fname = (
            f"{symbol}_{timeframe}_"
            f"{start_date.strftime('%Y%m%d')}_"
            f"{end_date.strftime('%Y%m%d')}.csv"
        )
        return CACHE_DIR / fname

    @staticmethod
    def _read_cache(path: Path) -> pd.DataFrame:
        df = pd.read_csv(path, parse_dates=["time"])
        return df

    @staticmethod
    def _write_cache(df: pd.DataFrame, path: Path):
        df.to_csv(path, index=False)
