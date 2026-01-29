from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def update_config_file(config_path: Path | str, updates: dict[str, Any]) -> dict[str, Any]:
    path = Path(config_path)
    if not path.exists():
        return {}

    data = _read_config(path)
    applied: dict[str, Any] = {}
    for key, value in updates.items():
        if value is None:
            continue
        _set_nested_value(data, key, value)
        applied[key] = value

    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return applied


def _read_config(path: Path) -> dict[str, Any]:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _set_nested_value(data: dict[str, Any], key: str, value: Any) -> None:
    if "." not in key:
        data[key] = value
        return
    parts = key.split(".")
    cursor = data
    for part in parts[:-1]:
        if part not in cursor or not isinstance(cursor[part], dict):
            cursor[part] = {}
        cursor = cursor[part]
    cursor[parts[-1]] = value
