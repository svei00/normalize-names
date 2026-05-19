#!/usr/bin/env bash
# Normalizador de Nombres - Lanzador Linux/Mac
# Requiere: pip install PySide6

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Verificar Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 no encontrado."
    exit 1
fi

# Verificar PySide6
if ! python3 -c "import PySide6" &>/dev/null; then
    echo "PySide6 no encontrado. Instalando..."
    pip3 install PySide6 || { echo "ERROR: no se pudo instalar PySide6"; exit 1; }
fi

python3 normalize_names.py
