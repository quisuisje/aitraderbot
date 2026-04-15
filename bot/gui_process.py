"""
AITraderBot GUI — Surec Yoneticisi
Bot ve Web UI alt sureclerini baslat/durdur/izle.
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    """PyInstaller EXE icinde mi calisiyoruz?"""
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Uygulama kok dizini (EXE veya kaynak icin)."""
    if is_frozen():
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def env_file_path() -> Path:
    """.env dosyasinin yolu."""
    root = app_root()
    return root / ".env"


def read_env_file() -> dict[str, str]:
    """.env dosyasini oku."""
    env: dict[str, str] = {}
    path = env_file_path()
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, _, v = line.partition("=")
                        env[k.strip()] = v.strip().strip("'\"")
        except Exception:
            pass
    return env


def write_env_file(values: dict[str, str]) -> None:
    """.env dosyasina degerleri yaz (mevcutlari koruyarak)."""
    path = env_file_path()
    existing = read_env_file()
    existing.update(values)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f'{k}={v}\n' for k, v in existing.items()]
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_mode_command(mode: str) -> list[str]:
    """
    'bot' veya 'web' modu icin komut uret.
    - EXE icinde: kendi EXE'yi --mode arguman ile cagir
    - Kaynak: python -m bot.main / -m bot.webapp
    """
    if is_frozen():
        return [sys.executable, "--mode", mode]
    if mode == "bot":
        return [sys.executable, "-m", "bot.main"]
    if mode == "web":
        return [sys.executable, "-m", "bot.webapp"]
    return [sys.executable]


class ManagedProcess:
    """Cikti yakalamali tek bir alt surec."""

    def __init__(self, name: str, log_queue: queue.Queue) -> None:
        self.name = name
        self._proc: Optional[subprocess.Popen] = None
        self._log_queue = log_queue
        self._reader_thread: Optional[threading.Thread] = None

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def pid(self) -> Optional[int]:
        return self._proc.pid if self._proc else None

    def start(self, cmd: list[str], cwd: Optional[Path] = None) -> None:
        if self.is_running():
            self._log(f"[{self.name}] Zaten calisiyor.")
            return
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(cwd) if cwd else None,
                env=env,
            )
            self._reader_thread = threading.Thread(
                target=self._read_output, daemon=True
            )
            self._reader_thread.start()
            self._log(f"[{self.name}] Baslatildi (PID={self._proc.pid})")
        except Exception as e:
            self._log(f"[{self.name}] HATA: Baslatilamadi: {e}")
            self._proc = None

    def stop(self, timeout: float = 5.0) -> None:
        if not self.is_running():
            return
        assert self._proc is not None
        try:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=2)
            self._log(f"[{self.name}] Durduruldu.")
        except Exception as e:
            self._log(f"[{self.name}] Durdurma hatasi: {e}")

    def _read_output(self) -> None:
        if not self._proc or not self._proc.stdout:
            return
        try:
            for line in iter(self._proc.stdout.readline, ""):
                if line:
                    self._log_queue.put((f"[{self.name}] {line.rstrip()}", self.name))
        except Exception:
            pass
        finally:
            try:
                if self._proc and self._proc.stdout:
                    self._proc.stdout.close()
            except Exception:
                pass

    def _log(self, message: str) -> None:
        self._log_queue.put((message, self.name))
