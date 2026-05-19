@echo off
:: Normalizador de Nombres - Lanzador Windows
:: Requiere: pip install PySide6

cd /d "%~dp0"

:: Verificar Python disponible
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python no encontrado en el PATH.
    echo Instala Python desde https://python.org y marca "Add to PATH".
    pause
    exit /b 1
)

:: Verificar PySide6
python -c "import PySide6" >nul 2>&1
if errorlevel 1 (
    echo PySide6 no encontrado. Instalando...
    pip install PySide6
    if errorlevel 1 (
        echo ERROR: No se pudo instalar PySide6.
        pause
        exit /b 1
    )
)

python normalize_names.py
