@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title PDF Privado - Crear el .exe

echo ============================================================
echo   PDF Privado: crear el ejecutable para Windows
echo ============================================================
echo.

rem --- 1. Buscar Python (py launcher o python en el PATH) ---
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (
    python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [ERROR] No se encontro Python.
    echo Instala Python 3.11 o mas nuevo desde https://www.python.org
    echo y marca la casilla "Add python.exe to PATH" al instalarlo.
    echo Luego vuelve a dar doble clic a este archivo.
    pause
    exit /b 1
)
for /f "delims=" %%v in ('%PY% --version 2^>^&1') do echo Python encontrado: %%v
echo.

rem --- 2. Crear el entorno virtual si no existe ---
if not exist ".venv\Scripts\python.exe" (
    echo Creando el entorno virtual .venv ...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
) else (
    echo Entorno virtual .venv ya existe, se reutiliza.
)
set "VPY=.venv\Scripts\python.exe"
echo.

rem --- 3. Instalar dependencias de la app + PyInstaller ---
echo Instalando dependencias (la primera vez tarda unos minutos)...
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r requirements-build.txt
if errorlevel 1 (
    echo [ERROR] Fallo la instalacion de dependencias.
    echo Revisa tu conexion a internet y vuelve a intentarlo.
    pause
    exit /b 1
)
echo.

rem --- 4. Compilar con el spec ---
echo Compilando el .exe con PyInstaller...
"%VPY%" -m PyInstaller --noconfirm --clean pdf-privado.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller fallo. Revisa los mensajes de arriba.
    pause
    exit /b 1
)
echo.

rem --- 5. Confirmar el resultado ---
if exist "dist\PDF Privado.exe" (
    echo ============================================================
    echo   Listo: dist\PDF Privado.exe
    echo   Es un solo archivo, sin consola, con su icono.
    echo   La primera vez Windows SmartScreen puede avisar porque
    echo   no tiene firma digital: "Mas informacion" y luego
    echo   "Ejecutar de todas formas". Es normal en apps personales.
    echo ============================================================
) else (
    echo [ERROR] La compilacion termino pero no aparece dist\PDF Privado.exe
)
echo.
pause
endlocal
