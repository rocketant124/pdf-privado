"""Iconos dibujados con QPainter (formas vectoriales, sin emoji).

Cada herramienta tiene un pictograma simple en blanco sobre el color
de su categoría, en el espíritu de las tarjetas de la referencia pero
con identidad propia: nada de logos ni assets de iLovePDF.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

from .tema import color_categoria

BLANCO = QColor("white")


def _pluma(ancho=3.0):
    pluma = QPen(BLANCO, ancho)
    pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
    pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pluma


def _documento(p, x, y, w, h, lineas=2):
    p.setPen(_pluma(2.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)
    p.setPen(_pluma(2.2))
    for i in range(lineas):
        ly = y + h * (0.38 + 0.2 * i)
        p.drawLine(QPointF(x + w * 0.22, ly), QPointF(x + w * 0.78, ly))


def _flecha(p, x1, y1, x2, y2):
    p.setPen(_pluma(3.0))
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    # Punta simple en la dirección dominante.
    if abs(x2 - x1) >= abs(y2 - y1):
        signo = 1 if x2 > x1 else -1
        p.drawLine(QPointF(x2, y2), QPointF(x2 - 6 * signo, y2 - 5))
        p.drawLine(QPointF(x2, y2), QPointF(x2 - 6 * signo, y2 + 5))
    else:
        signo = 1 if y2 > y1 else -1
        p.drawLine(QPointF(x2, y2), QPointF(x2 - 5, y2 - 6 * signo))
        p.drawLine(QPointF(x2, y2), QPointF(x2 + 5, y2 - 6 * signo))


def _dibujar(p, herramienta_id):
    """Dibuja en un lienzo lógico de 56x56."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if herramienta_id == "fusionar":
        _documento(p, 8, 10, 24, 32, 2)
        _documento(p, 24, 14, 24, 32, 2)
    elif herramienta_id == "separar":
        _documento(p, 6, 12, 20, 32, 2)
        _documento(p, 30, 12, 20, 32, 2)
        p.setPen(QPen(BLANCO, 2.4, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(28, 8), QPointF(28, 48))
    elif herramienta_id == "organizar":
        for i, y in enumerate((10, 23, 36)):
            _documento(p, 10, y, 26, 11, 0)
        _flecha(p, 44, 14, 44, 30)
        _flecha(p, 44, 42, 44, 34)
    elif herramienta_id == "comprimir":
        _documento(p, 16, 14, 24, 30, 2)
        _flecha(p, 8, 8, 18, 18)
        _flecha(p, 48, 8, 38, 18)
        _flecha(p, 8, 48, 18, 38)
        _flecha(p, 48, 48, 38, 38)
    elif herramienta_id in ("pdf_word", "pdf_excel"):
        _documento(p, 14, 8, 28, 40, 0)
        fuente = QFont()
        fuente.setPixelSize(20)
        fuente.setBold(True)
        p.setFont(fuente)
        p.setPen(BLANCO)
        letra = "W" if herramienta_id == "pdf_word" else "X"
        p.drawText(QRectF(14, 16, 28, 26), Qt.AlignmentFlag.AlignCenter, letra)
    elif herramienta_id == "pdf_imagenes":
        for x, y in ((8, 8), (30, 8), (8, 30), (30, 30)):
            p.setPen(_pluma(2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(x, y, 18, 18), 3, 3)
            p.setBrush(BLANCO)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(x + 3, y + 3, 5, 5))
            p.drawPolygon([
                QPointF(x + 2, y + 16), QPointF(x + 8, y + 8),
                QPointF(x + 12, y + 12), QPointF(x + 16, y + 16),
            ])
    elif herramienta_id == "imagenes_pdf":
        p.setPen(_pluma(2.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(8, 10, 28, 28), 3, 3)
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(13, 15, 6, 6))
        p.drawPolygon([
            QPointF(10, 36), QPointF(20, 24), QPointF(26, 30),
            QPointF(31, 25), QPointF(34, 36),
        ])
        _documento(p, 30, 26, 18, 22, 1)
    elif herramienta_id == "insertar_imagen":
        # Trazo de firma + pluma.
        p.setPen(_pluma(3.0))
        camino = [
            QPointF(8, 38), QPointF(16, 24), QPointF(22, 40),
            QPointF(28, 28), QPointF(34, 38), QPointF(44, 34),
        ]
        for a, b in zip(camino, camino[1:]):
            p.drawLine(a, b)
        p.setPen(_pluma(2.4))
        p.drawLine(QPointF(8, 46), QPointF(48, 46))
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon([QPointF(40, 10), QPointF(48, 18), QPointF(36, 30),
                       QPointF(32, 20)])
    elif herramienta_id == "editar_pdf":
        _documento(p, 8, 8, 28, 40, 3)
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon([QPointF(34, 44), QPointF(50, 28), QPointF(44, 22),
                       QPointF(28, 38), QPointF(26, 46)])
    elif herramienta_id == "marca_agua":
        p.setPen(_pluma(2.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(14, 10, 28, 28))
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        fuente = QFont()
        fuente.setPixelSize(17)
        fuente.setBold(True)
        p.setFont(fuente)
        p.setPen(BLANCO)
        p.drawText(QRectF(14, 16, 28, 20), Qt.AlignmentFlag.AlignCenter, "1")
        p.setPen(_pluma(2.4))
        p.drawLine(QPointF(16, 46), QPointF(40, 46))
    elif herramienta_id == "password":
        p.setPen(_pluma(3.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(18, 8, 20, 24), 0, 180 * 16)
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(13, 24, 30, 24), 4, 4)
        p.setBrush(QColor("#047857"))
        p.drawEllipse(QRectF(24.5, 31, 7, 7))
        p.drawRect(QRectF(26.5, 35, 3, 7))
    elif herramienta_id == "extraer_imagenes":
        _documento(p, 10, 8, 26, 36, 0)
        p.setPen(_pluma(2.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(28, 26, 20, 20), 3, 3)
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(32, 30, 5, 5))
        p.drawPolygon([
            QPointF(30, 44), QPointF(37, 35), QPointF(42, 40), QPointF(46, 44),
        ])
    elif herramienta_id == "recortar":
        p.setPen(_pluma(3.0))
        # Esquinas de recorte.
        for x, y, dx, dy in ((12, 12, 1, 1), (44, 12, -1, 1),
                             (12, 44, 1, -1), (44, 44, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + 12 * dx, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + 12 * dy))
        p.setPen(QPen(BLANCO, 2.0, Qt.PenStyle.DashLine))
        p.drawRect(QRectF(20, 20, 16, 16))
    elif herramienta_id == "tapar":
        _documento(p, 14, 8, 28, 40, 0)
        p.setBrush(BLANCO)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(19, 18, 18, 6))
        p.drawRect(QRectF(19, 29, 13, 6))
        p.setPen(_pluma(2.2))
        p.drawLine(QPointF(19, 41), QPointF(37, 41))
    else:
        _documento(p, 16, 10, 24, 36, 3)


def pixmap_icono(herramienta_id, categoria, tamano=56):
    pixmap = QPixmap(tamano, tamano)
    pixmap.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(pixmap)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setBrush(QColor(color_categoria(categoria)))
    pintor.setPen(Qt.PenStyle.NoPen)
    pintor.drawRoundedRect(QRectF(1, 1, tamano - 2, tamano - 2), 14, 14)
    pintor.scale(tamano / 56, tamano / 56)
    _dibujar(pintor, herramienta_id)
    pintor.end()
    return pixmap


def icono_herramienta(herramienta_id, categoria, tamano=56):
    return QIcon(pixmap_icono(herramienta_id, categoria, tamano))


def pixmap_logo(tamano=44):
    """Logo propio: hoja con candado, sin marca de terceros."""
    pixmap = QPixmap(tamano, tamano)
    pixmap.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(pixmap)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setBrush(QColor("#c2410c"))
    pintor.setPen(Qt.PenStyle.NoPen)
    pintor.drawRoundedRect(QRectF(1, 1, tamano - 2, tamano - 2), 11, 11)
    pintor.scale(tamano / 56, tamano / 56)
    _dibujar(pintor, "password")
    pintor.end()
    return pixmap


def icono_linea(nombre, color="#17233b", tamano=26):
    """Icono de barra de herramientas: trazo simple, sin emoji.

    nombre: mano, texto, imagen, lapiz, formas, rectangulo, elipse,
    linea, flecha, subir, firma, escribir, color, eliminar, deshacer,
    rehacer, frente, atras, alinear_izquierda, alinear_centro,
    alinear_derecha, limpiar.
    """
    pixmap = QPixmap(tamano, tamano)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(tamano / 26, tamano / 26)
    pluma = QPen(QColor(color), 2.0)
    pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
    pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pluma)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if nombre == "mano":
        # Palma simplificada con dedos.
        for x, alto in ((8, 9), (12, 11), (16, 10), (20, 8)):
            p.drawLine(QPointF(x, 13), QPointF(x, 13 - alto + 4))
        p.drawArc(QRectF(6, 11, 16, 13), 180 * 16, 180 * 16)
        p.drawLine(QPointF(6, 17), QPointF(4, 13))
    elif nombre == "texto":
        fuente = QFont()
        fuente.setPixelSize(17)
        p.setFont(fuente)
        p.drawText(QRectF(1, 2, 16, 22), Qt.AlignmentFlag.AlignCenter, "A")
        p.drawLine(QPointF(20, 5), QPointF(20, 21))
        p.drawLine(QPointF(17.5, 5), QPointF(22.5, 5))
        p.drawLine(QPointF(17.5, 21), QPointF(22.5, 21))
    elif nombre == "imagen":
        p.drawRoundedRect(QRectF(3, 5, 20, 16), 2, 2)
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(6.5, 8, 3.5, 3.5))
        p.drawPolygon([QPointF(5, 19), QPointF(11, 12),
                       QPointF(15, 16), QPointF(18, 13), QPointF(21, 19)])
    elif nombre == "lapiz":
        p.drawLine(QPointF(5, 21), QPointF(7, 16))
        p.drawLine(QPointF(7, 16), QPointF(18, 5))
        p.drawLine(QPointF(18, 5), QPointF(21, 8))
        p.drawLine(QPointF(21, 8), QPointF(10, 19))
        p.drawLine(QPointF(10, 19), QPointF(5, 21))
        p.drawLine(QPointF(16, 7), QPointF(19, 10))
    elif nombre == "formas":
        p.drawRect(QRectF(3, 8, 13, 13))
        p.drawEllipse(QRectF(11, 3, 12, 12))
    elif nombre == "rectangulo":
        p.drawRect(QRectF(4, 7, 18, 12))
    elif nombre == "elipse":
        p.drawEllipse(QRectF(4, 6, 18, 14))
    elif nombre == "linea":
        p.drawLine(QPointF(5, 21), QPointF(21, 5))
    elif nombre == "flecha":
        p.drawLine(QPointF(5, 21), QPointF(20, 6))
        p.drawLine(QPointF(20, 6), QPointF(13, 6))
        p.drawLine(QPointF(20, 6), QPointF(20, 13))
    elif nombre == "subir":
        p.drawLine(QPointF(13, 17), QPointF(13, 5))
        p.drawLine(QPointF(13, 5), QPointF(8, 10))
        p.drawLine(QPointF(13, 5), QPointF(18, 10))
        p.drawLine(QPointF(4, 17), QPointF(4, 22))
        p.drawLine(QPointF(4, 22), QPointF(22, 22))
        p.drawLine(QPointF(22, 22), QPointF(22, 17))
    elif nombre in ("firma", "escribir"):
        camino = [QPointF(3, 18), QPointF(7, 9), QPointF(10, 19),
                  QPointF(13, 12), QPointF(16, 18), QPointF(22, 15)]
        for a, b in zip(camino, camino[1:]):
            p.drawLine(a, b)
        p.drawLine(QPointF(3, 23), QPointF(23, 23))
    elif nombre == "color":
        fuente = QFont()
        fuente.setPixelSize(16)
        fuente.setBold(True)
        p.setFont(fuente)
        p.drawText(QRectF(3, 0, 20, 18), Qt.AlignmentFlag.AlignCenter, "A")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#c2410c"))
        p.drawRoundedRect(QRectF(4, 20, 18, 3.5), 1.5, 1.5)
    elif nombre == "eliminar":
        p.drawLine(QPointF(5, 7), QPointF(21, 7))
        p.drawLine(QPointF(10, 7), QPointF(10, 4))
        p.drawLine(QPointF(10, 4), QPointF(16, 4))
        p.drawLine(QPointF(16, 4), QPointF(16, 7))
        p.drawLine(QPointF(7, 7), QPointF(8.5, 22))
        p.drawLine(QPointF(8.5, 22), QPointF(17.5, 22))
        p.drawLine(QPointF(17.5, 22), QPointF(19, 7))
        p.drawLine(QPointF(11, 11), QPointF(11.5, 18))
        p.drawLine(QPointF(15, 11), QPointF(14.5, 18))
    elif nombre in ("deshacer", "rehacer"):
        signo = 1 if nombre == "deshacer" else -1
        cx = 13
        p.drawArc(QRectF(6, 7, 14, 13), (30 if signo > 0 else 60) * 16,
                  270 * 16)
        punta = QPointF(cx - 7 * signo, 10)
        p.drawLine(punta, punta + QPointF(0, 6))
        p.drawLine(punta, punta + QPointF(6 * signo, 0))
    elif nombre in ("frente", "atras"):
        p.drawRect(QRectF(4, 10, 13, 13))
        if nombre == "frente":
            p.setBrush(QColor(color))
        p.drawRect(QRectF(10, 3, 13, 13))
    elif nombre.startswith("alinear"):
        for i, ancho in enumerate((16, 11, 16, 8)):
            y = 6 + i * 5
            if nombre == "alinear_izquierda":
                x0 = 5
            elif nombre == "alinear_derecha":
                x0 = 21 - ancho
            else:
                x0 = 13 - ancho / 2
            p.drawLine(QPointF(x0, y), QPointF(x0 + ancho, y))
    elif nombre == "resaltador":
        # Marcador grueso inclinado con su franja de color abajo.
        p.drawLine(QPointF(7, 17), QPointF(16, 4))
        p.drawLine(QPointF(16, 4), QPointF(22, 8))
        p.drawLine(QPointF(22, 8), QPointF(13, 21))
        p.drawLine(QPointF(13, 21), QPointF(7, 17))
        p.drawLine(QPointF(10, 13), QPointF(16, 17))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#facc15"))
        p.drawRoundedRect(QRectF(3, 21.5, 20, 3.5), 1.5, 1.5)
    elif nombre in ("flecha_arriba", "flecha_abajo"):
        signo = 1 if nombre == "flecha_arriba" else -1
        p.drawLine(QPointF(13, 13 - 8 * signo), QPointF(13, 13 + 8 * signo))
        p.drawLine(QPointF(13, 13 - 8 * signo),
                   QPointF(6, 13 - 2 * signo))
        p.drawLine(QPointF(13, 13 - 8 * signo),
                   QPointF(20, 13 - 2 * signo))
    elif nombre in ("expandir", "contraer"):
        # Cuatro esquinas; expandir hacia fuera, contraer hacia dentro.
        s = 1 if nombre == "expandir" else -1
        for cx, cy, dx, dy in ((5, 5, 1, 1), (21, 5, -1, 1),
                               (5, 21, 1, -1), (21, 21, -1, -1)):
            x0, y0 = cx + (0 if s > 0 else 6 * dx), cy + (0 if s > 0 else 6 * dy)
            p.drawLine(QPointF(x0, y0), QPointF(x0 + 6 * dx, y0))
            p.drawLine(QPointF(x0, y0), QPointF(x0, y0 + 6 * dy))
    elif nombre == "panel":
        p.drawRoundedRect(QRectF(3, 5, 20, 16), 2, 2)
        p.drawLine(QPointF(10, 5), QPointF(10, 21))
    elif nombre == "girar":
        p.drawArc(QRectF(5, 5, 16, 16), 40 * 16, 280 * 16)
        p.drawLine(QPointF(19, 3), QPointF(20, 9))
        p.drawLine(QPointF(20, 9), QPointF(14, 8))
    elif nombre == "limpiar":
        p.drawLine(QPointF(6, 20), QPointF(18, 8))
        p.drawLine(QPointF(18, 8), QPointF(21, 11))
        p.drawLine(QPointF(21, 11), QPointF(9, 23))
        p.drawLine(QPointF(9, 23), QPointF(6, 20))
        p.drawLine(QPointF(3, 6), QPointF(7, 6))
        p.drawLine(QPointF(5, 4), QPointF(5, 8))
    else:
        p.drawEllipse(QRectF(6, 6, 14, 14))
    p.end()
    return QIcon(pixmap)
