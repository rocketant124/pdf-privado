"""Previsualización reutilizable: renderiza páginas con PyMuPDF y las
muestra con capas encima (marca de agua, márgenes, zonas a tapar y la
firma arrastrable).

La conversión de coordenadas es una sola y compartida: la página se
dibuja ajustada dentro del lienzo conservando su proporción, y todo
overlay se define en puntos del PDF (la misma unidad del núcleo), así
lo que se ve es lo que se guarda.
"""

import copy
import math
import time
from pathlib import Path

from PySide6.QtCore import (QEvent, QItemSelectionModel, QPoint, QPointF,
                            QRectF, QSettings, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import (QColor, QFont, QIcon, QImage, QPainter, QPen,
                           QPixmap, QTextBlockFormat, QTextCursor, QTextOption)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .tema import tokens

_cache: dict = {}


def _clave(ruta, *extra):
    try:
        mtime = Path(ruta).stat().st_mtime_ns
    except OSError:
        mtime = 0
    return (str(ruta), mtime, *extra)


def info_pdf(ruta):
    """Datos básicos para mostrar: páginas, peso y si está protegido."""
    import pymupdf as fitz

    ruta = Path(ruta)
    if not ruta.is_file():
        return None
    try:
        doc = fitz.open(ruta)
    except Exception:
        return None
    try:
        protegido = bool(doc.needs_pass)
        datos = {
            "paginas": doc.page_count,
            "bytes": ruta.stat().st_size,
            "protegido": protegido,
            "ancho_pts": None,
            "alto_pts": None,
        }
        if not protegido and doc.page_count:
            rect = doc[0].rect
            datos["ancho_pts"], datos["alto_pts"] = rect.width, rect.height
        return datos
    finally:
        doc.close()


def tamanos_pdf(ruta):
    """[(ancho_pts, alto_pts), ...] de cada página, en orden visible.

    Lo usa el scroll continuo para apilar las hojas separadas sin
    renderizarlas todas: solo se conocen los tamaños y cada hoja se
    dibuja cuando entra en la vista.
    """
    import pymupdf as fitz

    clave = _clave(ruta, "tamanos")
    if clave in _cache:
        return _cache[clave]
    tamanos = []
    try:
        doc = fitz.open(ruta)
    except Exception:
        return tamanos
    try:
        if not doc.needs_pass:
            tamanos = [(doc[i].rect.width, doc[i].rect.height)
                       for i in range(doc.page_count)]
    except Exception:
        tamanos = []
    finally:
        doc.close()
    if len(_cache) > 90:
        _cache.clear()
    _cache[clave] = tamanos
    return tamanos


def renderizar_pagina(ruta, indice=0, ancho_px=760, rotacion_extra=0):
    """Devuelve (QPixmap|None, (ancho_pts, alto_pts)|None, total_páginas).

    QPixmap es None si el PDF está protegido o no se puede abrir.
    """
    import pymupdf as fitz

    clave = _clave(ruta, "pagina", indice, ancho_px, rotacion_extra)
    if clave in _cache:
        return _cache[clave]
    resultado = (None, None, 0)
    try:
        doc = fitz.open(ruta)
    except Exception:
        return resultado
    try:
        total = doc.page_count
        if doc.needs_pass or not 0 <= indice < total:
            resultado = (None, None, total)
        else:
            pagina = doc[indice]
            if rotacion_extra:
                pagina.set_rotation((pagina.rotation + rotacion_extra) % 360)
            rect = pagina.rect
            zoom = max(ancho_px, 50) / rect.width
            pix = pagina.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            imagen = QImage(
                pix.samples, pix.width, pix.height, pix.stride,
                QImage.Format.Format_RGB888,
            ).copy()
            resultado = (QPixmap.fromImage(imagen), (rect.width, rect.height), total)
    except Exception:
        resultado = (None, None, 0)
    finally:
        doc.close()
    if len(_cache) > 90:
        _cache.clear()
    _cache[clave] = resultado
    return resultado


def pixmap_imagen(ruta, ancho_px=520):
    pixmap = QPixmap(str(ruta))
    if pixmap.isNull():
        return None
    if pixmap.width() > ancho_px:
        pixmap = pixmap.scaledToWidth(
            ancho_px, Qt.TransformationMode.SmoothTransformation
        )
    return pixmap


def imagenes_incrustadas(ruta, tope=24):
    """(lista de (QPixmap, etiqueta), total) con las imágenes del PDF."""
    import pymupdf as fitz

    salida, vistos, total = [], set(), 0
    try:
        doc = fitz.open(ruta)
    except Exception:
        return salida, 0
    try:
        if doc.needs_pass:
            return salida, 0
        for num_pagina in range(doc.page_count):
            for info in doc.get_page_images(num_pagina, full=True):
                xref = info[0]
                if xref in vistos:
                    continue
                vistos.add(xref)
                total += 1
                if len(salida) >= tope:
                    continue
                try:
                    datos = doc.extract_image(xref)
                except Exception:
                    continue
                pixmap = QPixmap()
                if datos and datos.get("image") and pixmap.loadFromData(datos["image"]):
                    if pixmap.width() > 360:
                        pixmap = pixmap.scaledToWidth(
                            360, Qt.TransformationMode.SmoothTransformation
                        )
                    salida.append((pixmap, f"Imagen {total} · pág. {num_pagina + 1}"))
    finally:
        doc.close()
    return salida, total


def buscar_texto(ruta, textos):
    """Busca textos en todo el PDF.

    Devuelve ({índice_página: [(x0,y0,x1,y1), ...]}, total, [faltantes]).
    """
    import pymupdf as fitz

    zonas, total, faltantes = {}, 0, []
    try:
        doc = fitz.open(ruta)
    except Exception:
        return zonas, 0, list(textos)
    try:
        if doc.needs_pass:
            return zonas, 0, list(textos)
        from app.core.utilidades import rect_pdf_a_visible

        for texto in textos:
            encontrados = 0
            for indice in range(doc.page_count):
                pagina = doc[indice]
                for rect in pagina.search_for(texto):
                    # search_for da coordenadas sin rotar; el overlay va
                    # en coordenadas visibles (como se ve la página).
                    zonas.setdefault(indice, []).append(
                        rect_pdf_a_visible(pagina, rect)
                    )
                    encontrados += 1
            total += encontrados
            if not encontrados:
                faltantes.append(texto)
    finally:
        doc.close()
    return zonas, total, faltantes



class InfoPreview(QLabel):
    """Aviso superior de la herramienta (v1.1).

    La franja informativa de «cómo funciona» se quitó: quitaba
    espacio y la interfaz ya se explica con iconos y tooltips. Este
    aviso solo aparece con errores o advertencias que el usuario
    debe ver (protegido, no encontrado, falta algo); el texto
    informativo normal no ocupa ni un píxel y el espacio va al
    lienzo/cuadrícula. Los mensajes de resultado siguen en el
    estado del panel de opciones y en su diálogo.
    """

    _MARCAS = (
        "Atención:", "No se pudo", "No se encontró", "Debe quedar",
        "está protegido", "Ya está protegido", "no tiene contraseña",
        "Escribe su contraseña", "Escribe un texto de marca",
        "no se guardará nada", "Ahí no hay texto editable",
        "No queda ninguna", "Falta ", "Agrega al menos",
        "Dibuja al menos", "Primero elige",
    )

    def __init__(self, parent=None):
        super().__init__("", parent)
        self.setObjectName("infoPreview")
        self.setWordWrap(True)
        self.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        super().hide()

    def setText(self, texto):
        texto = texto or ""
        super().setText(texto)
        es_aviso = any(marca in texto for marca in self._MARCAS)
        super().setVisible(bool(texto) and es_aviso)


class _EditorInline(QPlainTextEdit):
    """Cuadro azul para escribir directamente sobre la página.

    Enter confirma (Shift+Enter = renglón nuevo), Esc cancela y el
    clic fuera confirma (focusOut)."""

    def __init__(self, lienzo):
        super().__init__(lienzo)
        self._lienzo = lienzo
        self.setObjectName("editorInline")
        self.setStyleSheet(
            "QPlainTextEdit#editorInline { background: rgba(219,234,254,235);"
            " color: #17233b; border: 2.5px solid #2563eb;"
            " border-radius: 4px; padding: 1px 3px; }")
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def keyPressEvent(self, evento):
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                evento.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._lienzo.confirmar_edicion_inline()
            evento.accept()
            return
        if evento.key() == Qt.Key.Key_Escape:
            self._lienzo.cancelar_edicion_inline()
            evento.accept()
            return
        super().keyPressEvent(evento)

    def focusOutEvent(self, evento):
        super().focusOutEvent(evento)
        self._lienzo.confirmar_edicion_inline()


class LienzoPagina(QWidget):
    """Página renderizada con overlays y firma arrastrable/redimensionable."""

    firma_cambiada = Signal(int, tuple)  # índice, rect en puntos del PDF
    firma_seleccionada = Signal(object)  # índice o None
    menu_firma = Signal(int, object)  # índice, posición global del clic
    menu_elemento = Signal(int, object)  # índice en la página, pos. global
    recorte_cambiado = Signal(dict)  # fracciones 0..1 por lado
    rectangulo_dibujado = Signal(tuple)  # rect en puntos del PDF
    zoom_cambiado = Signal(int)  # porcentaje visible (100 = tamaño real)
    # Editor avanzado (Editar PDF)
    elemento_creado = Signal(dict)
    elemento_seleccionado = Signal(object)  # índice o None
    elemento_movido = Signal(int, tuple)  # índice, rect nuevo en puntos
    texto_existente_clicado = Signal(tuple)  # punto en puntos del PDF
    texto_existente_doble_clic = Signal(tuple)
    pagina_pedida = Signal(int)  # +1/-1 con la rueda si la hoja cabe
    # Scroll continuo: la hoja que domina el centro cambió (índice 0-based).
    pagina_actual_cambiada = Signal(int)
    arrastre_iniciado = Signal()  # para foto de deshacer
    edicion_inline_iniciada = Signal(int)
    texto_inline_confirmado = Signal(int, str)
    texto_inline_cancelado = Signal(int, str)  # índice, texto original
    firma_duplicada = Signal(tuple, float)  # Alt+arrastrar firma
    elemento_rotado = Signal(int, float)  # índice, grados (giro libre)
    firma_rotada = Signal(int, float)  # índice, grados (giro libre)
    # Arrastrar la barra de scroll terminó: el panel puede refrescar
    # lo pesado que difirió mientras la barra se movía (v1.1).
    arrastre_scroll_terminado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 260)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pixmap = None
        self._ancho_pts = 612.0
        self._alto_pts = 792.0
        self._mensaje = "Elige un archivo y aquí verás cómo quedará."
        self._icono = None
        self._overlays = []
        self._firma_pixmap = None
        # Varias firmas en la página: [{"rect": (...), "rotacion": 0}, ...]
        self._firmas = []
        self._firma_elegida = None
        self._arrastre = None  # ("mover"|"tamano", índice, offset_x, offset_y)
        self._tema = "claro"
        self._modo = None  # None | "recorte" | "redaccion"
        self._recorte = {"izquierda": .05, "derecha": .05, "arriba": .05, "abajo": .05}
        self._arrastre_recorte = None
        self._dibujo_inicio = None
        self._dibujo_actual = None
        # Zoom: factor respecto a «ajustar a página» (1.0 = página completa).
        self._factor_zoom = 1.0
        self._ajuste = "pagina"  # "pagina" | "ancho" | None (zoom manual)
        self._desplazamiento = QPointF(0, 0)  # paneo en px de widget
        self._paneando = None
        # Editor avanzado
        self._elementos = []
        self._elemento_elegido = None
        self._herramienta_editor = None  # seleccionar|texto|imagen|dibujo|forma_*
        self._imagen_pendiente = None
        self._arrastre_elemento = None
        self._trazo_actual = None
        self._forma_inicio = None
        self._forma_actual = None
        self._pixmaps_elementos = {}
        self._scroll_paginas = False
        # Flujo continuo (v0.8): hojas apiladas con separación y sombra;
        # la rueda desplaza sin saltos y la página actual es la que
        # domina el centro. None = una sola hoja, como antes.
        self._flujo = None  # {total, actual, tamanos, cargador}
        self._pixmaps_flujo = {}  # índice -> QPixmap (solo vecinas)
        # Scroll tipo Word (v1.0): posición ABSOLUTA en el documento
        # (px de documento sobre el borde superior de la vista), no
        # relativa a la hoja actual. Cambiar de hoja actual ya no
        # mueve nada: la pila queda pixel a pixel donde estaba.
        self._doc_y = 0.0
        self._doc_y_destino = 0.0
        self._cola_precarga = []
        self._timer_precarga = QTimer(self)
        self._timer_precarga.setInterval(10)
        self._timer_precarga.timeout.connect(self._paso_precarga)
        self._acumulado_rueda = 0.0
        self._arrastre_scroll = None
        self._editor_inline = None
        self._indice_inline = None
        self._texto_inline_original = ""
        self._copia_alt = None  # ("elemento"|"firma", dict) temporal
        self._arrastre_notificado = False
        self._spans = []  # textos de la página, para ajustar el resaltado
        self._resaltado_inicio = None
        self._resaltado_actual = None
        self._giro = None  # arrastre del asa de giro (tipo Word)
        # Scroll suave: la rueda mueve un destino y un temporizador
        # acerca el desplazamiento con easing (sin saltos bruscos).
        self._destino_desplazamiento = QPointF(0, 0)
        self._timer_scroll = QTimer(self)
        self._timer_scroll.setInterval(16)
        self._timer_scroll.timeout.connect(self._paso_scroll_suave)
        # Indicador flotante «Página X de N» que se desvanece.
        self._info_pagina = (1, 1)
        self._indicador_alpha = 0.0
        self._indicador_hasta = 0.0
        self._timer_indicador = QTimer(self)
        self._timer_indicador.setInterval(40)
        self._timer_indicador.timeout.connect(self._paso_indicador)

    # --- estado ------------------------------------------------------------
    def aplicar_tema(self, nombre_tema):
        self._tema = nombre_tema
        self.update()

    def set_modo(self, modo):
        self._modo = modo
        self.setCursor(
            Qt.CursorShape.CrossCursor if modo == "redaccion"
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    @property
    def modo(self):
        return self._modo

    @property
    def ancho_pagina_pts(self):
        return self._ancho_pts

    @property
    def alto_pagina_pts(self):
        return self._alto_pts

    @property
    def hay_pagina(self):
        return self._pixmap is not None

    def set_recorte(self, fracciones):
        self._recorte = {
            lado: min(max(float(fracciones.get(lado, 0)), 0.0), 0.45)
            for lado in ("izquierda", "derecha", "arriba", "abajo")
        }
        self.update()

    @property
    def recorte(self):
        return dict(self._recorte)

    def set_mensaje(self, mensaje, icono=None):
        self._flujo = None
        self._pixmaps_flujo = {}
        self._pixmap = None
        self._mensaje = mensaje
        self._icono = icono
        self._overlays = []
        self._firma_pixmap = None
        self._firmas = []
        self._firma_elegida = None
        self.update()

    def set_pagina(self, pixmap, ancho_pts, alto_pts):
        self._pixmap = pixmap
        self._ancho_pts = float(ancho_pts)
        self._alto_pts = float(alto_pts)
        self._limitar_paneo()
        self.zoom_cambiado.emit(self.porcentaje_zoom)
        self.update()

    # --- flujo continuo de hojas separadas ----------------------------------
    SEPARACION_HOJAS = 30  # px entre hoja y hoja, como la referencia

    MARGEN_DOC = 18  # px sobre la primera hoja y bajo la última

    def set_flujo(self, total, actual, tamanos, cargador):
        """Activa el scroll continuo tipo Word: documento apilado.

        tamanos: [(ancho_pts, alto_pts)] por página; cargador(i) ->
        QPixmap de la hoja i. La posición es absoluta en el
        documento (_doc_y): si el panel llama con la página que el
        lienzo ya marcó al desplazar, no se mueve ni un píxel. Solo
        se salta cuando la navegación pide una hoja fuera de vista
        (barra, riel), y aterriza en su borde superior, no a mitad.
        """
        total = int(total)
        if total <= 1 or not tamanos or len(tamanos) < total:
            self._flujo = None
            self._pixmaps_flujo = {}
            return
        actual = min(max(int(actual), 0), total - 1)
        mismo_doc = self._flujo is not None \
            and self._flujo["total"] == total \
            and self._flujo["tamanos"] == list(tamanos)
        if not mismo_doc:
            self._pixmaps_flujo = {}
            self._cola_precarga = []
        anterior = self._flujo["actual"] if mismo_doc else None
        self._flujo = {"total": total, "actual": actual,
                       "tamanos": list(tamanos), "cargador": cargador}
        # Bordes superiores en puntos (suma prefija): doc_top(i) sin
        # recorrer la pila en cada paso del scroll.
        tops, acumulado = [], 0.0
        for _ancho, alto in tamanos:
            tops.append(acumulado)
            acumulado += float(alto)
        self._flujo["tops_pts"] = tops
        self._flujo["alto_total_pts"] = acumulado
        if self._pixmap is not None:
            self._pixmaps_flujo[actual] = self._pixmap
        if not mismo_doc:
            self._doc_y = self._doc_top(actual)
            self._doc_y_destino = self._doc_y
        elif actual != anterior and self.height() > 0 \
                and actual not in self._hojas_visibles():
            # Navegación explícita a una hoja lejana: borde superior
            # pegado al margen, como Word al ir a una página.
            self._timer_scroll.stop()
            self._doc_y = self._doc_top(actual)
            self._doc_y_destino = self._doc_y
        self._limitar_doc_y()
        self._sincronizar_desplazamiento()
        self._precargar_vecinas()
        self.update()

    def quitar_flujo(self):
        self._flujo = None
        self._pixmaps_flujo = {}
        self._cola_precarga = []
        self.update()

    @property
    def flujo_activo(self):
        return self._flujo is not None and self._pixmap is not None

    @property
    def arrastrando_scroll(self):
        """True mientras el usuario arrastra la barra de scroll."""
        return self._arrastre_scroll is not None

    def pixmap_en_cache(self, indice):
        """Hoja ya renderizada en la caché del flujo, o None.

        Cruzar de hoja al desplazar no debe renderizar de nuevo lo
        que la precarga ya dibujó: eso era parte del rezago al
        arrastrar la barra rápido (v1.1).
        """
        if indice == (self._flujo or {}).get("actual"):
            return self._pixmap
        return self._pixmaps_flujo.get(indice)

    @property
    def pagina_actual_flujo(self):
        return self._flujo["actual"] if self._flujo else None

    # --- coordenadas absolutas del documento (scroll tipo Word) -------------
    def _doc_top(self, indice, escala=None):
        """Px de documento del borde superior de la hoja índice."""
        escala = self.escala if escala is None else escala
        return (self._flujo["tops_pts"][indice] * escala
                + indice * self.SEPARACION_HOJAS)

    def _doc_total(self, escala=None):
        escala = self.escala if escala is None else escala
        total = self._flujo["total"]
        return (self._flujo["alto_total_pts"] * escala
                + (total - 1) * self.SEPARACION_HOJAS)

    def _rango_doc_y(self):
        """(min, max) de _doc_y: primera hoja con su margen arriba,
        última con su margen abajo; pila corta queda centrada."""
        maximo = self._doc_total() - (self.height() - 2 * self.MARGEN_DOC)
        if maximo <= 0:
            return maximo / 2, maximo / 2
        return 0.0, maximo

    def _limitar_doc_y(self):
        minimo, maximo = self._rango_doc_y()
        self._doc_y = min(max(self._doc_y, minimo), maximo)
        self._doc_y_destino = min(max(self._doc_y_destino, minimo), maximo)

    def _sincronizar_desplazamiento(self):
        """_desplazamiento.y derivado de _doc_y (compatibilidad con
        el paneo y las barras, que piensan en px de widget)."""
        if not self._flujo:
            return
        actual = self._flujo["actual"]
        alto = self._flujo["tamanos"][actual][1] * self.escala
        y_hoja = self.MARGEN_DOC + self._doc_top(actual) - self._doc_y
        self._desplazamiento.setY(y_hoja - (self.height() - alto) / 2)
        y_destino = (self.MARGEN_DOC + self._doc_top(actual)
                     - self._doc_y_destino)
        self._destino_desplazamiento.setY(
            y_destino - (self.height() - alto) / 2)

    def _offset_hoja(self, indice):
        """Px desde el borde superior de la hoja actual al de la índice."""
        return self._doc_top(indice) - self._doc_top(self._flujo["actual"])

    def _rect_hoja(self, indice):
        """Rect en widget de cualquier hoja del flujo."""
        ancho_pts, alto_pts = self._flujo["tamanos"][indice]
        escala = self.escala
        ancho, alto = ancho_pts * escala, alto_pts * escala
        return QRectF(
            (self.width() - ancho) / 2 + self._desplazamiento.x(),
            self.MARGEN_DOC + self._doc_top(indice, escala) - self._doc_y,
            ancho, alto)

    def _hojas_visibles(self):
        """Índices de hojas que tocan la vista (render perezoso)."""
        if not self.flujo_activo:
            return []
        visibles = []
        for indice in range(self._flujo["total"]):
            rect = self._rect_hoja(indice)
            if rect.bottom() < -40:
                continue
            if rect.y() > self.height() + 40:
                break
            visibles.append(indice)
        return visibles

    def _pixmap_hoja(self, indice):
        """Solo caché: NUNCA renderiza dentro del pintado (eso era el
        negro/tirón al llegar rápido a los extremos). Si falta, se
        encola la precarga y mientras se dibuja la hoja en blanco."""
        if indice == self._flujo["actual"]:
            return self._pixmap
        pixmap = self._pixmaps_flujo.get(indice)
        if pixmap is None:
            self._precargar_vecinas()
        return pixmap

    def _precargar_vecinas(self):
        """Encola las hojas ±2 de la actual (y las visibles) para
        renderizarlas entre frames, antes de que el usuario llegue."""
        if not self.flujo_activo:
            return
        actual = self._flujo["actual"]
        candidatas = set(range(max(0, actual - 2),
                               min(self._flujo["total"], actual + 3)))
        candidatas.update(self._hojas_visibles())
        # Solo vecinas en memoria: se sueltan las lejanas.
        self._pixmaps_flujo = {
            i: p for i, p in self._pixmaps_flujo.items()
            if abs(i - actual) <= 4}
        for indice in sorted(candidatas, key=lambda i: abs(i - actual)):
            if indice not in self._pixmaps_flujo \
                    and indice not in self._cola_precarga:
                self._cola_precarga.append(indice)
        if self._cola_precarga and not self._timer_precarga.isActive():
            self._timer_precarga.start()

    def _paso_precarga(self):
        if not self.flujo_activo or not self._cola_precarga:
            self._timer_precarga.stop()
            return
        indice = self._cola_precarga.pop(0)
        if indice not in self._pixmaps_flujo:
            try:
                pixmap = self._flujo["cargador"](indice)
            except Exception:
                pixmap = None
            if pixmap is not None:
                self._pixmaps_flujo[indice] = pixmap
                self.update()
        if not self._cola_precarga:
            self._timer_precarga.stop()

    def _cambiar_actual_flujo(self, nueva):
        """Marca otra hoja como actual: la pila NO se mueve (la
        posición es absoluta), solo cambian overlays e indicador."""
        flujo = self._flujo
        if not flujo or nueva == flujo["actual"]:
            return
        flujo["actual"] = nueva
        self._ancho_pts, self._alto_pts = (
            float(flujo["tamanos"][nueva][0]),
            float(flujo["tamanos"][nueva][1]))
        if nueva in self._pixmaps_flujo:
            # Ya precargada: el panel la reutiliza de la caché y su
            # refresco no renderiza nada a mitad del scroll.
            self._pixmap = self._pixmaps_flujo[nueva]
        self._sincronizar_desplazamiento()
        self._reposicionar_inline()
        self.mostrar_indicador_pagina(nueva + 1, flujo["total"])
        self._precargar_vecinas()
        self.pagina_actual_cambiada.emit(nueva)
        self.update()

    def _revisar_pagina_actual(self):
        """La página actual es la hoja que domina el centro de la vista."""
        if not self.flujo_activo:
            return
        centro = self.height() / 2
        for indice in range(self._flujo["total"]):
            rect = self._rect_hoja(indice)
            # La franja de separación cuenta para la hoja de arriba:
            # el cambio ocurre al cruzar el centro, no al tocar el borde.
            if rect.y() - self.SEPARACION_HOJAS / 2 <= centro \
                    < rect.bottom() + self.SEPARACION_HOJAS / 2:
                self._cambiar_actual_flujo(indice)
                return

    def set_overlays(self, overlays):
        self._overlays = list(overlays or [])
        self.update()

    def set_firmas(self, pixmap, firmas, elegida=None):
        """firmas: lista de {"rect": (x0,y0,x1,y1), "rotacion": grados}."""
        self._firma_pixmap = pixmap
        self._firmas = [
            {"rect": tuple(f["rect"]),
             "rotacion": float(f.get("rotacion") or 0),
             "pixmap": f.get("pixmap")}
            for f in (firmas or [])
        ]
        self._firma_elegida = elegida
        self.update()

    def set_firma(self, pixmap, rect_pts):
        # Compatibilidad: una sola firma sin girar (o ninguna).
        self.set_firmas(
            pixmap,
            [{"rect": tuple(rect_pts), "rotacion": 0}] if rect_pts else [],
            0 if rect_pts else None,
        )

    @property
    def firmas(self):
        return [dict(f) for f in self._firmas]

    @property
    def firma_elegida(self):
        return self._firma_elegida

    @property
    def firma_rect(self):
        if self._firma_elegida is not None and \
                0 <= self._firma_elegida < len(self._firmas):
            return self._firmas[self._firma_elegida]["rect"]
        return self._firmas[0]["rect"] if self._firmas else None

    # --- conversión de coordenadas (única fuente de verdad) -----------------
    # --- zoom y paneo ------------------------------------------------------
    # 100% = tamaño real en pantalla (1 pt = 1/72 pulgada, a 96 dpi).
    ESCALA_100 = 96 / 72

    def _escala_ajuste(self):
        margen = 18
        disponible_w = max(self.width() - 2 * margen, 50)
        disponible_h = max(self.height() - 2 * margen, 50)
        if self._flujo:
            # Escala estable para todo el documento (como Word): si
            # dependiera de la hoja actual, al cruzar a una hoja de
            # otro tamaño toda la pila cambiaría de alto y saltaría.
            ancho_pts = max(t[0] for t in self._flujo["tamanos"])
            alto_pts = max(t[1] for t in self._flujo["tamanos"])
        else:
            ancho_pts, alto_pts = self._ancho_pts, self._alto_pts
        return min(disponible_w / ancho_pts, disponible_h / alto_pts)

    @property
    def porcentaje_zoom(self):
        return int(round(self.escala / self.ESCALA_100 * 100))

    def _limitar_paneo(self):
        if self.flujo_activo:
            min_x, max_x, _min_y, _max_y = self._rango_desplazamiento()
            self._desplazamiento.setX(
                min(max(self._desplazamiento.x(), min_x), max_x))
            self._limitar_doc_y()
            self._sincronizar_desplazamiento()
            return
        rect = self.rect_pagina_widget()
        # La página no se puede perder: siempre queda una franja visible.
        max_x = max((rect.width() - self.width()) / 2 + 90, 0)
        max_y = max((rect.height() - self.height()) / 2 + 90, 0)
        self._desplazamiento.setX(
            min(max(self._desplazamiento.x(), -max_x), max_x))
        self._desplazamiento.setY(
            min(max(self._desplazamiento.y(), -max_y), max_y))

    def fijar_factor_zoom(self, factor, centro_widget=None):
        if not getattr(self, "_aplicando_ajuste", False):
            self._ajuste = None  # zoom manual: ya no es un ajuste
        factor = min(max(float(factor), 0.25), 12.0)
        if self.flujo_activo and self._pixmap is not None:
            # Zoom sin teletransporte: la hoja y fracción bajo el
            # cursor (o el centro) se quedan bajo el cursor.
            centro = centro_widget or QPointF(
                self.width() / 2, self.height() / 2)
            doc_en_cursor = self._doc_y + centro.y() - self.MARGEN_DOC
            hoja, fraccion = self._flujo["actual"], 0.0
            for indice in range(self._flujo["total"]):
                alto = (self._flujo["tamanos"][indice][1] * self.escala)
                if doc_en_cursor < self._doc_top(indice) + alto \
                        + self.SEPARACION_HOJAS:
                    hoja = indice
                    fraccion = ((doc_en_cursor - self._doc_top(indice))
                                / max(alto, 1))
                    break
            else:
                hoja = self._flujo["total"] - 1
                fraccion = 1.0
            punto_pdf = self.widget_a_pdf(centro.x(), centro.y())
            self._factor_zoom = factor
            alto_nuevo = self._flujo["tamanos"][hoja][1] * self.escala
            self._doc_y = (self._doc_top(hoja) + fraccion * alto_nuevo
                           - (centro.y() - self.MARGEN_DOC))
            self._doc_y_destino = self._doc_y
            x, _y = self.pdf_a_widget(*punto_pdf)
            self._desplazamiento.setX(
                self._desplazamiento.x() + centro.x() - x)
        elif centro_widget is not None and self._pixmap is not None:
            # El punto del PDF bajo el cursor se queda bajo el cursor.
            punto_pdf = self.widget_a_pdf(centro_widget.x(), centro_widget.y())
            self._factor_zoom = factor
            x, y = self.pdf_a_widget(*punto_pdf)
            self._desplazamiento += QPointF(
                centro_widget.x() - x, centro_widget.y() - y)
        else:
            self._factor_zoom = factor
        if factor <= 1.001 and not self.flujo_activo:
            self._desplazamiento = QPointF(0, 0)
            self._destino_desplazamiento = QPointF(0, 0)
        elif factor <= 1.001:
            # En flujo continuo el zoom no debe teletransportar: solo
            # se centra en horizontal y la pila queda donde estaba.
            self._desplazamiento.setX(0)
            self._destino_desplazamiento.setX(0)
        self._limitar_paneo()
        self._reposicionar_inline()
        self.zoom_cambiado.emit(self.porcentaje_zoom)
        self.update()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._reposicionar_inline()

    def zoom_relativo(self, multiplicador):
        centro = QPointF(self.width() / 2, self.height() / 2)
        self.fijar_factor_zoom(self._factor_zoom * multiplicador, centro)

    def ajustar_a_pagina(self):
        self._ajuste = "pagina"
        self._aplicando_ajuste = True
        try:
            self.fijar_factor_zoom(1.0)
        finally:
            self._aplicando_ajuste = False
        if self.flujo_activo:
            # La hoja actual completa y centrada, como antes.
            self._fijar_desplazamiento(QPointF(0, 0), revisar=False)

    def ajustar_a_ancho(self):
        """La página ocupa todo el ancho útil; se desplaza en vertical."""
        self._ajuste = "ancho"
        margen = 18
        escala_ancho = max(self.width() - 2 * margen, 50) / self._ancho_pts
        self._aplicando_ajuste = True
        try:
            self.fijar_factor_zoom(escala_ancho / self._escala_ajuste())
        finally:
            self._aplicando_ajuste = False

    @property
    def ajuste_actual(self):
        return getattr(self, "_ajuste", "pagina")

    def alternar_ajuste(self):
        """Un solo botón, dos estados: página ⇄ ancho. Devuelve el nuevo."""
        if self.ajuste_actual == "pagina":
            self.ajustar_a_ancho()
        else:
            self.ajustar_a_pagina()
        return self.ajuste_actual

    def fijar_porcentaje_zoom(self, porcentaje):
        escala = self.ESCALA_100 * max(float(porcentaje), 5) / 100
        self.fijar_factor_zoom(escala / self._escala_ajuste())

    def set_scroll_paginas(self, activo):
        """Con la hoja completa visible, la rueda pasa de página."""
        self._scroll_paginas = bool(activo)

    def _rango_desplazamiento(self):
        """(min_x, max_x, min_y, max_y) para que la hoja no se pierda."""
        rect = self.rect_pagina_widget()
        margen = 18
        if rect.width() > self.width() - 2 * margen:
            max_x = margen - (self.width() - rect.width()) / 2
            min_x = (self.width() - rect.width()) / 2 - margen
        else:
            min_x = max_x = 0.0
        if rect.height() > self.height() - 2 * margen:
            max_y = margen - (self.height() - rect.height()) / 2
            min_y = (self.height() - rect.height()) / 2 - margen
        else:
            min_y = max_y = 0.0
        if self.flujo_activo:
            # Rango vertical derivado de _doc_y: max_y cuando la
            # primera hoja está arriba con su margen, min_y cuando
            # la última está abajo con el suyo.
            actual = self._flujo["actual"]
            alto = self._flujo["tamanos"][actual][1] * self.escala
            base = (self.MARGEN_DOC + self._doc_top(actual)
                    - (self.height() - alto) / 2)
            doc_min, doc_max = self._rango_doc_y()
            max_y = base - doc_min
            min_y = base - doc_max
        return min_x, max_x, min_y, max_y

    def _desplazar_scroll(self, dx, dy):
        """Rueda tipo Word: píxeles suaves hacia un destino cercano.

        El destino nunca se aleja más de una pantalla de la posición
        actual: girar mucho no acumula un viaje largo que aterrice
        a mitad de una hoja lejana; cada muesca mueve ~100 px y el
        easing llega en pocos frames, sin saltos.
        """
        min_x, max_x, min_y, max_y = self._rango_desplazamiento()
        if self.flujo_activo:
            doc_min, doc_max = self._rango_doc_y()
            destino = min(max(self._doc_y_destino - dy, doc_min), doc_max)
            destino = min(max(destino, self._doc_y - self.height()),
                          self._doc_y + self.height())
            nuevo_x = min(max(
                self._destino_desplazamiento.x() + dx, min_x), max_x)
            if destino == self._doc_y_destino and \
                    nuevo_x == self._destino_desplazamiento.x():
                return False
            self._doc_y_destino = destino
            self._destino_desplazamiento.setX(nuevo_x)
        else:
            nuevo = QPointF(
                min(max(self._destino_desplazamiento.x() + dx, min_x), max_x),
                min(max(self._destino_desplazamiento.y() + dy, min_y), max_y))
            if nuevo == self._destino_desplazamiento:
                return False
            self._destino_desplazamiento = nuevo
        if not self._timer_scroll.isActive():
            self._timer_scroll.start()
        self.mostrar_indicador_pagina()
        return True

    def _paso_scroll_suave(self):
        if self.flujo_activo:
            diferencia_y = self._doc_y_destino - self._doc_y
            diferencia_x = (self._destino_desplazamiento.x()
                            - self._desplazamiento.x())
            if abs(diferencia_y) < 0.6 and abs(diferencia_x) < 0.6:
                self._doc_y = self._doc_y_destino
                self._desplazamiento.setX(
                    self._destino_desplazamiento.x())
                self._timer_scroll.stop()
            else:
                # Easing rápido y continuo: sin discontinuidades.
                self._doc_y += diferencia_y * 0.45
                self._desplazamiento.setX(
                    self._desplazamiento.x() + diferencia_x * 0.45)
            self._sincronizar_desplazamiento()
        else:
            diferencia = self._destino_desplazamiento - self._desplazamiento
            if abs(diferencia.x()) < 0.6 and abs(diferencia.y()) < 0.6:
                self._desplazamiento = QPointF(self._destino_desplazamiento)
                self._timer_scroll.stop()
            else:
                self._desplazamiento += diferencia * 0.45
        self._reposicionar_inline()
        self._revisar_pagina_actual()
        self._precargar_vecinas()
        self.update()

    def _fijar_desplazamiento(self, punto, revisar=True):
        """Desplazamiento directo (paneo/arrastre): sin animación."""
        self._timer_scroll.stop()
        if self.flujo_activo:
            actual = self._flujo["actual"]
            alto = self._flujo["tamanos"][actual][1] * self.escala
            self._doc_y = (self.MARGEN_DOC + self._doc_top(actual)
                           - ((self.height() - alto) / 2 + punto.y()))
            self._limitar_doc_y()
            self._doc_y_destino = self._doc_y
            self._desplazamiento.setX(punto.x())
            self._destino_desplazamiento.setX(punto.x())
            self._sincronizar_desplazamiento()
        else:
            self._desplazamiento = QPointF(punto)
            self._destino_desplazamiento = QPointF(punto)
        self._reposicionar_inline()
        if revisar:
            self._revisar_pagina_actual()
        self._precargar_vecinas()
        self.update()

    def aterrizar_arriba(self):
        """Navegación explícita: la hoja actual entra desde arriba.

        Solo para barra/riel/teclas; la rueda nunca aterriza, rueda
        continuo como Word. Nunca a mitad del texto.
        """
        if self.flujo_activo:
            self._timer_scroll.stop()
            self._doc_y = self._doc_top(self._flujo["actual"])
            self._limitar_doc_y()
            self._doc_y_destino = self._doc_y
            self._desplazamiento.setX(0)
            self._destino_desplazamiento.setX(0)
            self._sincronizar_desplazamiento()
            self._precargar_vecinas()
            self.mostrar_indicador_pagina()
            self.update()
            return
        _min_x, _max_x, _min_y, max_y = self._rango_desplazamiento()
        self._fijar_desplazamiento(QPointF(0, max_y))
        self.mostrar_indicador_pagina()

    def set_info_pagina(self, actual, total):
        self._info_pagina = (max(int(actual), 1), max(int(total), 1))

    def mostrar_indicador_pagina(self, actual=None, total=None):
        if actual is not None:
            self.set_info_pagina(actual, total or self._info_pagina[1])
        self._indicador_alpha = 1.0
        self._indicador_hasta = time.monotonic() + 1.1
        if not self._timer_indicador.isActive():
            self._timer_indicador.start()
        self.update()

    def _paso_indicador(self):
        if time.monotonic() < self._indicador_hasta:
            return
        self._indicador_alpha = max(0.0, self._indicador_alpha - 0.08)
        if self._indicador_alpha <= 0:
            self._timer_indicador.stop()
        self.update()

    def _dibujar_indicador_pagina(self, pintor):
        if self._indicador_alpha <= 0 or self._pixmap is None:
            return
        actual, total = self._info_pagina
        texto = f"Página {actual} de {total}"
        fuente = QFont()
        fuente.setPixelSize(14)
        fuente.setBold(True)
        pintor.setFont(fuente)
        ancho = pintor.fontMetrics().horizontalAdvance(texto) + 28
        caja = QRectF((self.width() - ancho) / 2, 12, ancho, 34)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(QColor(35, 43, 58, int(215 * self._indicador_alpha)))
        pintor.drawRoundedRect(caja, 17, 17)
        pintor.setPen(QColor(241, 245, 249, int(255 * self._indicador_alpha)))
        pintor.drawText(caja, Qt.AlignmentFlag.AlignCenter, texto)

    def wheelEvent(self, evento):
        if self._pixmap is None:
            return super().wheelEvent(evento)
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier:
            pasos = evento.angleDelta().y() / 120
            if pasos:
                self.fijar_factor_zoom(
                    self._factor_zoom * (1.18 ** pasos), evento.position())
            evento.accept()
            return
        delta = evento.pixelDelta()
        if delta.isNull():
            # Una muesca de rueda (120) ≈ 100 px de desplazamiento.
            delta = evento.angleDelta() * (100 / 120)
        horizontal = bool(evento.modifiers()
                          & Qt.KeyboardModifier.ShiftModifier)
        if self.flujo_activo:
            # Documento continuo tipo Word: la rueda mueve píxeles y
            # al llegar al principio/final simplemente se detiene.
            # Nunca pide otra página ni aterriza de golpe (eso era
            # el salto a mitad de la siguiente hoja).
            if horizontal:
                self._desplazar_scroll(delta.y(), 0)
            else:
                self._desplazar_scroll(delta.x(), delta.y())
            evento.accept()
            return
        min_x, max_x, min_y, max_y = self._rango_desplazamiento()
        cabe = (min_x == max_x == 0 and min_y == max_y == 0)
        if cabe:
            # Hoja completa: la rueda pasa de página con un umbral,
            # para que un toque accidental no cambie de hoja.
            if self._scroll_paginas and not horizontal:
                self._acumulado_rueda += evento.angleDelta().y()
                if abs(self._acumulado_rueda) >= 240:
                    paso = -1 if self._acumulado_rueda > 0 else 1
                    self._acumulado_rueda = 0.0
                    self.pagina_pedida.emit(paso)
                evento.accept()
                return
            return super().wheelEvent(evento)
        if horizontal:
            movio = self._desplazar_scroll(delta.y(), 0)
        else:
            movio = self._desplazar_scroll(delta.x(), delta.y())
        if movio:
            evento.accept()
        else:
            # Al llegar al borde, seguir girando pasa de página.
            if self._scroll_paginas and not horizontal:
                self._acumulado_rueda += evento.angleDelta().y()
                if abs(self._acumulado_rueda) >= 240:
                    paso = -1 if self._acumulado_rueda > 0 else 1
                    self._acumulado_rueda = 0.0
                    self.pagina_pedida.emit(paso)
            evento.accept()

    def _barras_scroll(self):
        """Geometría de las barras visibles: {eje: (track, thumb)}."""
        if self._pixmap is None:
            return {}
        rect = self.rect_pagina_widget()
        min_x, max_x, min_y, max_y = self._rango_desplazamiento()
        barras = {}
        grosor = 10
        if max_y > min_y:
            alto_track = self.height() - 16
            if self.flujo_activo:
                # Proporcional a TODO el documento, como Word: el
                # thumb dice qué fracción se ve y dónde vas.
                alto_doc = self._doc_total() + 2 * self.MARGEN_DOC
                fraccion = min(self.height() / max(alto_doc, 1), 1.0)
                doc_min, doc_max = self._rango_doc_y()
                avance = ((self._doc_y - doc_min)
                          / max(doc_max - doc_min, 1))
            else:
                fraccion = min(self.height() / max(rect.height(), 1), 1.0)
                avance = (max_y - self._desplazamiento.y()) / (max_y - min_y)
            alto_thumb = max(40.0, alto_track * fraccion)
            y = 8 + avance * (alto_track - alto_thumb)
            barras["vertical"] = (
                QRectF(self.width() - grosor - 3, 8, grosor, alto_track),
                QRectF(self.width() - grosor - 3, y, grosor, alto_thumb))
        if max_x > min_x:
            ancho_track = self.width() - 16
            fraccion = min(self.width() / max(rect.width(), 1), 1.0)
            ancho_thumb = max(40.0, ancho_track * fraccion)
            avance = (max_x - self._desplazamiento.x()) / (max_x - min_x)
            x = 8 + avance * (ancho_track - ancho_thumb)
            barras["horizontal"] = (
                QRectF(8, self.height() - grosor - 3, ancho_track, grosor),
                QRectF(x, self.height() - grosor - 3, ancho_thumb, grosor))
        return barras

    def _dibujar_barras_scroll(self, pintor):
        for track, thumb in self._barras_scroll().values():
            pintor.setPen(Qt.PenStyle.NoPen)
            pintor.setBrush(QColor(100, 116, 139, 70))
            pintor.drawRoundedRect(track, 5, 5)
            pintor.setBrush(QColor(71, 85, 105, 190))
            pintor.drawRoundedRect(thumb, 5, 5)

    # --- edición de texto directamente sobre el cuadro ----------------------
    def iniciar_edicion_inline(self, indice):
        if not (0 <= indice < len(self._elementos)):
            return False
        elemento = self._elementos[indice]
        if elemento.get("tipo") not in ("texto", "reemplazo"):
            return False
        self.confirmar_edicion_inline()
        self._indice_inline = indice
        self._elemento_elegido = indice
        self._texto_inline_original = str(elemento.get("texto") or "")
        editor = _EditorInline(self)
        self._editor_inline = editor
        editor.setPlainText(self._texto_inline_original)
        alineacion = int(elemento.get("alineacion") or 0)
        cursor = editor.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        formato = QTextBlockFormat()
        formato.setAlignment(
            (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignCenter,
             Qt.AlignmentFlag.AlignRight)[alineacion])
        cursor.mergeBlockFormat(formato)
        self._reposicionar_inline()
        editor.show()
        editor.raise_()
        editor.setFocus()
        editor.selectAll()
        self.edicion_inline_iniciada.emit(indice)
        self.update()
        return True

    def _reposicionar_inline(self):
        editor = getattr(self, "_editor_inline", None)
        if editor is None or self._indice_inline is None:
            return
        if not (0 <= self._indice_inline < len(self._elementos)):
            return
        elemento = self._elementos[self._indice_inline]
        rect = self.rect_pdf_a_widget(elemento["rect"])
        editor.setGeometry(rect.toRect().adjusted(-2, -2, 2, 6))
        fuente = QFont(elemento.get("fuente") or "Segoe UI")
        fuente.setPixelSize(max(10, int(
            float(elemento.get("tamano") or 14) * self.escala)))
        fuente.setBold(bool(elemento.get("negrita")))
        fuente.setItalic(bool(elemento.get("cursiva")))
        fuente.setUnderline(bool(elemento.get("subrayado")))
        editor.setFont(fuente)
        color = elemento.get("color") or "#17233b"
        editor.setStyleSheet(
            "QPlainTextEdit#editorInline { background: rgba(219,234,254,235);"
            f" color: {color}; border: 2.5px solid #2563eb;"
            " border-radius: 4px; padding: 1px 3px; }")

    @property
    def editando_inline(self):
        return self._editor_inline is not None

    def confirmar_edicion_inline(self):
        editor, indice = self._editor_inline, self._indice_inline
        if editor is None:
            return
        texto = editor.toPlainText()
        self._editor_inline = None
        self._indice_inline = None
        editor.hide()
        editor.deleteLater()
        if indice is not None and 0 <= indice < len(self._elementos):
            self._elementos[indice]["texto"] = texto
            self.texto_inline_confirmado.emit(indice, texto)
        self.setFocus()
        self.update()

    def cancelar_edicion_inline(self):
        editor, indice = self._editor_inline, self._indice_inline
        if editor is None:
            return
        original = self._texto_inline_original
        self._editor_inline = None
        self._indice_inline = None
        editor.hide()
        editor.deleteLater()
        if indice is not None and 0 <= indice < len(self._elementos):
            self._elementos[indice]["texto"] = original
            self.texto_inline_cancelado.emit(indice, original)
        self.setFocus()
        self.update()

    def mouseDoubleClickEvent(self, evento):
        if self._pixmap is not None and \
                evento.button() == Qt.MouseButton.LeftButton:
            indice = self._elemento_en(evento.position())
            if indice is not None and self._elementos[indice].get(
                    "tipo") in ("texto", "reemplazo"):
                self.elemento_seleccionado.emit(indice)
                self.iniciar_edicion_inline(indice)
                evento.accept()
                return
            if self._herramienta_editor == "seleccionar":
                x_pdf, y_pdf = self.widget_a_pdf(
                    evento.position().x(), evento.position().y())
                if 0 <= x_pdf <= self._ancho_pts and \
                        0 <= y_pdf <= self._alto_pts:
                    # El panel crea/selecciona el reemplazo y abre el
                    # cuadro azul encima (doble clic = editar).
                    self.texto_existente_doble_clic.emit((x_pdf, y_pdf))
                    evento.accept()
                    return
        super().mouseDoubleClickEvent(evento)

    def rect_pagina_widget(self) -> QRectF:
        escala = self._escala_ajuste() * self._factor_zoom
        ancho = self._ancho_pts * escala
        alto = self._alto_pts * escala
        if self._flujo:
            y = (self.MARGEN_DOC
                 + self._doc_top(self._flujo["actual"], escala)
                 - self._doc_y)
        else:
            y = (self.height() - alto) / 2 + self._desplazamiento.y()
        return QRectF(
            (self.width() - ancho) / 2 + self._desplazamiento.x(),
            y, ancho, alto,
        )

    @property
    def escala(self):
        return self.rect_pagina_widget().width() / self._ancho_pts

    def pdf_a_widget(self, x_pts, y_pts):
        rect = self.rect_pagina_widget()
        return (
            rect.x() + x_pts * self.escala,
            rect.y() + y_pts * self.escala,
        )

    def widget_a_pdf(self, x_widget, y_widget):
        rect = self.rect_pagina_widget()
        return (
            (x_widget - rect.x()) / self.escala,
            (y_widget - rect.y()) / self.escala,
        )

    def rect_pdf_a_widget(self, rect_pts) -> QRectF:
        x0, y0 = self.pdf_a_widget(rect_pts[0], rect_pts[1])
        x1, y1 = self.pdf_a_widget(rect_pts[2], rect_pts[3])
        return QRectF(x0, y0, x1 - x0, y1 - y0)

    def rect_widget_a_pdf(self, rect: QRectF):
        x0, y0 = self.widget_a_pdf(rect.x(), rect.y())
        x1, y1 = self.widget_a_pdf(rect.x() + rect.width(), rect.y() + rect.height())
        return (x0, y0, x1, y1)

    # --- firma: mover y cambiar tamaño --------------------------------------
    def _limitar_firma(self, rect):
        x0, y0, x1, y1 = rect
        ancho, alto = x1 - x0, y1 - y0
        escala = min(1.0, self._ancho_pts / ancho, self._alto_pts / alto)
        ancho, alto = ancho * escala, alto * escala
        x0 = min(max(x0, 0.0), self._ancho_pts - ancho)
        y0 = min(max(y0, 0.0), self._alto_pts - alto)
        return (x0, y0, x0 + ancho, y0 + alto)

    def mover_firma_a(self, x_pts, y_pts, indice=None):
        """Mueve la esquina superior izquierda de una firma (en puntos)."""
        if indice is None:
            indice = self._firma_elegida if self._firma_elegida is not None else 0
        if not (0 <= indice < len(self._firmas)):
            return
        x0, y0, x1, y1 = self._firmas[indice]["rect"]
        nuevo = self._limitar_firma(
            (x_pts, y_pts, x_pts + (x1 - x0), y_pts + (y1 - y0)))
        self._firmas[indice]["rect"] = nuevo
        self.firma_cambiada.emit(indice, nuevo)
        self.update()

    def redimensionar_firma(self, ancho_pts, indice=None):
        """Cambia el ancho conservando proporción y posición si cabe."""
        if indice is None:
            indice = self._firma_elegida if self._firma_elegida is not None else 0
        if not (0 <= indice < len(self._firmas)):
            return
        x0, y0, x1, y1 = self._firmas[indice]["rect"]
        proporcion = (y1 - y0) / (x1 - x0) if x1 > x0 else 0.5
        ancho_pts = max(ancho_pts, 20.0)
        nuevo = self._limitar_firma(
            (x0, y0, x0 + ancho_pts, y0 + ancho_pts * proporcion)
        )
        self._firmas[indice]["rect"] = nuevo
        self.firma_cambiada.emit(indice, nuevo)
        self.update()

    @staticmethod
    def _girar_punto(punto, centro, grados):
        rad = math.radians(grados)
        dx, dy = punto.x() - centro.x(), punto.y() - centro.y()
        return QPointF(centro.x() + dx * math.cos(rad) - dy * math.sin(rad),
                       centro.y() + dx * math.sin(rad) + dy * math.cos(rad))

    def _esquinas_widget(self, rect_pts, rotacion=0):
        """Esquinas del recuadro ya giradas, en coordenadas widget."""
        r = self.rect_pdf_a_widget(rect_pts)
        centro = r.center()
        esquinas = [r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()]
        if rotacion:
            esquinas = [self._girar_punto(e, centro, rotacion)
                        for e in esquinas]
        return esquinas, centro

    def _asa_giro(self, rect_pts, rotacion=0):
        """(centro del asa, punto superior, centro del recuadro).

        Como Word: círculo sobre el borde superior, unido por una
        línea, a 30 px del recuadro ya girado.
        """
        esquinas, centro = self._esquinas_widget(rect_pts, rotacion)
        superior = (esquinas[0] + esquinas[1]) / 2
        direccion = superior - centro
        largo = math.hypot(direccion.x(), direccion.y()) or 1.0
        asa = superior + direccion * (30 / largo)
        return asa, superior, centro

    def _dibujar_asa_giro(self, pintor, rect_pts, rotacion, color):
        asa, superior, _centro = self._asa_giro(rect_pts, rotacion)
        pintor.setPen(QPen(QColor(color), 2))
        pintor.drawLine(superior, asa)
        pintor.setBrush(QColor("white"))
        pintor.drawEllipse(asa, 11, 11)
        # Flecha circular dentro del asa.
        pintor.setPen(QPen(QColor(color), 2))
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.drawArc(QRectF(asa.x() - 6, asa.y() - 6, 12, 12),
                       40 * 16, 280 * 16)
        punta = asa + QPointF(6.5, -3.5)
        pintor.drawLine(punta, punta + QPointF(-5, -1))
        pintor.drawLine(punta, punta + QPointF(-1, 5))
        if self._giro is not None:
            grados = self._giro.get("grados", rotacion)
            texto = f"{grados:.0f}°"
            fuente = QFont()
            fuente.setPixelSize(14)
            fuente.setBold(True)
            pintor.setFont(fuente)
            ancho = pintor.fontMetrics().horizontalAdvance(texto) + 16
            caja = QRectF(asa.x() + 16, asa.y() - 13, ancho, 26)
            pintor.setPen(Qt.PenStyle.NoPen)
            pintor.setBrush(QColor(35, 43, 58, 225))
            pintor.drawRoundedRect(caja, 13, 13)
            pintor.setPen(QColor("#f1f5f9"))
            pintor.drawText(caja, Qt.AlignmentFlag.AlignCenter, texto)
        return asa

    def _en_rect_girado(self, pos_widget, rect_pts, rotacion=0):
        r = self.rect_pdf_a_widget(rect_pts)
        if rotacion:
            pos_widget = self._girar_punto(pos_widget, r.center(), -rotacion)
        return r.contains(pos_widget)

    def _firma_en(self, pos_widget):
        """Índice de la firma superior bajo el cursor, o None."""
        for indice in range(len(self._firmas) - 1, -1, -1):
            firma = self._firmas[indice]
            if self._en_rect_girado(
                    pos_widget, firma["rect"], firma.get("rotacion") or 0):
                return indice
        return None

    def _iniciar_giro(self, tipo, indice, rect_pts, rotacion, pos):
        asa, _superior, centro = self._asa_giro(rect_pts, rotacion)
        if math.hypot(pos.x() - asa.x(), pos.y() - asa.y()) > 16:
            return False
        self.arrastre_iniciado.emit()
        self._giro = {
            "tipo": tipo, "indice": indice, "centro": centro,
            "angulo0": math.degrees(math.atan2(
                pos.y() - centro.y(), pos.x() - centro.x())),
            "rot0": float(rotacion or 0), "grados": float(rotacion or 0),
            "rect0": tuple(rect_pts),
        }
        if tipo == "elemento" and 0 <= indice < len(self._elementos):
            elemento = self._elementos[indice]
            self._giro["trazos0"] = copy.deepcopy(elemento.get("trazos"))
            self._giro["puntos0"] = copy.deepcopy(elemento.get("puntos"))
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()
        return True

    def _mover_giro(self, pos, modificadores):
        giro = self._giro
        centro = giro["centro"]
        angulo = math.degrees(math.atan2(
            pos.y() - centro.y(), pos.x() - centro.x()))
        delta = (angulo - giro["angulo0"] + 180) % 360 - 180
        nueva = giro["rot0"] + delta
        if modificadores & Qt.KeyboardModifier.ShiftModifier:
            nueva = round(nueva / 15) * 15  # Shift: pasos de 15°
        nueva = (nueva + 180) % 360 - 180
        giro["grados"] = nueva
        indice = giro["indice"]
        if giro["tipo"] == "firma":
            if 0 <= indice < len(self._firmas):
                self._firmas[indice]["rotacion"] = nueva
                self.firma_rotada.emit(indice, nueva)
        elif 0 <= indice < len(self._elementos):
            elemento = self._elementos[indice]
            elemento["rotacion"] = nueva
            aplicado = nueva - giro["rot0"]
            centro_pts = ((giro["rect0"][0] + giro["rect0"][2]) / 2,
                          (giro["rect0"][1] + giro["rect0"][3]) / 2)
            if elemento.get("tipo") == "dibujo" and giro.get("trazos0"):
                from .menus import punto_girado

                elemento["trazos"] = [
                    [punto_girado(pt, centro_pts, aplicado) for pt in trazo]
                    for trazo in giro["trazos0"]]
                self.elemento_movido.emit(
                    indice, tuple(self._rect_elemento(elemento)))
            elif elemento.get("puntos") and giro.get("puntos0"):
                from .menus import punto_girado

                elemento["puntos"] = tuple(
                    punto_girado(pt, centro_pts, aplicado)
                    for pt in giro["puntos0"])
                xs = [pt[0] for pt in elemento["puntos"]]
                ys = [pt[1] for pt in elemento["puntos"]]
                elemento["rect"] = (min(xs), min(ys), max(xs), max(ys))
                self.elemento_movido.emit(indice, tuple(elemento["rect"]))
            self.elemento_rotado.emit(indice, nueva)
        self.update()
        return True

    # --- editor avanzado: elementos sobre la página -------------------------
    def set_elementos(self, elementos, elegido=None):
        self._elementos = list(elementos or [])
        self._elemento_elegido = elegido
        self.update()

    @property
    def elementos(self):
        return self._elementos

    @property
    def elemento_elegido(self):
        return self._elemento_elegido

    def set_herramienta_editor(self, herramienta, imagen_pendiente=None):
        self._herramienta_editor = herramienta
        self._imagen_pendiente = imagen_pendiente
        cursores = {
            "texto": Qt.CursorShape.IBeamCursor,
            "dibujo": Qt.CursorShape.CrossCursor,
            "resaltado": Qt.CursorShape.CrossCursor,
        }
        if herramienta and herramienta.startswith("forma"):
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif herramienta in cursores:
            self.setCursor(cursores[herramienta])
        else:
            self.unsetCursor()
        self.update()

    def set_spans(self, spans):
        """Textos de la página para ajustar el resaltado a sus líneas."""
        self._spans = list(spans or [])

    def _rects_resaltado(self, arrastre):
        """Rects de línea que toca el arrastre, fusionados por renglón."""
        x0, y0, x1, y1 = arrastre
        tocados = []
        for span in self._spans:
            r = span["rect"]
            if r[0] < x1 and r[2] > x0 and r[1] < y1 and r[3] > y0:
                tocados.append(tuple(r))
        if not tocados:
            return [arrastre]
        tocados.sort(key=lambda r: (r[1], r[0]))
        fusionados = []
        for r in tocados:
            if fusionados and r[1] < fusionados[-1][3] and \
                    r[3] > fusionados[-1][1] and r[0] - fusionados[-1][2] < 24:
                a = fusionados[-1]
                fusionados[-1] = (min(a[0], r[0]), min(a[1], r[1]),
                                  max(a[2], r[2]), max(a[3], r[3]))
            else:
                fusionados.append(r)
        return fusionados

    def _rect_elemento(self, elemento):
        if elemento.get("tipo") == "dibujo":
            puntos = [pt for trazo in elemento.get("trazos", []) for pt in trazo]
            if not puntos:
                return None
            xs = [pt[0] for pt in puntos]
            ys = [pt[1] for pt in puntos]
            return (min(xs), min(ys), max(xs), max(ys))
        rect = elemento.get("rect")
        return tuple(rect) if rect else None

    def _elemento_en(self, pos_widget):
        """Índice del elemento superior bajo el cursor, o None."""
        for indice in range(len(self._elementos) - 1, -1, -1):
            elemento = self._elementos[indice]
            rect = self._rect_elemento(elemento)
            if not rect:
                continue
            rotacion = 0 if elemento.get("tipo") == "dibujo" \
                else float(elemento.get("rotacion") or 0)
            if self._en_rect_girado(pos_widget, rect, rotacion):
                return indice
        return None

    def _mover_elemento(self, indice, dx_pts, dy_pts):
        elemento = self._elementos[indice]
        if elemento.get("tipo") == "dibujo":
            elemento["trazos"] = [
                [(x + dx_pts, y + dy_pts) for x, y in trazo]
                for trazo in elemento["trazos"]
            ]
            rect = self._rect_elemento(elemento)
        else:
            x0, y0, x1, y1 = elemento["rect"]
            ancho, alto = x1 - x0, y1 - y0
            nx0 = min(max(x0 + dx_pts, 0), max(self._ancho_pts - ancho, 0))
            ny0 = min(max(y0 + dy_pts, 0), max(self._alto_pts - alto, 0))
            ddx, ddy = nx0 - x0, ny0 - y0
            elemento["rect"] = (nx0, ny0, nx0 + ancho, ny0 + alto)
            if elemento.get("rects"):
                elemento["rects"] = [
                    (a + ddx, b + ddy, c + ddx, d + ddy)
                    for a, b, c, d in elemento["rects"]]
            rect = elemento["rect"]
        self.elemento_movido.emit(indice, tuple(rect))
        self.update()

    def _redimensionar_elemento(self, indice, x1_pts, y1_pts):
        elemento = self._elementos[indice]
        if elemento.get("tipo") == "dibujo":
            return
        x0, y0, x1_ant, y1_ant = elemento["rect"]
        nx1 = min(max(x1_pts, x0 + 14), self._ancho_pts)
        ny1 = min(max(y1_pts, y0 + 10), self._alto_pts)
        if elemento.get("tipo") == "imagen" and x1_ant > x0:
            # La imagen conserva su proporción: manda el ancho.
            proporcion = (y1_ant - y0) / (x1_ant - x0)
            ny1 = min(y0 + (nx1 - x0) * proporcion, self._alto_pts)
            nx1 = x0 + (ny1 - y0) / proporcion
        elemento["rect"] = (x0, y0, nx1, ny1)
        if elemento.get("puntos") and x1_ant > x0 and y1_ant > y0:
            elemento["puntos"] = tuple(
                (x0 + (px - x0) * (nx1 - x0) / (x1_ant - x0),
                 y0 + (py - y0) * (ny1 - y0) / (y1_ant - y0))
                for px, py in elemento["puntos"])
        self.elemento_movido.emit(indice, tuple(elemento["rect"]))
        self.update()

    def _press_editor(self, pos, modificadores=Qt.KeyboardModifier.NoModifier):
        """True si el clic lo consumió el editor."""
        herramienta = self._herramienta_editor
        if not herramienta:
            return False
        x_pdf, y_pdf = self.widget_a_pdf(pos.x(), pos.y())
        dentro = 0 <= x_pdf <= self._ancho_pts and 0 <= y_pdf <= self._alto_pts
        if herramienta == "texto" and dentro:
            ancho = min(240.0, self._ancho_pts - x_pdf)
            self.elemento_creado.emit({
                "tipo": "texto",
                "rect": (x_pdf, y_pdf, x_pdf + ancho, y_pdf + 30),
                "texto": "Escribe aquí", "tamano": 14, "color": "#17233b",
                "fuente": "helv", "fuente_archivo": None,
            })
            return True
        if herramienta == "imagen" and dentro and self._imagen_pendiente:
            pixmap = pixmap_imagen(self._imagen_pendiente, 700)
            proporcion = (pixmap.height() / pixmap.width()) if pixmap else 0.6
            ancho = min(170.0, self._ancho_pts - x_pdf)
            self.elemento_creado.emit({
                "tipo": "imagen",
                "rect": (x_pdf, y_pdf, x_pdf + ancho, y_pdf + ancho * proporcion),
                "imagen": str(self._imagen_pendiente),
            })
            return True
        if herramienta == "dibujo" and dentro:
            self._trazo_actual = [(x_pdf, y_pdf)]
            return True
        if herramienta == "resaltado" and dentro:
            self._resaltado_inicio = (x_pdf, y_pdf)
            self._resaltado_actual = (x_pdf, y_pdf)
            return True
        if herramienta.startswith("forma") and dentro:
            self._forma_inicio = (x_pdf, y_pdf)
            self._forma_actual = (x_pdf, y_pdf)
            return True
        if herramienta == "seleccionar":
            elegido = self._elemento_elegido
            if elegido is not None and 0 <= elegido < len(self._elementos):
                elemento = self._elementos[elegido]
                rect = self._rect_elemento(elemento)
                if rect and self._iniciar_giro(
                        "elemento", elegido, rect,
                        float(elemento.get("rotacion") or 0), pos):
                    return True
            indice = self._elemento_en(pos)
            if indice is not None:
                if modificadores & Qt.KeyboardModifier.AltModifier:
                    # Alt+arrastrar: se mueve una copia temporal y al
                    # soltar el panel la agrega como elemento nuevo.
                    copia = copy.deepcopy(self._elementos[indice])
                    self._elementos.append(copia)
                    indice = len(self._elementos) - 1
                    self._copia_alt = ("elemento", copia)
                self._elemento_elegido = indice
                if self._copia_alt is None:
                    self.elemento_seleccionado.emit(indice)
                elemento = self._elementos[indice]
                rect_e = self._rect_elemento(elemento)
                rot_e = 0 if elemento.get("tipo") == "dibujo" \
                    else float(elemento.get("rotacion") or 0)
                esquinas, _c = self._esquinas_widget(rect_e, rot_e)
                esquina = QRectF(esquinas[2].x() - 13, esquinas[2].y() - 13,
                                 26, 26)
                self._arrastre_notificado = False
                self._arrastre_elemento = {
                    "modo": "tamano" if esquina.contains(pos) and
                    elemento.get("tipo") != "dibujo" else "mover",
                    "indice": indice, "x0": x_pdf, "y0": y_pdf,
                    "rect0": tuple(elemento["rect"])
                    if elemento.get("rect") else None,
                    "trazos0": copy.deepcopy(elemento.get("trazos")),
                    "puntos0": copy.deepcopy(elemento.get("puntos")),
                    "rects0": copy.deepcopy(elemento.get("rects")),
                }
                self.update()
                return True
            # Sin elemento: puede ser texto existente del documento.
            self._elemento_elegido = None
            self.elemento_seleccionado.emit(None)
            if dentro:
                self.texto_existente_clicado.emit((x_pdf, y_pdf))
                return True
        return False

    def _move_editor(self, pos, modificadores=Qt.KeyboardModifier.NoModifier):
        x_pdf, y_pdf = self.widget_a_pdf(pos.x(), pos.y())
        x_pdf = min(max(x_pdf, 0), self._ancho_pts)
        y_pdf = min(max(y_pdf, 0), self._alto_pts)
        if self._trazo_actual is not None:
            ultimo = self._trazo_actual[-1]
            if abs(x_pdf - ultimo[0]) + abs(y_pdf - ultimo[1]) >= 1.2:
                self._trazo_actual.append((x_pdf, y_pdf))
                self.update()
            return True
        if self._forma_inicio is not None:
            self._forma_actual = (x_pdf, y_pdf)
            self.update()
            return True
        if self._resaltado_inicio is not None:
            self._resaltado_actual = (x_pdf, y_pdf)
            self.update()
            return True
        if self._arrastre_elemento:
            arrastre = self._arrastre_elemento
            indice = arrastre["indice"]
            if not self._arrastre_notificado and self._copia_alt is None:
                self._arrastre_notificado = True
                self.arrastre_iniciado.emit()
            if arrastre["modo"] == "mover":
                dx, dy = x_pdf - arrastre["x0"], y_pdf - arrastre["y0"]
                if modificadores & Qt.KeyboardModifier.ShiftModifier:
                    # Shift: línea recta, manda el eje dominante.
                    if abs(dx) >= abs(dy):
                        dy = 0.0
                    else:
                        dx = 0.0
                elemento = self._elementos[indice]
                if elemento.get("tipo") == "dibujo":
                    elemento["trazos"] = [
                        [(x + dx, y + dy) for x, y in trazo]
                        for trazo in arrastre["trazos0"]]
                    self.elemento_movido.emit(
                        indice, tuple(self._rect_elemento(elemento)))
                    self.update()
                else:
                    x0, y0, x1, y1 = arrastre["rect0"]
                    ancho, alto = x1 - x0, y1 - y0
                    nx0 = min(max(x0 + dx, 0), max(self._ancho_pts - ancho, 0))
                    ny0 = min(max(y0 + dy, 0), max(self._alto_pts - alto, 0))
                    elemento["rect"] = (nx0, ny0, nx0 + ancho, ny0 + alto)
                    if arrastre["puntos0"]:
                        elemento["puntos"] = tuple(
                            (x + nx0 - x0, y + ny0 - y0)
                            for x, y in arrastre["puntos0"])
                    if arrastre.get("rects0"):
                        elemento["rects"] = [
                            (a + nx0 - x0, b + ny0 - y0,
                             c + nx0 - x0, d + ny0 - y0)
                            for a, b, c, d in arrastre["rects0"]]
                    self.elemento_movido.emit(indice, tuple(elemento["rect"]))
                    self.update()
            else:
                self._redimensionar_elemento_girado(
                    indice, x_pdf, y_pdf, arrastre["rect0"],
                    arrastre.get("rects0"))
            return True
        return False

    def _redimensionar_elemento_girado(self, indice, x_pdf, y_pdf,
                                       rect0, rects0=None):
        """Esquina inferior derecha girada; la opuesta queda fija."""
        elemento = self._elementos[indice]
        x0, y0, x1_ant, y1_ant = rect0
        rotacion = float(elemento.get("rotacion") or 0)
        rad = math.radians(rotacion)
        ux, uy = (math.cos(rad), math.sin(rad)), (-math.sin(rad), math.cos(rad))
        centro0 = ((x0 + x1_ant) / 2, (y0 + y1_ant) / 2)
        # Esquina superior izquierda ya girada = punto fijo.
        fijo = (centro0[0] + (x0 - centro0[0]) * ux[0]
                + (y0 - centro0[1]) * uy[0],
                centro0[1] + (x0 - centro0[0]) * ux[1]
                + (y0 - centro0[1]) * uy[1])
        vx, vy = x_pdf - fijo[0], y_pdf - fijo[1]
        ancho = max(vx * ux[0] + vy * ux[1], 14.0)
        alto = max(vx * uy[0] + vy * uy[1], 10.0)
        if elemento.get("tipo") == "imagen" and x1_ant > x0:
            alto = ancho * (y1_ant - y0) / (x1_ant - x0)
        centro = (fijo[0] + (ancho / 2) * ux[0] + (alto / 2) * uy[0],
                  fijo[1] + (ancho / 2) * ux[1] + (alto / 2) * uy[1])
        elemento["rect"] = (centro[0] - ancho / 2, centro[1] - alto / 2,
                            centro[0] + ancho / 2, centro[1] + alto / 2)
        if rects0 and x1_ant > x0 and y1_ant > y0:
            # Los rects de línea escalan con el recuadro, en su marco.
            nuevos = []
            for a, b, c, d in rects0:
                na = centro[0] - ancho / 2 + (a - x0) * ancho / (x1_ant - x0)
                nb = centro[1] - alto / 2 + (b - y0) * alto / (y1_ant - y0)
                nc = centro[0] - ancho / 2 + (c - x0) * ancho / (x1_ant - x0)
                nd = centro[1] - alto / 2 + (d - y0) * alto / (y1_ant - y0)
                nuevos.append((na, nb, nc, nd))
            elemento["rects"] = nuevos
        self.elemento_movido.emit(indice, tuple(elemento["rect"]))
        self.update()

    def _release_editor(self):
        if self._trazo_actual is not None:
            trazo, self._trazo_actual = self._trazo_actual, None
            self.update()
            if len(trazo) >= 2:
                self.elemento_creado.emit({
                    "tipo": "dibujo", "trazos": [trazo],
                    "color": "#17233b", "grosor": 2.5,
                })
            return True
        if self._forma_inicio is not None:
            (x0, y0), (x1, y1) = self._forma_inicio, self._forma_actual
            self._forma_inicio = self._forma_actual = None
            self.update()
            rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            if rect[2] - rect[0] >= 8 and rect[3] - rect[1] >= 5:
                forma = self._herramienta_editor.replace("forma_", "")
                self.elemento_creado.emit({
                    "tipo": "forma", "forma": forma, "rect": rect,
                    "color": "#c2410c", "grosor": 2.5, "relleno": None,
                })
            return True
        if self._resaltado_inicio is not None:
            (x0, y0), (x1, y1) = self._resaltado_inicio, self._resaltado_actual
            self._resaltado_inicio = self._resaltado_actual = None
            self.update()
            arrastre = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            if arrastre[2] - arrastre[0] >= 6 and arrastre[3] - arrastre[1] >= 4:
                rects = self._rects_resaltado(arrastre)
                rect = (min(r[0] for r in rects), min(r[1] for r in rects),
                        max(r[2] for r in rects), max(r[3] for r in rects))
                self.elemento_creado.emit({
                    "tipo": "resaltado", "rect": rect, "rects": rects,
                    "color": "#fde047", "rotacion": 0,
                })
            return True
        if self._arrastre_elemento:
            self._arrastre_elemento = None
            if self._copia_alt and self._copia_alt[0] == "elemento":
                copia = self._copia_alt[1]
                self._copia_alt = None
                if copia in self._elementos:
                    self._elementos.remove(copia)
                self.elemento_creado.emit(copy.deepcopy(copia))
            return True
        return False

    @staticmethod
    def _rect_local(r, rotacion):
        """Rectángulo sin girar, centrado en el origen, para pintar rotado."""
        if rotacion in (90, 270):
            ancho, alto = r.height(), r.width()
        else:
            ancho, alto = r.width(), r.height()
        return QRectF(-ancho / 2, -alto / 2, ancho, alto)

    def _dibujar_elementos(self, pintor):
        for indice, elemento in enumerate(self._elementos):
            tipo = elemento.get("tipo")
            color = QColor(elemento.get("color") or "#17233b")
            if tipo == "reemplazo":
                # Tapar visualmente el original mientras se edita.
                r = self.rect_pdf_a_widget(elemento["rect_original"])
                pintor.fillRect(r, QColor("white"))
            if tipo in ("texto", "reemplazo") and indice == self._indice_inline:
                pass  # lo muestra el cuadro azul de edición
            elif tipo in ("texto", "reemplazo"):
                r = self.rect_pdf_a_widget(elemento["rect"])
                fuente = QFont(elemento.get("fuente") or "Segoe UI")
                fuente.setPixelSize(max(8, int(
                    float(elemento.get("tamano") or 14) * self.escala)))
                fuente.setBold(bool(elemento.get("negrita")))
                fuente.setItalic(bool(elemento.get("cursiva")))
                fuente.setUnderline(bool(elemento.get("subrayado")))
                pintor.setFont(fuente)
                pintor.setPen(color)
                rotacion = float(elemento.get("rotacion") or 0)
                if rotacion:
                    pintor.save()
                    pintor.translate(r.center())
                    pintor.rotate(rotacion)
                    local = QRectF(-r.width() / 2, -r.height() / 2,
                                   r.width(), r.height())
                    pintor.drawText(local, Qt.TextFlag.TextWordWrap | (
                        Qt.AlignmentFlag.AlignLeft,
                        Qt.AlignmentFlag.AlignHCenter,
                        Qt.AlignmentFlag.AlignRight)[
                        int(elemento.get("alineacion") or 0)],
                                    str(elemento.get("texto") or ""))
                    pintor.restore()
                else:
                    pintor.drawText(r, Qt.TextFlag.TextWordWrap | (
                        Qt.AlignmentFlag.AlignLeft,
                        Qt.AlignmentFlag.AlignHCenter,
                        Qt.AlignmentFlag.AlignRight)[
                        int(elemento.get("alineacion") or 0)],
                                    str(elemento.get("texto") or ""))
            elif tipo == "imagen":
                r = self.rect_pdf_a_widget(elemento["rect"])
                ruta = str(elemento.get("imagen") or "")
                if ruta not in self._pixmaps_elementos:
                    self._pixmaps_elementos[ruta] = pixmap_imagen(ruta, 900)
                pixmap = self._pixmaps_elementos[ruta]
                if pixmap is not None:
                    rotacion = float(elemento.get("rotacion") or 0)
                    if rotacion:
                        pintor.save()
                        pintor.translate(r.center())
                        pintor.rotate(rotacion)
                        pintor.drawPixmap(QRectF(
                            -r.width() / 2, -r.height() / 2,
                            r.width(), r.height()).toRect(), pixmap)
                        pintor.restore()
                    else:
                        pintor.drawPixmap(r.toRect(), pixmap)
            elif tipo == "forma":
                r = self.rect_pdf_a_widget(elemento["rect"])
                pluma = QPen(color, max(1.0, float(
                    elemento.get("grosor") or 2) * self.escala))
                pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
                pintor.setPen(pluma)
                relleno = elemento.get("relleno")
                pintor.setBrush(QColor(relleno) if relleno
                                else Qt.BrushStyle.NoBrush)
                forma = elemento.get("forma")
                rotacion = float(elemento.get("rotacion") or 0)
                if forma in ("rectangulo", "elipse") and rotacion:
                    pintor.save()
                    pintor.translate(r.center())
                    pintor.rotate(rotacion)
                    local = QRectF(-r.width() / 2, -r.height() / 2,
                                   r.width(), r.height())
                    if forma == "rectangulo":
                        pintor.drawRect(local)
                    else:
                        pintor.drawEllipse(local)
                    pintor.restore()
                elif forma == "rectangulo":
                    pintor.drawRect(r)
                elif forma == "elipse":
                    pintor.drawEllipse(r)
                elif forma in ("linea", "flecha"):
                    puntos = elemento.get("puntos")
                    if puntos and len(puntos) == 2:
                        inicio = QPointF(*self.pdf_a_widget(*puntos[0]))
                        fin = QPointF(*self.pdf_a_widget(*puntos[1]))
                    else:
                        inicio, fin = r.topLeft(), r.bottomRight()
                    pintor.drawLine(inicio, fin)
                    if forma == "flecha":
                        import math
                        angulo = math.atan2(fin.y() - inicio.y(),
                                            fin.x() - inicio.x())
                        for desvio in (2.65, -2.65):
                            pintor.drawLine(fin, fin + QPointF(
                                14 * math.cos(angulo + desvio),
                                14 * math.sin(angulo + desvio)))
                pintor.setBrush(Qt.BrushStyle.NoBrush)
            elif tipo == "resaltado":
                rotacion = float(elemento.get("rotacion") or 0)
                rect_base = self._rect_elemento(elemento)
                pintor.save()
                if rotacion and rect_base:
                    centro_w = self.rect_pdf_a_widget(rect_base).center()
                    pintor.translate(centro_w)
                    pintor.rotate(rotacion)
                    pintor.translate(-centro_w)
                color_res = QColor(elemento.get("color") or "#fde047")
                color_res.setAlpha(110)
                pintor.setPen(Qt.PenStyle.NoPen)
                pintor.setBrush(color_res)
                for rect_linea in elemento.get("rects") or [rect_base]:
                    if rect_linea:
                        pintor.drawRect(self.rect_pdf_a_widget(rect_linea))
                pintor.restore()
                pintor.setBrush(Qt.BrushStyle.NoBrush)
            elif tipo == "dibujo":
                pluma = QPen(color, max(1.0, float(
                    elemento.get("grosor") or 2) * self.escala))
                pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
                pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                pintor.setPen(pluma)
                for trazo in elemento.get("trazos", []):
                    puntos = [QPointF(*self.pdf_a_widget(x, y)) for x, y in trazo]
                    for a, b in zip(puntos, puntos[1:]):
                        pintor.drawLine(a, b)
            if indice == self._elemento_elegido:
                rect = self._rect_elemento(elemento)
                if rect:
                    rotacion = 0 if tipo == "dibujo" \
                        else float(elemento.get("rotacion") or 0)
                    esquinas, _c = self._esquinas_widget(rect, rotacion)
                    pintor.setPen(QPen(QColor("#0f766e"), 2, Qt.PenStyle.DashLine))
                    pintor.setBrush(Qt.BrushStyle.NoBrush)
                    for a, b in zip(esquinas, esquinas[1:] + esquinas[:1]):
                        pintor.drawLine(a, b)
                    esquina = QRectF(esquinas[2].x() - 8, esquinas[2].y() - 8,
                                     16, 16)
                    pintor.fillRect(esquina, QColor("#0f766e"))
                    self._dibujar_asa_giro(pintor, rect, rotacion, "#0f766e")
        # Trazo/forma en curso
        if self._trazo_actual:
            pintor.setPen(QPen(QColor("#17233b"), 2.5,
                               Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            puntos = [QPointF(*self.pdf_a_widget(x, y))
                      for x, y in self._trazo_actual]
            for a, b in zip(puntos, puntos[1:]):
                pintor.drawLine(a, b)
        if self._forma_inicio is not None and self._forma_actual is not None:
            x0, y0 = self._forma_inicio
            x1, y1 = self._forma_actual
            r = self.rect_pdf_a_widget(
                (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
            pintor.setPen(QPen(QColor("#c2410c"), 2, Qt.PenStyle.DashLine))
            pintor.drawRect(r)
        if self._resaltado_inicio is not None and \
                self._resaltado_actual is not None:
            x0, y0 = self._resaltado_inicio
            x1, y1 = self._resaltado_actual
            arrastre = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            pintor.setPen(Qt.PenStyle.NoPen)
            pintor.setBrush(QColor(253, 224, 71, 110))
            for rect_linea in self._rects_resaltado(arrastre):
                pintor.drawRect(self.rect_pdf_a_widget(rect_linea))
            pintor.setBrush(Qt.BrushStyle.NoBrush)

    # --- recorte con asas ----------------------------------------------------
    def _asas_recorte(self):
        """Asas en coordenadas widget: esquinas y centros de borde."""
        r = self.rect_pagina_widget()
        x0 = r.x() + r.width() * self._recorte["izquierda"]
        x1 = r.right() - r.width() * self._recorte["derecha"]
        y0 = r.y() + r.height() * self._recorte["arriba"]
        y1 = r.bottom() - r.height() * self._recorte["abajo"]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return {
            "arriba-izquierda": (x0, y0), "arriba": (cx, y0),
            "arriba-derecha": (x1, y0), "izquierda": (x0, cy),
            "derecha": (x1, cy), "abajo-izquierda": (x0, y1),
            "abajo": (cx, y1), "abajo-derecha": (x1, y1),
        }

    def _mover_asa_recorte(self, asa, pos):
        r = self.rect_pagina_widget()
        fx = min(max((pos.x() - r.x()) / r.width(), 0.0), 1.0)
        fy = min(max((pos.y() - r.y()) / r.height(), 0.0), 1.0)
        nuevo = dict(self._recorte)
        # Dejar siempre al menos 10% útil en cada eje.
        if "izquierda" in asa:
            nuevo["izquierda"] = min(fx, 0.9 - nuevo["derecha"])
        if "derecha" in asa:
            nuevo["derecha"] = min(1 - fx, 0.9 - nuevo["izquierda"])
        if asa.startswith("arriba"):
            nuevo["arriba"] = min(fy, 0.9 - nuevo["abajo"])
        if asa.startswith("abajo"):
            nuevo["abajo"] = min(1 - fy, 0.9 - nuevo["arriba"])
        self.set_recorte(nuevo)
        self.recorte_cambiado.emit(self.recorte)

    def contextMenuEvent(self, evento):
        """Clic derecho: selecciona primero y pide el menú al panel."""
        if self._pixmap is None:
            return super().contextMenuEvent(evento)
        pos = evento.pos()
        indice = self._elemento_en(pos)
        if indice is not None:
            self._elemento_elegido = indice
            self.elemento_seleccionado.emit(indice)
            self.update()
            self.menu_elemento.emit(indice, evento.globalPos())
            evento.accept()
            return
        indice_firma = self._firma_en(pos)
        if indice_firma is not None:
            self._firma_elegida = indice_firma
            self.firma_seleccionada.emit(indice_firma)
            self.update()
            self.menu_firma.emit(indice_firma, evento.globalPos())
            evento.accept()
            return
        super().contextMenuEvent(evento)

    def mousePressEvent(self, evento):
        self.setFocus()
        if self._pixmap is None:
            return super().mousePressEvent(evento)
        pos = evento.position()
        if evento.button() == Qt.MouseButton.MiddleButton:
            self._paneando = pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            evento.accept()
            return
        if evento.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(evento)
        for eje, (track, thumb) in self._barras_scroll().items():
            if thumb.contains(pos) or track.contains(pos):
                # Directo 1:1 (v1.1): se recuerda DÓNDE se agarró el
                # thumb y ese punto sigue al cursor sin salto ni
                # animación que lo persiga; suave = suave, rápido =
                # rápido, pegado a la mano como en Word. La suavidad
                # animada queda solo para la rueda.
                self._timer_scroll.stop()
                if thumb.contains(pos):
                    agarre = (pos.y() - thumb.y() if eje == "vertical"
                              else pos.x() - thumb.x())
                else:
                    agarre = (thumb.height() if eje == "vertical"
                              else thumb.width()) / 2
                    self._mover_scroll_a(eje, pos, agarre)
                self._arrastre_scroll = (eje, agarre)
                evento.accept()
                return
        if self.flujo_activo and not self.rect_pagina_widget().contains(pos):
            # Clic en otra hoja visible: pasa a ser la actual (el panel
            # sincroniza elementos/firmas de esa página por la señal).
            for indice in self._hojas_visibles():
                if indice != self._flujo["actual"] and \
                        self._rect_hoja(indice).contains(pos):
                    self._cambiar_actual_flujo(indice)
                    evento.accept()
                    return
        if self._firma_elegida is not None and \
                0 <= self._firma_elegida < len(self._firmas):
            firma = self._firmas[self._firma_elegida]
            if self._iniciar_giro(
                    "firma", self._firma_elegida, firma["rect"],
                    float(firma.get("rotacion") or 0), pos):
                evento.accept()
                return
        if self._press_editor(pos, evento.modifiers()):
            evento.accept()
            return
        if self._modo == "recorte":
            for asa, (x, y) in self._asas_recorte().items():
                if QRectF(x - 13, y - 13, 26, 26).contains(pos):
                    self._arrastre_recorte = asa
                    evento.accept()
                    return
        if self._modo == "redaccion":
            rect = self.rect_pagina_widget()
            if rect.contains(pos):
                self._dibujo_inicio = self.widget_a_pdf(pos.x(), pos.y())
                self._dibujo_actual = self._dibujo_inicio
                evento.accept()
                return
        indice_firma = self._firma_en(pos)
        if indice_firma is not None:
            if evento.modifiers() & Qt.KeyboardModifier.AltModifier:
                copia = copy.deepcopy(self._firmas[indice_firma])
                self._firmas.append(copia)
                indice_firma = len(self._firmas) - 1
                self._copia_alt = ("firma", copia)
            rect = self._firmas[indice_firma]["rect"]
            esquinas, _c = self._esquinas_widget(
                rect, float(self._firmas[indice_firma].get("rotacion") or 0))
            esquina = QRectF(esquinas[2].x() - 13, esquinas[2].y() - 13,
                             26, 26)
            self._firma_elegida = indice_firma
            if self._copia_alt is None:
                self.firma_seleccionada.emit(indice_firma)
            x_pdf, y_pdf = self.widget_a_pdf(pos.x(), pos.y())
            self._arrastre_notificado = False
            self._arrastre = {
                "modo": "tamano" if esquina.contains(pos) else "mover",
                "indice": indice_firma, "x0": x_pdf, "y0": y_pdf,
                "rect0": tuple(rect)}
            if self._arrastre["modo"] == "mover":
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            self.update()
            evento.accept()
            return
        # Clic en zona vacía: deselecciona la firma (seleccionar no
        # debe bloquear añadir otra) y arrastra el flujo/zoom.
        if self._firma_elegida is not None:
            self._firma_elegida = None
            self.firma_seleccionada.emit(None)
            self.update()
        if self._factor_zoom > 1.001 or self.flujo_activo:
            self._paneando = pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            evento.accept()
            return
        super().mousePressEvent(evento)

    def _redimensionar_firma_girada(self, indice, x_pdf, y_pdf, rect0):
        firma = self._firmas[indice]
        x0, y0, x1_ant, y1_ant = rect0
        rotacion = float(firma.get("rotacion") or 0)
        rad = math.radians(rotacion)
        ux, uy = (math.cos(rad), math.sin(rad)), (-math.sin(rad), math.cos(rad))
        centro0 = ((x0 + x1_ant) / 2, (y0 + y1_ant) / 2)
        fijo = (centro0[0] + (x0 - centro0[0]) * ux[0]
                + (y0 - centro0[1]) * uy[0],
                centro0[1] + (x0 - centro0[0]) * ux[1]
                + (y0 - centro0[1]) * uy[1])
        vx, vy = x_pdf - fijo[0], y_pdf - fijo[1]
        ancho = max(vx * ux[0] + vy * ux[1], 20.0)
        proporcion = (y1_ant - y0) / (x1_ant - x0) if x1_ant > x0 else 0.5
        alto = ancho * proporcion
        centro = (fijo[0] + (ancho / 2) * ux[0] + (alto / 2) * uy[0],
                  fijo[1] + (ancho / 2) * ux[1] + (alto / 2) * uy[1])
        nuevo = (centro[0] - ancho / 2, centro[1] - alto / 2,
                 centro[0] + ancho / 2, centro[1] + alto / 2)
        firma["rect"] = nuevo
        self.firma_cambiada.emit(indice, nuevo)
        self.update()

    def _mover_scroll_a(self, eje, pos, agarre=None):
        """La barra sigue al cursor en el mismo evento, sin easing."""
        barras = self._barras_scroll()
        if eje not in barras:
            return
        track, thumb = barras[eje]
        min_x, max_x, min_y, max_y = self._rango_desplazamiento()
        nuevo = QPointF(self._desplazamiento)
        if eje == "vertical":
            if agarre is None:
                agarre = thumb.height() / 2
            avance = (pos.y() - track.y() - agarre) / max(
                track.height() - thumb.height(), 1)
            avance = min(max(avance, 0.0), 1.0)
            nuevo.setY(max_y - avance * (max_y - min_y))
        else:
            if agarre is None:
                agarre = thumb.width() / 2
            avance = (pos.x() - track.x() - agarre) / max(
                track.width() - thumb.width(), 1)
            avance = min(max(avance, 0.0), 1.0)
            nuevo.setX(max_x - avance * (max_x - min_x))
        self._fijar_desplazamiento(nuevo)
        self.mostrar_indicador_pagina()

    def mouseMoveEvent(self, evento):
        pos = evento.position()
        if self._giro is not None:
            self._mover_giro(pos, evento.modifiers())
            evento.accept()
            return
        if self._arrastre_scroll is not None:
            eje, agarre = self._arrastre_scroll
            self._mover_scroll_a(eje, pos, agarre)
            evento.accept()
            return
        if self._paneando is not None:
            self._timer_scroll.stop()
            delta = pos - self._paneando
            self._paneando = pos
            if self.flujo_activo:
                self._desplazamiento.setX(
                    self._desplazamiento.x() + delta.x())
                self._doc_y -= delta.y()
                self._limitar_paneo()
                self._doc_y_destino = self._doc_y
                self._destino_desplazamiento.setX(
                    self._desplazamiento.x())
                self._sincronizar_desplazamiento()
                self._revisar_pagina_actual()
                self._precargar_vecinas()
            else:
                self._desplazamiento += delta
                self._limitar_paneo()
                self._destino_desplazamiento = QPointF(self._desplazamiento)
            self._reposicionar_inline()
            self.update()
            evento.accept()
            return
        if self._move_editor(pos, evento.modifiers()):
            evento.accept()
            return
        if self._arrastre_recorte:
            self._mover_asa_recorte(self._arrastre_recorte, pos)
            evento.accept()
            return
        if self._dibujo_inicio is not None:
            x, y = self.widget_a_pdf(pos.x(), pos.y())
            self._dibujo_actual = (
                min(max(x, 0), self._ancho_pts), min(max(y, 0), self._alto_pts)
            )
            self.update()
            evento.accept()
            return
        if self._arrastre:
            x_pdf, y_pdf = self.widget_a_pdf(pos.x(), pos.y())
            arrastre = self._arrastre
            indice = arrastre["indice"]
            if not self._arrastre_notificado and self._copia_alt is None:
                self._arrastre_notificado = True
                self.arrastre_iniciado.emit()
            if arrastre["modo"] == "mover":
                dx, dy = x_pdf - arrastre["x0"], y_pdf - arrastre["y0"]
                if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    if abs(dx) >= abs(dy):
                        dy = 0.0
                    else:
                        dx = 0.0
                rect0 = arrastre["rect0"]
                self.mover_firma_a(rect0[0] + dx, rect0[1] + dy, indice)
            elif 0 <= indice < len(self._firmas):
                self._redimensionar_firma_girada(
                    indice, x_pdf, y_pdf, arrastre["rect0"])
            evento.accept()
            return
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento):
        if self._giro is not None:
            self._giro = None
            self.unsetCursor()
            self.update()
            evento.accept()
            return
        if self._arrastre_scroll is not None:
            self._arrastre_scroll = None
            self.arrastre_scroll_terminado.emit()
            evento.accept()
            return
        if self._paneando is not None:
            self._paneando = None
            self.unsetCursor()
            evento.accept()
            return
        if self._release_editor():
            evento.accept()
            return
        if self._dibujo_inicio is not None and self._dibujo_actual is not None:
            x0, y0 = self._dibujo_inicio
            x1, y1 = self._dibujo_actual
            rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            self._dibujo_inicio = None
            self._dibujo_actual = None
            self.update()
            # Ignorar clics sin arrastre (menos de ~4 mm).
            if rect[2] - rect[0] >= 12 and rect[3] - rect[1] >= 8:
                self.rectangulo_dibujado.emit(rect)
            evento.accept()
            return
        if self._copia_alt and self._copia_alt[0] == "firma":
            copia = self._copia_alt[1]
            self._copia_alt = None
            if copia in self._firmas:
                self._firmas.remove(copia)
            self.firma_duplicada.emit(
                tuple(copia["rect"]), float(copia.get("rotacion") or 0))
        self._arrastre = None
        self._arrastre_recorte = None
        if self._modo != "redaccion":
            self.unsetCursor()
        super().mouseReleaseEvent(evento)

    # --- dibujo --------------------------------------------------------------
    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pintor.fillRect(self.rect(), QColor(tokens(self._tema)["lienzo"]))

        if self._pixmap is None:
            # Hoja en blanco dibujada (sin emoji) sobre el fondo neutro.
            ancho_hoja = min(210, self.width() * 0.42)
            alto_hoja = ancho_hoja * 1.29
            hoja = QRectF(
                (self.width() - ancho_hoja) / 2,
                max(24, self.height() / 2 - alto_hoja / 2 - 34),
                ancho_hoja, alto_hoja,
            )
            pintor.fillRect(hoja.translated(4, 5), QColor(15, 23, 42, 70))
            pintor.fillRect(hoja, QColor("white"))
            pintor.setPen(QPen(QColor(tokens(self._tema)["borde"]), 1.5))
            pintor.drawRect(hoja)
            pintor.setPen(QPen(QColor("#c3cedd"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(5):
                y = hoja.y() + 34 + i * 26
                if y < hoja.bottom() - 18:
                    pintor.drawLine(
                        QPointF(hoja.x() + 24, y),
                        QPointF(hoja.right() - 24 - (36 if i == 4 else 0), y),
                    )
            pintor.setPen(QColor(tokens(self._tema)["texto_suave"]))
            fuente = QFont()
            fuente.setPixelSize(16)
            fuente.setBold(True)
            pintor.setFont(fuente)
            pintor.drawText(
                QRectF(30, hoja.bottom() + 18, self.width() - 60, 80),
                Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
                self._mensaje,
            )
            return

        rect = self.rect_pagina_widget()
        if self.flujo_activo:
            # Hojas apiladas con separación y sombra: se ve salir una
            # y entrar la siguiente, sin salto entre páginas.
            for indice in self._hojas_visibles():
                r_hoja = self._rect_hoja(indice)
                pintor.fillRect(r_hoja.translated(4, 5),
                                QColor(30, 41, 59, 70))
                # Hoja SIEMPRE blanca con sombra, también mientras su
                # render llega de la precarga: nunca un hueco negro.
                pintor.fillRect(r_hoja, QColor("white"))
                pixmap_hoja = self._pixmap_hoja(indice)
                if pixmap_hoja is not None:
                    pintor.drawPixmap(r_hoja.toRect(), pixmap_hoja)
                else:
                    pintor.setPen(QPen(QColor("#d7dee9"), 3,
                                       Qt.PenStyle.SolidLine,
                                       Qt.PenCapStyle.RoundCap))
                    for i in range(6):
                        y = r_hoja.y() + 44 + i * 30
                        if y < r_hoja.bottom() - 30:
                            pintor.drawLine(
                                QPointF(r_hoja.x() + 36, y),
                                QPointF(r_hoja.right() - 36
                                        - (70 if i == 5 else 0), y))
                pintor.setPen(QPen(QColor(tokens(self._tema)["borde"]), 1))
                pintor.drawRect(r_hoja)
        else:
            sombra = rect.translated(4, 5)
            pintor.fillRect(sombra, QColor(30, 41, 59, 70))
            pintor.fillRect(rect, QColor("white"))
            pintor.drawPixmap(rect.toRect(), self._pixmap)
            pintor.setPen(QPen(QColor(tokens(self._tema)["borde"]), 1))
            pintor.drawRect(rect)

        for overlay in self._overlays:
            tipo = overlay.get("tipo")
            if tipo == "rect":
                r = self.rect_pdf_a_widget(overlay["rect"])
                pintor.fillRect(r, overlay.get("relleno", QColor(0, 0, 0)))
                if overlay.get("borde"):
                    pintor.setPen(QPen(overlay["borde"], 2))
                    pintor.drawRect(r)
            elif tipo == "margenes":
                self._dibujar_margenes(pintor, rect, overlay)
            elif tipo == "marca":
                self._dibujar_marca(pintor, rect, overlay)
            elif tipo == "numero":
                self._dibujar_numero(pintor, rect, overlay)

        self._dibujar_elementos(pintor)
        if self._modo == "recorte":
            self._dibujar_margenes(pintor, rect, self._recorte)
            for x, y in self._asas_recorte().values():
                asa = QRectF(x - 9, y - 9, 18, 18)
                pintor.fillRect(asa, QColor("#c2410c"))
                pintor.setPen(QPen(QColor("white"), 2))
                pintor.drawRect(asa)
        if self._dibujo_inicio is not None and self._dibujo_actual is not None:
            x0, y0 = self._dibujo_inicio
            x1, y1 = self._dibujo_actual
            r = self.rect_pdf_a_widget(
                (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            )
            pintor.fillRect(r, QColor(0, 0, 0, 190))
            pintor.setPen(QPen(QColor("#c2410c"), 2, Qt.PenStyle.DashLine))
            pintor.drawRect(r)

        if self._firmas:
            for indice, firma in enumerate(self._firmas):
                pixmap_firma = firma.get("pixmap") or self._firma_pixmap
                if pixmap_firma is None:
                    continue
                r = self.rect_pdf_a_widget(firma["rect"])
                rotacion = float(firma.get("rotacion") or 0)
                if rotacion:
                    pintor.save()
                    pintor.translate(r.center())
                    pintor.rotate(rotacion)
                    pintor.drawPixmap(QRectF(
                        -r.width() / 2, -r.height() / 2,
                        r.width(), r.height()).toRect(), pixmap_firma)
                    pintor.restore()
                else:
                    pintor.drawPixmap(r.toRect(), pixmap_firma)
                elegida = indice == self._firma_elegida
                esquinas, _c = self._esquinas_widget(firma["rect"], rotacion)
                pluma = QPen(QColor("#ea580c"), 2.5 if elegida else 1.5,
                             Qt.PenStyle.DashLine)
                pintor.setPen(pluma)
                pintor.setBrush(Qt.BrushStyle.NoBrush)
                for a, b in zip(esquinas, esquinas[1:] + esquinas[:1]):
                    pintor.drawLine(a, b)
                if elegida:
                    esquina = QRectF(esquinas[2].x() - 8, esquinas[2].y() - 8,
                                     16, 16)
                    pintor.fillRect(esquina, QColor("#ea580c"))
                    pintor.setPen(QPen(QColor("white"), 2))
                    pintor.drawLine(
                        esquina.bottomLeft() + QPointF(3, -3),
                        esquina.topRight() + QPointF(-3, 3),
                    )
                    self._dibujar_asa_giro(
                        pintor, firma["rect"], rotacion, "#ea580c")
        self._dibujar_barras_scroll(pintor)
        self._dibujar_indicador_pagina(pintor)

    def _dibujar_margenes(self, pintor, rect, overlay):
        sombreado = QColor(234, 88, 12, 110)
        izq = rect.width() * overlay.get("izquierda", 0)
        der = rect.width() * overlay.get("derecha", 0)
        arr = rect.height() * overlay.get("arriba", 0)
        aba = rect.height() * overlay.get("abajo", 0)
        pintor.fillRect(QRectF(rect.x(), rect.y(), izq, rect.height()), sombreado)
        pintor.fillRect(
            QRectF(rect.right() - der, rect.y(), der, rect.height()), sombreado
        )
        pintor.fillRect(QRectF(rect.x(), rect.y(), rect.width(), arr), sombreado)
        pintor.fillRect(
            QRectF(rect.x(), rect.bottom() - aba, rect.width(), aba), sombreado
        )
        util = QRectF(
            rect.x() + izq, rect.y() + arr,
            rect.width() - izq - der, rect.height() - arr - aba,
        )
        pintor.setPen(QPen(QColor("#ea580c"), 2, Qt.PenStyle.DashLine))
        pintor.drawRect(util)

    def _dibujar_marca(self, pintor, rect, overlay):
        texto = overlay.get("texto", "")
        if not texto:
            return
        tamano = max(14.0, 42 * self.escala)
        # Encoger si el texto es más ancho que la página (como el núcleo).
        fuente = QFont()
        fuente.setPixelSize(int(tamano))
        fuente.setBold(True)
        pintor.setFont(fuente)
        ancho = pintor.fontMetrics().horizontalAdvance(texto)
        if ancho > rect.width() * 1.2:
            tamano = max(10.0, tamano * rect.width() * 1.2 / ancho)
            fuente.setPixelSize(int(tamano))
            pintor.setFont(fuente)
        pintor.save()
        pintor.translate(rect.center())
        pintor.rotate(-45)
        color = QColor(140, 140, 140, int(255 * overlay.get("opacidad", 0.18)))
        pintor.setPen(color)
        pintor.drawText(
            QRectF(-rect.width(), -tamano, rect.width() * 2, tamano * 2),
            Qt.AlignmentFlag.AlignCenter, texto,
        )
        pintor.restore()

    def _dibujar_numero(self, pintor, rect, overlay):
        fuente = QFont()
        fuente.setPixelSize(max(10, int(10 * self.escala)))
        pintor.setFont(fuente)
        pintor.setPen(QColor(64, 64, 64))
        pintor.drawText(
            QRectF(rect.x(), rect.bottom() - 24 * self.escala - 4, rect.width(), 22),
            Qt.AlignmentFlag.AlignHCenter, overlay.get("texto", ""),
        )


class TiraMiniaturas(QListWidget):
    """Cuadrícula de miniaturas con etiqueta; opcionalmente arrastrable.

    Arrastre para reordenar propio (v0.9), no el InternalMove de Qt:
    al arrastrar una tarjeta las demás se apartan en vivo (el bloque
    elegido se mueve de verdad en la lista y la cuadrícula refluye,
    efecto imán), los números se renumeran al momento y al soltar se
    emite la permutación de filas. Arrastrar desde espacio vacío
    sigue siendo selección de rango (lo maneja Qt), y Ctrl/Shift+clic
    no se tocan. Los iconos subir/bajar de cada panel quedan como
    alternativa de un solo puntero (WCAG 2.5.7).
    """

    orden_cambiado = Signal(list)  # permutación: filas viejas en orden nuevo
    zoom_cambiado = Signal(float)  # factor de tamaño de miniatura

    _ROL_CARGADOR = Qt.ItemDataRole.UserRole + 3
    _ROL_FILA_ORIGINAL = Qt.ItemDataRole.UserRole + 4
    _ROL_PIXMAP = Qt.ItemDataRole.UserRole + 5  # origen nítido p/ zoom

    def __init__(self, arrastrable=False, vertical=False, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        if vertical:
            self.setIconSize(QSize(84, 106))
            self.setGridSize(QSize(116, 140))
            self.setFlow(QListWidget.Flow.TopToBottom)
            self.setWrapping(False)
            self.setMinimumWidth(128)
            self.setMaximumWidth(150)
        else:
            self.setIconSize(QSize(118, 150))
            self.setGridSize(QSize(138, 184))
            self.setFlow(QListWidget.Flow.LeftToRight)
            self.setWrapping(True)
            self.setMinimumHeight(220)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        # Barra discreta pegada al borde derecho (v1.1): la vertical
        # solo cuando hace falta y nada de barra horizontal en medio
        # de la cuadrícula, que envuelve las tarjetas por filas.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff if not vertical
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setWordWrap(True)
        self._vertical = vertical
        self._pad_lateral = 6
        self._tema_tira = "claro"
        self._reordenable = False
        self._arrastre_bloque = True
        self._marca_toggle = False  # Dividir: clic marca/desmarca
        self._ancla_marca = None
        # Zoom de miniaturas (v1.0), recordado entre sesiones.
        self._zoom = 1.0
        if not vertical:
            try:
                guardado = float(QSettings(
                    "PDF Privado", "PDF Privado").value(
                        "zoom_cuadricula", 1.0))
            except (TypeError, ValueError):
                guardado = 1.0
            self._zoom = min(max(guardado, 0.6), 1.8)
            self._aplicar_zoom()
        self._formato_numero = None  # (posición 1..N, datos) -> etiqueta
        self._arrastre_tira = None
        self._marco_tira = None  # marco de selección propio (v1.1)
        self._timer_carga = QTimer(self)
        self._timer_carga.setSingleShot(True)
        self._timer_carga.setInterval(30)
        self._timer_carga.timeout.connect(self._cargar_visibles)
        self.verticalScrollBar().valueChanged.connect(
            lambda _v: self._programar_carga())
        self.horizontalScrollBar().valueChanged.connect(
            lambda _v: self._programar_carga())
        self.aplicar_tema("claro")
        # Sin InternalMove: el reordenamiento es propio (ver docstring)
        # y así arrastrar desde vacío selecciona rango sin pelear.
        self.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
        if arrastrable:
            self.set_reordenable(True)

    # --- zoom de miniaturas + márgenes simétricos (v1.0) ---------------------
    def _aplicar_zoom(self):
        # Como el explorador de archivos: cambia el tamaño de la
        # miniatura y todo se reacomoda; el icono se redibuja desde
        # el origen a ese tamaño, nítido también al máximo (antes se
        # escalaba un lienzo de 118 px y al 180 % se veía borroso).
        factor = self._zoom
        self.setIconSize(QSize(round(118 * factor), round(150 * factor)))
        self.setGridSize(QSize(round(138 * factor), round(184 * factor)))
        for i in range(self.count()):
            item = self.item(i)
            origen = item.data(self._ROL_PIXMAP)
            if origen is not None:
                self._poner_icono(item, origen)
            elif item.data(self._ROL_CARGADOR) is not None:
                item.setIcon(self._icono_placeholder())
        self._centrar_margenes()
        self._programar_carga()

    @property
    def zoom(self):
        return self._zoom

    def set_zoom(self, factor, guardar=True):
        factor = min(max(float(factor), 0.6), 1.8)
        if abs(factor - self._zoom) < 0.001:
            return
        self._zoom = factor
        self._aplicar_zoom()
        if guardar:
            QSettings("PDF Privado", "PDF Privado").setValue(
                "zoom_cuadricula", factor)
        self.zoom_cambiado.emit(factor)

    def _centrar_margenes(self):
        """Margen izquierdo = derecho: la cuadrícula deja de verse
        inclinada a la izquierda y el espacio lateral sirve para
        empezar el marco de selección desde cualquier lado.

        Se logra con padding lateral simétrico: el sobrante tras
        llenar las columnas se reparte a ambos lados.
        (setViewportMargins no desplaza los ítems en IconMode.)
        """
        if getattr(self, "_vertical", True) or \
                getattr(self, "_centrando_margenes", False):
            return
        # Columnas que de verdad caben (Qt reserva ~20 px para la
        # barra de scroll al envolver) y sobrante repartido a ambos
        # lados: margen izquierdo ≈ derecho, sin inclinación.
        celda = self.gridSize().width()
        if self.width() <= 0 or celda <= 0:
            return
        columnas = max(1, (self.width() - 32) // celda)
        pad = max((self.width() - 20 - columnas * celda) // 2 - 4, 6)
        if pad == getattr(self, "_pad_lateral", 6):
            return
        self._pad_lateral = pad
        self._centrando_margenes = True
        try:
            self.aplicar_tema(self._tema_tira)
        finally:
            self._centrando_margenes = False

    def wheelEvent(self, evento):
        if not self._vertical and evento.modifiers() & \
                Qt.KeyboardModifier.ControlModifier:
            pasos = evento.angleDelta().y() / 120
            if pasos:
                self.set_zoom(self._zoom * (1.12 ** pasos))
            evento.accept()
            return
        super().wheelEvent(evento)

    def set_reordenable(self, activo, formato_numero=None, bloque=True,
                        marca_toggle=False):
        """Activa el arrastre para reordenar en esta tira.

        formato_numero(posición, datos) devuelve la etiqueta con UN
        solo número, el de la posición actual; se reaplica en vivo
        mientras se arrastra y tras cada reordenamiento. Con
        bloque=True arrastrar una de varias elegidas mueve el bloque
        (archivos); con bloque=False mueve solo la agarrada y la
        selección se conserva (Dividir: elegir = extraer, no mover
        juntas; si no, con todo elegido no se podría reordenar).
        """
        self._reordenable = bool(activo)
        self._arrastre_bloque = bloque
        self._marca_toggle = bool(marca_toggle)
        self._formato_numero = formato_numero if activo else None
        self._arrastre_tira = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if activo
                       else Qt.CursorShape.ArrowCursor)

    @property
    def reordenable(self):
        return self._reordenable

    def renumerar(self):
        if self._formato_numero is None:
            return
        for i in range(self.count()):
            item = self.item(i)
            item.setText(self._formato_numero(
                i + 1, item.data(Qt.ItemDataRole.UserRole)))

    def aplicar_tema(self, nombre_tema):
        self._tema_tira = nombre_tema
        t = tokens(nombre_tema)
        pad = getattr(self, "_pad_lateral", 6)
        self.setStyleSheet(
            f"QListWidget {{ background: {t['lienzo']}; color: {t['texto']};"
            f" border: 1.5px solid {t['borde']}; border-radius: 12px;"
            f" padding: 6px {pad}px; }}"
            "QListWidget::item { background: transparent; }"
            f"QListWidget::item:selected {{ background: {t['seleccion']}; }}"
        )

    def agregar(self, pixmap, etiqueta, datos=None, resaltada=False):
        from PySide6.QtGui import QIcon

        item = QListWidgetItem()
        if pixmap is not None:
            # Marco con borde: una página blanca sobre fondo blanco no se ve.
            self._poner_icono(item, pixmap)
        item.setText(etiqueta)
        item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
        item.setData(Qt.ItemDataRole.UserRole, datos)
        if resaltada:
            item.setBackground(QColor("#93c5fd"))
        self.addItem(item)
        return item

    def datos_en_orden(self):
        return [
            self.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.count())
        ]

    # Carga perezosa: sin tope de páginas; cada miniatura se renderiza
    # solo cuando entra en la zona visible del riel/cuadrícula. El
    # cargador vive en el item (no por fila): reordenar arrastrando
    # cambia las filas y el cargador debe viajar con su miniatura.
    def clear(self):
        super().clear()

    def _icono_placeholder(self):
        ancho = max(self.iconSize().width(), 40)
        alto = max(self.iconSize().height(), 50)
        pixmap = QPixmap(ancho, alto)
        pixmap.fill(QColor("#e2e8f0"))
        pintor = QPainter(pixmap)
        pintor.setPen(QPen(QColor("#94a3b8"), 1))
        pintor.drawRect(round(ancho * .12), round(alto * .05),
                        round(ancho * .76), round(alto * .89))
        pintor.setPen(QPen(QColor("#c3cedd"), 3, Qt.PenStyle.SolidLine,
                           Qt.PenCapStyle.RoundCap))
        for i in range(4):
            y = alto * (.25 + i * .16)
            pintor.drawLine(QPointF(ancho * .25, y),
                            QPointF(ancho * .75, y))
        pintor.end()
        return QIcon(pixmap)

    def agregar_perezosa(self, etiqueta, datos, cargador, resaltada=False):
        item = QListWidgetItem()
        item.setIcon(self._icono_placeholder())
        item.setText(etiqueta)
        item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
        item.setData(Qt.ItemDataRole.UserRole, datos)
        if resaltada:
            item.setBackground(QColor("#93c5fd"))
        item.setData(self._ROL_CARGADOR, cargador)
        self.addItem(item)
        self._programar_carga()
        return item

    def _hay_pendientes(self):
        return any(self.item(i).data(self._ROL_CARGADOR) is not None
                   for i in range(self.count()))

    def _programar_carga(self):
        timer = getattr(self, "_timer_carga", None)
        if timer is not None and not timer.isActive():
            timer.start()

    def _cargar_visibles(self):
        zona = self.viewport().rect().adjusted(-60, -160, 60, 160)
        cargadas = 0
        for fila in range(self.count()):
            if cargadas >= 24:
                break
            item = self.item(fila)
            cargador = item.data(self._ROL_CARGADOR)
            if cargador is None:
                continue
            if self.visualItemRect(item).intersects(zona):
                item.setData(self._ROL_CARGADOR, None)
                try:
                    pixmap = cargador()
                except Exception:
                    pixmap = None
                if pixmap is not None:
                    self._poner_icono(item, pixmap)
                cargadas += 1
        if cargadas and self._hay_pendientes():
            self._programar_carga()

    def _poner_icono(self, item, pixmap):
        # El origen se guarda en el item: al cambiar el zoom el icono
        # se redibuja a ese tamaño desde la imagen nítida.
        item.setData(self._ROL_PIXMAP, pixmap)
        ancho = max(self.iconSize().width(), 40)
        alto = max(self.iconSize().height(), 50)
        escalado = pixmap.scaled(
            ancho - 4, alto - 4, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        lienzo = QPixmap(ancho, alto)
        lienzo.fill(QColor("#e2e8f0"))
        pintor = QPainter(lienzo)
        x = (ancho - escalado.width()) // 2
        y = (alto - escalado.height()) // 2
        pintor.fillRect(x + 2, y + 3, escalado.width(), escalado.height(),
                        QColor(30, 41, 59, 80))
        pintor.drawPixmap(x, y, escalado)
        pintor.setPen(QPen(QColor("#94a3b8"), 1))
        pintor.drawRect(x, y, escalado.width() - 1, escalado.height() - 1)
        pintor.end()
        item.setIcon(QIcon(lienzo))

    # --- arrastre para reordenar (v0.9) --------------------------------------
    def _insercion_en(self, pos):
        """Índice de inserción 0..N según el centro de cada tarjeta."""
        for i in range(self.count()):
            rect = self.visualItemRect(self.item(i))
            if pos.y() < rect.top():
                return i
            if pos.y() <= rect.bottom() and pos.x() < rect.center().x():
                return i
        return self.count()

    def _mover_bloque_en_vivo(self, insercion):
        """Mueve el bloque elegido al hueco indicado; las demás se
        apartan porque la cuadrícula refluye. True si cambió algo."""
        arrastre = self._arrastre_tira
        if self._arrastre_bloque:
            filas = sorted({self.row(i) for i in self.selectedItems()})
        else:
            filas = [self.row(arrastre["item"])]
        if not filas:
            return False
        antes = sum(1 for f in filas if f < insercion)
        destino = insercion - antes
        if destino == filas[0] and filas == list(
                range(filas[0], filas[0] + len(filas))):
            return False
        items = [self.item(f) for f in filas]
        elegidos = {id(i) for i in items if i.isSelected()}
        for item in items:
            self.takeItem(self.row(item))
        for desplazamiento, item in enumerate(items):
            self.insertItem(destino + desplazamiento, item)
            # takeItem quita la selección: se restaura tal cual estaba
            # (en Dividir la hoja movida sigue elegida para extraer).
            item.setSelected(id(item) in elegidos)
        self.setCurrentRow(
            destino, QItemSelectionModel.SelectionFlag.NoUpdate)
        arrastre["movido"] = True
        self.renumerar()
        self._programar_carga()
        return True

    def mousePressEvent(self, evento):
        if self._reordenable and \
                evento.button() == Qt.MouseButton.LeftButton and \
                not (evento.modifiers() & (
                    Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.ShiftModifier)):
            pos = evento.position().toPoint()
            item = self.itemAt(pos)
            if item is not None:
                if self._marca_toggle:
                    # Explorador (v1.0): presionar NO cambia la marca.
                    # Si el gesto resulta clic, al soltar se marca o
                    # desmarca; si arrastra, mueve sin tocar la marca.
                    # Antes el press seleccionaba solo esa hoja y el
                    # panel reconstruía la tira: selección y arrastre
                    # se cancelaban entre sí.
                    pass
                elif not item.isSelected():
                    self.clearSelection()
                    item.setSelected(True)
                self.setCurrentItem(
                    item, QItemSelectionModel.SelectionFlag.NoUpdate)
                for i in range(self.count()):
                    self.item(i).setData(self._ROL_FILA_ORIGINAL, i)
                self._arrastre_tira = {
                    "inicio": pos, "pos": pos, "activa": False,
                    "movido": False, "item": item,
                    "varias": len(self.selectedItems()) > 1,
                }
                self.setFocus()
                evento.accept()
                return
        if not self._vertical and                 evento.button() == Qt.MouseButton.LeftButton and                 self.itemAt(evento.position().toPoint()) is None:
            # Marco propio desde espacio vacío o desde el margen
            # izquierdo/derecho (v1.1): el de Qt no empezaba desde la
            # izquierda y eso restaba. Ctrl+arrastre suma a lo previo.
            self.setFocus()
            self._marco_tira = {
                "inicio": evento.position().toPoint(),
                "pos": evento.position().toPoint(),
                "activa": False,
                "suma": bool(evento.modifiers()
                             & Qt.KeyboardModifier.ControlModifier),
                "previa": {self.row(i) for i in self.selectedItems()},
            }
            evento.accept()
            return
        # Ctrl/Shift sobre una tarjeta: selección de rango/sueltas de Qt.
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento):
        if self._marco_tira is not None:
            marco = self._marco_tira
            pos = evento.position().toPoint()
            marco["pos"] = pos
            delta = pos - marco["inicio"]
            if not marco["activa"] and delta.x() ** 2 + delta.y() ** 2 < 49:
                evento.accept()
                return
            marco["activa"] = True
            rect = QRectF(marco["inicio"], pos).normalized()
            elegidas = set(marco["previa"]) if marco["suma"] else set()
            for i in range(self.count()):
                if QRectF(self.visualItemRect(self.item(i))).intersects(rect):
                    elegidas.add(i)
            for i in range(self.count()):
                self.item(i).setSelected(i in elegidas)
            self.viewport().update()
            evento.accept()
            return
        arrastre = self._arrastre_tira
        if arrastre is None:
            return super().mouseMoveEvent(evento)
        pos = evento.position().toPoint()
        arrastre["pos"] = pos
        if not arrastre["activa"]:
            delta = pos - arrastre["inicio"]
            if delta.x() ** 2 + delta.y() ** 2 < 49:  # umbral ~7 px
                evento.accept()
                return
            arrastre["activa"] = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._mover_bloque_en_vivo(self._insercion_en(pos))
        self.viewport().update()
        evento.accept()

    def mouseReleaseEvent(self, evento):
        if self._marco_tira is not None:
            marco, self._marco_tira = self._marco_tira, None
            if not marco["activa"] and not marco["suma"]:
                self.clearSelection()  # clic en vacío: limpia
            self.viewport().update()
            evento.accept()
            return
        arrastre = self._arrastre_tira
        if arrastre is None:
            return super().mouseReleaseEvent(evento)
        self._arrastre_tira = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.viewport().update()
        if arrastre["activa"]:
            if arrastre["movido"]:
                permutacion = [
                    self.item(i).data(self._ROL_FILA_ORIGINAL)
                    for i in range(self.count())]
                self.orden_cambiado.emit(permutacion)
        elif self._marca_toggle:
            # Clic sin arrastre: marca o desmarca para extraer, sin
            # tocar las demás (como Ctrl+clic del explorador, pero
            # directo porque aquí marcar ES la función principal).
            item = arrastre["item"]
            item.setSelected(not item.isSelected())
            self._ancla_marca = self.row(item)
            self.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.NoUpdate)
        elif arrastre["varias"]:
            # Clic simple sobre una de varias: queda solo esa elegida,
            # como hacía la selección extendida de Qt.
            self.clearSelection()
            arrastre["item"].setSelected(True)
            self.setCurrentItem(
                arrastre["item"],
                QItemSelectionModel.SelectionFlag.NoUpdate)
        evento.accept()

    def keyPressEvent(self, evento):
        if not self._vertical and evento.modifiers() & \
                Qt.KeyboardModifier.ControlModifier:
            if evento.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self.set_zoom(self._zoom * 1.12)
                evento.accept()
                return
            if evento.key() == Qt.Key.Key_Minus:
                self.set_zoom(self._zoom / 1.12)
                evento.accept()
                return
            if evento.key() == Qt.Key.Key_0:
                self.set_zoom(1.0)
                evento.accept()
                return
        if self.selectionMode() == \
                QAbstractItemView.SelectionMode.ExtendedSelection:
            if evento.key() == Qt.Key.Key_Escape:
                self.clearSelection()
                evento.accept()
                return
            if evento.modifiers() & Qt.KeyboardModifier.ControlModifier \
                    and evento.key() == Qt.Key.Key_A:
                self.selectAll()
                evento.accept()
                return
        super().keyPressEvent(evento)

    def paintEvent(self, evento):
        super().paintEvent(evento)
        marco = self._marco_tira
        if marco and marco["activa"]:
            pintor = QPainter(self.viewport())
            rect = QRectF(marco["inicio"], marco["pos"]).normalized()
            pintor.setPen(QPen(QColor("#ea580c"), 1.5))
            pintor.setBrush(QColor(234, 88, 12, 45))
            pintor.drawRoundedRect(rect, 4, 4)
            pintor.end()
        arrastre = self._arrastre_tira
        if not arrastre or not arrastre["activa"]:
            return
        # Fantasma semitransparente bajo el cursor + marco punteado en
        # el hueco donde caerá el bloque (ya apartado en vivo).
        pintor = QPainter(self.viewport())
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        movidos = self.selectedItems() if self._arrastre_bloque \
            else [arrastre["item"]]
        for item in movidos:
            rect = self.visualItemRect(item).adjusted(2, 2, -2, -2)
            pintor.setPen(QPen(QColor("#ea580c"), 2.5,
                               Qt.PenStyle.DashLine))
            pintor.setBrush(QColor(234, 88, 12, 36))
            pintor.drawRoundedRect(rect, 10, 10)
        icono = arrastre["item"].icon()
        if not icono.isNull():
            lado = self.iconSize()
            pixmap = icono.pixmap(lado)
            pos = arrastre["pos"]
            pintor.setOpacity(0.75)
            pintor.drawPixmap(pos.x() - lado.width() // 2,
                              pos.y() - lado.height() // 2, pixmap)
            pintor.setOpacity(1.0)
        pintor.end()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._centrar_margenes()
        self._programar_carga()

    def showEvent(self, evento):
        super().showEvent(evento)
        self._centrar_margenes()
        self._programar_carga()


def _icono_ajustar_ancho():
    """Icono de «ajustar a ancho»: flecha horizontal entre dos bordes."""
    pixmap = QPixmap(22, 22)
    pixmap.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(pixmap)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pluma = QPen(QColor("#f1f5f9"), 2.2)
    pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
    pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pintor.setPen(pluma)
    pintor.drawLine(QPointF(2, 4), QPointF(2, 18))
    pintor.drawLine(QPointF(20, 4), QPointF(20, 18))
    pintor.drawLine(QPointF(5, 11), QPointF(17, 11))
    pintor.drawLine(QPointF(5, 11), QPointF(9, 7))
    pintor.drawLine(QPointF(5, 11), QPointF(9, 15))
    pintor.drawLine(QPointF(17, 11), QPointF(13, 7))
    pintor.drawLine(QPointF(17, 11), QPointF(13, 15))
    pintor.end()
    return QIcon(pixmap)


def _icono_ajustar():
    """Icono dibujado de «ajustar a la página»: esquinas que abrazan la hoja."""
    pixmap = QPixmap(22, 22)
    pixmap.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(pixmap)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pluma = QPen(QColor("#f1f5f9"), 2.2)
    pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
    pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pintor.setPen(pluma)
    # Cuatro esquinas en L apuntando hacia afuera.
    for x, y, dx, dy in ((3, 3, 1, 1), (19, 3, -1, 1),
                         (3, 19, 1, -1), (19, 19, -1, -1)):
        pintor.drawLine(QPointF(x + 6 * dx, y), QPointF(x, y))
        pintor.drawLine(QPointF(x, y), QPointF(x, y + 6 * dy))
    pintor.end()
    return QIcon(pixmap)


class BarraVisor(QWidget):
    """Barra flotante del visor: navegación de página y zoom.

    Píldora oscura compacta abajo al centro, como la referencia de Sub:
    flechas de página, «X / N», − / + con porcentaje y un solo icono de
    ajustar. Un mecanismo por función, sin duplicados: los campos no
    llevan flechitas de spinbox. Emite señales; el panel las conecta.

    Discreta (v0.7): más pequeña y semitransparente en reposo para no
    tapar el texto; opaca al pasar el ratón, al enfocar o al usarla.
    No se oculta del todo: depender solo del hover esconde la función
    (skill ui-ux-pro-max) y los objetivos quedan en 40 px, razonables
    con ratón en escritorio.
    """

    OPACIDAD_REPOSO = 0.55

    pagina_anterior = Signal()
    pagina_siguiente = Signal()
    ir_a_pagina = Signal(int)  # base 1
    zoom_menos = Signal()
    zoom_mas = Signal()
    ajustar_pedido = Signal()  # alterna página ⇄ ancho
    porcentaje_pedido = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("barraVisor")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "QWidget#barraVisor { background: #232b3a; border-radius: 12px; }"
            "QWidget#barraVisor QPushButton { background: transparent;"
            " color: #f1f5f9; border: none; border-radius: 8px;"
            " padding: 2px 6px; font-weight: 700; font-size: 15px; }"
            "QWidget#barraVisor QPushButton:hover { background: #39445c; }"
            "QWidget#barraVisor QPushButton:focus { border: 2px solid #2dd4bf; }"
            "QWidget#barraVisor QPushButton:disabled { color: #7c8aa5; }"
            "QWidget#barraVisor QLabel { color: #c3cede; font-weight: 700;"
            " font-size: 13px; }"
            "QWidget#barraVisor QSpinBox { background: #39445c;"
            " color: #f1f5f9; border: none; border-radius: 7px;"
            " padding: 2px 4px; font-weight: 700; font-size: 13px; }"
        )
        fila = QHBoxLayout(self)
        fila.setContentsMargins(6, 4, 6, 4)
        fila.setSpacing(2)
        self._efecto_opacidad = QGraphicsOpacityEffect(self)
        self._efecto_opacidad.setOpacity(self.OPACIDAD_REPOSO)
        self.setGraphicsEffect(self._efecto_opacidad)
        self._timer_reposo = QTimer(self)
        self._timer_reposo.setSingleShot(True)
        self._timer_reposo.setInterval(1400)
        self._timer_reposo.timeout.connect(self._volver_a_reposo)

        def boton(texto, ayuda, senal):
            b = QPushButton(texto)
            b.setMinimumSize(38, 40)
            b.setToolTip(ayuda)
            b.setAccessibleName(ayuda)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(senal)
            fila.addWidget(b)
            return b

        def campo(ayuda, ancho):
            # Campo numérico SIN flechitas: las flechas/botones de al lado
            # ya hacen ese trabajo y duplicarlo confunde.
            spin = QSpinBox()
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setMinimumHeight(40)
            spin.setFixedWidth(ancho)
            spin.setToolTip(ayuda)
            spin.setAccessibleName(ayuda)
            return spin

        self.boton_anterior = boton("‹", "Página anterior", self.pagina_anterior)
        self.spin_pagina = campo(
            "Página actual: escribe el número y pulsa Enter", 42)
        self.spin_pagina.setRange(1, 1)
        self.spin_pagina.editingFinished.connect(
            lambda: self.ir_a_pagina.emit(self.spin_pagina.value()))
        fila.addWidget(self.spin_pagina)
        self.etiqueta_total = QLabel("/ 1")
        fila.addWidget(self.etiqueta_total)
        self.boton_siguiente = boton("›", "Página siguiente", self.pagina_siguiente)
        fila.addWidget(self._separador())
        self.boton_zoom_menos = boton("−", "Alejar", self.zoom_menos)
        self.spin_zoom = campo(
            "Zoom en porcentaje: escribe uno y pulsa Enter", 58)
        self.spin_zoom.setRange(10, 800)
        self.spin_zoom.setSuffix("%")
        self.spin_zoom.editingFinished.connect(
            lambda: self.porcentaje_pedido.emit(self.spin_zoom.value()))
        fila.addWidget(self.spin_zoom)
        self.boton_zoom_mas = boton(
            "+", "Acercar (también Ctrl + rueda del ratón)", self.zoom_mas)
        fila.addWidget(self._separador())
        self.boton_ajustar = boton(
            "", "Ajustar a la página", self.ajustar_pedido)
        self.boton_ajustar.setIconSize(QSize(20, 20))
        for hijo in self.findChildren(QWidget):
            hijo.installEventFilter(self)
        self._estado_ajuste = "pagina"
        self.set_estado_ajuste("pagina")

    @property
    def estado_ajuste(self):
        return self._estado_ajuste

    @property
    def opacidad(self):
        return self._efecto_opacidad.opacity()

    def _despertar(self):
        self._efecto_opacidad.setOpacity(1.0)
        self._timer_reposo.start()

    def _volver_a_reposo(self):
        if not self.underMouse() and not self.hasFocus() and not any(
                hijo.hasFocus() for hijo in self.findChildren(QWidget)):
            self._efecto_opacidad.setOpacity(self.OPACIDAD_REPOSO)

    def enterEvent(self, evento):
        self._efecto_opacidad.setOpacity(1.0)
        self._timer_reposo.stop()
        super().enterEvent(evento)

    def leaveEvent(self, evento):
        self._timer_reposo.start()
        super().leaveEvent(evento)

    def eventFilter(self, objeto, evento):
        if evento.type() in (QEvent.Type.FocusIn, QEvent.Type.MouseButtonPress,
                             QEvent.Type.KeyPress, QEvent.Type.Wheel):
            self._despertar()
        return super().eventFilter(objeto, evento)

    def set_estado_ajuste(self, estado):
        """El icono muestra el estado ACTUAL; el tooltip, el siguiente.

        estado: "pagina" | "ancho" | None (zoom manual: icono de
        página, un clic ajusta a la página).
        """
        self._estado_ajuste = estado
        if estado == "ancho":
            self.boton_ajustar.setIcon(_icono_ajustar_ancho())
            ayuda = "Ajustado al ancho · clic para ajustar a la página"
        elif estado == "pagina":
            self.boton_ajustar.setIcon(_icono_ajustar())
            ayuda = "Ajustado a la página · clic para ajustar al ancho"
        else:
            self.boton_ajustar.setIcon(_icono_ajustar())
            ayuda = "Clic para ajustar a la página"
        self.boton_ajustar.setToolTip(ayuda)
        self.boton_ajustar.setAccessibleName(ayuda)

    @staticmethod
    def _separador():
        etiqueta = QLabel("|")
        etiqueta.setStyleSheet("color: #55637c;")
        return etiqueta

    def actualizar(self, pagina, total, porcentaje):
        if getattr(self, "_ultima_actualizacion", None) != (pagina, porcentaje):
            self._ultima_actualizacion = (pagina, porcentaje)
            self._despertar()
        self.spin_pagina.blockSignals(True)
        self.spin_pagina.setRange(1, max(total, 1))
        self.spin_pagina.setValue(min(max(pagina, 1), max(total, 1)))
        self.spin_pagina.blockSignals(False)
        self.etiqueta_total.setText(f"/ {max(total, 1)}")
        self.boton_anterior.setEnabled(pagina > 1)
        self.boton_siguiente.setEnabled(pagina < total)
        self.spin_zoom.blockSignals(True)
        self.spin_zoom.setValue(int(porcentaje))
        self.spin_zoom.blockSignals(False)


class _FilaPagina(QWidget):
    """Una miniatura de página en la lista de Organizar."""

    ALTO = 150

    def __init__(self, pixmap, etiqueta, datos, parent=None, cargador=None):
        super().__init__(parent)
        self.datos = datos
        self.cargador = cargador  # carga perezosa: render al verse
        self.setFixedHeight(self.ALTO)
        columna = QVBoxLayout(self)
        columna.setContentsMargins(6, 6, 6, 4)
        columna.setSpacing(2)
        self.imagen = QLabel()
        imagen = self.imagen
        imagen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        imagen.setMinimumHeight(96)
        imagen.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if pixmap is not None:
            self.set_pixmap(pixmap)
        columna.addWidget(imagen)
        texto = QLabel(etiqueta)
        texto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        texto.setWordWrap(True)
        texto.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        columna.addWidget(texto)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_pixmap(self, pixmap):
        if pixmap is not None:
            self.imagen.setPixmap(pixmap.scaled(
                84, 96, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        self.cargador = None


class ListaPaginasArrastrable(QScrollArea):
    """Miniaturas verticales que se reordenan arrastrando, con imán.

    Sustituye el InternalMove de QListWidget en Organizar (arrastrar
    hacia atrás fallaba y las hojas quedaban en lugares raros): aquí
    el destino se calcula por la posición Y, se muestra una línea de
    inserción y al soltar la hoja cae exactamente en su lugar (snap),
    en ambas direcciones.
    """

    orden_cambiado = Signal(list)  # datos en el nuevo orden
    seleccion_cambiada = Signal(int)  # fila elegida
    menu_hoja = Signal(int, object)  # fila, posición global del clic

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMinimumWidth(132)
        self.setMaximumWidth(156)
        self._contenedor = QWidget()
        self._columna = QVBoxLayout(self._contenedor)
        self._columna.setContentsMargins(6, 8, 6, 8)
        self._columna.setSpacing(8)
        self._columna.addStretch(1)
        self.setWidget(self._contenedor)
        # El ratón puede caer sobre la fila, el contenedor o el viewport:
        # un filtro los unifica para agarrar desde TODO el dibujo.
        self.viewport().installEventFilter(self)
        self._contenedor.installEventFilter(self)
        self._filas = []
        self._elegida = -1
        self._arrastre = None  # {fila, y_inicio, destino, activa}
        self._indicador = QWidget(self._contenedor)
        self._indicador.setFixedHeight(5)
        self._indicador.setStyleSheet(
            "background: #0f766e; border-radius: 2px;")
        self._indicador.hide()
        self._timer_carga = QTimer(self)
        self._timer_carga.setSingleShot(True)
        self._timer_carga.setInterval(30)
        self._timer_carga.timeout.connect(self._cargar_visibles)
        self.verticalScrollBar().valueChanged.connect(
            lambda _v: self._programar_carga())
        self.aplicar_tema("claro")

    def _programar_carga(self):
        if not self._timer_carga.isActive():
            self._timer_carga.start()

    def _cargar_visibles(self):
        """Renderiza solo las miniaturas visibles (sin tope de páginas)."""
        if not self._filas:
            return
        arriba = self.verticalScrollBar().value() - 320
        abajo = arriba + self.viewport().height() + 640
        cargadas = 0
        for fila in self._filas:
            if fila.cargador is None:
                continue
            if fila.y() + fila.height() < arriba or fila.y() > abajo:
                continue
            if cargadas >= 24:
                break
            cargador, fila.cargador = fila.cargador, None
            try:
                fila.set_pixmap(cargador())
            except Exception:
                pass
            cargadas += 1
        if cargadas:
            self._programar_carga()

    def asegurar_visible(self, fila_indice):
        if 0 <= fila_indice < len(self._filas):
            self.ensureWidgetVisible(self._filas[fila_indice], 0, 40)
            self._programar_carga()

    def aplicar_tema(self, nombre_tema):
        t = tokens(nombre_tema)
        self._tema = nombre_tema
        self.setStyleSheet(
            f"QScrollArea {{ background: {t['lienzo']};"
            f" border: 1.5px solid {t['borde']}; border-radius: 12px; }}"
        )
        self._contenedor.setStyleSheet(f"background: {t['lienzo']};")
        self._pintar_seleccion()

    def set_paginas(self, paginas, elegida=0):
        """paginas: lista de (pixmap|None, etiqueta, datos[, cargador]).

        Si las hojas no cambiaron no se reconstruye nada: recrear las
        filas al seleccionar borraba la miniatura agarrada a mitad del
        arrastre y el gesto de un solo movimiento se rompía.
        """
        firma = [(p[1], p[2]) for p in paginas]
        if firma == getattr(self, "_firma_paginas", None) and self._filas:
            self._elegida = min(max(elegida, 0), len(self._filas) - 1)
            self._pintar_seleccion()
            self._programar_carga()
            return
        self._firma_paginas = firma
        for fila in self._filas:
            self._columna.removeWidget(fila)
            fila.deleteLater()
        self._filas = []
        for pagina in paginas:
            pixmap, etiqueta, datos = pagina[0], pagina[1], pagina[2]
            cargador = pagina[3] if len(pagina) > 3 else None
            fila = _FilaPagina(pixmap, etiqueta, datos, self._contenedor,
                               cargador=cargador)
            fila.installEventFilter(self)
            self._columna.insertWidget(len(self._filas), fila)
            self._filas.append(fila)
        self._elegida = min(max(elegida, 0), max(len(self._filas) - 1, 0)) \
            if self._filas else -1
        self._pintar_seleccion()
        self._programar_carga()

    def datos_en_orden(self):
        return [fila.datos for fila in self._filas]

    @property
    def fila_elegida(self):
        return self._elegida

    def elegir(self, fila):
        if 0 <= fila < len(self._filas):
            self._elegida = fila
            self._pintar_seleccion()
            self.seleccion_cambiada.emit(fila)

    def _pintar_seleccion(self):
        t = tokens(getattr(self, "_tema", "claro"))
        for i, fila in enumerate(self._filas):
            if i == self._elegida:
                fila.setStyleSheet(
                    f"background: {t['seleccion']}; border: 2.5px solid #0f766e;"
                    " border-radius: 10px;")
            else:
                fila.setStyleSheet(
                    f"background: {t['superficie']};"
                    f" border: 1.5px solid {t['borde']}; border-radius: 10px;")

    # --- arrastre con imán ---------------------------------------------------
    def _fila_en_y(self, y_contenedor):
        for i, fila in enumerate(self._filas):
            if fila.y() <= y_contenedor < fila.y() + fila.height() + 8:
                return i
        return len(self._filas) - 1 if self._filas else -1

    def _destino_en_y(self, y_contenedor):
        """Índice de inserción 0..n según el centro de cada fila (snap)."""
        for i, fila in enumerate(self._filas):
            if y_contenedor < fila.y() + fila.height() / 2:
                return i
        return len(self._filas)

    def _mostrar_indicador(self, destino):
        if not self._filas:
            return
        if destino < len(self._filas):
            y = self._filas[destino].y() - 6
        else:
            ultima = self._filas[-1]
            y = ultima.y() + ultima.height() + 2
        self._indicador.setGeometry(6, max(y, 2),
                                    self._contenedor.width() - 12, 5)
        self._indicador.raise_()
        self._indicador.show()

    def mover_fila(self, origen, destino_insercion):
        """Mueve la fila origen al hueco destino (0..n). True si cambió."""
        if not (0 <= origen < len(self._filas)):
            return False
        destino = destino_insercion - 1 if destino_insercion > origen \
            else destino_insercion
        destino = min(max(destino, 0), len(self._filas) - 1)
        if destino == origen:
            return False
        fila = self._filas.pop(origen)
        self._filas.insert(destino, fila)
        self._columna.removeWidget(fila)
        self._columna.insertWidget(destino, fila)
        self._elegida = destino
        self._pintar_seleccion()
        self.orden_cambiado.emit(self.datos_en_orden())
        self.seleccion_cambiada.emit(destino)
        return True

    def eventFilter(self, objeto, evento):
        tipo = evento.type()
        if tipo in (QEvent.Type.MouseButtonPress,
                    QEvent.Type.MouseMove,
                    QEvent.Type.MouseButtonRelease,
                    QEvent.Type.ContextMenu):
            if objeto is self.viewport():
                pos = evento.pos() - self._contenedor.pos()
            elif objeto is self._contenedor:
                pos = evento.pos()
            else:  # una fila: mapTo (mapFrom falla con el scroll)
                pos = objeto.mapTo(self._contenedor, evento.pos())
            if tipo == QEvent.Type.ContextMenu:
                return self._menu_en(pos, evento.globalPos())
            if tipo == QEvent.Type.MouseButtonPress:
                return self._press_en(pos, evento.button())
            if tipo == QEvent.Type.MouseMove:
                return self._move_en(pos)
            return self._release_en()
        return super().eventFilter(objeto, evento)

    def _menu_en(self, pos, pos_global):
        if not self._filas:
            return False
        fila = self._fila_en_y(pos.y())
        if fila < 0:
            return False
        self.elegir(fila)  # el clic derecho selecciona primero
        self.menu_hoja.emit(fila, pos_global)
        return True

    def _press_en(self, pos, boton):
        self.setFocus()
        if boton != Qt.MouseButton.LeftButton or not self._filas:
            return False
        fila = self._fila_en_y(pos.y())
        if fila < 0:
            return False
        # Un solo gesto: seleccionar y arrastrar sin clic previo.
        self.elegir(fila)
        self._arrastre = {"fila": fila, "y": pos.y(), "activa": False,
                          "destino": fila}
        return True

    def _move_en(self, pos):
        if not self._arrastre:
            return False
        umbral = QApplication.startDragDistance()
        if not self._arrastre["activa"] and \
                abs(pos.y() - self._arrastre["y"]) < umbral:
            return True
        self._arrastre["activa"] = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        destino = self._destino_en_y(pos.y())
        self._arrastre["destino"] = destino
        self._mostrar_indicador(destino)
        return True

    def _release_en(self):
        if not self._arrastre:
            return False
        arrastre, self._arrastre = self._arrastre, None
        self._indicador.hide()
        self.unsetCursor()
        if arrastre["activa"]:
            self.mover_fila(arrastre["fila"], arrastre["destino"])
        return True

    def mousePressEvent(self, evento):
        pos = evento.position().toPoint() - self._contenedor.pos()
        if not self._press_en(pos, evento.button()):
            return super().mousePressEvent(evento)
        evento.accept()

    def mouseMoveEvent(self, evento):
        pos = evento.position().toPoint() - self._contenedor.pos()
        if not self._move_en(pos):
            return super().mouseMoveEvent(evento)
        evento.accept()

    def mouseReleaseEvent(self, evento):
        if not self._release_en():
            return super().mouseReleaseEvent(evento)
        evento.accept()


class _CeldaPagina(QFrame):
    """Una hoja en la cuadrícula de Organizar: miniatura + UN número.

    El número es la posición actual en el orden de salida y se
    renumera al mover (v0.9); el sufijo opcional es solo el giro
    («90°»), nunca un segundo número de página.
    """

    ANCHO, ALTO = 152, 196
    IMG_ANCHO, IMG_ALTO = 134, 152

    def __init__(self, sufijo="", cargador=None):
        super().__init__()
        self.setObjectName("celdaPagina")
        self.setFixedSize(self.ANCHO, self.ALTO)
        self.cargador = cargador
        self.sufijo = sufijo
        self._pixmap_original = None
        self._zoom = 1.0
        self._columna = QVBoxLayout(self)
        columna = self._columna
        columna.setContentsMargins(8, 8, 8, 6)
        columna.setSpacing(4)
        self.imagen = QLabel()
        self.imagen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.imagen.setFixedSize(134, 152)
        self.imagen.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        columna.addWidget(self.imagen)
        self.texto = QLabel("")
        self.texto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.texto.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        columna.addWidget(self.texto)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def renumerar(self, posicion):
        self.texto.setText(
            f"{posicion} · {self.sufijo}" if self.sufijo else str(posicion))

    def set_zoom(self, factor):
        self._zoom = factor
        self.setFixedSize(round(self.ANCHO * factor),
                          round(self.ALTO * factor))
        self.imagen.setFixedSize(round(self.IMG_ANCHO * factor),
                                 round(self.IMG_ALTO * factor))
        margen = max(round(8 * factor), 4)
        self._columna.setContentsMargins(
            margen, margen, margen, max(round(6 * factor), 3))
        self._columna.setSpacing(max(round(4 * factor), 2))
        fuente = self.texto.font()
        fuente.setPixelSize(max(round(14 * factor), 10))
        self.texto.setFont(fuente)
        if self._pixmap_original is not None:
            self._pintar_pixmap()

    def _pintar_pixmap(self):
        self.imagen.setPixmap(self._pixmap_original.scaled(
            round(self.IMG_ANCHO * self._zoom),
            round(self.IMG_ALTO * self._zoom),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def set_pixmap(self, pixmap):
        if pixmap is not None:
            self._pixmap_original = pixmap
            self._pintar_pixmap()
        self.cargador = None

    def marcar(self, propiedad, valor):
        # El QSS compara [elegida="true"]: el bool hay que pasarlo
        # como texto o el borde de selección nunca se pinta.
        valor = "true" if valor else "false"
        if self.property(propiedad) != valor:
            self.setProperty(propiedad, valor)
            self.style().unpolish(self)
            self.style().polish(self)


class CuadriculaPaginas(QScrollArea):
    """Cuadrícula de hojas de Organizar (v0.8).

    Varias por fila según el ancho, número bajo cada hoja, arrastre
    imán en un solo gesto desde toda la miniatura, selección múltiple
    (Ctrl+clic suma/quita, Shift+clic rango, Ctrl+A todas, Esc limpia)
    y doble clic para abrir la hoja en pantalla completa. Las
    miniaturas se cargan solo cuando la celda entra en la vista, así
    un PDF de 84+ páginas no renderiza todo de golpe.
    """

    mover_pagina = Signal(int, int)       # desde, hasta (posiciones)
    # Permutación completa al soltar: posiciones viejas en orden
    # nuevo. Es lo que usa el panel: sirve igual para una hoja que
    # para el bloque elegido moviéndose junto (v1.1).
    orden_cambiado = Signal(list, list)  # permutación, selección nueva
    zoom_cambiado = Signal(float)
    seleccion_cambiada = Signal()
    doble_clic = Signal(int)              # posición
    menu_contextual = Signal(int, object)  # posición, punto global

    def __init__(self, tema="claro"):
        super().__init__()
        self._tema = tema
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        # Barra discreta pegada al borde derecho (v1.1), sin barra
        # horizontal en medio: la cuadrícula refluye por filas.
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._contenedor = QWidget()
        self._rejilla = QGridLayout(self._contenedor)
        self._rejilla.setContentsMargins(14, 14, 14, 14)
        self._rejilla.setSpacing(14)
        self.setWidget(self._contenedor)
        self._celdas = []
        self._seleccion = set()
        self._ancla = None
        self._arrastre = None
        self._marco = None  # selección con marco desde vacío/margen
        self._columnas = 0
        try:
            guardado = float(QSettings(
                "PDF Privado", "PDF Privado").value("zoom_cuadricula", 1.0))
        except (TypeError, ValueError):
            guardado = 1.0
        self._zoom = min(max(guardado, 0.6), 1.8)
        self._caja_marco = QWidget(self._contenedor)
        self._caja_marco.setStyleSheet(
            "background: rgba(234, 88, 12, 45);"
            " border: 1.5px solid #ea580c; border-radius: 4px;")
        self._caja_marco.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._caja_marco.hide()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.verticalScrollBar().valueChanged.connect(self._cargar_visibles)
        self.horizontalScrollBar().valueChanged.connect(self._cargar_visibles)

    def set_tema(self, tema):
        self._tema = tema

    def set_items(self, items, seleccion=None):
        """items: lista de (sufijo, cargador|None); el número lo pone
        la posición (un solo número, renumerado al mover)."""
        for celda in self._celdas:
            self._rejilla.removeWidget(celda)
            celda.hide()
            celda.setParent(None)
            celda.deleteLater()
        self._celdas = [_CeldaPagina(sufijo, cargador)
                        for sufijo, cargador in items]
        for i, celda in enumerate(self._celdas):
            celda.indice_original = i
        for celda in self._celdas:
            celda.set_zoom(self._zoom)
        self._renumerar()
        if seleccion is not None:
            self._seleccion = {i for i in seleccion
                               if 0 <= i < len(self._celdas)}
        else:
            self._seleccion = {i for i in self._seleccion
                               if i < len(self._celdas)}
        self._columnas = 0
        self._refluir()
        self._pintar_seleccion()
        # Tras el layout: antes las celdas están en (0,0) y parecerían
        # todas visibles, rompiendo la carga perezosa.
        QTimer.singleShot(0, self._cargar_visibles)

    def seleccion(self):
        return sorted(self._seleccion)

    def set_seleccion(self, posiciones):
        self._seleccion = {i for i in posiciones
                           if 0 <= i < len(self._celdas)}
        if self._seleccion:
            self._ancla = min(self._seleccion)
        self._pintar_seleccion()
        self.seleccion_cambiada.emit()

    def _pintar_seleccion(self):
        for i, celda in enumerate(self._celdas):
            celda.marcar("elegida", i in self._seleccion)

    def _renumerar(self):
        for i, celda in enumerate(self._celdas):
            celda.renumerar(i + 1)

    @property
    def zoom(self):
        return self._zoom

    def set_zoom(self, factor, guardar=True):
        factor = min(max(float(factor), 0.6), 1.8)
        if abs(factor - self._zoom) < 0.001:
            return
        self._zoom = factor
        for celda in self._celdas:
            celda.set_zoom(factor)
        self._columnas = 0
        self._refluir()
        if guardar:
            QSettings("PDF Privado", "PDF Privado").setValue(
                "zoom_cuadricula", factor)
        self.zoom_cambiado.emit(factor)
        QTimer.singleShot(0, self._cargar_visibles)

    def wheelEvent(self, evento):
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier:
            pasos = evento.angleDelta().y() / 120
            if pasos:
                self.set_zoom(self._zoom * (1.12 ** pasos))
            evento.accept()
            return
        super().wheelEvent(evento)

    def _ancho_celda(self):
        return round(_CeldaPagina.ANCHO * self._zoom)

    def _alto_celda(self):
        return round(_CeldaPagina.ALTO * self._zoom)

    def _columnas_para_ancho(self):
        ancho = max(self.viewport().width() - 28, self._ancho_celda())
        return max(1, (ancho + 14) // (self._ancho_celda() + 14))

    def _refluir(self):
        columnas = self._columnas_para_ancho()
        if columnas == self._columnas and self._celdas:
            return
        self._columnas = columnas
        for celda in self._celdas:
            self._rejilla.removeWidget(celda)
        for i, celda in enumerate(self._celdas):
            self._rejilla.addWidget(celda, i // columnas, i % columnas)
        filas = (len(self._celdas) + columnas - 1) // columnas
        self._rejilla.setRowStretch(filas, 1)
        # Sin columna extra de stretch: sumaba su spacing al ancho y
        # al zoom máximo el contenido se cortaba por la derecha.
        # Margen izquierdo = derecho (v1.0): el sobrante se reparte
        # a ambos lados y ese espacio sirve para empezar el marco
        # de selección desde la izquierda o la derecha.
        usado = columnas * self._ancho_celda() + (columnas - 1) * 14
        sobrante = max(self.viewport().width() - usado, 28)
        margen = sobrante // 2
        self._rejilla.setContentsMargins(margen, 14, margen, 14)
        # Alto real del contenido: sin esto el scroll aplasta las
        # filas dentro del viewport y la carga perezosa no discrimina.
        self._contenedor.setMinimumHeight(
            filas * (self._alto_celda() + 14) + 28 if filas else 0)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._columnas = 0  # recentrar márgenes con el nuevo ancho
        self._refluir()
        QTimer.singleShot(0, self._cargar_visibles)

    def _cargar_visibles(self, *_):
        if len(self._celdas) > 1 and \
                self._celdas[-1].geometry().topLeft().isNull():
            # El layout aún no colocó las celdas: todas parecerían
            # visibles en (0,0). Se reintenta en el siguiente ciclo.
            QTimer.singleShot(0, self._cargar_visibles)
            return
        vista = self.viewport().rect()
        for celda in self._celdas:
            if celda.cargador is None:
                continue
            esquina = celda.mapTo(self.viewport(), celda.rect().topLeft())
            rect = celda.rect().translated(esquina)
            if rect.intersects(vista.adjusted(0, -220, 0, 220)):
                try:
                    celda.set_pixmap(celda.cargador())
                except Exception:
                    celda.cargador = None

    def _posicion_en(self, pos_contenedor):
        for i, celda in enumerate(self._celdas):
            if celda.geometry().contains(pos_contenedor):
                return i
        return None

    def _posicion_cercana(self, pos_contenedor):
        """Celda destino del arrastre: la más cercana al puntero."""
        mejor, distancia = None, None
        for i, celda in enumerate(self._celdas):
            centro = celda.geometry().center()
            d = (centro.x() - pos_contenedor.x()) ** 2 + \
                (centro.y() - pos_contenedor.y()) ** 2
            if distancia is None or d < distancia:
                mejor, distancia = i, d
        return mejor

    def _insercion_en(self, pos_contenedor):
        """Índice de inserción 0..N según el centro de cada celda."""
        for i, celda in enumerate(self._celdas):
            rect = celda.geometry()
            if pos_contenedor.y() < rect.top():
                return i
            if pos_contenedor.y() <= rect.bottom() and \
                    pos_contenedor.x() < rect.center().x():
                return i
        return len(self._celdas)

    def mousePressEvent(self, evento):
        pos = evento.position().toPoint() - self._contenedor.pos()
        indice = self._posicion_en(pos)
        if indice is None:
            if evento.button() == Qt.MouseButton.LeftButton:
                # Marco desde espacio vacío o desde el margen, como
                # el explorador: marca lo que toca al arrastrar.
                self.setFocus()
                self._marco = {
                    "inicio": pos, "activa": False,
                    "suma": bool(evento.modifiers()
                                 & Qt.KeyboardModifier.ControlModifier),
                    "previa": set(self._seleccion),
                }
                evento.accept()
                return
            return super().mousePressEvent(evento)
        if evento.button() == Qt.MouseButton.RightButton:
            if indice not in self._seleccion:
                self.set_seleccion([indice])
            self.menu_contextual.emit(
                indice, evento.globalPosition().toPoint())
            evento.accept()
            return
        if evento.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(evento)
        modificadores = evento.modifiers()
        if modificadores & Qt.KeyboardModifier.ControlModifier:
            seleccion = set(self._seleccion)
            if indice in seleccion:
                seleccion.discard(indice)
            else:
                seleccion.add(indice)
            self._ancla = indice
            self.set_seleccion(sorted(seleccion))
            evento.accept()
            return
        if modificadores & Qt.KeyboardModifier.ShiftModifier and \
                self._ancla is not None:
            a, b = sorted((self._ancla, indice))
            self.set_seleccion(list(range(a, b + 1)))
            evento.accept()
            return
        if indice not in self._seleccion:
            self.set_seleccion([indice])
        # Si la agarrada es una de varias elegidas, la selección se
        # conserva: al arrastrar se mueve el bloque completo, como
        # en el explorador (antes se reducía a una y el bloque no
        # se movía, v1.1). Clic sin arrastre deja solo esa al soltar.
        self._ancla = indice
        self._arrastre = {"desde": indice, "inicio": pos,
                          "bloque": sorted(self._seleccion),
                          "activa": False, "movido": False}
        evento.accept()

    def mouseMoveEvent(self, evento):
        if self._marco is not None:
            pos = evento.position().toPoint() - self._contenedor.pos()
            delta = pos - self._marco["inicio"]
            if not self._marco["activa"] and \
                    delta.x() ** 2 + delta.y() ** 2 < 49:
                evento.accept()
                return
            self._marco["activa"] = True
            x0, x1 = sorted((self._marco["inicio"].x(), pos.x()))
            y0, y1 = sorted((self._marco["inicio"].y(), pos.y()))
            self._caja_marco.setGeometry(x0, y0, x1 - x0, y1 - y0)
            self._caja_marco.raise_()
            self._caja_marco.show()
            tocadas = {i for i, celda in enumerate(self._celdas)
                       if celda.geometry().intersects(
                           self._caja_marco.geometry())}
            if self._marco["suma"]:
                tocadas |= self._marco["previa"]
            self._seleccion = tocadas
            self._pintar_seleccion()
            self.seleccion_cambiada.emit()
            evento.accept()
            return
        if not self._arrastre:
            return super().mouseMoveEvent(evento)
        pos = evento.position().toPoint() - self._contenedor.pos()
        if not self._arrastre["activa"]:
            delta = pos - self._arrastre["inicio"]
            if abs(delta.x()) + abs(delta.y()) < 8:
                evento.accept()
                return
            self._arrastre["activa"] = True
            self._arrastre["celdas_bloque"] = [
                self._celdas[i] for i in self._arrastre["bloque"]
                if 0 <= i < len(self._celdas)]
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        insercion = self._insercion_en(pos)
        bloque = [i for i, celda in enumerate(self._celdas)
                  if celda in self._arrastre["celdas_bloque"]]
        if not bloque:
            evento.accept()
            return
        antes = sum(1 for f in bloque if f < insercion)
        destino = insercion - antes
        if destino == bloque[0] and bloque == list(
                range(bloque[0], bloque[0] + len(bloque))):
            evento.accept()
            return
        # Imán en vivo: el bloque elegido (una o varias hojas, en su
        # orden interno) se mueve de verdad en la cuadrícula y las
        # demás se apartan dejando el hueco; números al momento.
        celdas = [self._celdas[i] for i in bloque]
        for celda in celdas:
            self._celdas.remove(celda)
        for desplazamiento, celda in enumerate(celdas):
            self._celdas.insert(destino + desplazamiento, celda)
        self._arrastre["movido"] = True
        self._seleccion = set(range(destino, destino + len(celdas)))
        self._ancla = destino
        self._columnas = 0
        self._refluir()
        self._contenedor.layout().activate()
        self._renumerar()
        self._pintar_seleccion()
        for i, otra in enumerate(self._celdas):
            otra.marcar("destino", i in self._seleccion)
        self.seleccion_cambiada.emit()
        QTimer.singleShot(0, self._cargar_visibles)
        evento.accept()

    def mouseReleaseEvent(self, evento):
        if self._marco is not None:
            marco, self._marco = self._marco, None
            self._caja_marco.hide()
            if not marco["activa"] and not marco["suma"]:
                # Clic en vacío sin arrastrar: limpia, como antes.
                self.set_seleccion([])
            evento.accept()
            return
        if not self._arrastre:
            return super().mouseReleaseEvent(evento)
        arrastre, self._arrastre = self._arrastre, None
        self.unsetCursor()
        for celda in self._celdas:
            celda.marcar("destino", False)
        if arrastre["activa"] and arrastre["movido"]:
            permutacion = [celda.indice_original
                           for celda in self._celdas]
            if permutacion != list(range(len(permutacion))):
                self.orden_cambiado.emit(
                    permutacion, sorted(self._seleccion))
        elif not arrastre["activa"] and len(arrastre["bloque"]) > 1:
            # Clic simple sobre una de varias: queda solo esa, como
            # en el explorador; arrastrar, en cambio, mueve el bloque.
            self.set_seleccion([arrastre["desde"]])
        evento.accept()

    def mouseDoubleClickEvent(self, evento):
        pos = evento.position().toPoint() - self._contenedor.pos()
        indice = self._posicion_en(pos)
        if indice is not None:
            self.set_seleccion([indice])
            self.doble_clic.emit(indice)
            evento.accept()
            return
        super().mouseDoubleClickEvent(evento)

    def keyPressEvent(self, evento):
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if evento.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self.set_zoom(self._zoom * 1.12)
                evento.accept()
                return
            if evento.key() == Qt.Key.Key_Minus:
                self.set_zoom(self._zoom / 1.12)
                evento.accept()
                return
            if evento.key() == Qt.Key.Key_0:
                self.set_zoom(1.0)
                evento.accept()
                return
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier and \
                evento.key() == Qt.Key.Key_A:
            self.set_seleccion(list(range(len(self._celdas))))
            evento.accept()
            return
        if evento.key() == Qt.Key.Key_Escape:
            self.set_seleccion([])
            evento.accept()
            return
        super().keyPressEvent(evento)
