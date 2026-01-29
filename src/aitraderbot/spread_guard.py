from __future__ import annotations


def is_spread_acceptable(current_spread: float, max_allowed_spread: float = 2.0) -> bool:
    """Return True when the spread is within the allowed threshold."""
    return current_spread <= max_allowed_spread
