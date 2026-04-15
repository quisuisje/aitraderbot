from __future__ import annotations

import argparse
import signal
import subprocess
import sys
import time
import webbrowser
from collections.abc import Sequence

from bot.config import load_config


def _spawn(cmd: Sequence[str]) -> subprocess.Popen:
    return subprocess.Popen(cmd)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TraderBot suite launcher (Bot + Flask Web UI + Streamlit Dashboard)."
    )
    parser.add_argument(
        "--mode",
        choices=["all", "bot", "web", "dashboard"],
        default="all",
        help="Hangi bileşen(ler) başlatılsın.",
    )
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Flask Web UI adresini tarayıcıda otomatik aç.",
    )
    args = parser.parse_args()

    cfg = load_config()
    processes: list[subprocess.Popen] = []

    if args.mode in {"all", "bot"}:
        processes.append(_spawn([sys.executable, "-m", "bot.main"]))
    if args.mode in {"all", "web"}:
        processes.append(_spawn([sys.executable, "-m", "bot.webapp"]))
    if args.mode in {"all", "dashboard"}:
        processes.append(_spawn([sys.executable, "-m", "streamlit", "run", "bot/dashboard.py"]))

    if args.open_browser and args.mode in {"all", "web"}:
        time.sleep(2)
        webbrowser.open(cfg.web_public_url)

    def _shutdown(*_: object) -> None:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
        for proc in processes:
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        while True:
            for proc in processes:
                code = proc.poll()
                if code is not None:
                    _shutdown()
            time.sleep(1)
    except KeyboardInterrupt:
        _shutdown()


if __name__ == "__main__":
    main()
