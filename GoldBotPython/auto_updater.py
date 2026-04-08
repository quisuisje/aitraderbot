"""
auto_updater.py – Her 5 dakikada bir GitHub'da yeni commit olup olmadığını kontrol eder.
Yeni commit varsa güvenli bir şekilde günceller ve botu yeniden başlatır.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime

# ── Config yükle ─────────────────────────────────────────────────────────────
def _load_config() -> dict:
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}

_cfg = _load_config()
_updater_cfg = _cfg.get("updater", {})

# ── Ayarlar (config.json: updater bölümü) ────────────────────────────────────
LOG_DIR       = os.path.join(os.path.dirname(__file__), "logs")
UPDATER_LOG   = os.path.join(LOG_DIR, "auto_updater.log")
INTERVAL_SEC  = int(_updater_cfg.get("interval_minutes", 5)) * 60
REMOTE        = str(_updater_cfg.get("remote", "origin"))
BRANCH        = str(_updater_cfg.get("branch", "main"))

# ── Yardımcı fonksiyonlar ─────────────────────────────────────────────────────

def _ensure_log_dir() -> None:
    os.makedirs(LOG_DIR, exist_ok=True)


def _ulog(message: str) -> None:
    """Updater'ın kendi log dosyasına yazar ve konsola basar."""
    _ensure_log_dir()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {message}"
    print(line)
    with open(UPDATER_LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def _run(cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    """Komutu çalıştırır; (returncode, stdout, stderr) döner."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=cwd,
            timeout=60,
        )
        return result.returncode, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "Zaman aşımı (60 sn)"
    except FileNotFoundError as exc:
        return -1, "", f"Komut bulunamadı: {exc}"
    except Exception as exc:
        return -1, "", str(exc)


def _repo_root() -> str:
    """Scriptin bulunduğu dizini proje kökü olarak döner."""
    return os.path.dirname(os.path.abspath(__file__))


def _get_local_head(root: str) -> str | None:
    rc, out, err = _run(["git", "rev-parse", "HEAD"], cwd=root)
    if rc != 0:
        _ulog(f"[HATA] git rev-parse HEAD: {err}")
        return None
    return out


def _get_remote_head(root: str) -> str | None:
    """fetch + remote HEAD hash'ini döner."""
    rc, out, err = _run(["git", "fetch", REMOTE, BRANCH], cwd=root)
    if rc != 0:
        _ulog(f"[HATA] git fetch: {err}")
        return None

    rc, out, err = _run(["git", "rev-parse", f"{REMOTE}/{BRANCH}"], cwd=root)
    if rc != 0:
        _ulog(f"[HATA] git rev-parse {REMOTE}/{BRANCH}: {err}")
        return None
    return out


def _stash_has_entry(root: str) -> bool:
    rc, out, _ = _run(["git", "stash", "list"], cwd=root)
    return rc == 0 and bool(out)


def _restart_bot() -> None:
    """bot_state.py üzerinden botu durdurur ve yeniden başlatır."""
    try:
        # bot_state modülünü import edip stop/start callback'lerini çağır
        repo = _repo_root()
        if repo not in sys.path:
            sys.path.insert(0, repo)

        from src.bot_state import BotState  # type: ignore[import]
        state = BotState.get()

        if state.stop_bot_fn:
            _ulog("Bot durduruluyor…")
            state.stop_bot_fn()
            time.sleep(3)

        if state.start_bot_fn:
            _ulog("Bot yeniden başlatılıyor…")
            state.start_bot_fn()
            _ulog("Bot yeniden başlatıldı.")
        else:
            _ulog("[UYARI] start_bot_fn tanımlı değil; botu manuel yeniden başlatın.")
    except Exception as exc:
        _ulog(f"[HATA] Bot yeniden başlatılamadı: {exc}")
        _ulog("Lütfen botu manuel olarak yeniden başlatın.")


def _apply_update(root: str) -> bool:
    """stash → pull → stash pop adımlarını uygular. Başarıyı döner."""
    # 1) Yerel değişiklikleri sakla
    rc, out, err = _run(["git", "stash", "--include-untracked"], cwd=root)
    if rc != 0:
        _ulog(f"[HATA] git stash: {err}")
        return False
    stashed = "No local changes" not in out
    _ulog(f"git stash: {out or 'değişiklik yok'}")

    # 2) Güncellemeyi çek
    rc, out, err = _run(["git", "pull", REMOTE, BRANCH], cwd=root)
    if rc != 0:
        _ulog(f"[HATA] git pull: {err}")
        # stash'i geri al
        if stashed:
            _run(["git", "stash", "pop"], cwd=root)
        return False
    _ulog(f"git pull: {out}")

    # 3) Saklanan değişiklikleri geri getir
    if stashed:
        rc, out, err = _run(["git", "stash", "pop"], cwd=root)
        if rc != 0:
            _ulog(f"[HATA] git stash pop başarısız (merge çakışması): {err}")
            _ulog("[HATA] Repo çakışmalı durumda — güncelleme geri alınıyor.")
            # Pull'u geri al ve önceki duruma dön
            _run(["git", "reset", "--hard", "HEAD@{1}"], cwd=root)
            return False
        else:
            _ulog(f"git stash pop: {out}")

    return True


# ── Ana döngü ─────────────────────────────────────────────────────────────────

def check_once() -> None:
    """Tek bir güncelleme kontrolünü gerçekleştirir."""
    root = _repo_root()
    _ulog("── Güncelleme kontrolü başlatılıyor ──")

    local  = _get_local_head(root)
    remote = _get_remote_head(root)

    if local is None or remote is None:
        _ulog("Hash alınamadı; bu tur atlanıyor.")
        return

    _ulog(f"Yerel HEAD : {local[:12]}")
    _ulog(f"Uzak HEAD  : {remote[:12]}")

    if local == remote:
        _ulog("Sonuç: Güncel – işlem gerekmez.")
        return

    _ulog(f"Yeni commit tespit edildi: {remote[:12]} – güncelleme uygulanıyor…")

    success = _apply_update(root)
    if success:
        _ulog("Güncelleme başarıyla uygulandı.")
        _restart_bot()
    else:
        _ulog("[HATA] Güncelleme başarısız – botu manuel kontrol edin.")

    _ulog("── Güncelleme kontrolü tamamlandı ──")


def main() -> None:
    _ensure_log_dir()
    _ulog("auto_updater başlatıldı.")
    _ulog(f"Kontrol aralığı: {INTERVAL_SEC // 60} dakika | Uzak: {REMOTE}/{BRANCH}")

    while True:
        try:
            check_once()
        except Exception as exc:
            _ulog(f"[BEKLENMEDIK HATA] {exc}")

        _ulog(f"Sonraki kontrol {INTERVAL_SEC // 60} dakika sonra…")
        time.sleep(INTERVAL_SEC)


if __name__ == "__main__":
    main()
