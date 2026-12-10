@echo off
chcp 65001 >nul
title Instalar Content OS
cd /d "%~dp0"

echo.
echo   ===== Instalacion de Content OS =====
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo   [X] No encuentro Python. Instalalo desde https://www.python.org/downloads/
    echo       y marca la casilla "Add python.exe to PATH" durante la instalacion.
    pause
    exit /b 1
)
python --version

where ffmpeg >nul 2>nul
if errorlevel 1 (
    echo.
    echo   [!] No encuentro FFmpeg (lo necesita Whisper para transcribir).
    echo       Instalalo con:   winget install Gyan.FFmpeg
    echo       y vuelve a abrir esta ventana. Puedes seguir sin el, pero algunos videos no se transcribiran.
    echo.
)

echo.
echo   Instalando librerias (puede tardar 5-10 minutos la primera vez)...
python -m pip install --upgrade pip
python -m pip install -r requirements-whisper.txt
if errorlevel 1 (
    echo   [X] Hubo un error instalando las librerias. Revisa el mensaje de arriba.
    pause
    exit /b 1
)

if not exist ".streamlit\secrets.toml" (
    copy ".streamlit\secrets.toml.example" ".streamlit\secrets.toml" >nul
    echo.
    echo   [OK] Cree el archivo .streamlit\secrets.toml
    echo        Abrelo con el Bloc de notas y pega tus claves de Anthropic y Apify.
    notepad ".streamlit\secrets.toml"
)

echo.
echo   ===== Listo =====
echo   Para abrir la app: doble clic en "Abrir Content OS.bat"
echo.
pause
