@echo off
chcp 65001 >nul
title Content OS
cd /d "%~dp0"

rem Si ya está abierto, solo abre el navegador
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8502 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if %errorlevel%==0 (
    start "" http://localhost:8502
    exit /b
)

rem Al encender Windows (argumento "inicio") arranca sin abrir el navegador
set ABRIR=false
if /i not "%~1"=="inicio" set ABRIR=true
set HEADLESS=true
if "%ABRIR%"=="true" set HEADLESS=false

echo.
echo   Content OS esta funcionando en http://localhost:8502
echo   NO cierres esta ventana mientras uses la app (puedes minimizarla).
echo.
python -m streamlit run app.py --server.port 8502 --server.headless %HEADLESS%
echo.
echo   Content OS se detuvo. Pulsa una tecla para cerrar.
pause >nul
