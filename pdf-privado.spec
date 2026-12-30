# -*- mode: python ; coding: utf-8 -*-
"""Spec de PyInstaller para PDF Privado.

Un solo ejecutable (onefile), sin consola, con icono propio.
En Windows produce ``dist/PDF Privado.exe``; el mismo spec sirve
para validar el empaquetado en Linux (binario sin extensión).

Uso:  pyinstaller --noconfirm --clean pdf-privado.spec
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

RAIZ = Path(SPECPATH)

# Datos que viajan dentro del ejecutable: icono de ventana y licencia.
# python-docx (dependencia de pdf2docx) necesita sus plantillas .docx/.xml.
datas = [
    (str(RAIZ / "assets" / "icono.png"), "assets"),
    (str(RAIZ / "assets" / "icono.ico"), "assets"),
    (str(RAIZ / "LICENSE"), "."),
]
datas += collect_data_files("docx")

# Imports que el análisis estático no siempre ve: el núcleo importa
# pymupdf dentro de funciones y pdf2docx carga submódulos dinámicamente.
hiddenimports = [
    "pymupdf",
    "fitz",
    "pypdf",
    "pdf2docx",
    "docx",
    "cv2",
    "numpy",
    "PIL",
]
hiddenimports += collect_submodules("pdf2docx")

# Módulos pesados que la app no usa; fuera para no inflar el .exe.
excludes = [
    "tkinter",
    "matplotlib",
    "scipy",
    "pandas",
    "IPython",
    "pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtBluetooth",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtWebSockets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtSql",
    "PySide6.QtTest",
]

a = Analysis(
    [str(RAIZ / "main.py")],
    pathex=[str(RAIZ)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
# El hook de PySide6 mete todas las librerías Qt aunque el módulo esté
# excluido; fuera las que la app no usa (QML/Quick/Pdf/WebEngine/3D/...).
# La app solo usa QtCore, QtGui y QtWidgets.
_QT_SIN_USO = (
    "Qt6Qml", "Qt6Quick", "Qt6Pdf", "Qt6VirtualKeyboard", "Qt63D",
    "Qt6Multimedia", "Qt6Charts", "Qt6Sql", "Qt6Test", "Qt6WebEngine",
    "Qt6WebChannel", "Qt6WebSockets", "Qt6WebView", "Qt6Bluetooth",
    "Qt6Positioning", "Qt6Location", "Qt6Sensors", "Qt6SerialPort",
    "Qt6Nfc", "Qt6DataVisualization", "Qt6Graphs", "Qt6SpatialAudio",
    "Qt6ShaderTools", "Qt6Designer", "Qt6Help", "Qt6UiTools",
    "Qt6RemoteObjects", "Qt6Scxml", "Qt6StateMachine", "Qt6TextToSpeech",
    "Qt6HttpServer", "Qt6Concurrent", "Qt6Xml",
)
a.binaries = [
    b for b in a.binaries
    if not any(marca in Path(b[0]).name for marca in _QT_SIN_USO)
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PDF Privado",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # Sin UPX: comprime poco en onefile y dispara falsos positivos
    # de antivirus con más frecuencia.
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # app de ventana, sin consola negra detrás
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(RAIZ / "assets" / "icono.ico") if sys.platform == "win32" else None,
)
