"""Menú contextual (clic derecho) y utilidades de atajos.

Un solo constructor para Editar PDF, Firmar y Organizar: mismo estilo
(tema claro/oscuro vía QSS global), acciones con su atajo visible a la
derecha y filas de al menos 44 px (skill ui-ux-pro-max: objetivos
clicables grandes, alternativa de un solo puntero a arrastrar y
operación completa con teclado).
"""

import copy
import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QTextEdit,
)


def crear_menu_contextual(padre, acciones):
    """acciones: lista de (texto, atajo|None, función) o None = separador.

    Una tupla de 4 elementos añade si está habilitada. El atajo solo se
    muestra en el menú; quien lo ejecuta es el panel (keyPressEvent),
    para no disparar dos veces.
    """
    menu = QMenu(padre)
    for accion in acciones:
        if accion is None:
            menu.addSeparator()
            continue
        texto, atajo, funcion = accion[0], accion[1], accion[2]
        habilitada = accion[3] if len(accion) > 3 else True
        qaccion = QAction(texto, menu)
        if atajo:
            qaccion.setShortcut(QKeySequence(atajo))
            qaccion.setShortcutVisibleInContextMenu(True)
        qaccion.setEnabled(bool(habilitada))
        qaccion.triggered.connect(lambda _=False, f=funcion: f())
        menu.addAction(qaccion)
    return menu


def instalar_atajos(panel, mapa):
    """Atajos activos solo cuando el panel (o un hijo) tiene el foco.

    mapa: {secuencia_o_clave_estandar: función}. Devuelve la lista de
    QShortcut para que el panel la conserve.
    """
    atajos = []
    for secuencia, funcion in mapa.items():
        atajo = QShortcut(QKeySequence(secuencia), panel)
        atajo.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        atajo.activated.connect(funcion)
        atajos.append(atajo)
    return atajos


def foco_en_campo():
    """True si el foco está en un campo donde se escribe/edita un valor.

    Ahí los atajos de elemento (Supr, flechas, Ctrl+C/V…) no deben
    dispararse: son del campo.
    """
    widget = QApplication.focusWidget()
    return isinstance(
        widget,
        (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox),
    )


def rect_girado(rect):
    """Recuadro tras girar 90° sobre su centro (ancho/alto cruzados)."""
    x0, y0, x1, y1 = (float(v) for v in rect)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    ancho, alto = y1 - y0, x1 - x0
    return (cx - ancho / 2, cy - alto / 2, cx + ancho / 2, cy + alto / 2)


def punto_girado(punto, centro, grados=90):
    """Gira un punto en sentido horario alrededor del centro."""
    x, y = punto
    cx, cy = centro
    rad = math.radians(grados)
    dx, dy = x - cx, y - cy
    return (cx + dx * math.cos(rad) - dy * math.sin(rad),
            cy + dx * math.sin(rad) + dy * math.cos(rad))


def centro_elemento(elemento):
    """Centro del recuadro sin girar (o de los trazos) en puntos."""
    if elemento.get("tipo") == "dibujo":
        puntos = [pt for trazo in elemento.get("trazos", []) for pt in trazo]
        if not puntos:
            return (0.0, 0.0)
        xs = [pt[0] for pt in puntos]
        ys = [pt[1] for pt in puntos]
        return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    rect = elemento["rect"]
    return ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)


def girar_elemento(elemento, grados=90):
    """Gira un elemento de Editar PDF (en sitio, sentido horario).

    El "rect" es el recuadro SIN girar y no cambia: texto, imagen,
    forma y resaltado guardan su "rotacion" (cualquier ángulo) para
    el núcleo; la línea/flecha gira sus extremos y el dibujo a mano
    gira cada punto de sus trazos (su rotación es informativa).
    """
    tipo = elemento.get("tipo")
    rotacion = (float(elemento.get("rotacion") or 0) + grados) % 360
    elemento["rotacion"] = rotacion - 360 if rotacion > 180 else rotacion
    centro = centro_elemento(elemento)
    if tipo == "dibujo":
        elemento["trazos"] = [
            [punto_girado(pt, centro, grados) for pt in trazo]
            for trazo in elemento.get("trazos", [])
        ]
        return elemento
    if tipo == "forma" and elemento.get("forma") in ("linea", "flecha"):
        rect = tuple(float(v) for v in elemento["rect"])
        puntos = elemento.get("puntos") or ((rect[0], rect[1]), (rect[2], rect[3]))
        elemento["puntos"] = tuple(
            punto_girado(pt, centro, grados) for pt in puntos)
        xs = [pt[0] for pt in elemento["puntos"]]
        ys = [pt[1] for pt in elemento["puntos"]]
        elemento["rect"] = (min(xs), min(ys), max(xs), max(ys))
    return elemento


def desplazar_elemento(elemento, dx, dy, ancho_pagina=None, alto_pagina=None):
    """Mueve un elemento dx/dy puntos, sin salirse de la página."""
    if elemento.get("tipo") == "dibujo":
        elemento["trazos"] = [
            [(x + dx, y + dy) for x, y in trazo]
            for trazo in elemento.get("trazos", [])
        ]
        return elemento
    x0, y0, x1, y1 = (float(v) for v in elemento["rect"])
    ancho, alto = x1 - x0, y1 - y0
    nx0, ny0 = x0 + dx, y0 + dy
    if ancho_pagina:
        nx0 = min(max(nx0, 0.0), max(ancho_pagina - ancho, 0.0))
    if alto_pagina:
        ny0 = min(max(ny0, 0.0), max(alto_pagina - alto, 0.0))
    ddx, ddy = nx0 - x0, ny0 - y0
    elemento["rect"] = (nx0, ny0, nx0 + ancho, ny0 + alto)
    if elemento.get("puntos"):
        elemento["puntos"] = tuple(
            (x + ddx, y + ddy) for x, y in elemento["puntos"])
    if elemento.get("rects"):
        elemento["rects"] = [
            (a + ddx, b + ddy, c + ddx, d + ddy)
            for a, b, c, d in elemento["rects"]]
    if elemento.get("tipo") == "reemplazo" and elemento.get("rect_original"):
        # El original a borrar no se mueve: solo el texto nuevo.
        pass
    return elemento


def copia_elemento(elemento, dx=18, dy=18, ancho_pagina=None, alto_pagina=None):
    """Copia profunda desplazada, lista para pegar/duplicar."""
    nuevo = copy.deepcopy(elemento)
    return desplazar_elemento(nuevo, dx, dy, ancho_pagina, alto_pagina)


def distancia(punto_a, punto_b):
    return math.hypot(punto_a[0] - punto_b[0], punto_a[1] - punto_b[1])


class Historial:
    """Deshacer/rehacer por fotos del estado (deepcopy).

    registrar(estado_antes) se llama ANTES de cada cambio; deshacer
    devuelve el estado anterior y guarda el actual para rehacer.
    """

    def __init__(self, tope=60):
        self._pasados = []
        self._futuros = []
        self._tope = tope

    def registrar(self, estado_antes):
        self._pasados.append(copy.deepcopy(estado_antes))
        del self._pasados[:-self._tope]
        self._futuros.clear()

    def deshacer(self, estado_actual):
        if not self._pasados:
            return None
        self._futuros.append(copy.deepcopy(estado_actual))
        return self._pasados.pop()

    def rehacer(self, estado_actual):
        if not self._futuros:
            return None
        self._pasados.append(copy.deepcopy(estado_actual))
        return self._futuros.pop()

    @property
    def puede_deshacer(self):
        return bool(self._pasados)

    @property
    def puede_rehacer(self):
        return bool(self._futuros)

    def limpiar(self):
        self._pasados.clear()
        self._futuros.clear()
