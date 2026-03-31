"""
Risk management module for GoldBotPython.

Handles:
- Position sizing (fixed lot / risk-based)
- Daily loss limit check
- Max drawdown protection
- Trailing stop updates  (ATR-based)
- Breakeven logic
- Partial close logic  (original 50 % single level)
- Partial TP logic     (new 33 / 33 / 34 % three-level system)
"""
from __future__ import annotations

import math
from typing import Optional, Dict, Any, Tuple

from .logger import setup_logger

log = setup_logger("RiskManager")


class RiskManager:
    """Centralised risk control for the XAUUSD scalping bot."""

    def __init__(self, config: dict):
        self.config  = config

        # Runtime state (initialised once)
        self._day_start_balance:     float = 0.0
        self._peak_equity:           float = 0.0
        self._daily_loss_hit:        bool  = False
        self._breakevenned_tickets:  set   = set()
        self._partial_closed_tickets: set  = set()   # legacy single-level tracking
        self._tp1_done_tickets:       set  = set()   # TP1 33 % done
        self._tp2_done_tickets:       set  = set()   # TP2 33 % done
        self._original_volumes: Dict[int, float] = {}  # ticket → pozisyon açılış hacmi

        self._load_params()

    def _load_params(self):
        """Load/reload all parameters from self.config."""
        trading = self.config.get("trading", {})
        risk    = self.config.get("risk", {})

        self.lot_mode:      str   = trading.get("lot_mode", "risk")
        self.fixed_lot:     float = float(trading.get("fixed_lot", 0.01))
        self.risk_pct:      float = float(trading.get("risk_percent", 1.0))
        self.max_positions: int   = int(
            risk.get("max_positions", trading.get("max_open_positions", 3))
        )
        self.max_lot:       float = float(trading.get("max_lot", 5.0))

        self.daily_loss_limit_enabled: bool  = bool(risk.get("daily_loss_limit_enabled", True))
        self.daily_loss_limit_pct:     float = float(risk.get("daily_loss_limit_percent", 3.0))
        self.drawdown_pct:             float = float(risk.get("drawdown_protection_percent", 5.0))

        self.trailing_enabled:      bool  = bool(risk.get("trailing_stop_enabled", True))
        self.trailing_atr_mult:     float = float(risk.get("trailing_stop_atr_multiplier", 1.0))

        self.breakeven_enabled:       bool  = bool(risk.get("breakeven_enabled", True))
        self.breakeven_trigger_pct:   float = float(risk.get("breakeven_trigger_percent", 50.0))

        # Legacy single-level partial close (kept for backward compat)
        self.partial_close_enabled:       bool  = bool(risk.get("partial_close_enabled", True))
        self.partial_close_pct:           float = float(risk.get("partial_close_percent", 50.0))
        self.partial_close_trigger_pct:   float = float(risk.get("partial_close_trigger_percent", 50.0))

        # Partial TP percentages  [TP1 %, TP2 %, TP3 trailing %]
        partial_tp = risk.get("partial_tp_levels", [33, 33, 34])
        self.partial_tp_pct = [float(x) for x in partial_tp]

        # Pyramiding
        self.pyramiding_enabled:    bool  = bool(risk.get("pyramiding_enabled", True))
        self.pyramid_max_adds:      int   = int(risk.get("pyramiding_max_additions", 2))
        self.pyramid_min_score:     float = float(risk.get("pyramiding_min_score", 70.0))

    def reload_config(self, config: dict):
        """Hot-reload all risk parameters without resetting daily counters."""
        self.config = config
        self._load_params()
        trading = config.get("trading", {})
        risk = config.get("risk", {})
        max_positions = int(risk.get("max_positions", trading.get("max_open_positions", 3)))
        risk_pct = float(trading.get("risk_percent", 1.0))
        log.info(f"Config yeniden yüklendi: max_positions={max_positions} risk_pct={risk_pct}")

    # ------------------------------------------------------------------
    # Session initialisation
    # ------------------------------------------------------------------

    def reset_daily(self, balance: float):
        self._day_start_balance = balance
        if self._peak_equity < balance:
            self._peak_equity = balance
        self._daily_loss_hit = False
        log.info(f"Daily counters reset. Start balance: {balance:.2f}")

    def update_peak(self, equity: float):
        if equity > self._peak_equity:
            self._peak_equity = equity

    def register_position(self, ticket: int, volume: float):
        """Pozisyon açıldığında orijinal hacmi kaydet (kısmi TP hesabı için)."""
        self._original_volumes[ticket] = volume
        log.debug(f"register_position: ticket={ticket} original_volume={volume:.2f}")

    # ------------------------------------------------------------------
    # Guard checks
    # ------------------------------------------------------------------

    @property
    def trading_halted(self) -> bool:
        return self._daily_loss_hit

    def check_daily_loss(self, balance: float) -> Tuple[bool, str]:
        risk = self.config.get("risk", {})
        daily_loss_limit_enabled = bool(risk.get("daily_loss_limit_enabled", True))
        daily_loss_limit_pct = float(risk.get("daily_loss_limit_percent", 3.0))
        if not daily_loss_limit_enabled:
            return False, ""
        if self._day_start_balance <= 0:
            return False, ""
        loss_pct = (self._day_start_balance - balance) / self._day_start_balance * 100
        if math.isnan(loss_pct) or math.isinf(loss_pct):
            log.warning(
                f"dailyLossPct hesaplanamadı (NaN/infinity): "
                f"start={self._day_start_balance:.2f} balance={balance:.2f} — hesaplama atlandı"
            )
            return False, ""
        if loss_pct >= daily_loss_limit_pct:
            self._daily_loss_hit = True
            msg = (f"Daily loss limit hit: {loss_pct:.2f}% >= {daily_loss_limit_pct}%")
            log.warning(msg)
            return True, msg
        return False, ""

    def check_drawdown(self, equity: float) -> Tuple[bool, str]:
        risk = self.config.get("risk", {})
        drawdown_pct = float(risk.get("drawdown_protection_percent", 5.0))
        if self._peak_equity <= 0:
            return False, ""
        dd_pct = (self._peak_equity - equity) / self._peak_equity * 100
        if math.isnan(dd_pct) or math.isinf(dd_pct):
            return False, ""
        if dd_pct >= drawdown_pct:
            msg = (f"Drawdown protection: {dd_pct:.2f}% >= {drawdown_pct}%")
            log.warning(msg)
            return True, msg
        return False, ""

    def can_open_new_position(self, open_count: int) -> Tuple[bool, str]:
        trading = self.config.get("trading", {})
        risk = self.config.get("risk", {})
        max_positions = int(
            risk.get("max_positions", trading.get("max_open_positions", 3))
        )
        if self._daily_loss_hit:
            return False, "Daily loss limit reached."
        if open_count >= max_positions:
            return False, f"Max pozisyon limitine ulaşıldı: {open_count} pozisyon açık"
        return True, ""

    # ------------------------------------------------------------------
    # Position sizing
    # ------------------------------------------------------------------

    def calculate_lot_size(self, balance: float,
                           sl_distance_price: float,
                           contract_size: float = 100.0,
                           pip_value: float = 1.0) -> float:
        """
        Calculate lot size for XAUUSD.

        XAUUSD pip convention:
          - 1 pip  = $0.01 price move
          - 1 lot  = 100 oz
          - pip_value = $1.00 per lot per pip

        Formula:
          sl_pips = sl_distance_price / 0.01
          risk_amount = balance * risk_pct / 100
          lots = risk_amount / (sl_pips * pip_value)

        Lot limits: min=0.01, max=5.0, rounded to nearest 0.01.
        """
        trading = self.config.get("trading", {})
        lot_mode  = trading.get("lot_mode", "risk")
        fixed_lot = float(trading.get("fixed_lot", 0.01))
        risk_pct  = float(trading.get("risk_percent", 1.0))
        max_lot   = float(trading.get("max_lot", 5.0))

        if lot_mode == "fixed":
            log.info(f"Lot calc (fixed): lot={fixed_lot:.2f}")
            return fixed_lot
        if sl_distance_price <= 0:
            log.warning("SL distance is zero; using fixed lot.")
            return fixed_lot

        # XAUUSD: 1 pip = $0.01 price move
        # pip_value is provided dynamically (tick_value / tick_size * point from MT5)
        # Falls back to 1.0 if not supplied.
        xau_pip_size  = 0.01                              # one pip in price terms
        xau_pip_value = pip_value if pip_value > 0 else 1.0   # dynamic from MT5 symbol info
        sl_pips       = sl_distance_price / xau_pip_size

        risk_amount   = balance * (risk_pct / 100.0)
        raw_lots      = risk_amount / (sl_pips * xau_pip_value)

        # NaN veya infinity kontrolü — hatalı hesaplamayı sabit lot ile güvenceye al
        if math.isnan(raw_lots) or math.isinf(raw_lots) or raw_lots <= 0:
            log.warning(
                f"Lot hesabı geçersiz (raw_lots={raw_lots}) — sabit lot kullanılıyor: {fixed_lot}"
            )
            return fixed_lot

        # Round down to nearest 0.01 then clamp
        lots = int(raw_lots / 0.01) * 0.01
        lots = round(lots, 2)
        lots = max(0.01, min(lots, max_lot))

        log.info(
            f"Lot calc: balance={balance:.2f} risk_pct={risk_pct:.2f}% "
            f"risk_amount={risk_amount:.2f} sl_price_dist={sl_distance_price:.5f} "
            f"sl_pips={sl_pips:.2f} pip_value={xau_pip_value:.4f} (dinamik={pip_value != 1.0}) "
            f"raw_lots={raw_lots:.4f} final_lots={lots:.2f}"
        )
        return lots

    # ------------------------------------------------------------------
    # Position management helpers  (called by TradeManager each tick)
    # ------------------------------------------------------------------

    def check_breakeven(self, position: Dict[str, Any],
                        current_price: float) -> Optional[float]:
        """
        If position has reached the breakeven trigger level, return new SL = entry.
        """
        if not self.breakeven_enabled:
            return None
        ticket = position["ticket"]
        if ticket in self._breakevenned_tickets:
            return None

        entry    = position["price_open"]
        tp       = position["tp"]
        sl       = position["sl"]
        pos_type = position["type"]  # 0=BUY, 1=SELL

        if tp == 0 or sl == 0:
            return None

        tp_dist      = abs(tp - entry)
        trigger_dist = tp_dist * (self.breakeven_trigger_pct / 100.0)

        if pos_type == 0:  # BUY
            if current_price >= entry + trigger_dist and sl < entry:
                self._breakevenned_tickets.add(ticket)
                log.info(f"Breakeven triggered: ticket={ticket} new_sl={entry:.5f}")
                return entry
        else:  # SELL
            if current_price <= entry - trigger_dist and sl > entry:
                self._breakevenned_tickets.add(ticket)
                log.info(f"Breakeven triggered: ticket={ticket} new_sl={entry:.5f}")
                return entry
        return None

    def check_partial_close(self, position: Dict[str, Any],
                            current_price: float,
                            volume_min: float = 0.01) -> Optional[float]:
        """
        Legacy single-level partial close (50 % at 50 % of TP).
        Returns volume to close, or None.

        If remaining volume after partial close would be below volume_min,
        the full position is closed instead.
        """
        if not self.partial_close_enabled:
            return None
        ticket = position["ticket"]
        if ticket in self._partial_closed_tickets:
            return None

        entry    = position["price_open"]
        tp       = position["tp"]
        volume   = position["volume"]
        pos_type = position["type"]

        if tp == 0:
            return None

        tp_dist      = abs(tp - entry)
        trigger_dist = tp_dist * (self.partial_close_trigger_pct / 100.0)

        triggered = (
            (pos_type == 0 and current_price >= entry + trigger_dist) or
            (pos_type == 1 and current_price <= entry - trigger_dist)
        )
        if triggered:
            close_vol = round(volume * (self.partial_close_pct / 100.0), 2)
            close_vol = max(0.01, close_vol)

            # Minimum lot check: if remaining would be below volume_min, close all
            remaining_vol = round(volume - close_vol, 2)
            if remaining_vol < volume_min:
                log.warning(
                    f"Partial close: kalan lot {remaining_vol:.2f} < volume_min {volume_min:.2f} "
                    f"— tüm pozisyon kapatılıyor (ticket={ticket})"
                )
                self._partial_closed_tickets.add(ticket)
                return volume  # full close

            if close_vol >= volume:
                return None
            self._partial_closed_tickets.add(ticket)
            log.info(f"Partial close: ticket={ticket} vol={close_vol}")
            return close_vol
        return None

    def check_partial_tp(self, position: Dict[str, Any],
                         current_price: float,
                         tp_level: float,
                         stage: int = 0,
                         volume_min: float = 0.01) -> Optional[float]:
        """
        New 33/33/34 partial TP system.

        Args:
            position:      MT5 position dict
            current_price: Current bid/ask
            tp_level:      Price level for this TP stage
            stage:         0 = TP1 (33 %), 1 = TP2 (33 %), 2 = trailing (34 %)
            volume_min:    Minimum lot size for the symbol (from MT5 symbol_info)

        Returns:
            Volume to close (33 or 34 % of original), or None.
            Returns full volume if remaining would be below volume_min.
        """
        if stage not in (0, 1):
            return None   # stage 2 handled by trailing stop

        ticket   = position["ticket"]
        pos_type = position["type"]  # 0=BUY, 1=SELL
        volume   = position["volume"]   # mevcut (kısmen kapatılmış olabilir) hacim

        tracking_set = self._tp1_done_tickets if stage == 0 else self._tp2_done_tickets
        if ticket in tracking_set:
            return None

        reached = (
            (pos_type == 0 and current_price >= tp_level) or
            (pos_type == 1 and current_price <= tp_level)
        )
        if not reached:
            return None

        pct = self.partial_tp_pct[stage] if stage < len(self.partial_tp_pct) else 33.0

        # TP1 ve TP2 için orijinal hacim üzerinden hesapla; TP3 için kalan hacmi kapat
        original_volume = self._original_volumes.get(ticket, volume)
        close_vol = round(original_volume * (pct / 100.0), 2)
        close_vol = max(0.01, close_vol)

        # Kapatılacak lot mevcut hacmi geçemez
        close_vol = min(close_vol, volume)

        # Minimum lot check: if remaining would be below volume_min, close full position
        remaining_vol = round(volume - close_vol, 2)
        if remaining_vol < volume_min:
            log.warning(
                f"Partial TP{stage + 1}: kalan lot {remaining_vol:.2f} < volume_min {volume_min:.2f} "
                f"— tüm pozisyon kapatılıyor (ticket={ticket})"
            )
            # tracking_set.add(ticket) → confirm_partial_tp() ile yapılacak
            log.info(f"Full close (min lot nedeniyle TP{stage+1}): ticket={ticket} vol={volume}")
            return volume  # full close

        if close_vol >= volume:
            return None   # safety guard
        # NOT: tracking_set.add(ticket) burada YAPILMIYOR.
        # Takip, yalnızca MT5 close emri başarılı olursa confirm_partial_tp() ile yapılır.
        log.info(
            f"Partial TP{stage+1} ({pct:.0f}% of original {original_volume:.2f} lot): "
            f"ticket={ticket} close_vol={close_vol}"
        )
        return close_vol

    def confirm_partial_tp(self, ticket: int, stage: int) -> None:
        """
        MT5 kısmi kapatma başarılı olduğunda çağrılır.
        Tracking set'i yalnızca burada günceller — emir başarısız olursa tekrar deneme yapılabilir.
        """
        if stage == 0:
            self._tp1_done_tickets.add(ticket)
        elif stage == 1:
            self._tp2_done_tickets.add(ticket)
        log.debug(f"Partial TP{stage+1} onayland: ticket={ticket}")

    def calculate_trailing_stop(self, position: Dict[str, Any],
                                 current_price: float,
                                 atr: float) -> Optional[float]:
        """
        ATR-based trailing stop.  Returns new SL if it should be moved, else None.
        """
        if not self.trailing_enabled or atr <= 0:
            return None

        entry      = position["price_open"]
        current_sl = position["sl"]
        pos_type   = position["type"]
        trail_dist = atr * self.trailing_atr_mult

        if pos_type == 0:  # BUY
            new_sl = current_price - trail_dist
            if new_sl > current_sl and new_sl > entry:
                return round(new_sl, 5)
        else:  # SELL
            new_sl = current_price + trail_dist
            if new_sl < current_sl and new_sl < entry:
                return round(new_sl, 5)
        return None

    def remove_ticket_tracking(self, ticket: int):
        """Clean up all internal state when a position is closed."""
        self._breakevenned_tickets.discard(ticket)
        self._partial_closed_tickets.discard(ticket)
        self._tp1_done_tickets.discard(ticket)
        self._tp2_done_tickets.discard(ticket)
        self._original_volumes.pop(ticket, None)
