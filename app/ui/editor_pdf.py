"""Panel «Editar PDF»: añadir texto, imágenes, formas y dibujos a mano,
y editar el texto que ya trae el documento.

Layout confirmado por Sub: miniaturas a la izquierda, página grande
al centro (con barra flotante de navegación/zoom), opciones y lista
de elementos a la derecha, botón grande «Guardar cambios» abajo a la
derecha. Barra de modos arriba del lienzo, estilo referencia.

Límites honestos (también en la UI): al editar texto existente se
borra el original y se escribe el nuevo con tamaño/color aproximados;
la fuente exacta puede no coincidir y si el texto nuevo es más largo
puede no caber como en Word. En escaneados sin texto no hay nada que
editar, pero sí se puede añadir encima.
"""

import copy
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QSizePolicy,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core import ErrorPDF, aplicar_edicion, extraer_spans

from .firma import fuentes_autograficas
from .iconos import icono_linea, pixmap_icono
from .menus import (
    Historial,
    copia_elemento,
    crear_menu_contextual,
    desplazar_elemento,
    foco_en_campo,
    girar_elemento,
    instalar_atajos,
)
from .previsualizacion import (
    BarraVisor,
    InfoPreview,
    LienzoPagina,
    TiraMiniaturas,
    info_pdf,
    renderizar_pagina,
    tamanos_pdf,
)
from .tema import color_categoria, tokens

FILTRO_PDF = "Archivos PDF (*.pdf)"
FILTRO_IMAGEN = "Imágenes (*.jpg *.jpeg *.png *.bmp *.gif *.tif *.tiff *.webp)"

MODOS = [
    ("seleccionar", "Seleccionar", "mano", "V",
     "Clic y arrastra un elemento para moverlo; doble clic en un "
     "texto para editarlo ahí mismo."),
    ("texto", "Añadir texto", "texto", "T",
     "Haz clic en la página y escribe directamente en el cuadro azul."),
    ("imagen", "Añadir imagen", "imagen", "I",
     "Elige la imagen en el explorador y haz clic donde irá."),
    ("dibujo", "Dibujar a mano", "lapiz", "D",
     "Arrastra sobre la página para dibujar."),
    ("resaltado", "Resaltar texto", "resaltador", "H",
     "Arrastra sobre el texto y queda resaltado translúcido, "
     "ajustado a las líneas."),
    ("forma_rectangulo", "Rectángulo", "rectangulo", "F",
     "Arrastra para dibujar el rectángulo."),
    ("forma_elipse", "Elipse", "elipse", "F",
     "Arrastra para dibujar la elipse."),
    ("forma_linea", "Línea", "linea", "F",
     "Arrastra de un punto a otro."),
    ("forma_flecha", "Flecha", "flecha", "F",
     "Arrastra de la cola a la punta."),
]

NOMBRES_ELEMENTO = {
    "texto": "Texto", "imagen": "Imagen", "forma": "Forma",
    "dibujo": "Dibujo a mano", "reemplazo": "Texto editado",
    "resaltado": "Resaltado",
}


def _archivo_de_fuente(familia, negrita=False, cursiva=False):
    """Archivo de una familia (y su variante B/I si existe).

    Sin variante en disco devuelve None: el núcleo usa entonces la
    fuente base con negrita/cursiva de verdad."""
    if not familia:
        return None
    objetivo = familia.lower().replace(" ", "")
    carpetas = [
        Path("C:/Windows/Fonts"),
        Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".fonts",
    ]
    for carpeta in carpetas:
        if not carpeta.is_dir():
            continue
        candidatos = [
            ruta for ruta in carpeta.rglob("*")
            if ruta.suffix.lower() in (".ttf", ".otf")
            and objetivo in ruta.stem.lower().replace(" ", "").replace("-", "")]
        if not candidatos:
            continue
        if negrita or cursiva:
            for ruta in candidatos:
                nombre = ruta.stem.lower()
                es_negrita = any(p in nombre for p in ("bold", "bd", "black"))
                es_cursiva = any(p in nombre for p in ("italic", "oblique", "it"))
                if es_negrita == bool(negrita) and es_cursiva == bool(cursiva):
                    return str(ruta)
            return None
        for ruta in candidatos:
            nombre = ruta.stem.lower()
            if not any(p in nombre for p in ("bold", "italic", "oblique")):
                return str(ruta)
        return str(candidatos[0])
    return None


class _Trabajador(QObject):
    terminado = Signal(str, object)
    error = Signal(str)

    def __init__(self, funcion, valores):
        super().__init__()
        self._funcion = funcion
        self._valores = valores

    def ejecutar(self):
        try:
            mensaje, ruta = self._funcion(self._valores)
        except ErrorPDF as exc:
            self.error.emit(str(exc))
        except Exception as exc:
            self.error.emit(f"Ocurrió un error inesperado: {exc}")
        else:
            self.terminado.emit(mensaje, ruta)


class PanelEditorPDF(QWidget):
    def __init__(self, definicion, al_volver):
        super().__init__()
        self.definicion = definicion
        self.id = definicion["id"]
        self.color = color_categoria(definicion.get("categoria", "editar"))
        self._tema = "claro"
        self._ruta = None
        self._pagina = 0
        self._total = 0
        self._elementos = []  # todos, con "pagina" base 1
        self._elegido = None  # índice en _elementos
        self._modo = "seleccionar"
        self._imagen_pendiente = None
        self._spans = []
        self._hilo = None
        self._trabajador = None
        self._actualizando = False
        self._pdf_cargado = False
        self._portapapeles = None
        self._historial = Historial()
        self._botones_icono = []  # (botón, nombre) para recolorear
        self._inline_nuevo = None
        self._color_resaltado = "#fde047"
        self._firma_riel = None
        self._riel_permitido = False
        self._riel_visible = True  # visible de primeras (v1.1)
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(self._crear_encabezado(al_volver))
        layout.addWidget(self._crear_barra_modos())
        layout.addWidget(self._crear_fila_contextual())
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(12)
        cuerpo.addWidget(self._crear_riel(), 0)
        cuerpo.addWidget(self._crear_centro(), 1)
        cuerpo.addWidget(self._crear_opciones(), 0)
        layout.addLayout(cuerpo, 1)
        self._atajos = instalar_atajos(self, {
            "Delete": lambda: self._atajo("eliminar"),
            "Ctrl+D": lambda: self._atajo("duplicar"),
            "Ctrl+C": lambda: self._atajo("copiar"),
            "Ctrl+V": lambda: self._atajo("pegar"),
            "Left": lambda: self._atajo_mover(-1, 0),
            "Right": lambda: self._atajo_mover(1, 0),
            "Up": lambda: self._atajo_mover(0, -1),
            "Down": lambda: self._atajo_mover(0, 1),
            "Shift+Left": lambda: self._atajo_mover(-10, 0),
            "Shift+Right": lambda: self._atajo_mover(10, 0),
            "Shift+Up": lambda: self._atajo_mover(0, -10),
            "Shift+Down": lambda: self._atajo_mover(0, 10),
            "Escape": self._atajo_escape,
            "PgUp": lambda: self._atajo_pagina(-1),
            "PgDown": lambda: self._atajo_pagina(1),
            "Ctrl++": lambda: self._atajo_zoom(1.25),
            "Ctrl+=": lambda: self._atajo_zoom(1.25),
            "Ctrl+-": lambda: self._atajo_zoom(1 / 1.25),
            "Ctrl+0": self._atajo_ajustar,
            "Ctrl+Z": self._deshacer,
            "Ctrl+Y": self._rehacer,
            "Ctrl+Shift+Z": self._rehacer,
            "Ctrl+S": self._atajo_guardar,
            "Ctrl+A": self._atajo_todos,
            "Ctrl+\\": self._alternar_riel,
            "Home": lambda: self._atajo_extremo(1),
            "End": lambda: self._atajo_extremo(None),
        })
        self.actualizar_preview()

    # --- estructura ---------------------------------------------------------
    def _crear_encabezado(self, al_volver):
        fila = QHBoxLayout()
        fila.setSpacing(12)
        boton_volver = QPushButton("← Todas las herramientas")
        boton_volver.setMinimumHeight(44)
        boton_volver.clicked.connect(al_volver)
        fila.addWidget(boton_volver)
        icono = QLabel()
        icono.setPixmap(pixmap_icono(self.id, "editar", 44))
        icono.setFixedSize(44, 44)
        fila.addWidget(icono)
        textos = QVBoxLayout()
        textos.setSpacing(0)
        titulo = QLabel("Editar PDF")
        titulo.setStyleSheet("font-size: 21px; font-weight: 800;")
        descripcion = QLabel(
            "Añade texto, imágenes, formas y dibujos, o toca un texto "
            "del documento para cambiarlo.")
        descripcion.setWordWrap(True)
        self._descripcion_encabezado = descripcion
        textos.addWidget(titulo)
        textos.addWidget(descripcion)
        fila.addLayout(textos, 1)
        privacidad = QLabel(
            "Todo se procesa en esta computadora.\nTu original nunca se sobrescribe.")
        self._privacidad_encabezado = privacidad
        fila.addWidget(privacidad)
        contenedor = QWidget()
        contenedor.setLayout(fila)
        return contenedor

    def _boton_icono(self, nombre, ayuda, accion, tamano=26):
        boton = QPushButton()
        boton.setObjectName("botonIcono")
        boton.setIcon(icono_linea(
            nombre, tokens(self._tema)["texto"], tamano))
        boton.setIconSize(boton.iconSize().__class__(tamano, tamano))
        boton.setFixedSize(48, 48)
        boton.setToolTip(ayuda)
        boton.setAccessibleName(ayuda)
        boton.setCursor(Qt.CursorShape.PointingHandCursor)
        boton.clicked.connect(accion)
        self._botones_icono.append((boton, nombre))
        return boton

    def _crear_barra_modos(self):
        marco = QFrame()
        marco.setObjectName("panelCentro")
        fila = QHBoxLayout(marco)
        fila.setContentsMargins(10, 4, 10, 4)
        fila.setSpacing(4)
        self._botones_modo = {}
        principales = [m for m in MODOS if not m[0].startswith("forma_")]
        for modo, texto, icono, atajo, _ayuda in principales:
            boton = self._boton_icono(
                icono, f"{texto} ({atajo})",
                lambda _=False, m=modo: self._pedir_modo(m))
            self._botones_modo[modo] = boton
            fila.addWidget(boton)
        boton_formas = self._boton_icono(
            "formas", "Formas (F)",
            lambda: self._cambiar_modo(
                self._modo if self._modo.startswith("forma_")
                else "forma_rectangulo"))
        self._botones_modo["formas"] = boton_formas
        fila.addWidget(boton_formas)
        fila.addStretch(1)
        self.boton_deshacer = self._boton_icono(
            "deshacer", "Deshacer (Ctrl+Z)", self._deshacer)
        self.boton_rehacer = self._boton_icono(
            "rehacer", "Rehacer (Ctrl+Y)", self._rehacer)
        fila.addWidget(self.boton_deshacer)
        fila.addWidget(self.boton_rehacer)
        return marco

    def _crear_fila_contextual(self):
        """Segunda fila que cambia según herramienta/elemento elegido."""
        marco = QFrame()
        marco.setObjectName("panelCentro")
        fila = QHBoxLayout(marco)
        fila.setContentsMargins(10, 4, 10, 4)
        fila.setSpacing(6)
        self._contextuales = {}

        def registrar(clave, widget):
            self._contextuales.setdefault(clave, []).append(widget)
            fila.addWidget(widget)
            return widget

        # Formas: tipo
        self._botones_forma = {}
        for modo, texto, icono, _atajo, _ayuda in MODOS:
            if modo.startswith("forma_"):
                boton = self._boton_icono(
                    icono, texto,
                    lambda _=False, m=modo: self._cambiar_modo(m))
                self._botones_forma[modo] = boton
                registrar("forma", boton)
        # Texto: fuente, tamaño, B/I/U, alineación
        self.combo_fuente = QComboBox()
        self.combo_fuente.setEditable(True)
        self.combo_fuente.setMinimumHeight(44)
        self.combo_fuente.setToolTip("Tipografía")
        familias = ["Segoe UI", "Arial", "Times New Roman", "Georgia",
                    "Courier New"] + fuentes_autograficas()
        for familia in dict.fromkeys(familias):
            if familia in QFontDatabase.families() or familia in (
                    "Segoe UI", "Arial", "Times New Roman", "Courier New"):
                self.combo_fuente.addItem(familia, familia)
                indice = self.combo_fuente.count() - 1
                fuente_item = QFont(familia)
                fuente_item.setPixelSize(16)
                self.combo_fuente.setItemData(
                    indice, fuente_item, Qt.ItemDataRole.FontRole)
        self.combo_fuente.currentTextChanged.connect(self._al_cambiar_fuente)
        registrar("texto", self.combo_fuente)
        self.spin_tamano = QDoubleSpinBox()
        self.spin_tamano.setRange(6, 96)
        self.spin_tamano.setValue(14)
        self.spin_tamano.setSuffix(" pt")
        self.spin_tamano.setMinimumHeight(44)
        self.spin_tamano.setToolTip("Tamaño de letra")
        self.spin_tamano.valueChanged.connect(self._al_cambiar_tamano)
        registrar("texto", self.spin_tamano)
        self._botones_estilo = {}
        for clave, letra, ayuda in (
                ("negrita", "B", "Negrita (Ctrl+B)"),
                ("cursiva", "I", "Cursiva (Ctrl+I)"),
                ("subrayado", "U", "Subrayado (Ctrl+U)")):
            boton = QPushButton(letra)
            boton.setObjectName("botonIcono")
            boton.setFixedSize(48, 48)
            boton.setCheckable(True)
            boton.setToolTip(ayuda)
            boton.setAccessibleName(ayuda)
            fuente = QFont()
            fuente.setPixelSize(18)
            fuente.setBold(clave == "negrita")
            fuente.setItalic(clave == "cursiva")
            fuente.setUnderline(clave == "subrayado")
            boton.setFont(fuente)
            boton.toggled.connect(
                lambda activo, c=clave: self._al_cambiar_estilo(c, activo))
            self._botones_estilo[clave] = boton
            registrar("texto", boton)
        self._botones_alineacion = {}
        for valor, icono, ayuda in (
                (0, "alinear_izquierda", "Alinear a la izquierda"),
                (1, "alinear_centro", "Centrar"),
                (2, "alinear_derecha", "Alinear a la derecha")):
            boton = self._boton_icono(
                icono, ayuda,
                lambda _=False, v=valor: self._al_cambiar_alineacion(v))
            self._botones_alineacion[valor] = boton
            registrar("texto", boton)
        # Color (texto, forma y dibujo)
        self.boton_color = self._boton_icono(
            "color", "Color", self._elegir_color)
        registrar("color", self.boton_color)
        self.muestra_color = QLabel()
        self.muestra_color.setFixedSize(34, 34)
        registrar("color", self.muestra_color)
        # Resaltado: colores a elegir
        registrar("resaltado", QLabel("Resaltado:"))
        self.muestras_resaltado = []
        for nombre, color in (("amarillo", "#fde047"), ("verde", "#86efac"),
                              ("rosa", "#f9a8d4"), ("azul", "#93c5fd")):
            muestra = QPushButton()
            muestra.setObjectName("botonIcono")
            muestra.setFixedSize(44, 44)
            muestra.setToolTip(f"Resaltado {nombre}")
            muestra.setAccessibleName(f"Resaltado {nombre}")
            muestra.setCheckable(True)
            muestra.setChecked(color == self._color_resaltado)
            muestra.setStyleSheet(
                f"QPushButton {{ background: {color}; border-radius: 9px;"
                " border: 2px solid transparent; }"
                "QPushButton:checked { border: 2px solid #0f766e; }"
                "QPushButton:hover { border: 2px solid #64748b; }")
            muestra.clicked.connect(
                lambda _c=False, c=color: self._elegir_color_resaltado(c))
            registrar("resaltado", muestra)
            self.muestras_resaltado.append((color, muestra))
        # Grosor (forma y dibujo)
        etiqueta_grosor = QLabel("Grosor")
        registrar("grosor", etiqueta_grosor)
        self.spin_grosor = QDoubleSpinBox()
        self.spin_grosor.setRange(0.5, 20)
        self.spin_grosor.setValue(2.5)
        self.spin_grosor.setSingleStep(0.5)
        self.spin_grosor.setMinimumHeight(44)
        self.spin_grosor.setToolTip("Grosor del trazo")
        self.spin_grosor.valueChanged.connect(self._al_cambiar_grosor)
        registrar("grosor", self.spin_grosor)
        self.ayuda_modo = QLabel("")
        self.ayuda_modo.setWordWrap(True)
        fila.addWidget(self.ayuda_modo, 1)
        self.boton_eliminar_ctx = self._boton_icono(
            "eliminar", "Eliminar elemento (Supr)", self._eliminar_elegido)
        registrar("eliminar", self.boton_eliminar_ctx)
        self._marco_contextual = marco
        return marco

    def _actualizar_contextual(self):
        elemento = self._elemento_elegido()
        tipo = elemento["tipo"] if elemento else None
        modo = self._modo
        mostrar = {
            "forma": modo.startswith("forma_") or tipo == "forma",
            "texto": modo == "texto" or tipo in ("texto", "reemplazo"),
            "color": modo in ("texto", "dibujo") or modo.startswith("forma_")
            or tipo in ("texto", "reemplazo", "forma", "dibujo"),
            "grosor": modo == "dibujo" or modo.startswith("forma_")
            or tipo in ("forma", "dibujo"),
            "eliminar": elemento is not None,
            "resaltado": modo == "resaltado" or tipo == "resaltado",
        }
        for clave, widgets in self._contextuales.items():
            for widget in widgets:
                widget.setVisible(mostrar.get(clave, False))
        for clave, boton in self._botones_forma.items():
            boton.setProperty(
                "activa", "true" if clave == modo else "false")
            boton.style().unpolish(boton)
            boton.style().polish(boton)
        if mostrar["resaltado"]:
            color_actual = (elemento.get("color") if tipo == "resaltado"
                            else self._color_resaltado) or "#fde047"
            for c, muestra in self.muestras_resaltado:
                muestra.setChecked(c == color_actual)
        if hasattr(self, "boton_deshacer"):
            self.boton_deshacer.setEnabled(self._historial.puede_deshacer)
            self.boton_rehacer.setEnabled(self._historial.puede_rehacer)

    def _crear_riel(self):
        # Botón pegado al propio panel, a un lado (v1.1), visible de
        # primeras; solo se quita cuando el usuario lo pide.
        contenedor = QWidget()
        fila = QHBoxLayout(contenedor)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(6)
        self.boton_riel = self._boton_icono(
            "panel",
            "Mostrar/ocultar las páginas de la izquierda (Ctrl+\\)",
            self._alternar_riel)
        self.boton_riel.setCheckable(True)
        self.boton_riel.setChecked(self._riel_visible)
        self.boton_riel.setFixedSize(40, 48)
        self.boton_riel.hide()
        fila.addWidget(self.boton_riel, 0, Qt.AlignmentFlag.AlignTop)
        marco = QFrame()
        marco.setObjectName("riel")
        columna = QVBoxLayout(marco)
        columna.setContentsMargins(8, 10, 8, 10)
        columna.setSpacing(8)
        etiqueta = QLabel("Páginas")
        etiqueta.setStyleSheet("font-weight: 800; font-size: 14px;")
        etiqueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        columna.addWidget(etiqueta)
        self.riel = TiraMiniaturas(vertical=True)
        self.riel.itemClicked.connect(
            lambda item: self._ir_a_pagina(
                item.data(Qt.ItemDataRole.UserRole) + 1))
        columna.addWidget(self.riel, 1)
        self._marco_riel = marco
        marco.hide()
        fila.addWidget(marco)
        return contenedor

    def _fijar_riel_permitido(self, permitido):
        self._riel_permitido = bool(permitido)
        self._marco_riel.setVisible(
            self._riel_permitido and self._riel_visible)
        if hasattr(self, "boton_riel"):
            self.boton_riel.setVisible(self._riel_permitido)
            self.boton_riel.setChecked(self._riel_visible)

    def _alternar_riel(self):
        self._riel_visible = not self._riel_visible
        self._fijar_riel_permitido(self._riel_permitido)

    def _crear_centro(self):
        marco = QFrame()
        marco.setObjectName("panelCentro")
        columna = QVBoxLayout(marco)
        columna.setContentsMargins(12, 10, 12, 12)
        columna.setSpacing(8)
        # Sin franja informativa (v1.1): solo errores/avisos.
        self.info_preview = InfoPreview()
        columna.addWidget(self.info_preview)
        self.lienzo = LienzoPagina()
        self.lienzo.elemento_creado.connect(self._al_crear_elemento)
        self.lienzo.elemento_seleccionado.connect(self._al_seleccionar_en_lienzo)
        self.lienzo.elemento_movido.connect(self._al_mover_elemento)
        self.lienzo.elemento_rotado.connect(self._al_girar_elemento_asa)
        self.lienzo.texto_existente_clicado.connect(self._al_tocar_texto)
        self.lienzo.texto_existente_doble_clic.connect(
            lambda punto: self._al_tocar_texto(punto, editar=True))
        self.lienzo.set_scroll_paginas(True)
        self.lienzo.pagina_pedida.connect(
            lambda delta: self._ir_a_pagina(self._pagina + 1 + delta))
        self.lienzo.arrastre_iniciado.connect(self._registrar_historial)
        self.lienzo.edicion_inline_iniciada.connect(
            lambda _i: self._registrar_historial())
        self.lienzo.texto_inline_confirmado.connect(
            self._al_confirmar_inline)
        self.lienzo.texto_inline_cancelado.connect(
            self._al_cancelar_inline)
        self.lienzo.menu_elemento.connect(self._menu_elemento)
        self.lienzo.zoom_cambiado.connect(self._al_cambiar_zoom)
        self.lienzo.pagina_actual_cambiada.connect(
            self._al_cambiar_pagina_flujo)
        self.lienzo.arrastre_scroll_terminado.connect(
            self._al_soltar_barra_scroll)
        self.lienzo.setAcceptDrops(True)
        self.lienzo.installEventFilter(self)
        self._contenedor_lienzo = QWidget()
        caja = QVBoxLayout(self._contenedor_lienzo)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.addWidget(self.lienzo)
        self.barra_visor = BarraVisor(self._contenedor_lienzo)
        self.barra_visor.pagina_anterior.connect(
            lambda: self._ir_a_pagina(self._pagina))
        self.barra_visor.pagina_siguiente.connect(
            lambda: self._ir_a_pagina(self._pagina + 2))
        self.barra_visor.ir_a_pagina.connect(self._ir_a_pagina)
        self.barra_visor.zoom_menos.connect(
            lambda: self.lienzo.zoom_relativo(1 / 1.25))
        self.barra_visor.zoom_mas.connect(
            lambda: self.lienzo.zoom_relativo(1.25))
        self.barra_visor.ajustar_pedido.connect(self._alternar_ajuste)
        self.barra_visor.porcentaje_pedido.connect(
            self.lienzo.fijar_porcentaje_zoom)
        self.barra_visor.raise_()
        columna.addWidget(self._contenedor_lienzo, 1)
        return marco

    def _crear_opciones(self):
        marco = QFrame()
        marco.setObjectName("panelOpciones")
        marco.setFixedWidth(348)
        self._marco_opciones = marco
        columna = QVBoxLayout(marco)
        columna.setContentsMargins(18, 16, 18, 16)
        columna.setSpacing(12)
        titulo = QLabel("Editar PDF")
        titulo.setStyleSheet("font-size: 19px; font-weight: 800;")
        columna.addWidget(titulo)

        interior = QWidget()
        interior.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        controles = QVBoxLayout(interior)
        controles.setContentsMargins(0, 0, 4, 0)
        controles.setSpacing(10)

        self.zona_pdf = QPushButton("Arrastra tu PDF aquí\no haz clic para elegirlo")
        self.zona_pdf.setObjectName("zonaSoltar")
        self.zona_pdf.setMinimumHeight(76)
        self.zona_pdf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zona_pdf.clicked.connect(self._elegir_pdf)
        self.zona_pdf.setAcceptDrops(True)
        self.zona_pdf.installEventFilter(self)
        controles.addWidget(self.zona_pdf)
        self.etiqueta_archivo = QLabel("Todavía no elegiste archivo.")
        self.etiqueta_archivo.setWordWrap(True)
        controles.addWidget(self.etiqueta_archivo)

        # Lista de elementos agrupada por página, con eliminar por fila.
        fila_lista = QHBoxLayout()
        etiqueta_lista = QLabel("Elementos")
        etiqueta_lista.setStyleSheet("font-weight: 800;")
        fila_lista.addWidget(etiqueta_lista, 1)
        boton_todos = QPushButton("Eliminar todos")
        boton_todos.setObjectName("botonDiscreto")
        boton_todos.setMinimumHeight(44)
        boton_todos.clicked.connect(self._eliminar_todos)
        fila_lista.addWidget(boton_todos)
        controles.addLayout(fila_lista)
        self.lista_elementos = QListWidget()
        self.lista_elementos.setMinimumHeight(180)
        self.lista_elementos.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection)
        self.lista_elementos.currentRowChanged.connect(
            self._al_elegir_en_lista)
        controles.addWidget(self.lista_elementos)
        fila_capas = QHBoxLayout()
        fila_capas.addStretch(1)
        for icono, ayuda, accion in (
            ("frente", "Traer al frente", lambda: self._reordenar_capa(1)),
            ("atras", "Enviar atrás", lambda: self._reordenar_capa(-1)),
        ):
            fila_capas.addWidget(self._boton_icono(icono, ayuda, accion))
        controles.addLayout(fila_capas)

        nota = QLabel(
            "Editar texto del documento: doble clic sobre el texto y "
            "escribe encima. La fuente exacta puede no coincidir y si "
            "el texto nuevo es más largo puede no caber como en Word. "
            "En escaneados sin texto no hay nada que editar, pero sí "
            "puedes añadir encima."
        )
        nota.setWordWrap(True)
        controles.addWidget(nota)
        controles.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(interior)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        columna.addWidget(scroll, 1)

        # Sin apartado de salida: al guardar se abre el explorador.
        self._salida = None

        self.estado = QLabel("")
        self.estado.setObjectName("estado")
        self.estado.setWordWrap(True)
        self.estado.hide()
        columna.addWidget(self.estado)

        self.boton_ejecutar = QPushButton("Guardar cambios")
        self.boton_ejecutar.setMinimumHeight(58)
        self.boton_ejecutar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ejecutar.setStyleSheet(
            f"QPushButton {{ background: {self.color}; color: white;"
            " border: none; border-radius: 14px; font-size: 18px;"
            " font-weight: 800; padding: 12px; }"
            "QPushButton:hover { border: 2.5px solid white; }"
            "QPushButton:disabled { background: #64748b; color: white; }"
        )
        self.boton_ejecutar.clicked.connect(self._ejecutar)
        columna.addWidget(self.boton_ejecutar)
        self._cambiar_modo("seleccionar")
        self._pintar_muestra("#17233b")
        return marco

    # --- tema / barra flotante ---------------------------------------------
    def aplicar_tema(self, nombre_tema):
        self._tema = nombre_tema
        self.lienzo.aplicar_tema(nombre_tema)
        self.riel.aplicar_tema(nombre_tema)
        for boton, nombre in self._botones_icono:
            boton.setIcon(icono_linea(
                nombre, tokens(nombre_tema)["texto"], 26))

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        ancho = self.width()
        if hasattr(self, "_marco_opciones"):
            self._marco_opciones.setFixedWidth(
                348 if ancho >= 1100 else max(252, min(320, ancho // 3)))
        if hasattr(self, "_privacidad_encabezado"):
            self._privacidad_encabezado.setVisible(ancho >= 1050)
            self._descripcion_encabezado.setVisible(ancho >= 760)
        # El riel no se oculta solo en ventana pequeña (v1.1).
        self._colocar_barra()

    def _colocar_barra(self):
        if not hasattr(self, "barra_visor"):
            return
        barra = self.barra_visor
        barra.adjustSize()
        contenedor = self._contenedor_lienzo
        barra.move(max((contenedor.width() - barra.width()) // 2, 4),
                   max(contenedor.height() - barra.height() - 14, 4))

    def _alternar_ajuste(self):
        estado = self.lienzo.alternar_ajuste()
        self.barra_visor.set_estado_ajuste(estado)

    def _actualizar_visibilidad_barra(self):
        self.barra_visor.setVisible(self._pdf_cargado)
        if self.barra_visor.isVisible():
            self.barra_visor.raise_()
            self._colocar_barra()

    def _al_cambiar_zoom(self, porcentaje):
        self.lienzo.set_info_pagina(self._pagina + 1, max(self._total, 1))
        self.barra_visor.actualizar(
            self._pagina + 1, max(self._total, 1), porcentaje)
        self.barra_visor.set_estado_ajuste(self.lienzo.ajuste_actual)
        self._colocar_barra()

    # --- archivos ------------------------------------------------------------
    def _elegir_pdf(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Elige un PDF", "", FILTRO_PDF)
        if ruta:
            self.cargar_pdf(ruta)

    def cargar_pdf(self, ruta):
        if ruta != self._ruta:
            self._elementos = []
            self._elegido = None
            self._pagina = 0
        self._ruta = ruta
        self.etiqueta_archivo.setText(f"Elegido: {Path(ruta).name}")
        self.zona_pdf.setText(
            "Arrastra otro PDF aquí\no haz clic para cambiarlo")
        if not self._salida:
            destino = Path(ruta)
            self._salida = str(
                destino.with_name(f"{destino.stem}_editado.pdf"))
        self.actualizar_preview()

    def _elegir_imagen(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Elige la imagen a añadir", "", FILTRO_IMAGEN)
        if ruta:
            self._imagen_pendiente = ruta
            self._cambiar_modo("imagen")
            return True
        return False

    def _pedir_modo(self, modo):
        # Añadir imagen abre directamente el explorador del sistema.
        if modo == "imagen":
            if not self._elegir_imagen():
                self._cambiar_modo("seleccionar")
            return
        self._cambiar_modo(modo)

    def _elegir_salida(self):
        """Explorador para guardar; None si el usuario cancela."""
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar como", self._salida or "", FILTRO_PDF)
        if not ruta:
            return None
        if not ruta.lower().endswith(".pdf"):
            ruta += ".pdf"
        self._salida = ruta
        return ruta

    def _resaltar_soltar(self, activo):
        if hasattr(self, "zona_pdf"):
            self.zona_pdf.setProperty(
                "arrastrando", "true" if activo else "false")
            self.zona_pdf.style().unpolish(self.zona_pdf)
            self.zona_pdf.style().polish(self.zona_pdf)

    def eventFilter(self, objeto, evento):
        if evento.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if evento.mimeData().hasUrls():
                self._resaltar_soltar(True)
                evento.acceptProposedAction()
                return True
        elif evento.type() == QEvent.Type.DragLeave:
            self._resaltar_soltar(False)
        elif evento.type() == QEvent.Type.Drop:
            self._resaltar_soltar(False)
            self.dropEvent(evento)
            return True
        return super().eventFilter(objeto, evento)

    def dragEnterEvent(self, evento):
        if evento.mimeData().hasUrls():
            self._resaltar_soltar(True)
            evento.acceptProposedAction()

    def dragLeaveEvent(self, evento):
        self._resaltar_soltar(False)
        super().dragLeaveEvent(evento)

    def dropEvent(self, evento):
        self._resaltar_soltar(False)
        rutas = [u.toLocalFile() for u in evento.mimeData().urls()
                 if u.toLocalFile()]
        pdfs = [r for r in rutas if r.lower().endswith(".pdf")]
        if pdfs:
            self.cargar_pdf(pdfs[0])
        evento.acceptProposedAction()

    # --- modos y elementos ----------------------------------------------------
    def _cambiar_modo(self, modo):
        self._modo = modo
        for clave, boton in self._botones_modo.items():
            activa = clave == modo or (
                clave == "formas" and modo.startswith("forma_"))
            boton.setProperty("activa", "true" if activa else "false")
            boton.style().unpolish(boton)
            boton.style().polish(boton)
        self.ayuda_modo.setText(
            next(ayuda for m, _t, _i, _a, ayuda in MODOS if m == modo))
        self.lienzo.set_herramienta_editor(modo, self._imagen_pendiente)
        self._actualizar_contextual()

    def _elementos_pagina(self):
        return [e for e in self._elementos if e["pagina"] == self._pagina + 1]

    def _elegir_color_resaltado(self, color):
        self._color_resaltado = color
        for c, muestra in self.muestras_resaltado:
            muestra.setChecked(c == color)
        elegido = self._elemento_elegido()
        if elegido is not None and elegido.get("tipo") == "resaltado":
            self._registrar_historial()
            elegido["color"] = color
            self._refrescar(solo_lista=True)

    def _al_girar_elemento_asa(self, indice_pagina, grados):
        # El lienzo ya giró el elemento; aquí solo se sincroniza la lista.
        de_pagina = self._elementos_pagina()
        if 0 <= indice_pagina < len(de_pagina):
            self._elegido = self._elementos.index(de_pagina[indice_pagina])
        self._refrescar(solo_lista=True)

    def _al_crear_elemento(self, elemento):
        self._registrar_historial()
        elemento = dict(elemento)
        elemento["pagina"] = self._pagina + 1
        if elemento["tipo"] == "resaltado":
            elemento["color"] = self._color_resaltado
        if elemento["tipo"] in ("texto", "forma", "dibujo"):
            # Color/grosor/fuente actuales del panel.
            elemento["color"] = self._color_actual()
            if elemento["tipo"] in ("forma", "dibujo"):
                elemento["grosor"] = self.spin_grosor.value()
            if elemento["tipo"] == "texto":
                elemento["tamano"] = self.spin_tamano.value()
                elemento["fuente"] = self.combo_fuente.currentText()
                for clave, boton in self._botones_estilo.items():
                    elemento[clave] = boton.isChecked()
                elemento["fuente_archivo"] = _archivo_de_fuente(
                    self.combo_fuente.currentText(),
                    elemento.get("negrita"), elemento.get("cursiva"))
        self._elementos.append(elemento)
        self._elegido = len(self._elementos) - 1
        if elemento["tipo"] in ("texto", "imagen", "forma"):
            # Recién puesto, lo natural es poder arrastrarlo de inmediato.
            self._cambiar_modo("seleccionar")
        self._refrescar()
        if elemento["tipo"] == "texto":
            # Cuadro nuevo en azul, listo para escribir de inmediato.
            self._inline_nuevo = self._elegido
            self.lienzo.iniciar_edicion_inline(
                self._elementos_pagina().index(elemento))

    def _al_seleccionar_en_lienzo(self, indice_pagina):
        if indice_pagina is None:
            self._elegido = None
        else:
            de_pagina = self._elementos_pagina()
            if 0 <= indice_pagina < len(de_pagina):
                self._elegido = self._elementos.index(de_pagina[indice_pagina])
        self._refrescar(solo_lista=True)

    def _al_mover_elemento(self, indice_pagina, rect):
        de_pagina = self._elementos_pagina()
        if 0 <= indice_pagina < len(de_pagina):
            elemento = de_pagina[indice_pagina]
            if elemento["tipo"] != "dibujo":
                elemento["rect"] = tuple(rect)

    def _al_tocar_texto(self, punto, editar=False):
        """Clic sobre texto existente: lo convierte en elemento editable."""
        x, y = punto
        candidatos = [
            s for s in self._spans
            if s["rect"][0] - 2 <= x <= s["rect"][2] + 2
            and s["rect"][1] - 2 <= y <= s["rect"][3] + 2
        ]
        if not candidatos:
            self.info_preview.setText(
                "Ahí no hay texto editable. Si es un escaneo, usa "
                "«Añadir texto» para escribir encima.")
            return
        span = min(candidatos,
                   key=lambda s: (s["rect"][2] - s["rect"][0])
                   * (s["rect"][3] - s["rect"][1]))
        # Si ya se está editando ese mismo texto, solo elegirlo.
        for indice, elemento in enumerate(self._elementos):
            if elemento["tipo"] == "reemplazo" \
                    and elemento["pagina"] == self._pagina + 1 \
                    and tuple(elemento["rect_original"]) == tuple(span["rect"]):
                self._elegido = indice
                self._refrescar()
                if editar:
                    self.lienzo.iniciar_edicion_inline(
                        self._elementos_pagina().index(
                            self._elementos[indice]))
                return
        self._registrar_historial()
        self._elementos.append({
            "tipo": "reemplazo",
            "pagina": self._pagina + 1,
            "rect_original": tuple(span["rect"]),
            "rect": tuple(span["rect"]),
            "texto": span["texto"],
            "tamano": span["tamano"],
            "color": span["color"],
            "fuente": span["fuente"] or "helv",
            "fuente_archivo": _archivo_de_fuente(span["fuente"]),
        })
        self._elegido = len(self._elementos) - 1
        self._refrescar()
        if editar:
            self.lienzo.iniciar_edicion_inline(
                self._elementos_pagina().index(self._elementos[-1]))

    # --- menú contextual (clic derecho) y atajos ------------------------------
    def _menu_elemento(self, indice_pagina, pos_global):
        de_pagina = self._elementos_pagina()
        if not (0 <= indice_pagina < len(de_pagina)):
            return
        self._elegido = self._elementos.index(de_pagina[indice_pagina])
        self._refrescar(solo_lista=True)
        indice = self._elegido
        menu = crear_menu_contextual(self, [
            ("Girar 90°", "R", lambda: self._girar_elegido()),
            ("Duplicar", "Ctrl+D", lambda: self._duplicar_elegido()),
            ("Copiar", "Ctrl+C", lambda: self._copiar_elegido()),
            ("Pegar", "Ctrl+V", lambda: self._pegar(),
             self._portapapeles is not None),
            None,
            ("Traer al frente", None, lambda: self._reordenar_capa(1),
             indice < len(self._elementos) - 1),
            ("Enviar atrás", None, lambda: self._reordenar_capa(-1),
             indice > 0),
            None,
            ("Eliminar", "Delete", lambda: self._eliminar_elegido()),
        ])
        menu.exec(pos_global)

    def _girar_elegido(self):
        elemento = self._elemento_elegido()
        if elemento is not None:
            self._registrar_historial()
            girar_elemento(elemento)
            self._refrescar()

    def _duplicar_elegido(self):
        elemento = self._elemento_elegido()
        if elemento is None:
            return
        self._registrar_historial()
        nuevo = copia_elemento(
            elemento, 18, 18,
            self.lienzo.ancho_pagina_pts, self.lienzo.alto_pagina_pts)
        self._elementos.append(nuevo)
        self._elegido = len(self._elementos) - 1
        self._refrescar()

    def _copiar_elegido(self):
        elemento = self._elemento_elegido()
        if elemento is not None:
            self._portapapeles = copy.deepcopy(elemento)

    def _pegar(self):
        if self._portapapeles is None:
            return
        self._registrar_historial()
        nuevo = copia_elemento(
            self._portapapeles, 18, 18,
            self.lienzo.ancho_pagina_pts, self.lienzo.alto_pagina_pts)
        nuevo["pagina"] = self._pagina + 1
        self._elementos.append(nuevo)
        self._elegido = len(self._elementos) - 1
        self._refrescar()

    def _atajo(self, accion):
        if foco_en_campo():
            return
        {"eliminar": self._eliminar_elegido,
         "duplicar": self._duplicar_elegido,
         "copiar": self._copiar_elegido,
         "pegar": self._pegar}[accion]()

    def _atajo_mover(self, dx, dy):
        if foco_en_campo():
            return
        elemento = self._elemento_elegido()
        if elemento is not None:
            desplazar_elemento(
                elemento, dx, dy,
                self.lienzo.ancho_pagina_pts, self.lienzo.alto_pagina_pts)
            self._refrescar(solo_lista=True)

    def _atajo_escape(self):
        if self.lienzo.editando_inline:
            self.lienzo.cancelar_edicion_inline()
            return
        if foco_en_campo():
            self.setFocus()
            return
        self._elegido = None
        self._refrescar(solo_lista=True)

    def _atajo_pagina(self, delta):
        if foco_en_campo() or not self._pdf_cargado:
            return
        self._ir_a_pagina(self._pagina + 1 + delta)

    def _atajo_zoom(self, multiplicador):
        if foco_en_campo() or not self._pdf_cargado:
            return
        self.lienzo.zoom_relativo(multiplicador)

    def _atajo_ajustar(self):
        if foco_en_campo() or not self._pdf_cargado:
            return
        self._alternar_ajuste()

    def keyPressEvent(self, evento):
        if foco_en_campo():
            return super().keyPressEvent(evento)
        ctrl = bool(evento.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if ctrl and evento.key() in (
                Qt.Key.Key_B, Qt.Key.Key_I, Qt.Key.Key_U):
            clave = {Qt.Key.Key_B: "negrita", Qt.Key.Key_I: "cursiva",
                     Qt.Key.Key_U: "subrayado"}[evento.key()]
            boton = self._botones_estilo[clave]
            boton.setChecked(not boton.isChecked())
            evento.accept()
            return
        if not evento.modifiers():
            modos_tecla = {
                Qt.Key.Key_V: "seleccionar", Qt.Key.Key_T: "texto",
                Qt.Key.Key_D: "dibujo", Qt.Key.Key_F: "forma_rectangulo",
                Qt.Key.Key_H: "resaltado",
            }
            if evento.key() == Qt.Key.Key_R:
                self._girar_elegido()
                evento.accept()
                return
            if evento.key() == Qt.Key.Key_I:
                self._pedir_modo("imagen")
                evento.accept()
                return
            if evento.key() in modos_tecla:
                self._cambiar_modo(modos_tecla[evento.key()])
                evento.accept()
                return
        super().keyPressEvent(evento)

    # --- historial e inline --------------------------------------------------
    def _foto_estado(self):
        return (copy.deepcopy(self._elementos), self._elegido)

    def _registrar_historial(self):
        self._historial.registrar(self._foto_estado())
        self._actualizar_contextual()

    def _restaurar_estado(self, estado):
        self._elementos, self._elegido = estado
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["pagina"] != self._pagina + 1:
            self._pagina = elemento["pagina"] - 1
            self.actualizar_preview()
        else:
            self._refrescar()

    def _deshacer(self):
        if foco_en_campo():
            return
        estado = self._historial.deshacer(self._foto_estado())
        if estado is not None:
            self._restaurar_estado(estado)

    def _rehacer(self):
        if foco_en_campo():
            return
        estado = self._historial.rehacer(self._foto_estado())
        if estado is not None:
            self._restaurar_estado(estado)

    def _al_confirmar_inline(self, indice_pagina, texto):
        de_pagina = self._elementos_pagina()
        self._inline_nuevo = None
        if 0 <= indice_pagina < len(de_pagina):
            elemento = de_pagina[indice_pagina]
            self._elegido = self._elementos.index(elemento)
            if not texto.strip():
                # Cuadro vacío confirmado: se elimina, no se guarda basura.
                self._elementos.remove(elemento)
                self._elegido = None
        self._refrescar()

    def _al_cancelar_inline(self, indice_pagina, original):
        de_pagina = self._elementos_pagina()
        if self._inline_nuevo is not None and \
                0 <= indice_pagina < len(de_pagina):
            elemento = de_pagina[indice_pagina]
            if self._elementos.index(elemento) == self._inline_nuevo:
                # Esc en un cuadro recién creado sin escribir: se va.
                self._elementos.remove(elemento)
                self._elegido = None
        self._inline_nuevo = None
        self._refrescar()

    def _atajo_guardar(self):
        if not foco_en_campo() and self._elementos:
            self._ejecutar()

    def _atajo_todos(self):
        if foco_en_campo():
            return
        self.lista_elementos.setFocus()
        self.lista_elementos.selectAll()

    def _atajo_extremo(self, numero):
        if foco_en_campo() or not self._pdf_cargado:
            return
        self._ir_a_pagina(numero if numero else self._total)

    def _refrescar(self, solo_lista=False):
        if self._ruta and self._total:
            self.info_preview.setText(
                f"{Path(self._ruta).name} · página {self._pagina + 1} de "
                f"{self._total} · {len(self._elementos)} elemento(s) "
                "añadido(s). Doble clic en un texto para editarlo ahí.")
        de_pagina = self._elementos_pagina()
        elegido_pagina = None
        if self._elegido is not None and 0 <= self._elegido < len(self._elementos):
            elegido = self._elementos[self._elegido]
            if elegido in de_pagina:
                elegido_pagina = de_pagina.index(elegido)
        self.lienzo.set_elementos(de_pagina, elegido_pagina)
        self._actualizando = True
        try:
            self.lista_elementos.clear()
            self._filas_lista = {}
            pagina_actual = None
            for indice, elemento in enumerate(self._elementos):
                if elemento["pagina"] != pagina_actual:
                    pagina_actual = elemento["pagina"]
                    cabecera = QListWidgetItem(f"Página {pagina_actual}")
                    cabecera.setFlags(Qt.ItemFlag.NoItemFlags)
                    fuente_cab = QFont()
                    fuente_cab.setBold(True)
                    cabecera.setFont(fuente_cab)
                    self.lista_elementos.addItem(cabecera)
                nombre = NOMBRES_ELEMENTO.get(elemento["tipo"], elemento["tipo"])
                detalle = ""
                if elemento["tipo"] in ("texto", "reemplazo"):
                    detalle = f": {str(elemento.get('texto') or '')[:28]}"
                elif elemento["tipo"] == "forma":
                    detalle = f": {elemento.get('forma', '')}"
                elif elemento["tipo"] == "imagen":
                    detalle = f": {Path(str(elemento.get('imagen'))).name}"
                item = QListWidgetItem()
                self.lista_elementos.addItem(item)
                fila = self.lista_elementos.row(item)
                self._filas_lista[fila] = indice
                widget_fila = QWidget()
                caja_fila = QHBoxLayout(widget_fila)
                caja_fila.setContentsMargins(4, 0, 0, 0)
                caja_fila.setSpacing(4)
                etiqueta = QLabel(f"{nombre}{detalle}")
                caja_fila.addWidget(etiqueta, 1)
                boton_borrar = self._boton_icono(
                    "eliminar", "Eliminar este elemento",
                    lambda _=False, i=indice: self._eliminar_indice(i),
                    tamano=20)
                boton_borrar.setFixedSize(44, 44)
                caja_fila.addWidget(boton_borrar)
                item.setSizeHint(widget_fila.sizeHint())
                self.lista_elementos.setItemWidget(item, widget_fila)
                if indice == self._elegido:
                    self.lista_elementos.setCurrentRow(fila)
            self._cargar_propiedades()
        finally:
            self._actualizando = False
        self._actualizar_contextual()

    def _eliminar_indice(self, indice):
        if 0 <= indice < len(self._elementos):
            self._registrar_historial()
            self._elementos.pop(indice)
            self._elegido = None
            self._refrescar()

    def _elemento_elegido(self):
        if self._elegido is not None and 0 <= self._elegido < len(self._elementos):
            return self._elementos[self._elegido]
        return None

    def _cargar_propiedades(self):
        elemento = self._elemento_elegido()
        if elemento is None:
            return
        if elemento["tipo"] in ("texto", "reemplazo"):
            self.spin_tamano.setValue(float(elemento.get("tamano") or 14))
            for clave, boton in self._botones_estilo.items():
                boton.blockSignals(True)
                boton.setChecked(bool(elemento.get(clave)))
                boton.blockSignals(False)
            for valor, boton in self._botones_alineacion.items():
                boton.setProperty(
                    "activa",
                    "true" if int(elemento.get("alineacion") or 0) == valor
                    else "false")
                boton.style().unpolish(boton)
                boton.style().polish(boton)
            fuente = str(elemento.get("fuente") or "")
            if fuente:
                self.combo_fuente.setCurrentText(fuente)
        if elemento["tipo"] in ("forma", "dibujo"):
            self.spin_grosor.setValue(float(elemento.get("grosor") or 2.5))
        self._pintar_muestra(elemento.get("color") or "#17233b")

    def _pintar_muestra(self, color):
        self._color = color
        self.muestra_color.setStyleSheet(
            f"background: {color}; border: 1.5px solid #94a3b8;"
            " border-radius: 10px;")

    def _color_actual(self):
        return getattr(self, "_color", "#17233b")

    def _al_elegir_en_lista(self, fila):
        if self._actualizando or fila < 0:
            return
        indice = getattr(self, "_filas_lista", {}).get(fila)
        if indice is None:
            return
        self._elegido = indice
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["pagina"] != self._pagina + 1:
            self._pagina = elemento["pagina"] - 1
            self.actualizar_preview()
        else:
            self._refrescar()

    def _eliminar_elegido(self):
        # Con varios elegidos en la lista (Ctrl+A / Ctrl+clic) van todos.
        filas = [self._filas_lista.get(self.lista_elementos.row(item))
                 for item in self.lista_elementos.selectedItems()]
        indices = sorted({f for f in filas if f is not None}, reverse=True)
        if len(indices) > 1:
            self._registrar_historial()
            for indice in indices:
                if 0 <= indice < len(self._elementos):
                    self._elementos.pop(indice)
            self._elegido = None
            self._refrescar()
            return
        if self._elemento_elegido() is not None:
            self._registrar_historial()
            self._elementos.pop(self._elegido)
            self._elegido = None
            self._refrescar()

    def _eliminar_todos(self):
        if self._elementos:
            self._registrar_historial()
        self._elementos = []
        self._elegido = None
        self._refrescar()

    def _reordenar_capa(self, delta):
        indice = self._elegido
        if indice is None:
            return
        destino = indice + delta
        if 0 <= destino < len(self._elementos):
            self._registrar_historial()
            self._elementos[indice], self._elementos[destino] = \
                self._elementos[destino], self._elementos[indice]
            self._elegido = destino
            self._refrescar()

    # --- propiedades ------------------------------------------------------------
    def _al_cambiar_fuente(self, familia):
        if self._actualizando:
            return
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["tipo"] in ("texto", "reemplazo") \
                and elemento.get("fuente") != familia:
            self._registrar_historial()
            elemento["fuente"] = familia
            elemento["fuente_archivo"] = _archivo_de_fuente(
                familia, elemento.get("negrita"), elemento.get("cursiva"))
            self._refrescar(solo_lista=True)

    def _al_cambiar_tamano(self, valor):
        if self._actualizando:
            return
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["tipo"] in ("texto", "reemplazo") \
                and float(elemento.get("tamano") or 14) != float(valor):
            self._registrar_historial()
            elemento["tamano"] = float(valor)
            self._refrescar(solo_lista=True)
            self.lienzo._reposicionar_inline()

    def _al_cambiar_estilo(self, clave, activo):
        if self._actualizando:
            return
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["tipo"] in ("texto", "reemplazo"):
            self._registrar_historial()
            elemento[clave] = bool(activo)
            elemento["fuente_archivo"] = _archivo_de_fuente(
                elemento.get("fuente"), elemento.get("negrita"),
                elemento.get("cursiva"))
            self._refrescar(solo_lista=True)

    def _al_cambiar_alineacion(self, valor):
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["tipo"] in ("texto", "reemplazo"):
            self._registrar_historial()
            elemento["alineacion"] = int(valor)
            self._refrescar(solo_lista=True)

    def _al_cambiar_grosor(self, valor):
        if self._actualizando:
            return
        elemento = self._elemento_elegido()
        if elemento is not None and elemento["tipo"] in ("forma", "dibujo") \
                and float(elemento.get("grosor") or 2.5) != float(valor):
            self._registrar_historial()
            elemento["grosor"] = float(valor)
            self._refrescar(solo_lista=True)

    def _elegir_color(self):
        color = QColorDialog.getColor(
            QColor(self._color_actual()), self, "Color del elemento")
        if color.isValid():
            self._pintar_muestra(color.name())
            elemento = self._elemento_elegido()
            if elemento is not None and "color" in elemento:
                self._registrar_historial()
                elemento["color"] = color.name()
                self._refrescar(solo_lista=True)

    # --- vista previa -------------------------------------------------------------
    def _ir_a_pagina(self, numero):
        if self._total:
            self._pagina = min(max(numero - 1, 0), self._total - 1)
        self.actualizar_preview()
        # La página nueva entra desde arriba, con indicador visible.
        self.lienzo.aterrizar_arriba()

    def _al_cambiar_pagina_flujo(self, indice):
        if indice == self._pagina:
            return
        self._pagina = indice
        if self.lienzo.arrastrando_scroll:
            # Barra directa 1:1 (v1.1): lo ligero ahora, el refresco
            # pesado (render/spans) al soltar la barra.
            self.lienzo.set_info_pagina(indice + 1, max(self._total, 1))
            self.barra_visor.actualizar(
                indice + 1, max(self._total, 1),
                self.lienzo.porcentaje_zoom)
            if 0 <= indice < self.riel.count():
                self.riel.setCurrentRow(indice)
                self.riel.scrollToItem(self.riel.item(indice))
            self._preview_pendiente_barra = True
            return
        self.actualizar_preview()

    def _al_soltar_barra_scroll(self):
        if getattr(self, "_preview_pendiente_barra", False):
            self._preview_pendiente_barra = False
            self.actualizar_preview()

    def actualizar_preview(self):
        if not self._ruta:
            self._pdf_cargado = False
            self._actualizar_visibilidad_barra()
            self._fijar_riel_permitido(False)
            self.lienzo.set_mensaje(
                "Elige un PDF y aquí podrás editarlo:\nañadir texto, "
                "imágenes, formas y dibujos.")
            self.info_preview.setText(
                "Elige un PDF para empezar a editarlo sin subirlo a ningún servidor.")
            self.barra_visor.actualizar(1, 1, self.lienzo.porcentaje_zoom)
            self._colocar_barra()
            return
        info = info_pdf(self._ruta)
        if info is None:
            self._pdf_cargado = False
            self._actualizar_visibilidad_barra()
            self.lienzo.set_mensaje("No se pudo abrir ese archivo. ¿Seguro que es un PDF?")
            return
        self._total = info["paginas"]
        self._pagina = min(max(self._pagina, 0), max(self._total - 1, 0))
        if info["protegido"]:
            self._pdf_cargado = False
            self._actualizar_visibilidad_barra()
            self._fijar_riel_permitido(False)
            self.lienzo.set_mensaje(
                "Este PDF está protegido con contraseña.\n"
                "Desbloquéalo primero para poder editarlo.")
            self.info_preview.setText(
                f"{Path(self._ruta).name} · {self._total} página(s) · protegido: sí")
            return
        self._fijar_riel_permitido(True)
        firma = (self._ruta, self._total)
        if firma != self._firma_riel:
            self._firma_riel = firma
            self.riel.clear()
            # Todas las páginas (84/84), render perezoso de lo visible.
            for indice in range(self._total):
                self.riel.agregar_perezosa(
                    f"Página {indice + 1}", indice,
                    lambda i=indice: renderizar_pagina(
                        self._ruta, i, ancho_px=200)[0])
        self.riel.setCurrentRow(self._pagina)
        self.riel.scrollToItem(self.riel.item(self._pagina))
        pixmap = self.lienzo.pixmap_en_cache(self._pagina)
        if pixmap is not None:
            tamanos = tamanos_pdf(self._ruta)
            tamano = tamanos[self._pagina] \
                if self._pagina < len(tamanos) else None
        else:
            pixmap, tamano, _ = renderizar_pagina(
                self._ruta, self._pagina, ancho_px=1500)
        if pixmap is None:
            self._pdf_cargado = False
            self._actualizar_visibilidad_barra()
            self.lienzo.set_mensaje("No se pudo mostrar la página de este PDF.")
            return
        self._pdf_cargado = True
        self._actualizar_visibilidad_barra()
        self.lienzo.set_pagina(pixmap, tamano[0], tamano[1])
        # Scroll continuo con hojas separadas (v0.8): los elementos
        # quedan pegados a su página y clic en otra hoja la vuelve
        # actual para editar ahí.
        if self._total > 1:
            self.lienzo.set_flujo(
                self._total, self._pagina, tamanos_pdf(self._ruta),
                lambda i: renderizar_pagina(self._ruta, i, ancho_px=1500)[0])
        else:
            self.lienzo.quitar_flujo()
        self.lienzo.set_firma(None, None)
        self.lienzo.set_overlays([])
        try:
            self._spans = extraer_spans(self._ruta, self._pagina + 1)
        except ErrorPDF:
            self._spans = []
        self.lienzo.set_spans(self._spans)
        self.lienzo.set_info_pagina(self._pagina + 1, self._total)
        self._refrescar()
        self.barra_visor.actualizar(
            self._pagina + 1, self._total, self.lienzo.porcentaje_zoom)
        self._colocar_barra()
        # Texto fijo: la página actual la dice la barra del visor y
        # el indicador flotante; aquí no cambia al desplazar.
        self.info_preview.setText(
            f"{Path(self._ruta).name} · {self._total} página(s). "
            "Doble clic en un texto para editarlo ahí mismo; "
            "desplázate con la rueda como en Word.")

    # --- guardar ---------------------------------------------------------------------
    def _ejecutar(self):
        if not self._ruta:
            QMessageBox.warning(self, "Falta el PDF", "Primero elige el PDF a editar.")
            return
        if not self._elementos:
            QMessageBox.warning(
                self, "Sin cambios",
                "Todavía no agregaste ni editaste nada en el documento.")
            return
        if not self._salida:
            destino = Path(self._ruta)
            self._salida = str(destino.with_name(f"{destino.stem}_editado.pdf"))
        destino = self._elegir_salida()
        if destino is None:
            return  # canceló en el explorador: no se pierde el trabajo
        valores = {
            "entrada": self._ruta,
            "salida": destino,
            "elementos": [dict(e) for e in self._elementos],
        }

        def guardar(v):
            resultado = aplicar_edicion(v["entrada"], v["salida"], v["elementos"])
            mensaje = (
                f"Cambios guardados ({resultado['aplicados']} elemento(s)) en:\n"
                f"{resultado['ruta']}")
            for aviso in resultado["avisos"]:
                mensaje += f"\nAviso: {aviso}"
            return mensaje, resultado["ruta"]

        self.boton_ejecutar.setEnabled(False)
        self._poner_estado("proceso", "Guardando cambios…")
        self._hilo = QThread(self)
        self._trabajador = _Trabajador(guardar, valores)
        self._trabajador.moveToThread(self._hilo)
        self._hilo.started.connect(self._trabajador.ejecutar)
        self._trabajador.terminado.connect(self._al_terminar)
        self._trabajador.error.connect(self._al_error)
        self._trabajador.terminado.connect(self._hilo.quit)
        self._trabajador.error.connect(self._hilo.quit)
        self._hilo.start()

    def _poner_estado(self, clase, texto):
        self.estado.setProperty("estado", clase)
        self.estado.style().unpolish(self.estado)
        self.estado.style().polish(self.estado)
        self.estado.setText(texto)
        self.estado.show()

    def _al_terminar(self, mensaje, ruta):
        self.boton_ejecutar.setEnabled(True)
        self._poner_estado("exito", mensaje)
        QMessageBox.information(self, "Listo", mensaje)

    def _al_error(self, mensaje):
        self.boton_ejecutar.setEnabled(True)
        self._poner_estado("error", mensaje)
        QMessageBox.warning(self, "No se pudo", mensaje)
