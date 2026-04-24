"""
auto_analyzer.py – Her 15 dakikada bir bot loglarını okur,
Claude API ile analiz eder ve gerekirse Claude Code CLI ile düzeltme uygular.
"""

import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from groq import Groq

# ── Config yükle ─────────────────────────────────────────────────────────────
def _load_config() -> dict:
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}

_cfg = _load_config()
_analyzer_cfg = _cfg.get("analyzer", {})

# ── Ayarlar (config.json: analyzer bölümü) ───────────────────────────────────
LOG_DIR        = os.path.join(os.path.dirname(__file__), "logs")
ANALYZER_LOG   = os.path.join(LOG_DIR, "auto_analyzer.log")
INTERVAL_SEC   = int(_analyzer_cfg.get("interval_minutes", 15)) * 60
MODEL          = str(_analyzer_cfg.get("model", "llama-3.3-70b-versatile"))
SYSTEM_PROMPT  = (
    "Sen bir Forex bot analistisin. GOLD scalping botunun loglarını analiz et. "
    "Hataları, düşük performansı, yanlış işlemleri tespit et. "
    "Eğer düzeltme gerekiyorsa Claude Code için net bir prompt yaz. "
    "Düzeltme gerekmiyorsa NO_ACTION döndür. "
    "Prompt şu formatda olsun: PROMPT_START ... PROMPT_END"
)

# ── Yardımcı fonksiyonlar ─────────────────────────────────────────────────────

def _ensure_log_dir() -> None:
    os.makedirs(LOG_DIR, exist_ok=True)


def _alog(message: str) -> None:
    """Analyzer'ın kendi log dosyasına yazar ve konsola basar."""
    _ensure_log_dir()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {message}"
    print(line)
    with open(ANALYZER_LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def _collect_recent_logs(minutes: int = 15) -> str:
    """LOG_DIR içindeki tüm .log dosyalarından son <minutes> dakikanın satırlarını döner."""
    _ensure_log_dir()
    # Log timestamps are written in local time by the stdlib logger, so the
    # cutoff must use naive local time too – otherwise UTC/local skew would
    # silently drop or include the wrong lines.
    cutoff = datetime.now() - timedelta(minutes=minutes)
    lines: list[str] = []

    log_files = [
        os.path.join(LOG_DIR, f)
        for f in os.listdir(LOG_DIR)
        if f.endswith(".log") and f != os.path.basename(ANALYZER_LOG)
    ]

    for path in sorted(log_files):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    raw = raw.rstrip()
                    # Tarih-saat prefix'i olan satırları filtrele: "2025-01-01 12:00:00"
                    m = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", raw)
                    if m:
                        try:
                            ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                            if ts >= cutoff:
                                lines.append(raw)
                        except ValueError:
                            pass
                    else:
                        # Tarih yoksa son eklenen satırlara devam satırı say
                        if lines:
                            lines.append(raw)
        except OSError as exc:
            _alog(f"Log dosyası okunamadı: {path} – {exc}")

    return "\n".join(lines) if lines else "(Son 15 dakikada log kaydı yok)"


def _extract_prompt(text: str) -> str | None:
    """PROMPT_START … PROMPT_END bloğunu çıkarır."""
    m = re.search(r"PROMPT_START\s*(.*?)\s*PROMPT_END", text, re.DOTALL)
    return m.group(1).strip() if m else None


_MAX_PROMPT_LEN = int(_analyzer_cfg.get("max_prompt_length", 4000))  # config: analyzer.max_prompt_length
_ALLOWED_PROMPT_PATTERN = re.compile(r"^[^\x00-\x08\x0b\x0c\x0e-\x1f`$|;&<>]+$", re.DOTALL)


def _validate_prompt(prompt: str) -> tuple[bool, str]:
    """
    LLM'den gelen prompt'u çalıştırmadan önce doğrular.

    Returns:
        (is_valid, reason)
    """
    if not prompt or not prompt.strip():
        return False, "Prompt boş"
    if len(prompt) > _MAX_PROMPT_LEN:
        return False, f"Prompt çok uzun: {len(prompt)} > {_MAX_PROMPT_LEN} karakter"
    # Kabuk injection karakterlerini reddet
    dangerous = ["`", "$(", "${", "&&", "||", ";", "|", "<(", ">(", "\x00"]
    for token in dangerous:
        if token in prompt:
            return False, f"Güvensiz karakter/token tespit edildi: {token!r}"
    return True, ""


def _run_claude_code(prompt: str) -> str:
    """Claude Code CLI'yi çalıştırır ve çıktısını döner."""
    valid, reason = _validate_prompt(prompt)
    if not valid:
        return f"[HATA] Prompt doğrulama başarısız — çalıştırılmıyor: {reason}"
    try:
        result = subprocess.run(
            ["claude", "--print", prompt],
            capture_output=True,
            text=True,
            timeout=300,
            encoding="utf-8",
        )
        output = result.stdout.strip()
        if result.returncode != 0:
            output += f"\n[STDERR]: {result.stderr.strip()}"
        return output
    except FileNotFoundError:
        return "[HATA] 'claude' komutu bulunamadı. Claude Code CLI kurulu mu?"
    except subprocess.TimeoutExpired:
        return "[HATA] Claude Code CLI zaman aşımına uğradı (5 dk)."
    except Exception as exc:
        return f"[HATA] Claude Code çalıştırılamadı: {exc}"


# ── Ana döngü ─────────────────────────────────────────────────────────────────

def analyze_once(client: Groq) -> None:
    """Tek bir analiz turunu gerçekleştirir."""
    _alog("── Analiz başlatılıyor ──")

    log_text = _collect_recent_logs(minutes=15)
    _alog(f"Toplanan log satırı: {log_text.count(chr(10)) + 1}")

    try:
        completion = client.chat.completions.create(
            model=MODEL,
            max_tokens=2048,
            timeout=60.0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Son 15 dakikanın bot logları:\n\n{log_text}",
                },
            ],
        )
    except Exception as api_exc:
        _alog(f"[HATA] Groq API hatası: {api_exc} — 5 dakika bekleniyor ve tekrar deneniyor.")
        time.sleep(5 * 60)
        return

    response_text: str = completion.choices[0].message.content if completion.choices else ""
    _alog(f"Claude yanıtı ({len(response_text)} karakter):\n{response_text}")

    if "NO_ACTION" in response_text:
        _alog("Sonuç: NO_ACTION – düzeltme gerekmiyor.")
        return

    extracted = _extract_prompt(response_text)
    if not extracted:
        _alog("Sonuç: PROMPT_START/PROMPT_END bloğu bulunamadı – işlem yapılmıyor.")
        return

    _alog(f"Çıkarılan prompt ({len(extracted)} karakter):\n{extracted}")
    _alog("Claude Code CLI çalıştırılıyor…")

    cc_output = _run_claude_code(extracted)
    _alog(f"Claude Code çıktısı:\n{cc_output}")
    _alog("── Analiz tamamlandı ──")


def main() -> None:
    _ensure_log_dir()
    _alog("auto_analyzer başlatıldı.")

    while True:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            _alog("[UYARI] GROQ_API_KEY ortam değişkeni bulunamadı. "
                  "5 dakika bekleniyor, tekrar kontrol edilecek…")
            time.sleep(5 * 60)
            continue

        try:
            client = Groq(api_key=api_key)
            analyze_once(client)
        except Exception as exc:
            _alog(f"[BEKLENMEDIK HATA] {exc}")

        _alog(f"Sonraki analiz {INTERVAL_SEC // 60} dakika sonra…")
        time.sleep(INTERVAL_SEC)


if __name__ == "__main__":
    main()
