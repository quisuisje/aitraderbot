#!/usr/bin/env python3
"""
AITraderBot — EXE Build Scripti
PyInstaller ile tek dosyalik Windows EXE olusturur.

Kullanim:
    python build_exe.py

Ciktilar:
    dist/AITraderBot.exe
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> None:
    entry = Path("run_gui.py")
    if not entry.exists():
        raise FileNotFoundError(
            "Entry point bulunamadi: run_gui.py\n"
            "Bu scripti proje kok dizininden calistirin."
        )

    # Hidden imports — PyInstaller otomatik yakalayamadiklari
    hidden_imports = [
        "dotenv",
        "tkinter",
        "tkinter.ttk",
        "tkinter.scrolledtext",
        "tkinter.messagebox",
        "tkinter.filedialog",
        "flask",
        "MetaTrader5",
        "numpy",
        "pandas",
        "plotly",
        "plotly.graph_objs",
        # Bot modulleri
        "bot",
        "bot.main",
        "bot.bot",
        "bot.config",
        "bot.mt5_client",
        "bot.indicators",
        "bot.execution",
        "bot.risk_manager",
        "bot.logging_setup",
        "bot.webapp",
        "bot.launcher",
        "bot.dashboard",
        "bot.gui_app",
        "bot.gui_process",
        "bot.gui_schema",
    ]

    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",          # Windows'ta konsol penceresini gizle
        "--name",
        "AITraderBot",
    ]

    # Hidden imports
    for mod in hidden_imports:
        cmd.extend(["--hidden-import", mod])

    # Collect all bot submodule
    cmd.extend(["--collect-submodules", "bot"])

    # Ornek .env dosyasini yanina koy (varsa)
    env_example = Path(".env.example")
    if env_example.exists():
        # Linux:  ".env.example:."
        # Windows: ".env.example;."
        sep = ";" if sys.platform.startswith("win") else ":"
        cmd.extend(["--add-data", f".env.example{sep}."])

    cmd.append(str(entry))

    print("=" * 60)
    print("AITraderBot EXE Build")
    print("=" * 60)
    print(f"Entry point : {entry}")
    print(f"Platform    : {sys.platform}")
    print(f"Python      : {sys.version.split()[0]}")
    print(f"Komut       : {' '.join(cmd)}")
    print("=" * 60)

    result = subprocess.run(cmd, check=False)

    if result.returncode == 0:
        exe_path = Path("dist") / ("AITraderBot.exe" if sys.platform.startswith("win") else "AITraderBot")
        print()
        print("=" * 60)
        print("BUILD BASARILI")
        print("=" * 60)
        print(f"EXE yolu: {exe_path.resolve()}")
        print()
        print("Kullanim:")
        print("  AITraderBot.exe                 -> GUI kontrol merkezi")
        print("  AITraderBot.exe --mode bot      -> Sadece bot (headless)")
        print("  AITraderBot.exe --mode web      -> Sadece web UI")
        print("  AITraderBot.exe --mode all      -> Bot + Web + Dashboard")
    else:
        print()
        print("=" * 60)
        print(f"BUILD BASARISIZ (exit code: {result.returncode})")
        print("=" * 60)
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
