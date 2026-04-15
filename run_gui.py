#!/usr/bin/env python3
"""
AITraderBot Professional — Universal Entry Point

Hem dogrudan Python ile hem de PyInstaller EXE olarak calisir.
Mod secenekleri:
  (argumansiz)         -> GUI (desktop kontrol merkezi)
  --mode gui           -> GUI
  --mode bot           -> Sadece trading bot (headless)
  --mode web           -> Sadece Flask web arayuzu
  --mode dashboard     -> Streamlit dashboard
  --mode all           -> Launcher (bot + web + dashboard)
"""
from __future__ import annotations

import sys
from pathlib import Path

# Kaynak moddayken bot/ modulunu path'e ekle
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def _parse_mode(argv: list[str]) -> str:
    """Komut satiri argumanlarindan mod bilgisini cikar."""
    if "--mode" in argv:
        try:
            idx = argv.index("--mode")
            return argv[idx + 1].lower()
        except (IndexError, ValueError):
            return "gui"
    return "gui"


def main() -> None:
    mode = _parse_mode(sys.argv[1:])

    if mode == "bot":
        from bot.main import main as bot_main
        bot_main()
        return

    if mode == "web":
        from bot.webapp import run as web_main
        web_main()
        return

    if mode == "dashboard":
        import subprocess
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", "bot/dashboard.py"],
            check=False,
        )
        return

    if mode == "all":
        from bot.launcher import main as launcher_main
        launcher_main()
        return

    # default: GUI
    from bot.gui_app import main as gui_main
    gui_main()


if __name__ == "__main__":
    main()
