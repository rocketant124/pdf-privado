"""Crear la firma sin subir foto: dibujarla o escribir el nombre.

Ambas vías producen un QPixmap con fondo transparente que luego se
arrastra/redimensiona sobre la página como la imagen subida.
"""

import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

# Tipografías tipo autógrafa habituales en Windows, en orden de gusto.
_CANDIDATAS = [
    "Segoe Script", "Brush Script MT", "Lucida Handwriting",
    "Segoe Print", "Bradley Hand ITC", "Ink Free", "Gabriola",
    "Comic Sans MS", "Segoe UI", "Arial",
]


def fuentes_autograficas():
    """Familias tipo autógrafa que SÍ existen en este sistema."""
    disponibles = set(QFontDatabase.families())
    encontradas = [f for f in _CANDIDATAS if f in disponibles]
    # Cualquier otra familia que huela a manuscrita.
    for familia in sorted(disponibles):
        baja = familia.lower()
        if "inscriptional" in baja:
            continue  # falso positivo: no es manuscrita
        palabras = set(baja.replace("-", " ").split())
        if palabras & {"script", "handwriting", "cursive", "brush", "hand"} \
                and familia not in encontradas:
            encontradas.append(familia)
    if encontradas:
        return encontradas
    # Sin manuscritas en este sistema: lo más parecido disponible.
    for preferida in ("Segoe UI", "Arial", "DejaVu Sans", "Noto Sans",
                      "Liberation Sans", "Times New Roman", "DejaVu Serif"):
        if preferida in disponibles:
            return [preferida]
    return sorted(disponibles)[:1] or ["Arial"]


def pixmap_firma_texto(nombre, familia, color="#17233b"):
    """Nombre escrito con tipografía autógrafa, fondo transparente."""
    nombre = (nombre or "").strip()
    if not nombre:
        return None
    fuente = QFont(familia)
    fuente.setPixelSize(120)
    metricas = QFontMetrics(fuente)
    ancho = metricas.horizontalAdvance(nombre) + 48
    alto = metricas.height() + 48
    imagen = QImage(ancho, alto, QImage.Format.Format_ARGB32)
    imagen.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    pintor.setFont(fuente)
    pintor.setPen(QColor(color))
    pintor.drawText(24, 24 + metricas.ascent(), nombre)
    pintor.end()
    return QPixmap.fromImage(imagen)


def guardar_firma_temporal(pixmap, nombre="firma-creada.png"):
    """Guarda la firma creada en un temporal y devuelve su ruta."""
    carpeta = Path(tempfile.gettempdir()) / "pdf-privado"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    pixmap.save(str(ruta), "PNG")
    return str(ruta)


class LienzoFirma(QWidget):
    """Lienzo para dibujar la firma con el ratón, fondo transparente."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._trazos = []
        self._trazo_actual = None
        self._color = QColor("#17233b")
        self._grosor = 3.0
        self._tema = "claro"

    def aplicar_tema(self, nombre_tema):
        self._tema = nombre_tema
        self.update()

    def set_color(self, color):
        self._color = QColor(color)

    @property
    def color(self):
        return self._color.name()

    def set_grosor(self, grosor):
        self._grosor = float(grosor)

    @property
    def hay_trazo(self):
        return bool(self._trazos)

    def limpiar(self):
        self._trazos = []
        self._trazo_actual = None
        self.update()

    def deshacer(self):
        if self._trazos:
            self._trazos.pop()
            self.update()

    def agregar_trazo(self, puntos):
        """Para pruebas y para el ratón: puntos en coords del widget."""
        if len(puntos) >= 2:
            self._trazos.append([QPointF(x, y) for x, y in puntos])
            self.update()

    def mousePressEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton:
            self._trazo_actual = [evento.position()]
            evento.accept()
            return
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento):
        if self._trazo_actual is not None:
            pos = evento.position()
            ultimo = self._trazo_actual[-1]
            if (pos - ultimo).manhattanLength() >= 2:
                self._trazo_actual.append(pos)
                self.update()
            evento.accept()
            return
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento):
        if self._trazo_actual is not None:
            if len(self._trazo_actual) >= 2:
                self._trazos.append(self._trazo_actual)
            self._trazo_actual = None
            self.update()
            evento.accept()
            return
        super().mouseReleaseEvent(evento)

    def _pintar_trazos(self, pintor, escala=1.0, desplazamiento=QPointF(0, 0)):
        pluma = QPen(self._color, self._grosor * escala)
        pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
        pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pintor.setPen(pluma)
        trazos = list(self._trazos)
        if self._trazo_actual:
            trazos.append(self._trazo_actual)
        for trazo in trazos:
            puntos = [p * escala + desplazamiento for p in trazo]
            for a, b in zip(puntos, puntos[1:]):
                pintor.drawLine(a, b)

    def paintEvent(self, _evento):
        from .tema import tokens

        t = tokens(self._tema)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.fillRect(self.rect(), QColor("white"))
        pintor.setPen(QPen(QColor(t["borde"]), 1.5))
        pintor.drawRect(self.rect().adjusted(0, 0, -1, -1))
        # Línea guía de firma.
        y = self.height() - 34
        pintor.setPen(QPen(QColor("#c3cedd"), 1.5, Qt.PenStyle.DashLine))
        pintor.drawLine(QPointF(24, y), QPointF(self.width() - 24, y))
        if not self._trazos and self._trazo_actual is None:
            pintor.setPen(QColor("#64748b"))
            fuente = QFont()
            fuente.setPixelSize(15)
            pintor.setFont(fuente)
            pintor.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter,
                "Dibuja tu firma aquí con el ratón",
            )
        self._pintar_trazos(pintor)

    def pixmap_firma(self):
        """Firma dibujada como QPixmap transparente, recortada al trazo."""
        if not self._trazos:
            return None
        puntos = [p for trazo in self._trazos for p in trazo]
        xs = [p.x() for p in puntos]
        ys = [p.y() for p in puntos]
        margen = 14
        x0, y0 = min(xs) - margen, min(ys) - margen
        ancho = max(xs) - min(xs) + 2 * margen
        alto = max(ys) - min(ys) + 2 * margen
        escala = 3.0  # resolución alta para que no se pixele al imprimir
        imagen = QImage(int(ancho * escala), int(alto * escala),
                        QImage.Format.Format_ARGB32)
        imagen.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(imagen)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._pintar_trazos(
            pintor, escala=escala,
            desplazamiento=QPointF(-x0 * escala, -y0 * escala))
        pintor.end()
        return QPixmap.fromImage(imagen)
