#!/usr/bin/env bash
# PDF Privado: crear el ejecutable para Linux (equivalente a build_exe.bat).
# Uso:  ./build_linux.sh
# Resultado: dist/PDF Privado  (un solo archivo, sin consola)
set -euo pipefail
cd "$(dirname "$0")"

echo "============================================================"
echo "  PDF Privado: crear el ejecutable para Linux"
echo "============================================================"
echo

# --- 1. Buscar Python 3.11+ ---
if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERROR] No se encontró python3."
    echo "Instálalo con el gestor de tu distro, por ejemplo:"
    echo "  sudo apt install python3 python3-venv   # Debian/Ubuntu"
    exit 1
fi
echo "Python encontrado: $(python3 --version)"
echo

# --- 2. Crear el entorno virtual si no existe ---
if [ ! -x ".venv/bin/python" ]; then
    echo "Creando el entorno virtual .venv ..."
    python3 -m venv .venv
else
    echo "Entorno virtual .venv ya existe, se reutiliza."
fi
VPY=".venv/bin/python"
echo

# --- 3. Instalar dependencias de la app + PyInstaller ---
echo "Instalando dependencias (la primera vez tarda unos minutos)..."
"$VPY" -m pip install --upgrade pip
"$VPY" -m pip install -r requirements-build.txt
echo

# --- 4. Compilar con el spec ---
echo "Compilando el ejecutable con PyInstaller..."
"$VPY" -m PyInstaller --noconfirm --clean pdf-privado.spec
echo

# --- 5. Confirmar el resultado ---
if [ -f "dist/PDF Privado" ]; then
    chmod +x "dist/PDF Privado"
    echo "============================================================"
    echo "  Listo: dist/PDF Privado"
    echo "  Ejecútalo con:  ./dist/\"PDF Privado\""
    echo "  Si tu distro pide librerías gráficas del sistema:"
    echo "    sudo apt install libegl1 libgl1 libxkbcommon-x11-0"
    echo "  Para integrarlo al menú, copia pdf-privado.desktop a"
    echo "  ~/.local/share/applications/ y assets/icono.png como"
    echo "  ~/.local/share/icons/pdf-privado.png, ajustando Exec="
    echo "  a la ruta donde dejes el binario."
    echo "============================================================"
else
    echo "[ERROR] La compilación terminó pero no aparece dist/PDF Privado"
    exit 1
fi
