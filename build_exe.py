from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> None:
    entry = Path("run_traderbot.py")
    if not entry.exists():
        raise FileNotFoundError("run_traderbot.py bulunamadı.")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "TraderBotSuite",
        str(entry),
    ]
    subprocess.run(cmd, check=True)
    print("EXE hazır: dist/TraderBotSuite.exe")


if __name__ == "__main__":
    main()
