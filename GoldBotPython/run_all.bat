@echo off
REM ─────────────────────────────────────────────────────────────────────────────
REM run_all.bat – GoldBotPython tam otomasyon başlatıcı
REM Her bileşen ayrı bir PowerShell penceresinde çalışır.
REM Gereksinim: ANTHROPIC_API_KEY ortam değişkeni tanımlı olmalı.
REM ─────────────────────────────────────────────────────────────────────────────

set GROQ_API_KEY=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

cd /d "%~dp0"

echo [GoldBot] Tum bilesenler baslatiliyor...

REM ── 1) Ana bot (main.py) ─────────────────────────────────────────────────────
start "GoldBot – Main" powershell.exe -NoExit -Command ^
    "Write-Host '=== GoldBot Ana Bot ===' -ForegroundColor Cyan; python main.py"

REM ── 2) Otomatik log analizörü (auto_analyzer.py) ─────────────────────────────
start "GoldBot – AutoAnalyzer" powershell.exe -NoExit -Command ^
    "Write-Host '=== GoldBot AutoAnalyzer ===' -ForegroundColor Yellow; python auto_analyzer.py"

REM ── 3) Otomatik güncelleyici (auto_updater.py) ───────────────────────────────
start "GoldBot – AutoUpdater" powershell.exe -NoExit -Command ^
    "Write-Host '=== GoldBot AutoUpdater ===' -ForegroundColor Green; python auto_updater.py"

echo [GoldBot] 3 pencere acildi.
echo   - GoldBot Main       : main.py
echo   - GoldBot AutoAnalyzer: auto_analyzer.py  (her 15 dk)
echo   - GoldBot AutoUpdater : auto_updater.py   (her 5 dk)
echo.
echo ANTHROPIC_API_KEY tanimli degilse auto_analyzer calismaz.
echo Tanimi icin: set GROQ_API_KEY=gsk-...
pause
