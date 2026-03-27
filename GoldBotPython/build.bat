@echo off
REM ─────────────────────────────────────────────────────────────────────────────
REM  GoldBotPython  –  PyInstaller Build Script
REM  Produces a single-file Windows executable: dist\GoldBotPython.exe
REM
REM  Prerequisites:
REM    pip install pyinstaller
REM    pip install -r requirements.txt
REM ─────────────────────────────────────────────────────────────────────────────

echo.
echo  ============================================================
echo   GoldBotPython  –  Building .exe with PyInstaller
echo  ============================================================
echo.

REM Activate virtual environment if present
if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
    echo [OK] Virtual environment activated.
)

REM Clean previous build artefacts
if exist "build"         rmdir /s /q "build"
if exist "dist"          rmdir /s /q "dist"
if exist "GoldBotPython.spec" del /q "GoldBotPython.spec"
echo [OK] Old build artefacts removed.

REM ── PyInstaller command ──────────────────────────────────────────────────────
pyinstaller ^
    --onefile ^
    --windowed ^
    --name "GoldBotPython" ^
    --icon "assets\icon.ico" ^
    --add-data "config.json;." ^
    --add-data "assets;assets" ^
    --hidden-import "MetaTrader5" ^
    --hidden-import "pandas_ta" ^
    --hidden-import "PyQt5.sip" ^
    --hidden-import "PyQt5.QtChart" ^
    --hidden-import "matplotlib.backends.backend_qt5agg" ^
    --collect-all "pandas_ta" ^
    --collect-all "MetaTrader5" ^
    --exclude-module "tkinter" ^
    main.py

REM Check result
if exist "dist\GoldBotPython.exe" (
    echo.
    echo  ============================================================
    echo   BUILD SUCCESSFUL!
    echo   Output: dist\GoldBotPython.exe
    echo  ============================================================
) else (
    echo.
    echo  ============================================================
    echo   BUILD FAILED – check output above for errors.
    echo  ============================================================
    exit /b 1
)

echo.
pause
