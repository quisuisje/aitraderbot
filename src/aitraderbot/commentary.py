from __future__ import annotations

from typing import Iterable


def generate_trade_comment(trade_data: dict) -> str:
    signals = _normalize_signals(trade_data.get("signals"))
    result = str(trade_data.get("tp_sl_result") or trade_data.get("result") or "").lower()
    duration = trade_data.get("duration_minutes")
    pip_change = trade_data.get("pip_change")
    signal_text = " ve ".join(signals) if signals else "sinyal desteği olmadan"

    duration_text = ""
    if isinstance(duration, (int, float)) and duration > 0:
        duration_text = f"{duration:.1f} dakikada "

    if result == "tp":
        result_text = "TP oldu"
    elif result == "sl":
        result_text = "SL oldu"
    elif result:
        result_text = f"{result.upper()} ile kapandı"
    else:
        result_text = "sonuçlandı"

    pip_text = ""
    if isinstance(pip_change, (int, float)):
        pip_text = f" ({pip_change:.1f} pip)"

    return f"Bu işlem {signal_text} ile {duration_text}{result_text}{pip_text}."


def _normalize_signals(signals: Iterable[str] | str | dict | None) -> list[str]:
    if signals is None:
        return []
    if isinstance(signals, dict):
        return [name.upper() for name, active in signals.items() if active]
    if isinstance(signals, str):
        parts = [segment.strip() for segment in signals.split(",") if segment.strip()]
        return [part.upper() for part in parts]
    return [str(signal).upper() for signal in signals if str(signal).strip()]
