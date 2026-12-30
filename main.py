"""Punto de entrada de PDF Privado.

Uso en Windows (con el entorno virtual activado):
    python main.py
"""

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.ui import VentanaPrincipal


def ruta_icono() -> Path:
    """assets/icono.png, tanto desde el código como dentro del .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / "icono.png"


def main() -> int:
    aplicacion = QApplication(sys.argv)
    aplicacion.setApplicationName("PDF Privado")
    icono = ruta_icono()
    if icono.exists():
        aplicacion.setWindowIcon(QIcon(str(icono)))
    # Tema propio claro/oscuro (la ventana aplica el guardado).
    aplicacion.setStyle("Fusion")
    ventana = VentanaPrincipal()
    ventana.show()
    return aplicacion.exec()


if __name__ == "__main__":
    raise SystemExit(main())
