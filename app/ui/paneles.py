"""Panel tipo editor: miniaturas a la izquierda, vista previa grande
al centro sobre fondo neutro y opciones a la derecha, con el botón
principal grande abajo a la derecha.

Menos botones a la vista: zona grande para arrastrar o hacer clic y
lo avanzado plegado. Al guardar se abre el explorador del sistema con
carpeta y nombre recomendados; el usuario decide al final (v0.7, sin
apartado «Se guardará como»).
Cada herramienta muestra antes de ejecutar cómo será el resultado (o
la mejor aproximación honesta: en Comprimir/PDF a Word se ve el
original con sus datos, porque el resultado exacto no se sabe sin
hacerlo).
"""

import copy
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QSizePolicy,
    QAbstractItemView,
    QCheckBox,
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
    QSlider,
    QStackedWidget,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core import ErrorPDF, parsear_seleccion
from app.core.editar import CM_A_PTS

from .herramientas import _parsear_rotaciones
from .firma import (
    LienzoFirma,
    fuentes_autograficas,
    guardar_firma_temporal,
    pixmap_firma_texto,
)
from .previsualizacion import (
    BarraVisor,
    CuadriculaPaginas,
    InfoPreview,
    LienzoPagina,
    ListaPaginasArrastrable,
    TiraMiniaturas,
    buscar_texto,
    imagenes_incrustadas,
    info_pdf,
    pixmap_imagen,
    renderizar_pagina,
    tamanos_pdf,
)
from .iconos import icono_linea, pixmap_icono
from .menus import Historial, crear_menu_contextual, foco_en_campo, instalar_atajos
from .tema import color_categoria, tokens

FILTRO_PDF = "Archivos PDF (*.pdf)"
FILTRO_IMAGEN = "Imágenes (*.jpg *.jpeg *.png *.bmp *.gif *.tif *.tiff *.webp)"
EXTENSIONES_IMAGEN = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"}

AYUDAS = {
    "entradas": "El orden de la lista es el orden del resultado. Arrastra para mover.",
    "imagenes": "El orden de la lista es el orden de las páginas. Arrastra para mover.",
    "seleccion": "También puedes tocar las miniaturas para elegir páginas.",
    "orden": "Las páginas que falten se eliminan del resultado.",
    "rotaciones": "Formato página:grados. Normalmente basta el botón de girar.",
    "textos": "Opcional si dibujas los rectángulos. Separa varios textos con ;",
    "contrasena": "Guárdala bien: sin ella no se puede desbloquear el PDF.",
}

# Campos plegados tras «Opciones avanzadas», por herramienta (v0.8,
# auditoría pedida por Sub): solo lo genuinamente avanzado o poco
# usado. La selección de páginas (Dividir/PDF a imágenes), la página
# de la firma, el tamaño de página (Imágenes a PDF) y los DPI son
# opciones simples y van visibles, sin desplegable. Quedan plegados
# el orden/rotaciones en texto de Organizar (duplican el arrastre y
# el botón de girar) y los porcentajes exactos de Recortar (duplican
# las asas; sirven para afinar al milímetro).
CAMPOS_AVANZADOS = {
    "organizar": {"orden", "rotaciones"},
    "recortar": {"izquierda", "derecha", "arriba", "abajo"},
}

TITULOS_OPCIONES = {
    "insertar_imagen": "Opciones de firma",
    "recortar": "Opciones de recorte",
    "tapar": "Opciones para tapar datos",
}

# La barra flotante de página/zoom solo donde se coloca o inspecciona
# algo sobre la hoja. En el resto la vista previa va sin barra.
# (Editar PDF tiene su propio panel y también la lleva.)
HERRAMIENTAS_CON_BARRA = {
    "organizar", "insertar_imagen", "marca_agua", "recortar", "tapar",
}

# Nombre recomendado al abrir el explorador para guardar: junto al
# original, con sufijo de la herramienta. El usuario decide al final.
SUFIJOS_SALIDA = {
    "fusionar": "_fusionado",
    "separar": "_paginas",
    "organizar": "_organizado",
    "comprimir": "_comprimido",
    "pdf_word": "",
    "imagenes_pdf": "_pdf",
    "insertar_imagen": "_firmado",
    "marca_agua": "_marca",
    "recortar": "_recortado",
    "tapar": "_tapado",
}


def _peso(bytes_):
    if bytes_ >= 1024 * 1024:
        return f"{bytes_ / (1024 * 1024):.1f} MB"
    return f"{max(bytes_ / 1024, 1):.0f} KB"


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


class PanelHerramienta(QWidget):
    def __init__(self, definicion, al_volver):
        super().__init__()
        self.definicion = definicion
        self.id = definicion["id"]
        self.color = color_categoria(definicion.get("categoria", "organizar"))
        self._widgets = {}
        self._hilo = None
        self._trabajador = None
        self._actualizando = False
        self._pagina_preview = 0
        self._total_preview = 0
        self._ultima_entrada = None
        self._ultima_imagen = None
        self._firmas = []  # [{"rect": (...), "rotacion": 0}] en la página
        self._firma_elegida = None
        self._portapapeles_firma = None
        self._pdf_cargado = False
        self._organizar_estado = []
        self._organizar_ruta = None
        self._rectangulos_dibujados = []
        self._tema = "claro"
        self._firma_riel = None
        self._modo_firma = "subir"  # subir | dibujar | escribir
        self._color_firma = "#17233b"
        self._organizar_elegida = 0
        self._historial_firmas = Historial()
        self._historial_organizar = Historial()
        # Deshacer/rehacer de las hermanas con estado propio (v1.1,
        # principio de herencia): lista de archivos, orden/marca de
        # Dividir. Editar/Firmar/Organizar tienen el suyo.
        self._historial_panel = Historial()
        self._rectangulos_rehacer = []
        self._firma_auto_puesta = False
        self._botones_icono = []
        self._pagina_firmas = None  # página (1-based) dueña de las firmas
        self._organizar_seleccion = [0]
        self._organizar_completa = False  # hoja en pantalla completa
        # Dividir: orden de las hojas en la tira (páginas base 1); el
        # número visible es la posición en este orden (v0.9).
        self._separar_orden = []
        self._separar_ruta = None
        self._pdf_imagenes_orden = []
        self._riel_permitido = False
        self._riel_visible = True  # visible de primeras (v1.1)
        self.setAcceptDrops(True)

        self._temporizador = QTimer(self)
        self._temporizador.setSingleShot(True)
        self._temporizador.setInterval(220)
        self._temporizador.timeout.connect(self.actualizar_preview)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(self._crear_encabezado(al_volver))

        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(12)
        cuerpo.addWidget(self._crear_riel(), 0)
        cuerpo.addWidget(self._crear_columna_preview(), 1)
        cuerpo.addWidget(self._crear_columna_opciones(), 0)
        layout.addLayout(cuerpo, 1)
        self._atajos = instalar_atajos(self, {
            "Delete": lambda: self._atajo_elemento("eliminar"),
            "Ctrl+D": lambda: self._atajo_elemento("duplicar"),
            "Ctrl+C": lambda: self._atajo_elemento("copiar"),
            "Ctrl+V": lambda: self._atajo_elemento("pegar"),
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
            "Ctrl+Z": self._deshacer_firma,
            "Ctrl+Y": self._rehacer_firma,
            "Ctrl+Shift+Z": self._rehacer_firma,
            "Ctrl+S": self._atajo_guardar,
            "Ctrl+A": self._atajo_todas,
            "Ctrl+B": self._alternar_riel,
            "Home": lambda: self._atajo_extremo(1),
            "End": lambda: self._atajo_extremo(None),
        })

        self.actualizar_preview()

    def _boton_icono(self, nombre, ayuda, accion, tamano=26):
        boton = QPushButton()
        boton.setObjectName("botonIcono")
        boton.setIcon(icono_linea(nombre, tokens(self._tema)["texto"], tamano))
        boton.setIconSize(boton.iconSize().__class__(tamano, tamano))
        boton.setFixedSize(48, 48)
        boton.setToolTip(ayuda)
        boton.setAccessibleName(ayuda)
        boton.setCursor(Qt.CursorShape.PointingHandCursor)
        boton.clicked.connect(accion)
        self._botones_icono.append((boton, nombre))
        return boton

    # --- estructura tipo editor ---------------------------------------------
    def _crear_encabezado(self, al_volver):
        fila = QHBoxLayout()
        fila.setSpacing(12)
        boton_volver = QPushButton("← Todas las herramientas")
        boton_volver.setMinimumHeight(44)
        boton_volver.clicked.connect(al_volver)
        fila.addWidget(boton_volver)

        icono = QLabel()
        icono.setPixmap(
            pixmap_icono(self.id, self.definicion.get("categoria", "organizar"), 44)
        )
        icono.setFixedSize(44, 44)
        fila.addWidget(icono)

        textos = QVBoxLayout()
        textos.setSpacing(0)
        titulo = QLabel(self.definicion["nombre"])
        titulo.setStyleSheet("font-size: 21px; font-weight: 800;")
        descripcion = QLabel(self.definicion["descripcion"])
        descripcion.setWordWrap(True)
        self._descripcion_encabezado = descripcion
        textos.addWidget(titulo)
        textos.addWidget(descripcion)
        fila.addLayout(textos, 1)

        privacidad = QLabel(
            "Todo se procesa en esta computadora.\nTu original nunca se sobrescribe."
        )
        self._privacidad_encabezado = privacidad
        fila.addWidget(privacidad)
        contenedor = QWidget()
        contenedor.setLayout(fila)
        return contenedor

    def _crear_riel(self):
        # Botón pegado al propio panel, a un lado (v1.1): arriba
        # junto al título se perdía. Visible de primeras; el botón
        # queda a la izquierda del panel y también cuando se oculta,
        # para volver a mostrarlo. Ctrl+B sigue.
        contenedor = QWidget()
        fila = QHBoxLayout(contenedor)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(6)
        self.boton_riel = self._boton_icono(
            "panel", "Mostrar/ocultar las páginas de la izquierda (Ctrl+B)",
            self._alternar_riel)
        self.boton_riel.setCheckable(True)
        self.boton_riel.setChecked(self._riel_visible)
        self.boton_riel.setFixedSize(40, 48)
        self.boton_riel.hide()  # hasta que haya páginas que mostrar
        fila.addWidget(self.boton_riel, 0, Qt.AlignmentFlag.AlignTop)
        marco = QFrame()
        marco.setObjectName("riel")
        columna = QVBoxLayout(marco)
        columna.setContentsMargins(8, 10, 8, 10)
        columna.setSpacing(8)
        self.etiqueta_riel = QLabel("Páginas")
        self.etiqueta_riel.setStyleSheet("font-weight: 800; font-size: 14px;")
        self.etiqueta_riel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        columna.addWidget(self.etiqueta_riel)
        self.lista_organizar = None
        self.riel = TiraMiniaturas(vertical=True)
        self.riel.itemClicked.connect(self._al_tocar_riel)
        columna.addWidget(self.riel, 1)
        self._marco_riel = marco
        marco.hide()
        fila.addWidget(marco)
        return contenedor

    def _fijar_riel_permitido(self, permitido):
        """El riel se ve si hay contenido y el usuario no lo quitó."""
        self._riel_permitido = bool(permitido)
        self._marco_riel.setVisible(self._riel_permitido and self._riel_visible)
        if hasattr(self, "boton_riel"):
            self.boton_riel.setVisible(self._riel_permitido)
            self.boton_riel.setChecked(self._riel_visible)

    def _alternar_riel(self):
        if self.id in ("fusionar", "imagenes_pdf", "organizar"):
            return
        self._riel_visible = not self._riel_visible
        self._fijar_riel_permitido(self._riel_permitido)

    def _crear_columna_opciones(self):
        marco = QFrame()
        marco.setObjectName("panelOpciones")
        marco.setFixedWidth(348)
        self._marco_opciones = marco
        columna = QVBoxLayout(marco)
        columna.setContentsMargins(18, 16, 18, 16)
        columna.setSpacing(12)

        titulo = QLabel(
            TITULOS_OPCIONES.get(
                self.id, f"Opciones: {self.definicion['nombre']}"
            )
        )
        titulo.setStyleSheet("font-size: 19px; font-weight: 800;")
        titulo.setWordWrap(True)
        columna.addWidget(titulo)

        # Controles con scroll propio; el botón principal queda fijo abajo.
        interior = QWidget()
        interior.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        controles = QVBoxLayout(interior)
        controles.setContentsMargins(0, 0, 4, 0)
        controles.setSpacing(10)

        campos = self.definicion["campos"]
        salidas = [c for c in campos if c[1] in ("salida_pdf", "salida_docx", "carpeta")]
        plegados = CAMPOS_AVANZADOS.get(self.id, set())
        principales = [
            c for c in campos
            if c not in salidas and c[0] not in plegados
        ]
        avanzados = [
            c for c in campos
            if c not in salidas and c[0] in plegados
        ]

        for campo in principales:
            if self.id == "insertar_imagen" and campo[0] == "imagen":
                continue  # va en la pestaña «Subir imagen» de la firma
            self._agregar_campo(controles, campo)

        if self.id == "insertar_imagen":
            controles.addWidget(self._crear_controles_firma())
        if self.id == "recortar":
            nota = QLabel(
                "Arrastra las asas naranjas sobre la página para definir "
                "qué parte de la hoja queda. Lo sombreado se recorta en "
                "todas las páginas; no es recortar una imagen."
            )
            nota.setWordWrap(True)
            controles.addWidget(nota)
        if self.id == "tapar":
            nota = QLabel(
                "Arrastra sobre la página para dibujar un rectángulo "
                "negro sobre lo que quieras borrar, o escribe el texto "
                "abajo para buscarlo en todo el PDF."
            )
            nota.setWordWrap(True)
            controles.addWidget(nota)
            fila = QHBoxLayout()
            self.boton_deshacer_rect = QPushButton("Deshacer rectángulo")
            self.boton_deshacer_rect.setMinimumHeight(44)
            self.boton_deshacer_rect.clicked.connect(self._deshacer_rectangulo)
            fila.addWidget(self.boton_deshacer_rect)
            self.boton_borrar_rects = QPushButton("Borrar dibujados")
            self.boton_borrar_rects.setMinimumHeight(44)
            self.boton_borrar_rects.clicked.connect(self._borrar_rectangulos)
            fila.addWidget(self.boton_borrar_rects)
            controles.addLayout(fila)

        if self.id == "organizar":
            nota = QLabel(
                "Arrastra las hojas de la cuadrícula para cambiar el "
                "orden: cada una cae en su lugar como un imán. "
                "Ctrl+clic elige varias, Shift+clic un rango y doble "
                "clic abre una hoja en grande."
            )
            nota.setWordWrap(True)
            controles.addWidget(nota)
            fila_iconos = QHBoxLayout()
            fila_iconos.setSpacing(6)
            # Deshacer/rehacer visibles (v0.9): no basta Ctrl+Z.
            self.boton_deshacer_org = self._boton_icono(
                "deshacer", "Deshacer (Ctrl+Z)",
                self._deshacer_organizar)
            self.boton_rehacer_org = self._boton_icono(
                "rehacer", "Rehacer (Ctrl+Y)",
                self._rehacer_organizar)
            self.boton_deshacer_org.setEnabled(False)
            self.boton_rehacer_org.setEnabled(False)
            fila_iconos.addWidget(self.boton_deshacer_org)
            fila_iconos.addWidget(self.boton_rehacer_org)
            for icono, ayuda, accion in (
                ("girar", "Girar la(s) hoja(s) elegida(s) (R)",
                 self._girar_pagina),
                ("flecha_arriba", "Mover antes en el orden",
                 lambda: self._mover_hoja(-1)),
                ("flecha_abajo", "Mover después en el orden",
                 lambda: self._mover_hoja(1)),
                ("eliminar", "Quitar la(s) hoja(s) elegida(s) (Supr)",
                 self._quitar_pagina),
            ):
                fila_iconos.addWidget(self._boton_icono(icono, ayuda, accion))
            self.boton_expandir = self._boton_icono(
                "expandir", "Ver la hoja elegida en grande (doble clic)",
                self._alternar_completa_organizar)
            fila_iconos.addWidget(self.boton_expandir)
            fila_iconos.addStretch(1)
            controles.addLayout(fila_iconos)
            boton_restaurar = QPushButton("Restaurar todas")
            boton_restaurar.setMinimumHeight(44)
            boton_restaurar.clicked.connect(self._restaurar_paginas)
            controles.addWidget(boton_restaurar)
        if avanzados:
            self.boton_avanzadas = QPushButton("Opciones avanzadas  ▸")
            self.boton_avanzadas.setObjectName("botonDiscreto")
            self.boton_avanzadas.setMinimumHeight(44)
            self.boton_avanzadas.setCheckable(True)
            self.boton_avanzadas.toggled.connect(self._alternar_avanzadas)
            controles.addWidget(self.boton_avanzadas)
            self._contenedor_avanzadas = QWidget()
            caja_avanzadas = QVBoxLayout(self._contenedor_avanzadas)
            caja_avanzadas.setContentsMargins(0, 0, 0, 0)
            caja_avanzadas.setSpacing(10)
            for campo in avanzados:
                self._agregar_campo(caja_avanzadas, campo)
            self._contenedor_avanzadas.hide()
            controles.addWidget(self._contenedor_avanzadas)
        controles.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(interior)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        columna.addWidget(scroll, 1)

        # Sin apartado «Se guardará como»: al pulsar el botón principal
        # se abre el explorador con la recomendación y decide el usuario.
        self.estado = QLabel("")
        self.estado.setObjectName("estado")
        self.estado.setWordWrap(True)
        self.estado.hide()
        columna.addWidget(self.estado)

        self.boton_ejecutar = QPushButton(self.definicion.get("accion", "Hacerlo"))
        self.boton_ejecutar.setMinimumHeight(58)
        self.boton_ejecutar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ejecutar.setStyleSheet(
            f"QPushButton {{ background: {self.color}; color: white;"
            " border: none; border-radius: 14px; font-size: 18px;"
            " font-weight: 800; padding: 12px; }"
            "QPushButton:hover { border: 2.5px solid white; }"
            "QPushButton:focus { border: 2.5px solid white; }"
            "QPushButton:disabled { background: #64748b; color: white; }"
        )
        self.boton_ejecutar.clicked.connect(self._ejecutar)
        columna.addWidget(self.boton_ejecutar)
        return marco

    def _alternar_avanzadas(self, abierto):
        self._contenedor_avanzadas.setVisible(abierto)
        self.boton_avanzadas.setText(
            "Opciones avanzadas  ▾" if abierto else "Opciones avanzadas  ▸"
        )

    def _agregar_campo(self, layout, campo, con_etiqueta=True):
        clave, tipo, etiqueta = campo[0], campo[1], campo[2]
        extra = campo[3] if len(campo) > 3 else None
        if con_etiqueta and tipo not in (
            "archivos_pdf", "archivos_imagen", "archivo_pdf", "archivo_imagen"
        ):
            etiqueta_widget = QLabel(etiqueta)
            etiqueta_widget.setStyleSheet("font-weight: 700;")
            layout.addWidget(etiqueta_widget)
        widget = self._crear_widget(clave, tipo, extra)
        self._widgets[clave] = (tipo, widget)
        layout.addWidget(widget)
        if clave in AYUDAS:
            ayuda = QLabel(AYUDAS[clave])
            ayuda.setWordWrap(True)
            layout.addWidget(ayuda)
        return widget

    def _crear_controles_firma(self):
        contenedor = QWidget()
        columna = QVBoxLayout(contenedor)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.setSpacing(10)

        etiqueta = QLabel("Tu firma, como prefieras")
        etiqueta.setStyleSheet("font-weight: 700;")
        columna.addWidget(etiqueta)
        fila_modos = QHBoxLayout()
        fila_modos.setSpacing(6)
        self._botones_modo_firma = {}
        for modo, texto, icono in (("subir", "Subir imagen de firma", "subir"),
                                   ("dibujar", "Dibujar la firma", "lapiz"),
                                   ("escribir", "Escribir la firma", "firma")):
            boton = self._boton_icono(
                icono, texto,
                lambda _=False, m=modo: self._pedir_modo_firma(m))
            self._botones_modo_firma[modo] = boton
            fila_modos.addWidget(boton)
        fila_modos.addStretch(1)
        self.boton_deshacer_firma = self._boton_icono(
            "deshacer", "Deshacer (Ctrl+Z)", self._deshacer_firma)
        self.boton_rehacer_firma = self._boton_icono(
            "rehacer", "Rehacer (Ctrl+Y)", self._rehacer_firma)
        fila_modos.addWidget(self.boton_deshacer_firma)
        fila_modos.addWidget(self.boton_rehacer_firma)
        columna.addLayout(fila_modos)

        self._pila_firma = QStackedWidget()
        # a) Subir imagen (como antes)
        pagina_subir = QWidget()
        caja_subir = QVBoxLayout(pagina_subir)
        caja_subir.setContentsMargins(0, 0, 0, 0)
        caja_subir.setSpacing(8)
        campo_imagen = next(
            c for c in self.definicion["campos"] if c[0] == "imagen")
        self._agregar_campo(caja_subir, campo_imagen)
        # El campo guarda la ruta; a la vista solo un botón limpio que
        # abre el explorador de archivos del sistema.
        self._widgets["imagen"][1].hide()
        fila_subir = QHBoxLayout()
        fila_subir.addWidget(self._boton_icono(
            "imagen", "Elegir imagen de firma en el explorador",
            self._elegir_imagen_firma))
        self.etiqueta_imagen_firma = QLabel("Todavía no elegiste imagen.")
        self.etiqueta_imagen_firma.setWordWrap(True)
        fila_subir.addWidget(self.etiqueta_imagen_firma, 1)
        caja_subir.addLayout(fila_subir)
        self._pila_firma.addWidget(pagina_subir)
        # b) Dibujar la firma
        pagina_dibujar = QWidget()
        caja_dibujar = QVBoxLayout(pagina_dibujar)
        caja_dibujar.setContentsMargins(0, 0, 0, 0)
        caja_dibujar.setSpacing(8)
        self.lienzo_firma = LienzoFirma()
        caja_dibujar.addWidget(self.lienzo_firma)
        fila_dibujo = QHBoxLayout()
        fila_dibujo.addWidget(self._boton_icono(
            "deshacer", "Deshacer trazo", self.lienzo_firma.deshacer))
        fila_dibujo.addWidget(self._boton_icono(
            "limpiar", "Limpiar el lienzo", self.lienzo_firma.limpiar))
        fila_dibujo.addStretch(1)
        caja_dibujar.addLayout(fila_dibujo)
        caja_dibujar.addWidget(QLabel("Grosor del trazo"))
        self.slider_grosor_firma = QSlider(Qt.Orientation.Horizontal)
        self.slider_grosor_firma.setRange(10, 80)
        self.slider_grosor_firma.setValue(30)
        self.slider_grosor_firma.setMinimumHeight(44)
        self.slider_grosor_firma.valueChanged.connect(
            lambda v: self.lienzo_firma.set_grosor(v / 10))
        caja_dibujar.addWidget(self.slider_grosor_firma)
        boton_usar_dibujo = QPushButton("Usar esta firma dibujada")
        boton_usar_dibujo.setMinimumHeight(48)
        boton_usar_dibujo.clicked.connect(self._usar_firma_dibujada)
        caja_dibujar.addWidget(boton_usar_dibujo)
        self._pila_firma.addWidget(pagina_dibujar)
        # c) Escribir el nombre con tipografía autógrafa
        pagina_escribir = QWidget()
        caja_escribir = QVBoxLayout(pagina_escribir)
        caja_escribir.setContentsMargins(0, 0, 0, 0)
        caja_escribir.setSpacing(8)
        caja_escribir.addWidget(QLabel("Escribe tu nombre o firma"))
        self.campo_nombre_firma = QLineEdit()
        self.campo_nombre_firma.setPlaceholderText("Ej. Sub Pérez")
        self.campo_nombre_firma.textChanged.connect(
            self._actualizar_vista_firma_texto)
        caja_escribir.addWidget(self.campo_nombre_firma)
        caja_escribir.addWidget(QLabel("Tipografía"))
        self.combo_fuente_firma = QComboBox()
        for familia in fuentes_autograficas():
            self.combo_fuente_firma.addItem(familia, familia)
            indice = self.combo_fuente_firma.count() - 1
            fuente_item = QFont(familia)
            fuente_item.setPixelSize(17)
            self.combo_fuente_firma.setItemData(
                indice, fuente_item, Qt.ItemDataRole.FontRole)
        self.combo_fuente_firma.currentIndexChanged.connect(
            self._actualizar_vista_firma_texto)
        caja_escribir.addWidget(self.combo_fuente_firma)
        self.vista_firma_texto = QLabel("Aquí verás tu firma escrita.")
        self.vista_firma_texto.setMinimumHeight(84)
        self.vista_firma_texto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vista_firma_texto.setStyleSheet(
            "background: white; border: 1.5px solid #c3cedd;"
            " border-radius: 10px; color: #64748b;")
        caja_escribir.addWidget(self.vista_firma_texto)
        boton_usar_texto = QPushButton("Usar esta firma escrita")
        boton_usar_texto.setMinimumHeight(48)
        boton_usar_texto.clicked.connect(self._usar_firma_escrita)
        caja_escribir.addWidget(boton_usar_texto)
        self._pila_firma.addWidget(pagina_escribir)
        columna.addWidget(self._pila_firma)

        fila_color = QHBoxLayout()
        self.boton_color_firma = QPushButton("Color de la firma")
        self.boton_color_firma.setMinimumHeight(44)
        self.boton_color_firma.clicked.connect(self._elegir_color_firma)
        fila_color.addWidget(self.boton_color_firma, 1)
        self.muestra_color_firma = QLabel()
        self.muestra_color_firma.setFixedSize(44, 44)
        fila_color.addWidget(self.muestra_color_firma)
        columna.addLayout(fila_color)
        self._pintar_muestra_color()

        # Sin slider de tamaño: duplicaba la esquina arrastrable. Queda
        # solo el dato en cm, de lectura, para saber cuánto mide.
        self.etiqueta_firma = QLabel("Tamaño: 5.0 cm de ancho")
        self.etiqueta_firma.setStyleSheet("font-weight: 700;")
        self.etiqueta_firma.setWordWrap(True)
        columna.addWidget(self.etiqueta_firma)
        fila_lista_firmas = QHBoxLayout()
        etiqueta_lista = QLabel("Firmas en la página")
        etiqueta_lista.setStyleSheet("font-weight: 800;")
        fila_lista_firmas.addWidget(etiqueta_lista, 1)
        boton_todas = QPushButton("Eliminar todas")
        boton_todas.setObjectName("botonDiscreto")
        boton_todas.setMinimumHeight(44)
        boton_todas.clicked.connect(self._quitar_todas_firmas)
        fila_lista_firmas.addWidget(boton_todas)
        columna.addLayout(fila_lista_firmas)
        self.lista_firmas = QListWidget()
        self.lista_firmas.setMinimumHeight(96)
        self.lista_firmas.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection)
        self.lista_firmas.currentRowChanged.connect(
            self._al_elegir_firma_lista)
        columna.addWidget(self.lista_firmas)
        ayuda = QLabel(
            "Arrastra la firma sobre la página para colocarla y tira de "
            "su esquina naranja para cambiar el tamaño. "
            "La firma dibujada y la escrita van con fondo transparente."
        )
        ayuda.setWordWrap(True)
        columna.addWidget(ayuda)
        self._cambiar_modo_firma("subir")
        return contenedor

    def _pedir_modo_firma(self, modo):
        # Subir abre directamente el explorador de archivos.
        self._cambiar_modo_firma(modo)
        if modo == "subir":
            self._elegir_imagen_firma()

    def _elegir_imagen_firma(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Elige la imagen de tu firma", "", FILTRO_IMAGEN)
        if ruta:
            self.etiqueta_imagen_firma.setText(
                f"Elegida: {Path(ruta).name}")
            if self._firmas:
                # Ya hay firma(s): esta se AÑADE, no reemplaza (v0.8).
                self._agregar_firma(ruta)
            else:
                self._widgets["imagen"][1].campo.setText(ruta)

    def _agregar_firma(self, ruta_imagen):
        """Añade una firma más en la página actual, siempre.

        Tener una firma seleccionada no bloquea añadir otra: la nueva
        nace desplazada para que se vea que son dos.
        """
        self._registrar_firmas()
        pixmap = pixmap_imagen(ruta_imagen, 700)
        proporcion = (pixmap.height() / max(pixmap.width(), 1)) \
            if pixmap else 0.4
        ancho = 5.0 * CM_A_PTS
        alto = ancho * proporcion
        desplazamiento = 18 * (len(self._firmas) % 5)
        x0 = 1.5 * CM_A_PTS + desplazamiento
        y0 = 1.5 * CM_A_PTS + desplazamiento
        self._firmas.append({
            "rect": (x0, y0, x0 + ancho, y0 + alto),
            "rotacion": 0, "imagen": str(ruta_imagen)})
        self._firma_elegida = len(self._firmas) - 1
        self._firma_auto_puesta = True
        self._pagina_firmas = self._pagina_preview + 1
        self._actualizando = True
        try:
            self._widgets["imagen"][1].campo.setText(str(ruta_imagen))
            self._ultima_imagen = str(ruta_imagen)
        finally:
            self._actualizando = False
        self._sugerir_salida()
        self.actualizar_preview()

    def _cambiar_modo_firma(self, modo):
        self._modo_firma = modo
        indice = {"subir": 0, "dibujar": 1, "escribir": 2}[modo]
        self._pila_firma.setCurrentIndex(indice)
        # Sin hueco muerto: la pila mide lo que pide el modo activo.
        self._pila_firma.setMaximumHeight(
            {"subir": 72, "dibujar": 340, "escribir": 330}[modo])
        for clave, boton in self._botones_modo_firma.items():
            boton.setProperty("activa", "true" if clave == modo else "false")
            boton.style().unpolish(boton)
            boton.style().polish(boton)

    def _pintar_muestra_color(self):
        self.muestra_color_firma.setStyleSheet(
            f"background: {self._color_firma}; border: 1.5px solid #94a3b8;"
            " border-radius: 10px;")

    def _elegir_color_firma(self):
        color = QColorDialog.getColor(
            QColor(self._color_firma), self, "Color de la firma")
        if color.isValid():
            self._color_firma = color.name()
            self.lienzo_firma.set_color(self._color_firma)
            self._pintar_muestra_color()
            self._actualizar_vista_firma_texto()

    def _poner_firma_creada(self, pixmap, nombre_archivo):
        if pixmap is None:
            QMessageBox.warning(
                self, "Falta la firma",
                "Primero dibuja tu firma o escribe tu nombre.")
            return
        ruta = guardar_firma_temporal(pixmap, nombre_archivo)
        self.etiqueta_imagen_firma.setText(f"Elegida: {Path(ruta).name}")
        # Dibujar/escribir otra firma la AÑADE a las que ya haya (v0.8):
        # antes reemplazaba todas y parecía que no dejaba poner otra.
        self._agregar_firma(ruta)

    def _usar_firma_dibujada(self):
        self._poner_firma_creada(
            self.lienzo_firma.pixmap_firma(), "firma-dibujada.png")

    def _actualizar_vista_firma_texto(self, *_):
        pixmap = pixmap_firma_texto(
            self.campo_nombre_firma.text(),
            self.combo_fuente_firma.currentData(),
            self._color_firma,
        )
        if pixmap is None:
            self.vista_firma_texto.setPixmap(pixmap.__class__())
            self.vista_firma_texto.setText("Aquí verás tu firma escrita.")
            return
        self.vista_firma_texto.setText("")
        self.vista_firma_texto.setPixmap(pixmap.scaled(
            280, 76, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def _usar_firma_escrita(self):
        pixmap = pixmap_firma_texto(
            self.campo_nombre_firma.text(),
            self.combo_fuente_firma.currentData(),
            self._color_firma,
        )
        self._poner_firma_creada(pixmap, "firma-escrita.png")

    def _crear_columna_preview(self):
        marco = QFrame()
        marco.setObjectName("panelCentro")
        columna = QVBoxLayout(marco)
        columna.setContentsMargins(12, 10, 12, 12)
        columna.setSpacing(8)

        # Sin franja informativa (v1.1): solo aparece con errores o
        # advertencias; el espacio va al lienzo/cuadrícula.
        self.info_preview = InfoPreview()
        columna.addWidget(self.info_preview)

        self.lienzo = LienzoPagina()
        self.lienzo.firma_cambiada.connect(self._al_mover_firma)
        self.lienzo.firma_rotada.connect(self._al_girar_firma_asa)
        self.lienzo.firma_seleccionada.connect(self._al_seleccionar_firma)
        self.lienzo.menu_firma.connect(self._menu_firma)
        self.lienzo.recorte_cambiado.connect(self._al_mover_asa_recorte)
        self.lienzo.rectangulo_dibujado.connect(self._al_dibujar_rectangulo)
        self.lienzo.zoom_cambiado.connect(self._al_cambiar_zoom)
        self.lienzo.set_scroll_paginas(self.id in HERRAMIENTAS_CON_BARRA)
        self.lienzo.pagina_pedida.connect(self._cambiar_pagina_preview)
        self.lienzo.arrastre_iniciado.connect(self._registrar_firmas)
        self.lienzo.firma_duplicada.connect(self._al_duplicar_arrastrando)
        self.lienzo.pagina_actual_cambiada.connect(
            self._al_cambiar_pagina_flujo)
        self.lienzo.arrastre_scroll_terminado.connect(
            self._al_soltar_barra_scroll)
        self._contenedor_lienzo = QWidget()
        caja_lienzo = QVBoxLayout(self._contenedor_lienzo)
        caja_lienzo.setContentsMargins(0, 0, 0, 0)
        caja_lienzo.addWidget(self.lienzo)
        self.barra_visor = BarraVisor(self._contenedor_lienzo)
        self.barra_visor.pagina_anterior.connect(
            lambda: self._cambiar_pagina_preview(-1))
        self.barra_visor.pagina_siguiente.connect(
            lambda: self._cambiar_pagina_preview(1))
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

        self.tira = TiraMiniaturas(arrastrable=True)
        self.tira.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tira.setSelectionRectVisible(True)
        self.tira.itemClicked.connect(self._al_tocar_miniatura)
        self.tira.orden_cambiado.connect(self._al_reordenar_tira)
        self.tira.itemSelectionChanged.connect(self._al_seleccionar_tira)
        self.tira.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.tira.customContextMenuRequested.connect(self._menu_tira)
        self.tira.setToolTip(
            "Arrastra una tarjeta para cambiar su lugar; desde un "
            "espacio vacío eliges un rango, Ctrl+clic suma o quita "
            "sueltas, Shift+clic elige rango, Ctrl+A todas, Esc limpia")
        self.tira.hide()
        columna.addWidget(self.tira, 1)

        self.cuadricula = CuadriculaPaginas()
        self.cuadricula.orden_cambiado.connect(
            self._al_reordenar_cuadricula)
        self.cuadricula.seleccion_cambiada.connect(
            self._al_seleccionar_cuadricula)
        self.cuadricula.doble_clic.connect(self._abrir_completa_organizar)
        self.cuadricula.menu_contextual.connect(self._menu_hoja)
        self.cuadricula.setToolTip(
            "Arrastra para reordenar; Ctrl+clic elige varias, "
            "Shift+clic un rango, doble clic abre la hoja en grande")
        self.cuadricula.hide()
        columna.addWidget(self.cuadricula, 1)
        for widget in (self.tira, self.lienzo, self.cuadricula):
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)

        # Zoom de miniaturas discreto (v1.0): − slider +; también
        # Ctrl+rueda y Ctrl+ +/−/0 sobre la cuadrícula.
        self._barra_zoom_cuadricula = QWidget()
        fila_zoom = QHBoxLayout(self._barra_zoom_cuadricula)
        fila_zoom.setContentsMargins(6, 0, 6, 0)
        fila_zoom.setSpacing(6)
        etiqueta_zoom = QLabel("Tamaño de miniaturas")
        fila_zoom.addWidget(etiqueta_zoom)
        boton_menos = QPushButton("−")
        boton_menos.setFixedSize(36, 36)
        boton_menos.setToolTip("Miniaturas más pequeñas (Ctrl+−)")
        boton_menos.clicked.connect(
            lambda: self._fijar_zoom_cuadricula(
                self._zoom_cuadricula_actual() / 1.12))
        fila_zoom.addWidget(boton_menos)
        self._slider_zoom = QSlider(Qt.Orientation.Horizontal)
        self._slider_zoom.setRange(60, 180)
        self._slider_zoom.setValue(round(self.tira.zoom * 100))
        self._slider_zoom.setToolTip(
            "Tamaño de miniaturas (Ctrl+rueda sobre la cuadrícula)")
        self._slider_zoom.valueChanged.connect(
            lambda v: self._fijar_zoom_cuadricula(v / 100))
        fila_zoom.addWidget(self._slider_zoom, 1)
        boton_mas = QPushButton("+")
        boton_mas.setFixedSize(36, 36)
        boton_mas.setToolTip("Miniaturas más grandes (Ctrl++)")
        boton_mas.clicked.connect(
            lambda: self._fijar_zoom_cuadricula(
                self._zoom_cuadricula_actual() * 1.12))
        fila_zoom.addWidget(boton_mas)
        self.tira.zoom_cambiado.connect(self._al_zoom_cuadricula)
        self.cuadricula.zoom_cambiado.connect(self._al_zoom_cuadricula)
        self._barra_zoom_cuadricula.hide()
        columna.addWidget(self._barra_zoom_cuadricula)

        self._controles_organizar = QWidget()
        fila_org = QHBoxLayout(self._controles_organizar)
        fila_org.setContentsMargins(0, 0, 0, 0)
        for texto, accion in (
            ("Girar página elegida", self._girar_pagina),
            ("Quitar página elegida", self._quitar_pagina),
            ("Restaurar todas", self._restaurar_paginas),
        ):
            boton = QPushButton(texto)
            boton.setMinimumHeight(44)
            boton.clicked.connect(accion)
            fila_org.addWidget(boton)
        self._controles_organizar.hide()
        columna.addWidget(self._controles_organizar)
        return marco

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        # Responsiva (v0.8): en media pantalla/cuarto el panel de
        # opciones se estrecha y el encabezado suelta lo accesorio,
        # sin controles cortados ni encimados.
        ancho = self.width()
        if hasattr(self, "_marco_opciones"):
            self._marco_opciones.setFixedWidth(
                348 if ancho >= 1100 else max(252, min(320, ancho // 3)))
        if hasattr(self, "_privacidad_encabezado"):
            self._privacidad_encabezado.setVisible(ancho >= 1050)
            self._descripcion_encabezado.setVisible(ancho >= 760)
        # El riel ya no se oculta solo en ventana pequeña (v1.1):
        # visible de primeras, se quita solo si el usuario lo pide.
        self._colocar_barra_visor()

    def _colocar_barra_visor(self):
        if not hasattr(self, "barra_visor"):
            return
        barra = self.barra_visor
        barra.adjustSize()
        contenedor = self._contenedor_lienzo
        x = max((contenedor.width() - barra.width()) // 2, 4)
        y = max(contenedor.height() - barra.height() - 14, 4)
        barra.move(x, y)

    def _alternar_ajuste(self):
        estado = self.lienzo.alternar_ajuste()
        self.barra_visor.set_estado_ajuste(estado)

    def _actualizar_visibilidad_barra(self):
        self.barra_visor.setVisible(
            self._pdf_cargado
            and self.id in HERRAMIENTAS_CON_BARRA
            and self._contenedor_lienzo.isVisible())
        if self.barra_visor.isVisible():
            self.barra_visor.raise_()
            self._colocar_barra_visor()

    def _al_cambiar_zoom(self, porcentaje):
        self.lienzo.set_info_pagina(
            self._pagina_preview + 1, max(self._total_preview, 1))
        self.barra_visor.actualizar(
            self._pagina_preview + 1, max(self._total_preview, 1), porcentaje)
        self.barra_visor.set_estado_ajuste(self.lienzo.ajuste_actual)
        self._colocar_barra_visor()

    def _ir_a_pagina(self, numero):
        if self.id == "organizar":
            # En Organizar la barra navega por POSICIÓN en el nuevo orden.
            total = len(self._organizar_estado)
            if total:
                self._organizar_elegida = min(max(numero - 1, 0), total - 1)
                self._organizar_seleccion = [self._organizar_elegida]
            self.actualizar_preview()
            self.lienzo.set_info_pagina(
                self._organizar_elegida + 1, max(total, 1))
            self.lienzo.aterrizar_arriba()
            return
        self._pagina_preview = min(
            max(numero - 1, 0), max(self._total_preview - 1, 0))
        # Sin recuadro «Página» (v1.1): la página destino de la firma
        # es la que se está viendo; las firmas ya puestas quedan en
        # SU página y reaparecen al volver a ella.
        self.actualizar_preview()
        # La página nueva entra desde arriba, con indicador visible.
        self.lienzo.aterrizar_arriba()

    def _al_cambiar_pagina_flujo(self, indice):
        """El scroll continuo cruzó a otra hoja: sincronizar sin saltar.

        Arrastrando la barra (v1.1) solo se sincroniza lo ligero
        —indicador, barra, riel— y el refresco pesado espera a soltar:
        renderizar cada hoja cruzada era el rezago que hacía que la
        barra no respondiera 1:1 a la mano.
        """
        if self._actualizando or indice == self._pagina_preview:
            return
        self._pagina_preview = indice
        self.lienzo.set_info_pagina(indice + 1, max(self._total_preview, 1))
        self.barra_visor.actualizar(
            indice + 1, max(self._total_preview, 1),
            self.lienzo.porcentaje_zoom)
        if 0 <= indice < self.riel.count():
            self.riel.setCurrentRow(indice)
            self.riel.scrollToItem(self.riel.item(indice))
        if self.lienzo.arrastrando_scroll:
            self._preview_pendiente_barra = True
            return
        self.actualizar_preview()

    def _al_soltar_barra_scroll(self):
        if getattr(self, "_preview_pendiente_barra", False):
            self._preview_pendiente_barra = False
            self.actualizar_preview()

    def aplicar_tema(self, nombre_tema):
        self._tema = nombre_tema
        self.lienzo.aplicar_tema(nombre_tema)
        self.tira.aplicar_tema(nombre_tema)
        self.riel.aplicar_tema(nombre_tema)
        self.cuadricula.set_tema(nombre_tema)
        if hasattr(self, "lienzo_firma"):
            self.lienzo_firma.aplicar_tema(nombre_tema)
        for boton, nombre in self._botones_icono:
            boton.setIcon(icono_linea(
                nombre, tokens(nombre_tema)["texto"], 26))

    # --- campos ---------------------------------------------------------------
    def _crear_widget(self, clave, tipo, extra):
        if tipo in ("archivos_pdf", "archivos_imagen"):
            return self._widget_lista_archivos(tipo)
        if tipo in ("archivo_pdf", "archivo_imagen", "salida_pdf", "salida_docx", "carpeta"):
            return self._widget_ruta(clave, tipo)
        if tipo == "texto":
            campo = QLineEdit()
            campo.textChanged.connect(self._programar_preview)
            if clave in ("orden", "rotaciones"):
                campo.editingFinished.connect(self._aplicar_texto_organizar)
            return campo
        if tipo == "contrasena":
            campo = QLineEdit()
            campo.setEchoMode(QLineEdit.EchoMode.Password)
            return campo
        if tipo == "numero":
            minimo, maximo, inicial = extra
            spin = QSpinBox()
            spin.setRange(minimo, maximo)
            spin.setValue(inicial)
            spin.valueChanged.connect(self._programar_preview)
            return spin
        if tipo == "decimal":
            minimo, maximo, inicial = extra
            spin = QDoubleSpinBox()
            spin.setRange(minimo, maximo)
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
            spin.setValue(inicial)
            spin.valueChanged.connect(self._programar_preview)
            return spin
        if tipo == "combo":
            combo = QComboBox()
            for etiqueta, valor in extra:
                combo.addItem(etiqueta, valor)
            combo.currentIndexChanged.connect(self._programar_preview)
            if clave == "modo":
                combo.currentIndexChanged.connect(self._actualizar_texto_accion)
            return combo
        if tipo == "checkbox":
            casilla = QCheckBox("Agregar números de página")
            casilla.setChecked(True)
            casilla.toggled.connect(self._programar_preview)
            return casilla
        raise ValueError(f"Tipo de campo desconocido: {tipo}")

    def _actualizar_texto_accion(self):
        if self.id == "password" and "modo" in self._widgets:
            modo = self._widgets["modo"][1].currentData()
            self.boton_ejecutar.setText(
                "Proteger ahora" if modo == "proteger" else "Desbloquear ahora"
            )

    def _agregar_a_lista(self, lista, ruta):
        # Un solo número: el lugar en el orden de salida (v0.9),
        # seguido del nombre para identificar el archivo.
        item = QListWidgetItem(f"{lista.count() + 1}. {Path(ruta).name}")
        item.setData(Qt.ItemDataRole.UserRole, str(ruta))
        item.setToolTip(str(ruta))
        lista.addItem(item)
        return item

    def _renumerar_lista(self, lista):
        for i in range(lista.count()):
            item = lista.item(i)
            ruta = item.data(Qt.ItemDataRole.UserRole)
            item.setText(f"{i + 1}. {Path(ruta).name}")

    def _widget_lista_archivos(self, tipo):
        contenedor = QWidget()
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        filtro = FILTRO_PDF if tipo == "archivos_pdf" else FILTRO_IMAGEN
        que = "PDF" if tipo == "archivos_pdf" else "imágenes"

        lista = QListWidget()
        lista.setMinimumHeight(96)
        lista.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        lista.setDefaultDropAction(Qt.DropAction.MoveAction)
        lista.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        lista.setToolTip(
            "Arrastra un archivo para cambiar su lugar. Ctrl+clic elige "
            "varios, Shift+clic un rango, Ctrl+A todos")

        zona = QPushButton(f"Arrastra tus {que} aquí\no haz clic para elegirlos")
        zona.setObjectName("zonaSoltar")
        zona.setMinimumHeight(84)
        zona.setCursor(Qt.CursorShape.PointingHandCursor)
        # Soltar desde el explorador sobre cualquier parte (v0.8): la
        # zona, la lista y el contenedor aceptan y resaltan al pasar.
        for widget in (contenedor, zona, lista):
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)
        contenedor.zona_soltar = zona

        def agregar():
            rutas, _ = QFileDialog.getOpenFileNames(self, "Elige archivos", "", filtro)
            if rutas:
                self._registrar_panel()
            for ruta in rutas:
                self._agregar_a_lista(lista, ruta)
            self._sugerir_salida()
            self.actualizar_preview()

        zona.clicked.connect(agregar)
        layout.addWidget(zona)
        layout.addWidget(lista)

        def quitar():
            if lista.selectedItems():
                self._registrar_panel()
            for item in lista.selectedItems():
                lista.takeItem(lista.row(item))
            self._renumerar_lista(lista)
            self.actualizar_preview()

        def mover(delta):
            filas = sorted({lista.row(i) for i in lista.selectedItems()})
            if not filas:
                filas = [lista.currentRow()] if lista.currentRow() >= 0 else []
            if not filas:
                return
            if delta < 0:
                if filas[0] == 0:
                    return
                orden = filas
            else:
                if filas[-1] >= lista.count() - 1:
                    return
                orden = list(reversed(filas))
            self._registrar_panel()
            for fila in orden:
                item = lista.takeItem(fila)
                lista.insertItem(fila + delta, item)
            lista.clearSelection()
            for fila in filas:
                lista.item(fila + delta).setSelected(True)
            lista.setCurrentRow(filas[0] + delta)
            self._renumerar_lista(lista)
            self.actualizar_preview()

        # Iconos dibujados con tooltip, sin palabras largas (v0.8).
        # Siguen siendo la alternativa de un solo puntero a arrastrar.
        fila_botones = QHBoxLayout()
        fila_botones.setSpacing(6)
        for icono, accion, ayuda in (
            ("flecha_arriba", lambda: mover(-1),
             "Mover antes: el/los elegido(s) pasa(n) un lugar antes"),
            ("flecha_abajo", lambda: mover(1),
             "Mover después: el/los elegido(s) pasa(n) un lugar después"),
            ("eliminar", quitar, "Quitar de la lista el/los elegido(s)"),
        ):
            fila_botones.addWidget(self._boton_icono(icono, ayuda, accion))
        fila_botones.addStretch(1)
        layout.addLayout(fila_botones)
        lista.model().rowsAboutToBeMoved.connect(
            lambda *_: self._registrar_panel())
        lista.model().rowsMoved.connect(
            lambda *_: (self._renumerar_lista(lista),
                        self._programar_preview()))
        # Clic derecho en la lista, como en la tira central.
        lista.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        lista.customContextMenuRequested.connect(
            lambda pos, l=lista: self._menu_lista_archivos(l, pos))
        lista.itemSelectionChanged.connect(self._sincronizar_tira_con_lista)
        contenedor.lista = lista
        return contenedor

    def _widget_ruta(self, clave, tipo):
        contenedor = QWidget()
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        campo = QLineEdit()
        campo.hide()  # el valor vive aquí; a la vista va la zona/etiqueta
        layout.addWidget(campo)

        if tipo in ("archivo_pdf", "archivo_imagen"):
            que = "tu PDF" if tipo == "archivo_pdf" else "la imagen o firma"
            zona = QPushButton(f"Arrastra {que} aquí\no haz clic para elegirlo")
            zona.setObjectName("zonaSoltar")
            zona.setMinimumHeight(84)
            zona.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(zona)
            etiqueta_nombre = QLabel("Todavía no elegiste archivo.")
            etiqueta_nombre.setWordWrap(True)
            layout.addWidget(etiqueta_nombre)

            def examinar():
                filtro = FILTRO_PDF if tipo == "archivo_pdf" else FILTRO_IMAGEN
                titulo = "Elige un PDF" if tipo == "archivo_pdf" else "Elige una imagen"
                ruta, _ = QFileDialog.getOpenFileName(self, titulo, "", filtro)
                if ruta:
                    campo.setText(ruta)
                    self._sugerir_salida()
                    self._programar_preview()

            def al_cambiar(texto):
                nombre = Path(texto.strip()).name if texto.strip() else ""
                etiqueta_nombre.setText(
                    f"Elegido: {nombre}" if nombre
                    else "Todavía no elegiste archivo."
                )
                zona.setText(
                    "Arrastra otro archivo aquí\no haz clic para cambiarlo"
                    if nombre else
                    f"Arrastra {que} aquí\no haz clic para elegirlo"
                )
                self._sugerir_salida()
                self._programar_preview()

            zona.clicked.connect(examinar)
            campo.textChanged.connect(al_cambiar)
            zona.setAcceptDrops(True)
            zona.installEventFilter(self)
            contenedor.zona_soltar = zona
        # (La salida ya no es un campo: se pide al guardar.)
        contenedor.campo = campo
        return contenedor

    def _rutas_de_lista(self, clave):
        widget = self._widgets[clave][1]
        return [
            widget.lista.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(widget.lista.count())
        ]

    def _texto_campo(self, clave):
        if clave not in self._widgets:
            return ""
        return self._widgets[clave][1].campo.text().strip()

    def _entrada_principal(self):
        for clave, (tipo, widget) in self._widgets.items():
            if tipo == "archivo_pdf" and widget.campo.text().strip():
                return Path(widget.campo.text().strip())
            if tipo in ("archivos_pdf", "archivos_imagen") and widget.lista.count():
                return Path(self._rutas_de_lista(clave)[0])
        return None

    def _sugerir_salida(self):
        """Recomendación para el explorador (ya no se muestra en el panel)."""
        entrada = self._entrada_principal()
        if entrada is None:
            return None
        for _clave, tipo, _etiqueta, *_resto in self.definicion["campos"]:
            if tipo == "salida_pdf":
                sufijo = SUFIJOS_SALIDA.get(self.id, f"_{self.id}")
                if self.id == "password":
                    modo = self._widgets["modo"][1].currentData() \
                        if "modo" in self._widgets else "proteger"
                    sufijo = "_protegido" if modo == "proteger" \
                        else "_desbloqueado"
                return str(entrada.with_name(f"{entrada.stem}{sufijo}.pdf"))
            if tipo == "salida_docx":
                return str(entrada.with_name(f"{entrada.stem}.docx"))
            if tipo == "carpeta":
                return str(entrada.parent / f"{entrada.stem}_salida")
        return None

    def _pedir_destino(self):
        """Explorador del sistema para guardar; None si cancela.

        Carpeta y nombre recomendados precargados (junto al original);
        la confirmación de sobrescribir es la del propio diálogo.
        """
        tipo_salida = next(
            (c[1] for c in self.definicion["campos"]
             if c[1] in ("salida_pdf", "salida_docx", "carpeta")), None)
        if tipo_salida is None:
            return None
        recomendada = self._sugerir_salida() or ""
        if tipo_salida == "carpeta":
            entrada = self._entrada_principal()
            carpeta_rec = Path(recomendada).name if recomendada else ""
            ruta = QFileDialog.getExistingDirectory(
                self,
                "Elige dónde guardar"
                + (f" (recomendado: carpeta «{carpeta_rec}» junto al original)"
                   if carpeta_rec else ""),
                str(entrada.parent) if entrada else "")
            return ruta or None
        filtro = FILTRO_PDF if tipo_salida == "salida_pdf" \
            else "Documento Word (*.docx)"
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar como", recomendada, filtro)
        if not ruta:
            return None
        extension = ".pdf" if tipo_salida == "salida_pdf" else ".docx"
        if not ruta.lower().endswith(extension):
            ruta += extension
        return ruta

    # --- arrastrar y soltar archivos -------------------------------------------
    def _zonas_soltar(self):
        zonas = []
        for _clave, (_tipo, widget) in self._widgets.items():
            zona = getattr(widget, "zona_soltar", None)
            if zona is not None:
                zonas.append(zona)
        return zonas

    def _resaltar_soltar(self, activo):
        for zona in self._zonas_soltar():
            zona.setProperty("arrastrando", "true" if activo else "false")
            zona.style().unpolish(zona)
            zona.style().polish(zona)

    def eventFilter(self, objeto, evento):
        # Los hijos (zona, lista, tira, lienzo) no deben tragarse el
        # arrastre desde el explorador: se resalta y se suelta igual
        # que sobre el panel entero.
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
        rutas = [u.toLocalFile() for u in evento.mimeData().urls() if u.toLocalFile()]
        pdfs = [r for r in rutas if r.lower().endswith(".pdf")]
        imagenes = [r for r in rutas if Path(r).suffix.lower() in EXTENSIONES_IMAGEN]
        if (pdfs or imagenes) and self.id in ("fusionar", "imagenes_pdf"):
            self._registrar_panel()
        for clave, (tipo, widget) in self._widgets.items():
            if tipo == "archivos_pdf":
                for ruta in pdfs:
                    self._agregar_a_lista(widget.lista, ruta)
            elif tipo == "archivos_imagen":
                for ruta in imagenes:
                    self._agregar_a_lista(widget.lista, ruta)
            elif tipo == "archivo_pdf" and pdfs:
                widget.campo.setText(pdfs[0])
            elif tipo == "archivo_imagen" and imagenes:
                if self.id == "insertar_imagen" and self._firmas:
                    for ruta in imagenes:
                        self._agregar_firma(ruta)
                else:
                    widget.campo.setText(imagenes[0])
        self._sugerir_salida()
        self._programar_preview()
        evento.acceptProposedAction()

    # --- riel de miniaturas a la izquierda -----------------------------------
    def _actualizar_riel(self):
        """Miniaturas de páginas (un PDF) o de archivos (listas)."""
        if self.id in ("organizar", "fusionar", "imagenes_pdf"):
            # Sin panel izquierdo (v0.8): Organizar usa la cuadrícula
            # central y Fusionar/Imágenes a PDF la tira central, que
            # ya muestran lo mismo sin duplicar.
            self._fijar_riel_permitido(False)
            return

        ruta = self._entrada()
        info = info_pdf(ruta) if ruta else None
        self.etiqueta_riel.setText("Páginas")
        if not info or info["protegido"] or not info["paginas"]:
            self._fijar_riel_permitido(False)
            self._firma_riel = None
            return
        self._fijar_riel_permitido(True)
        firma = (self.id, ruta, info["paginas"])
        if firma != self._firma_riel:
            self._firma_riel = firma
            self.riel.clear()
            # Todas las páginas (84/84): se renderiza solo lo visible.
            for indice in range(info["paginas"]):
                self.riel.agregar_perezosa(
                    f"Página {indice + 1}", indice,
                    lambda i=indice: renderizar_pagina(
                        ruta, i, ancho_px=200)[0])
        if 0 <= self._pagina_preview < self.riel.count():
            self.riel.setCurrentRow(self._pagina_preview)
            self.riel.scrollToItem(self.riel.item(self._pagina_preview))

    def _al_tocar_riel(self, item):
        indice = item.data(Qt.ItemDataRole.UserRole)
        if indice is None:
            return
        if self.id in ("fusionar", "imagenes_pdf"):
            clave = "entradas" if self.id == "fusionar" else "imagenes"
            lista = self._widgets[clave][1].lista
            if 0 <= indice < lista.count():
                lista.setCurrentRow(indice)
            return
        self._ir_a_pagina(int(indice) + 1)

    # --- previsualización --------------------------------------------------------
    def _programar_preview(self, *_):
        if not self._actualizando:
            self._temporizador.start()

    def _zoom_cuadricula_actual(self):
        return (self.cuadricula.zoom if self.cuadricula.isVisible()
                else self.tira.zoom)

    def _fijar_zoom_cuadricula(self, factor):
        # Un solo tamaño para todas las cuadrículas, recordado.
        self.tira.set_zoom(factor)
        self.cuadricula.set_zoom(factor)

    def _al_zoom_cuadricula(self, factor):
        if round(factor * 100) != self._slider_zoom.value():
            self._slider_zoom.blockSignals(True)
            self._slider_zoom.setValue(round(factor * 100))
            self._slider_zoom.blockSignals(False)

    def _mostrar(self, cual):
        self._contenedor_lienzo.setVisible(cual == "lienzo")
        if hasattr(self, "_barra_zoom_cuadricula"):
            self._barra_zoom_cuadricula.setVisible(
                cual in ("tira", "cuadricula"))
        if cual != "tira":
            self.tira.set_reordenable(False)
        self.tira.setVisible(cual == "tira")
        self.cuadricula.setVisible(cual == "cuadricula")
        self._actualizar_visibilidad_barra()
        self._controles_organizar.hide()
        if cual in ("tira", "cuadricula"):
            self.lienzo.set_modo(None)

    def _sin_archivo(self, mensaje):
        self._pdf_cargado = False
        self._mostrar("lienzo")
        self.lienzo.set_mensaje(mensaje)
        self.info_preview.setText(mensaje)

    def _entrada(self):
        return self._texto_campo("entrada") or None

    def _revisar_cambio_entrada(self):
        entrada = self._entrada()
        if entrada != self._ultima_entrada:
            self._ultima_entrada = entrada
            self._pagina_preview = 0
            self._firmas = []
            self._firma_elegida = None
            self._firma_auto_puesta = False
            self._pagina_firmas = None
            self._organizar_estado = []
            self._organizar_ruta = None
            self._historial_organizar.limpiar()
            self._rectangulos_dibujados = []
        imagen = self._texto_campo("imagen") or None
        if imagen != self._ultima_imagen:
            self._ultima_imagen = imagen
            if not self._firmas:
                self._firma_elegida = None
                self._firma_auto_puesta = False

    def _cambiar_pagina_preview(self, delta):
        if self.id == "organizar":
            self._ir_a_pagina(self._organizar_elegida + 1 + delta)
        else:
            self._ir_a_pagina(self._pagina_preview + 1 + delta)

    def _mostrar_pagina(self, ruta, indice=None, overlays=None):
        """Renderiza una página en el lienzo. Devuelve (info, total) o None."""
        info = info_pdf(ruta)
        if info is None:
            self._sin_archivo("No se pudo abrir ese archivo. ¿Seguro que es un PDF?")
            return None
        total = info["paginas"]
        self._total_preview = total
        if indice is None:
            indice = self._pagina_preview
        indice = min(max(indice, 0), max(total - 1, 0))
        self._pagina_preview = indice
        if info["protegido"]:
            self._pdf_cargado = False
            self._mostrar("lienzo")
            self.lienzo.set_mensaje(
                "Este PDF está protegido con contraseña.\n"
                "Desbloquéalo primero para poder verlo aquí."
            )
            return info, total
        pixmap = self.lienzo.pixmap_en_cache(indice) \
            if indice == self._pagina_preview else None
        if pixmap is not None:
            tamano = tamanos_pdf(ruta)[indice] \
                if indice < len(tamanos_pdf(ruta)) else None
        else:
            pixmap, tamano, _ = renderizar_pagina(
                ruta, indice, ancho_px=1500)
        if pixmap is None:
            self._sin_archivo("No se pudo mostrar la página de este PDF.")
            return None
        self._pdf_cargado = True
        self._mostrar("lienzo")
        if self.id not in ("recortar", "tapar"):
            self.lienzo.set_modo(None)
        self.lienzo.set_pagina(pixmap, tamano[0], tamano[1])
        # Scroll continuo con hojas separadas (v0.8) donde se coloca o
        # inspecciona sobre la hoja. Organizar no: su orden es otro y
        # la pantalla completa muestra una hoja; el resto de vistas
        # previas simples tampoco, para no cambiar lo que funciona.
        if self.id in HERRAMIENTAS_CON_BARRA and self.id != "organizar" \
                and total > 1:
            self.lienzo.set_flujo(
                total, indice, tamanos_pdf(ruta),
                lambda i, r=ruta: renderizar_pagina(r, i, ancho_px=1500)[0])
        else:
            self.lienzo.quitar_flujo()
        self.lienzo.set_firma(None, None)
        self.lienzo.set_overlays(overlays or [])
        self.lienzo.set_info_pagina(indice + 1, total)
        self.barra_visor.actualizar(
            indice + 1, total, self.lienzo.porcentaje_zoom)
        self._colocar_barra_visor()
        return info, total

    def _info_archivo(self, ruta, info, extra=""):
        protegido = "sí" if info["protegido"] else "no"
        texto = (
            f"{Path(ruta).name} · {info['paginas']} página(s) · "
            f"pesa {_peso(info['bytes'])} · protegido: {protegido}"
        )
        if extra:
            texto += f"\n{extra}"
        self.info_preview.setText(texto)

    def actualizar_preview(self):
        if self._actualizando:
            return
        self._revisar_cambio_entrada()
        self._actualizar_riel()
        metodo = getattr(self, f"_preview_{self.id}", None)
        if metodo is not None:
            metodo()
        self._actualizar_texto_accion()

    # Una vista previa por herramienta -------------------------------------
    def _preview_fusionar(self):
        rutas = self._rutas_de_lista("entradas")
        if not rutas:
            self._sin_archivo("Agrega los PDF a unir y aquí verás su primera página, en orden.")
            return
        self._mostrar("tira")
        totales = {}
        self._actualizando = True
        try:
            self.tira.clear()
            total_paginas = 0
            for numero, ruta in enumerate(rutas, 1):
                _pix, _tam, total = renderizar_pagina(ruta, 0, ancho_px=420)
                totales[ruta] = total
                total_paginas += total
                self.tira.agregar_perezosa(
                    f"{numero}. {Path(ruta).name}\n{total} página(s)", ruta,
                    lambda r=ruta: renderizar_pagina(r, 0, ancho_px=420)[0])
            self._restaurar_seleccion_tira("entradas")
        finally:
            self._actualizando = False
        # Arrastrar la tarjeta la mueve de lugar (v0.9); el número es
        # la posición y se renumera en vivo durante el arrastre.
        self.tira.set_reordenable(
            True,
            lambda n, ruta: f"{n}. {Path(ruta).name}\n"
                            f"{totales.get(ruta, 0)} página(s)")
        extra = ""
        self.info_preview.setText(
            f"Así quedará el orden: {len(rutas)} archivo(s){extra}, "
            f"{total_paginas} páginas en total. El número es el lugar en el resultado."
        )

    def _preview_separar(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo("Elige un PDF y toca las páginas que quieras extraer.")
            return
        info = info_pdf(ruta)
        if info is None:
            self._sin_archivo("No se pudo abrir ese archivo. ¿Seguro que es un PDF?")
            return
        if info["protegido"]:
            self._mostrar_pagina(ruta)
            self._info_archivo(ruta, info)
            return
        total = info["paginas"]
        texto = self._widgets["seleccion"][1].text().strip()
        elegidas, aviso = [], ""
        if texto:
            try:
                elegidas = [i + 1 for i in parsear_seleccion(texto, total)]
            except ErrorPDF as exc:
                aviso = f"Atención: {exc}"
        # Orden de las hojas en la tira (v0.9): arrastrar una
        # miniatura la mueve y ese es el orden de salida; el número
        # visible es la posición, no la página original (esa queda
        # en el tooltip para identificarla sin un segundo número).
        if self._separar_ruta != ruta or \
                sorted(self._separar_orden) != list(range(1, total + 1)):
            self._separar_ruta = ruta
            self._separar_orden = list(range(1, total + 1))
        conjunto = set(elegidas)
        self._mostrar("tira")
        self._actualizando = True
        try:
            self.tira.clear()
            for posicion, pagina in enumerate(self._separar_orden, 1):
                elegida = pagina in conjunto
                item = self.tira.agregar_perezosa(
                    f"{posicion}{' ✓' if elegida else ''}",
                    pagina,
                    lambda p=pagina: renderizar_pagina(
                        ruta, p - 1, ancho_px=420)[0],
                    resaltada=elegida,
                )
                item.setToolTip(f"Página original {pagina}")
                if elegida:
                    item.setSelected(True)
        finally:
            self._actualizando = False
        # La palomita refleja la marca ACTUAL de la tira, no una foto
        # vieja: renumerar tras marcar/desmarcar la actualiza en el
        # sitio, sin reconstruir nada.
        def formato_dividir(n, pagina):
            marcadas = {self.tira.item(f).data(Qt.ItemDataRole.UserRole)
                        for f in range(self.tira.count())
                        if self.tira.item(f).isSelected()}
            return f"{n}{' ✓' if pagina in marcadas else ''}"
        self.tira.set_reordenable(
            True, formato_dividir, bloque=False, marca_toggle=True)
        # Texto FIJO (v1.0): ya no se actualiza con la selección;
        # lo elegido se ve en las palomitas de las miniaturas.
        self.info_preview.setText(
            aviso or
            "Clic marca o desmarca · arrastra una hoja para moverla · "
            "marco desde un espacio vacío selecciona varias · "
            "Ctrl+clic suma sueltas, Shift+clic un rango.")

    def _preview_organizar(self):
        ruta = self._entrada()
        if not ruta:
            self._fijar_riel_permitido(False)
            self._organizar_completa = False
            self._sin_archivo(
                "Elige un PDF: las hojas saldrán en cuadrícula para "
                "reordenarlas arrastrando, y con doble clic verás una "
                "en grande.")
            return
        info = info_pdf(ruta)
        if info is None:
            self._sin_archivo("No se pudo abrir ese archivo. ¿Seguro que es un PDF?")
            return
        if info["protegido"]:
            self._fijar_riel_permitido(False)
            self._mostrar_pagina(ruta)
            self._info_archivo(ruta, info)
            return
        if self._organizar_ruta != ruta or not self._organizar_estado:
            self._organizar_ruta = ruta
            self._organizar_estado = [
                {"pagina": i + 1, "rotacion": 0} for i in range(info["paginas"])
            ]
            self._organizar_elegida = 0
            self._organizar_seleccion = [0]
            self._historial_organizar.limpiar()
            self._sincronizar_texto_organizar()
        self._fijar_riel_permitido(False)
        total = len(self._organizar_estado)
        self._organizar_elegida = min(
            max(self._organizar_elegida, 0), total - 1)
        self._organizar_seleccion = [
            i for i in self._organizar_seleccion if 0 <= i < total] \
            or [self._organizar_elegida]
        estado = self._organizar_estado[self._organizar_elegida]
        self._actualizar_botones_organizar()
        self._pdf_cargado = True
        self._total_preview = info["paginas"]
        if hasattr(self, "boton_expandir"):
            self.boton_expandir.setIcon(icono_linea(
                "contraer" if self._organizar_completa else "expandir",
                tokens(self._tema)["texto"], 26))
            self.boton_expandir.setToolTip(
                "Volver a la cuadrícula (Esc)" if self._organizar_completa
                else "Ver la hoja elegida en grande (doble clic)")
        if self._organizar_completa:
            # Pantalla completa discreta: hoja en grande con zoom y
            # navegación; mismo botón o Esc regresa a la cuadrícula.
            self._pagina_preview = estado["pagina"] - 1
            resultado = self._mostrar_pagina(ruta, indice=estado["pagina"] - 1)
            if resultado and estado["rotacion"]:
                pixmap, tamano, _ = renderizar_pagina(
                    ruta, estado["pagina"] - 1, ancho_px=1500,
                    rotacion_extra=estado["rotacion"])
                if pixmap is not None:
                    self.lienzo.set_pagina(pixmap, tamano[0], tamano[1])
            self.lienzo.set_info_pagina(self._organizar_elegida + 1, total)
            self.barra_visor.actualizar(
                self._organizar_elegida + 1, total,
                self.lienzo.porcentaje_zoom)
            self.info_preview.setText(
                f"Posición {self._organizar_elegida + 1} de {total}. "
                "Esc o el icono de contraer regresa a la cuadrícula "
                "sin perder el orden.")
            return
        # Cuadrícula central (v0.8): varias hojas por fila, número
        # bajo cada una, arrastre imán y carga perezosa.
        items = []
        for estado_i in self._organizar_estado:
            # Un solo número (v0.9): la posición actual, que la
            # cuadrícula renumera al mover. El sufijo es solo el giro.
            giro = f"{estado_i['rotacion']}°" if estado_i["rotacion"] else ""
            items.append((
                giro,
                lambda e=dict(estado_i): renderizar_pagina(
                    ruta, e["pagina"] - 1, ancho_px=420,
                    rotacion_extra=e["rotacion"])[0],
            ))
        self._mostrar("cuadricula")
        self._actualizando = True
        try:
            self.cuadricula.set_items(items, self._organizar_seleccion)
        finally:
            self._actualizando = False
        self.info_preview.setText(
            f"{total} hoja(s) en este orden. Arrastra para reordenar, "
            "marco desde un espacio vacío o Ctrl+clic elige varias y "
            "doble clic abre una en grande.")

    def _al_reordenar_organizar(self, datos):
        datos = [dict(d) for d in datos if isinstance(d, dict)]
        if not datos:
            return
        self._organizar_estado = datos
        self._organizar_elegida = self.lista_organizar.fila_elegida
        self._sincronizar_texto_organizar()
        self.actualizar_preview()

    def _al_elegir_organizar(self, fila):
        if fila != self._organizar_elegida:
            self._organizar_elegida = fila
            self.actualizar_preview()

    def _al_reordenar_cuadricula(self, permutacion, seleccion_nueva=None):
        """Bloque (o una hoja) movido en vivo: aplicar permutación.

        Deshacer cubre el movimiento en bloque: la foto se toma
        antes de aplicar el nuevo orden (v1.1).
        """
        if len(permutacion) != len(self._organizar_estado) or \
                sorted(permutacion) != list(range(len(permutacion))):
            return
        self._registrar_organizar()
        self._organizar_estado = [self._organizar_estado[i]
                                   for i in permutacion]
        self._organizar_seleccion = [
            i for i in (seleccion_nueva or [])
            if 0 <= i < len(self._organizar_estado)] or [0]
        self._organizar_elegida = self._organizar_seleccion[0]
        self._sincronizar_texto_organizar()
        # Sin reconstruir la cuadrícula: ya se movió en vivo durante
        # el arrastre; reconstruir era el efecto de recarga.
        self._actualizar_botones_organizar()

    def _al_seleccionar_cuadricula(self):
        if self._actualizando:
            return
        self._organizar_seleccion = self.cuadricula.seleccion()
        if self._organizar_seleccion:
            self._organizar_elegida = self._organizar_seleccion[0]

    def _abrir_completa_organizar(self, posicion):
        self._organizar_elegida = posicion
        self._organizar_seleccion = [posicion]
        self._organizar_completa = True
        self.actualizar_preview()
        self.lienzo.aterrizar_arriba()

    def _alternar_completa_organizar(self):
        if not self._organizar_estado:
            return
        self._organizar_completa = not self._organizar_completa
        self.actualizar_preview()
        if self._organizar_completa:
            self.lienzo.aterrizar_arriba()

    def _mover_hoja(self, delta):
        fila = self._organizar_elegida
        destino = fila + delta
        if 0 <= destino < len(self._organizar_estado):
            self._registrar_organizar()
            estado = self._organizar_estado.pop(fila)
            self._organizar_estado.insert(destino, estado)
            self._organizar_elegida = destino
            self._sincronizar_texto_organizar()
            self.actualizar_preview()

    def _sincronizar_texto_organizar(self):
        self._actualizando = True
        try:
            if "orden" in self._widgets:
                self._widgets["orden"][1].setText(
                    ", ".join(str(e["pagina"]) for e in self._organizar_estado)
                )
            if "rotaciones" in self._widgets:
                self._widgets["rotaciones"][1].setText(
                    ", ".join(
                        f"{e['pagina']}:{e['rotacion']}"
                        for e in self._organizar_estado if e["rotacion"]
                    )
                )
        finally:
            self._actualizando = False

    def _aplicar_texto_organizar(self):
        ruta = self._entrada()
        if not ruta or self.id != "organizar":
            return
        info = info_pdf(ruta)
        if not info or info["protegido"]:
            return
        try:
            orden = [i + 1 for i in parsear_seleccion(
                self._widgets["orden"][1].text(), info["paginas"]
            )]
            rotaciones = _parsear_rotaciones(self._widgets["rotaciones"][1].text())
        except ErrorPDF as exc:
            self.info_preview.setText(f"Atención: {exc}")
            return
        self._registrar_organizar()
        self._organizar_ruta = ruta
        self._organizar_estado = [
            {"pagina": p, "rotacion": rotaciones.get(p, 0) % 360} for p in orden
        ]
        self.actualizar_preview()

    def _al_reordenar_tira(self, permutacion):
        """La tira central se reordenó arrastrando (v0.9): aplicar la
        permutación al estado de la herramienta y refrescar."""
        if self.id in ("fusionar", "imagenes_pdf", "separar",
                       "pdf_imagenes"):
            self._registrar_panel()
        if self.id in ("fusionar", "imagenes_pdf"):
            clave = "entradas" if self.id == "fusionar" else "imagenes"
            lista = self._widgets[clave][1].lista
            if len(permutacion) != lista.count():
                return
            elegidas = {self.tira.row(i)
                        for i in self.tira.selectedItems()}
            items = [lista.item(i) for i in permutacion]
            self._actualizando = True
            try:
                for item in items:
                    lista.takeItem(lista.row(item))
                for item in items:
                    lista.addItem(item)
                lista.clearSelection()
                for fila in elegidas:
                    if fila < lista.count():
                        lista.item(fila).setSelected(True)
                if elegidas:
                    lista.setCurrentRow(min(elegidas))
            finally:
                self._actualizando = False
            self._renumerar_lista(lista)
            # La tira ya quedó en el nuevo orden durante el arrastre;
            # no se reconstruye (efecto de recarga, v1.0).
        elif self.id == "separar":
            if len(permutacion) != len(self._separar_orden):
                return
            self._separar_orden = [self._separar_orden[i]
                                   for i in permutacion]
            elegidas = {self.tira.item(f).data(Qt.ItemDataRole.UserRole)
                        for f in range(self.tira.count())
                        if self.tira.item(f).isSelected()}
            self._actualizando = True
            try:
                self._widgets["seleccion"][1].setText(", ".join(
                    str(p) for p in self._separar_orden if p in elegidas))
            finally:
                self._actualizando = False
            self.tira.renumerar()
        elif self.id == "pdf_imagenes":
            if len(permutacion) != len(self._pdf_imagenes_orden):
                return
            self._pdf_imagenes_orden = [self._pdf_imagenes_orden[i]
                                        for i in permutacion]
            self._actualizando = True
            try:
                self._widgets["seleccion"][1].setText(", ".join(
                    str(p) for p in self._pdf_imagenes_orden))
            finally:
                self._actualizando = False
            self.tira.renumerar()

    def _girar_pagina(self):
        filas = [f for f in (self._organizar_seleccion
                             or [self._organizar_elegida])
                 if 0 <= f < len(self._organizar_estado)]
        if filas:
            self._registrar_organizar()
        cambiada = False
        for fila in filas:
            if 0 <= fila < len(self._organizar_estado):
                estado = self._organizar_estado[fila]
                estado["rotacion"] = (estado["rotacion"] + 90) % 360
                cambiada = True
        if cambiada:
            self._sincronizar_texto_organizar()
            self.actualizar_preview()

    def _quitar_pagina(self):
        filas = sorted(
            {f for f in (self._organizar_seleccion
                         or [self._organizar_elegida])
             if 0 <= f < len(self._organizar_estado)}, reverse=True)
        if not filas:
            return
        if len(self._organizar_estado) - len(filas) < 1:
            self.info_preview.setText("Debe quedar al menos una página.")
            return
        self._registrar_organizar()
        for fila in filas:
            self._organizar_estado.pop(fila)
        self._organizar_elegida = min(
            filas[-1], len(self._organizar_estado) - 1)
        self._organizar_seleccion = [self._organizar_elegida]
        self._sincronizar_texto_organizar()
        self.actualizar_preview()

    def _restaurar_paginas(self):
        if self._organizar_estado:
            self._registrar_organizar()
        self._organizar_estado = []
        self._organizar_ruta = None
        self.actualizar_preview()

    def _al_tocar_miniatura(self, item):
        # La selección la maneja _al_seleccionar_tira (arrastre de
        # rango, Ctrl+clic, Shift+clic); el clic solo ya selecciona.
        return

    def _al_seleccionar_tira(self):
        if self._actualizando:
            return
        filas = sorted({self.tira.row(i) for i in self.tira.selectedItems()})
        if self.id == "separar":
            # En el orden de la tira: ese es el orden de salida (v0.9).
            paginas = [self.tira.item(f).data(Qt.ItemDataRole.UserRole)
                       for f in filas]
            self._actualizando = True
            try:
                self._widgets["seleccion"][1].setText(
                    ", ".join(str(p) for p in paginas))
            finally:
                self._actualizando = False
            # Solo palomita y fondo en el sitio (v1.0): nada de
            # reconstruir la tira ni de texto que empuje el layout.
            for f in range(self.tira.count()):
                item = self.tira.item(f)
                item.setBackground(
                    QColor("#93c5fd") if item.isSelected()
                    else QColor(0, 0, 0, 0))
            self.tira.renumerar()
        elif self.id in ("fusionar", "imagenes_pdf"):
            clave = "entradas" if self.id == "fusionar" else "imagenes"
            lista = self._widgets[clave][1].lista
            self._actualizando = True
            try:
                lista.clearSelection()
                for fila in filas:
                    if fila < lista.count():
                        lista.item(fila).setSelected(True)
                if filas:
                    lista.setCurrentRow(filas[0])
            finally:
                self._actualizando = False

    def _restaurar_seleccion_tira(self, clave):
        lista = self._widgets[clave][1].lista
        for item in lista.selectedItems():
            fila = lista.row(item)
            if fila < self.tira.count():
                self.tira.item(fila).setSelected(True)

    def _menu_tira(self, pos):
        # Clic derecho también en Fusionar/Imágenes a PDF/Dividir,
        # como ya había en Editar/Firmar/Organizar (paridad v0.8).
        item = self.tira.itemAt(pos)
        if self.id in ("separar", "extraer_imagenes"):
            acciones = [
                ("Seleccionar todas", "Ctrl+A",
                 lambda: self.tira.selectAll()),
                ("Limpiar selección", "Esc",
                 lambda: self.tira.clearSelection()),
            ]
            if self.id == "separar":
                acciones.append(
                    ("Desmarcar elegidas", "Delete",
                     lambda: self._atajo_elemento("eliminar")))
            menu = crear_menu_contextual(self, acciones)
            menu.exec(self.tira.mapToGlobal(pos))
            return
        if self.id == "pdf_imagenes":
            if item is not None and not item.isSelected():
                self.tira.clearSelection()
                item.setSelected(True)
            menu = crear_menu_contextual(self, [
                ("Seleccionar todas", "Ctrl+A",
                 lambda: self.tira.selectAll()),
                ("Limpiar selección", "Esc",
                 lambda: self.tira.clearSelection()),
                None,
                ("Quitar elegidas de la salida", "Delete",
                 lambda: self._atajo_elemento("eliminar")),
                ("Deshacer", "Ctrl+Z", self._deshacer_firma,
                 self._historial_panel.puede_deshacer),
            ])
            menu.exec(self.tira.mapToGlobal(pos))
            return
        if self.id not in ("fusionar", "imagenes_pdf") or item is None:
            return
        fila = self.tira.row(item)
        if not item.isSelected():
            self.tira.clearSelection()
            item.setSelected(True)
        clave = "entradas" if self.id == "fusionar" else "imagenes"
        lista = self._widgets[clave][1].lista

        def quitar():
            if lista.selectedItems():
                self._registrar_panel()
            for i in sorted({lista.row(x) for x in lista.selectedItems()},
                            reverse=True):
                lista.takeItem(i)
            self._renumerar_lista(lista)
            self.actualizar_preview()

        menu = crear_menu_contextual(self, [
            ("Mover antes", None,
             lambda: self._mover_en_lista(clave, -1), fila > 0),
            ("Mover después", None,
             lambda: self._mover_en_lista(clave, 1),
             fila < lista.count() - 1),
            None,
            ("Quitar de la lista", "Delete", quitar),
        ])
        menu.exec(self.tira.mapToGlobal(pos))

    def _mover_en_lista(self, clave, delta):
        lista = self._widgets[clave][1].lista
        filas = sorted({lista.row(i) for i in lista.selectedItems()})
        if not filas:
            return
        if delta < 0 and filas[0] == 0:
            return
        if delta > 0 and filas[-1] >= lista.count() - 1:
            return
        self._registrar_panel()
        for fila in (filas if delta < 0 else reversed(filas)):
            item = lista.takeItem(fila)
            lista.insertItem(fila + delta, item)
        lista.clearSelection()
        for fila in filas:
            lista.item(fila + delta).setSelected(True)
        self._renumerar_lista(lista)
        self.actualizar_preview()

    def _sincronizar_tira_con_lista(self):
        if self._actualizando or self.id not in ("fusionar", "imagenes_pdf"):
            return
        clave = "entradas" if self.id == "fusionar" else "imagenes"
        lista = self._widgets[clave][1].lista
        filas = {lista.row(i) for i in lista.selectedItems()}
        self._actualizando = True
        try:
            self.tira.clearSelection()
            for fila in filas:
                if fila < self.tira.count():
                    self.tira.item(fila).setSelected(True)
        finally:
            self._actualizando = False

    def _preview_simple(self, nota):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo("Elige un PDF y aquí lo verás antes de procesarlo.")
            return
        resultado = self._mostrar_pagina(ruta)
        if resultado:
            info, _ = resultado
            self._info_archivo(ruta, info, nota)

    def _preview_comprimir(self):
        self._preview_simple(
            "Vista del original. Al comprimir verás el peso antes y después; "
            "en escaneados puede bajar poco."
        )

    def _preview_pdf_word(self):
        self._preview_simple(
            "Vista del original. El Word intentará conservar texto, tablas e "
            "imágenes; en escaneados no saldrá texto."
        )

    def _preview_password(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo("Elige un PDF y aquí verás si ya tiene contraseña.")
            return
        resultado = self._mostrar_pagina(ruta)
        if resultado:
            info, _ = resultado
            modo = self._widgets["modo"][1].currentData()
            if info["protegido"] and modo == "proteger":
                nota = "Ya está protegido: desbloquéalo primero si quieres cambiar la contraseña."
            elif info["protegido"]:
                nota = "Escribe su contraseña actual y pulsa «Desbloquear ahora»."
            elif modo == "desbloquear":
                nota = "Este PDF no tiene contraseña: no hay nada que desbloquear."
            else:
                nota = "Se guardará una copia protegida; tu original queda como está."
            self._info_archivo(ruta, info, nota)

    def _preview_pdf_imagenes(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo("Elige un PDF y aquí verás las imágenes que saldrán.")
            return
        info = info_pdf(ruta)
        if info is None:
            self._sin_archivo("No se pudo abrir ese archivo. ¿Seguro que es un PDF?")
            return
        if info["protegido"]:
            self._mostrar_pagina(ruta)
            self._info_archivo(ruta, info)
            return
        total = info["paginas"]
        texto = self._widgets["seleccion"][1].text().strip()
        aviso = ""
        try:
            indices = parsear_seleccion(texto, total) if texto else list(range(total))
        except ErrorPDF as exc:
            indices, aviso = list(range(total)), f"Atención: {exc} "
        formato = self._widgets["formato"][1].currentText()
        dpi = self._widgets["dpi"][1].value()
        self._pdf_imagenes_orden = [i + 1 for i in indices]
        self._mostrar("tira")
        self.tira.clear()
        for posicion, indice in enumerate(indices, 1):
            item = self.tira.agregar_perezosa(
                f"{posicion}\n{formato} · {dpi} DPI", indice + 1,
                lambda i=indice: renderizar_pagina(ruta, i, ancho_px=420)[0])
            item.setToolTip(f"Página original {indice + 1}")
        # También aquí arrastrar reordena la salida (v0.9) y el
        # bloque elegido se mueve junto, como en Fusionar (v1.1).
        self.tira.set_reordenable(
            True, lambda n, _p: f"{n}\n{formato} · {dpi} DPI",
            bloque=True)
        mas = ""
        self.info_preview.setText(
            aviso + f"Saldrán {len(indices)} imagen(es) en {formato} a {dpi} DPI." + mas
        )

    def _preview_extraer_imagenes(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo("Elige un PDF y aquí verás las imágenes que trae dentro.")
            return
        info = info_pdf(ruta)
        if info is None:
            self._sin_archivo("No se pudo abrir ese archivo. ¿Seguro que es un PDF?")
            return
        if info["protegido"]:
            self._mostrar_pagina(ruta)
            self._info_archivo(ruta, info)
            return
        imagenes, total = imagenes_incrustadas(ruta, tope=24)
        if not imagenes:
            self._sin_archivo(
                "Este PDF no trae imágenes incrustadas.\n"
                "Si es un escaneo, usa «PDF a imágenes»."
            )
            return
        self._mostrar("tira")
        self.tira.set_reordenable(False)  # aquí el orden no cambia nada
        self.tira.clear()
        for pixmap, etiqueta in imagenes:
            self.tira.agregar(pixmap, etiqueta, etiqueta)
        mas = f" Se muestran 24 de {total}." if total > 24 else ""
        self.info_preview.setText(
            f"Se extraerán {total} imagen(es), tal cual están en el PDF." + mas
        )

    def _preview_imagenes_pdf(self):
        rutas = self._rutas_de_lista("imagenes")
        if not rutas:
            self._sin_archivo("Agrega imágenes y aquí verás el orden de las páginas.")
            return
        tamano = self._widgets["tamano"][1].currentText()
        self._mostrar("tira")
        self._actualizando = True
        try:
            self.tira.clear()
            for numero, ruta in enumerate(rutas, 1):
                self.tira.agregar_perezosa(
                    f"{numero}. {Path(ruta).name}", ruta,
                    lambda r=ruta: pixmap_imagen(r, 420))
            self._restaurar_seleccion_tira("imagenes")
        finally:
            self._actualizando = False
        self.tira.set_reordenable(
            True, lambda n, ruta: f"{n}. {Path(ruta).name}")
        mas = ""
        self.info_preview.setText(
            f"Saldrá un PDF de {len(rutas)} página(s){mas}, tamaño {tamano}, "
            "una imagen por página en este orden."
        )

    # Insertar imagen/firma: editor visual ------------------------------------
    def _preview_insertar_imagen(self):
        ruta = self._entrada()
        ruta_imagen = self._texto_campo("imagen") or None
        if not ruta:
            self._sin_archivo("Elige el PDF y la imagen; luego arrástrala sobre la página.")
            return
        # Sin recuadro «Página» (v1.1): se firma en la página que se
        # está viendo; las firmas viven en su página destino.
        pagina = self._pagina_preview + 1
        resultado = self._mostrar_pagina(ruta, indice=pagina - 1)
        if not resultado:
            return
        info, total = resultado
        if info["protegido"]:
            self._info_archivo(ruta, info)
            return
        if not ruta_imagen and not self._firmas:
            self.info_preview.setText(
                f"Página {pagina} de {total}. Ahora elige la imagen o firma "
                "y aparecerá aquí para que la arrastres."
            )
            return
        firma = pixmap_imagen(ruta_imagen, 700) if ruta_imagen else None
        if ruta_imagen and firma is None:
            self.info_preview.setText("No se pudo leer esa imagen. Prueba con JPG o PNG.")
            return
        ancho_pagina, alto_pagina = info["ancho_pts"], info["alto_pts"]
        # Tamaño de la página mostrada (puede diferir de la primera).
        _, tamano, _ = renderizar_pagina(ruta, pagina - 1, ancho_px=1500)
        if tamano:
            ancho_pagina, alto_pagina = tamano
        if firma is not None and not self._firmas \
                and not self._firma_auto_puesta:
            # Nace a 5 cm una sola vez por imagen/página. Si el usuario
            # borra la única firma, la lista vacía se respeta: antes
            # esta vista previa la recreaba y no se podía borrar.
            self._firma_auto_puesta = True
            ancho = 5.0 * CM_A_PTS
            alto = ancho * firma.height() / max(firma.width(), 1)
            escala = min(1.0, ancho_pagina / ancho, alto_pagina / alto)
            ancho, alto = ancho * escala, alto * escala
            margen = 1.5 * CM_A_PTS
            x0 = max(ancho_pagina - margen - ancho, 0)
            # Zona visible: la barra flotante tapa el borde inferior.
            y0 = min(alto_pagina * 0.68, max(alto_pagina - margen - alto, 0))
            self._firmas = [{"rect": (x0, y0, x0 + ancho, y0 + alto),
                             "rotacion": 0, "imagen": ruta_imagen}]
            self._firma_elegida = 0
            self._pagina_firmas = pagina
        # Las firmas viven en su página: al desplazarse a otra hoja no
        # se dibujan ahí, y al volver reaparecen donde estaban.
        en_esta_pagina = self._pagina_firmas in (None, pagina)
        firmas_lienzo = []
        if en_esta_pagina:
            for f in self._firmas:
                copia = dict(f)
                copia["pixmap"] = pixmap_imagen(
                    f.get("imagen") or ruta_imagen, 700) \
                    if (f.get("imagen") or ruta_imagen) else None
                firmas_lienzo.append(copia)
        self.lienzo.set_firmas(firma, firmas_lienzo, self._firma_elegida)
        self._sincronizar_controles_firma()
        if self._firmas and not en_esta_pagina:
            self.info_preview.setText(
                f"Página {pagina} de {total}. Tu(s) firma(s) están en la "
                f"página {self._pagina_firmas}; vuelve a ella para "
                "moverlas o añade otra firma aquí.")
        else:
            self.info_preview.setText(
                f"Página {pagina} de {total}. Arrastra la imagen a donde quieras; "
                "lo que ves aquí es lo que se guardará."
            )

    def _firma_actual(self):
        if self._firma_elegida is not None and \
                0 <= self._firma_elegida < len(self._firmas):
            return self._firmas[self._firma_elegida]
        return self._firmas[0] if self._firmas else None

    def _refrescar_lista_firmas(self):
        if not hasattr(self, "lista_firmas"):
            return
        self._actualizando = True
        try:
            self.lista_firmas.clear()
            for indice, firma in enumerate(self._firmas):
                item = QListWidgetItem()
                self.lista_firmas.addItem(item)
                widget_fila = QWidget()
                caja = QHBoxLayout(widget_fila)
                caja.setContentsMargins(4, 0, 0, 0)
                caja.setSpacing(4)
                ancho_cm = (firma["rect"][2] - firma["rect"][0]) / CM_A_PTS
                caja.addWidget(QLabel(
                    f"Firma {indice + 1} · {ancho_cm:.1f} cm"), 1)
                boton = self._boton_icono(
                    "eliminar", "Quitar esta firma",
                    lambda _=False, i=indice: self._quitar_firma(i),
                    tamano=20)
                boton.setFixedSize(44, 44)
                caja.addWidget(boton)
                item.setSizeHint(widget_fila.sizeHint())
                self.lista_firmas.setItemWidget(item, widget_fila)
            if self._firma_elegida is not None:
                self.lista_firmas.setCurrentRow(self._firma_elegida)
        finally:
            self._actualizando = False
        if hasattr(self, "boton_deshacer_firma"):
            self.boton_deshacer_firma.setEnabled(
                self._historial_firmas.puede_deshacer)
            self.boton_rehacer_firma.setEnabled(
                self._historial_firmas.puede_rehacer)

    def _al_elegir_firma_lista(self, fila):
        if self._actualizando or not (0 <= fila < len(self._firmas)):
            return
        self._firma_elegida = fila
        self.actualizar_preview()

    def _sincronizar_controles_firma(self):
        self._refrescar_lista_firmas()
        firma = self._firma_actual()
        if not firma:
            self.etiqueta_firma.setText(
                "Sin firmas en la página. Sube, dibuja o escribe una.")
            return
        rect = firma["rect"]
        ancho_cm = (rect[2] - rect[0]) / CM_A_PTS
        x_cm = rect[0] / CM_A_PTS
        y_cm = rect[1] / CM_A_PTS
        cuantas = len(self._firmas)
        extra = f" · {cuantas} firmas en la página" if cuantas > 1 else ""
        self.etiqueta_firma.setText(
            f"Tamaño: {ancho_cm:.1f} cm de ancho{extra}")
        self.lienzo.setToolTip(
            f"Posición: {x_cm:.1f} cm desde la izquierda, "
            f"{y_cm:.1f} cm desde arriba. Clic derecho para girar, "
            "duplicar o quitar la firma."
        )

    def _al_mover_firma(self, indice, rect):
        if 0 <= indice < len(self._firmas):
            self._firmas[indice]["rect"] = tuple(rect)
            self._firma_elegida = indice
            self._sincronizar_controles_firma()

    def _al_seleccionar_firma(self, indice):
        self._firma_elegida = indice
        self._sincronizar_controles_firma()

    def _al_girar_firma_asa(self, indice, grados):
        if 0 <= indice < len(self._firmas):
            self._firmas[indice]["rotacion"] = float(grados)
            self._firma_elegida = indice
            self._sincronizar_controles_firma()

    # --- menú contextual y acciones de firma --------------------------------
    def _menu_firma(self, indice, pos_global):
        self._firma_elegida = indice
        menu = crear_menu_contextual(self, [
            ("Girar 90°", "R", lambda: self._girar_firma(indice)),
            ("Duplicar firma", "Ctrl+D",
             lambda: self._duplicar_firma(indice)),
            ("Copiar", "Ctrl+C", lambda: self._copiar_firma(indice)),
            ("Pegar", "Ctrl+V", self._pegar_firma,
             self._portapapeles_firma is not None),
            None,
            ("Quitar firma", "Delete", lambda: self._quitar_firma(indice)),
        ])
        menu.exec(pos_global)

    def _refrescar_firmas(self):
        self.actualizar_preview()
        self._sincronizar_controles_firma()

    # --- historial de firmas --------------------------------------------------
    def _foto_firmas(self):
        return (copy.deepcopy(self._firmas), self._firma_elegida)

    def _registrar_firmas(self):
        if self.id == "insertar_imagen":
            self._historial_firmas.registrar(self._foto_firmas())
            self._refrescar_lista_firmas()

    def _restaurar_firmas(self, estado):
        self._firmas, self._firma_elegida = estado
        self._firma_auto_puesta = True  # vacío deshecho no se recrea
        self._refrescar_firmas()

    # --- deshacer/rehacer de hermanas con estado (herencia v1.1) --------
    def _foto_panel(self):
        if self.id in ("fusionar", "imagenes_pdf"):
            clave = "entradas" if self.id == "fusionar" else "imagenes"
            return ("lista", clave, self._rutas_de_lista(clave))
        if self.id == "separar":
            return ("separar", list(self._separar_orden),
                    self._widgets["seleccion"][1].text())
        if self.id == "pdf_imagenes":
            return ("pdf_imagenes", list(self._pdf_imagenes_orden),
                    self._widgets["seleccion"][1].text())
        return None

    def _registrar_panel(self):
        foto = self._foto_panel()
        if foto is not None:
            self._historial_panel.registrar(foto)

    def _restaurar_panel(self, foto):
        if foto is None:
            return
        if foto[0] == "lista":
            _tipo, clave, rutas = foto
            lista = self._widgets[clave][1].lista
            lista.clear()
            for ruta in rutas:
                self._agregar_a_lista(lista, ruta)
            self._renumerar_lista(lista)
        elif foto[0] == "separar":
            self._separar_orden = list(foto[1])
            self._actualizando = True
            try:
                self._widgets["seleccion"][1].setText(foto[2])
            finally:
                self._actualizando = False
        elif foto[0] == "pdf_imagenes":
            self._pdf_imagenes_orden = list(foto[1])
            self._actualizando = True
            try:
                self._widgets["seleccion"][1].setText(foto[2])
            finally:
                self._actualizando = False
        self.actualizar_preview()

    def _menu_lista_archivos(self, lista, pos):
        item = lista.itemAt(pos)
        if item is not None and not item.isSelected():
            lista.clearSelection()
            item.setSelected(True)
        clave = "entradas" if self.id == "fusionar" else "imagenes"
        fila = lista.row(item) if item is not None else -1
        menu = crear_menu_contextual(self, [
            ("Mover antes", None,
             lambda: self._mover_en_lista(clave, -1), fila > 0),
            ("Mover después", None,
             lambda: self._mover_en_lista(clave, 1),
             0 <= fila < lista.count() - 1),
            None,
            ("Quitar de la lista", "Delete",
             lambda: self._atajo_elemento("eliminar")),
            ("Deshacer", "Ctrl+Z", self._deshacer_firma,
             self._historial_panel.puede_deshacer),
            ("Rehacer", "Ctrl+Y", self._rehacer_firma,
             self._historial_panel.puede_rehacer),
        ])
        menu.exec(lista.mapToGlobal(pos))

    def _deshacer_firma(self):
        if foco_en_campo():
            return
        if self.id == "organizar":
            self._deshacer_organizar()
            return
        if self.id == "tapar":
            self._deshacer_rectangulo()
            return
        if self.id in ("fusionar", "imagenes_pdf", "separar",
                       "pdf_imagenes"):
            foto = self._historial_panel.deshacer(self._foto_panel())
            if foto is not None:
                self._restaurar_panel(foto)
            return
        if self.id != "insertar_imagen":
            return
        estado = self._historial_firmas.deshacer(self._foto_firmas())
        if estado is not None:
            self._restaurar_firmas(estado)

    def _rehacer_firma(self):
        if foco_en_campo():
            return
        if self.id == "organizar":
            self._rehacer_organizar()
            return
        if self.id == "tapar":
            self._rehacer_rectangulo()
            return
        if self.id in ("fusionar", "imagenes_pdf", "separar",
                       "pdf_imagenes"):
            foto = self._historial_panel.rehacer(self._foto_panel())
            if foto is not None:
                self._restaurar_panel(foto)
            return
        if self.id != "insertar_imagen":
            return
        estado = self._historial_firmas.rehacer(self._foto_firmas())
        if estado is not None:
            self._restaurar_firmas(estado)

    def _al_duplicar_arrastrando(self, rect, rotacion):
        if self.id != "insertar_imagen":
            return
        self._registrar_firmas()
        self._firmas.append({"rect": tuple(rect), "rotacion": rotacion})
        self._firma_elegida = len(self._firmas) - 1
        self._refrescar_firmas()

    def _quitar_todas_firmas(self):
        if self._firmas:
            self._registrar_firmas()
        self._firmas = []
        self._firma_elegida = None
        self._firma_auto_puesta = True
        self._refrescar_firmas()

    def _atajo_guardar(self):
        if not foco_en_campo():
            self._ejecutar()

    def _atajo_todas(self):
        if foco_en_campo():
            return
        if self.id == "insertar_imagen":
            self.lista_firmas.setFocus()
            self.lista_firmas.selectAll()
        elif self.id == "separar" and self.tira.isVisible():
            self.tira.selectAll()
        elif self.id == "organizar" and not self._organizar_completa:
            self.cuadricula.set_seleccion(
                list(range(len(self._organizar_estado))))
        elif self.id in ("fusionar", "imagenes_pdf"):
            clave = "entradas" if self.id == "fusionar" else "imagenes"
            self._widgets[clave][1].lista.selectAll()

    def _atajo_extremo(self, numero):
        if foco_en_campo() or not self._pdf_cargado:
            return
        if self.id in HERRAMIENTAS_CON_BARRA:
            self._ir_a_pagina(numero if numero else self._total_preview)

    def _girar_firma(self, indice=None):
        if indice is None:
            indice = self._firma_elegida
        if indice is None or not (0 <= indice < len(self._firmas)):
            return
        self._registrar_firmas()
        firma = self._firmas[indice]
        rotacion = (float(firma.get("rotacion") or 0) + 90) % 360
        firma["rotacion"] = rotacion - 360 if rotacion > 180 else rotacion
        self._firma_elegida = indice
        self._refrescar_firmas()

    def _duplicar_firma(self, indice=None):
        if indice is None:
            indice = self._firma_elegida
        if indice is None or not (0 <= indice < len(self._firmas)):
            return
        self._registrar_firmas()
        nueva = copy.deepcopy(self._firmas[indice])
        x0, y0, x1, y1 = nueva["rect"]
        nueva["rect"] = (x0 + 18, y0 + 18, x1 + 18, y1 + 18)
        self._firmas.append(nueva)
        self._firma_elegida = len(self._firmas) - 1
        self._refrescar_firmas()

    def _copiar_firma(self, indice=None):
        if indice is None:
            indice = self._firma_elegida
        if indice is not None and 0 <= indice < len(self._firmas):
            self._portapapeles_firma = copy.deepcopy(self._firmas[indice])

    def _pegar_firma(self):
        if self._portapapeles_firma is None:
            return
        self._registrar_firmas()
        nueva = copy.deepcopy(self._portapapeles_firma)
        x0, y0, x1, y1 = nueva["rect"]
        nueva["rect"] = (x0 + 18, y0 + 18, x1 + 18, y1 + 18)
        self._firmas.append(nueva)
        self._firma_elegida = len(self._firmas) - 1
        self._refrescar_firmas()

    def _quitar_firma(self, indice=None):
        if indice is None:
            # Varias elegidas en la lista (Ctrl+A) se quitan juntas.
            filas = sorted(
                {self.lista_firmas.row(item)
                 for item in self.lista_firmas.selectedItems()
                 if 0 <= self.lista_firmas.row(item) < len(self._firmas)},
                reverse=True)
            if len(filas) > 1:
                self._registrar_firmas()
                for fila in filas:
                    self._firmas.pop(fila)
                self._firma_elegida = None
                self._firma_auto_puesta = True
                self._refrescar_firmas()
                return
            indice = self._firma_elegida
        if indice is None or not (0 <= indice < len(self._firmas)):
            return
        self._registrar_firmas()
        self._firmas.pop(indice)
        self._firma_auto_puesta = True
        self._firma_elegida = min(indice, len(self._firmas) - 1) \
            if self._firmas else None
        self._refrescar_firmas()

    # --- menú contextual de Organizar ----------------------------------------
    def _menu_hoja(self, fila, pos_global):
        if fila not in self._organizar_seleccion:
            self._organizar_seleccion = [fila]
        self._organizar_elegida = fila
        total = len(self._organizar_estado)
        varias = len(self._organizar_seleccion) > 1
        menu = crear_menu_contextual(self, [
            ("Ver en grande", None,
             lambda: self._abrir_completa_organizar(fila)),
            ("Girar elegidas" if varias else "Girar hoja", "R",
             self._girar_pagina),
            ("Duplicar hoja", "Ctrl+D", self._duplicar_hoja),
            ("Subir", "Ctrl+Up", lambda: self._mover_hoja(-1), fila > 0),
            ("Bajar", "Ctrl+Down", lambda: self._mover_hoja(1),
             fila < total - 1),
            None,
            ("Deshacer", "Ctrl+Z", self._deshacer_organizar,
             self._historial_organizar.puede_deshacer),
            ("Rehacer", "Ctrl+Y", self._rehacer_organizar,
             self._historial_organizar.puede_rehacer),
            None,
            ("Quitar elegidas" if varias else "Quitar hoja", "Delete",
             self._quitar_pagina, total > 1),
        ])
        menu.exec(pos_global)

    # --- deshacer/rehacer de Organizar (v0.9) --------------------------------
    def _foto_organizar(self):
        return (copy.deepcopy(self._organizar_estado),
                self._organizar_elegida,
                list(self._organizar_seleccion))

    def _registrar_organizar(self):
        """Foto ANTES del cambio: reordenar, subir/bajar, girar,
        duplicar, quitar, restaurar y orden en texto pasan por aquí."""
        if self.id == "organizar" and self._organizar_estado:
            self._historial_organizar.registrar(self._foto_organizar())
            self._actualizar_botones_organizar()

    def _restaurar_organizar(self, foto):
        estado, elegida, seleccion = foto
        self._organizar_estado = copy.deepcopy(estado)
        total = len(self._organizar_estado)
        self._organizar_elegida = min(max(elegida, 0), total - 1) \
            if total else 0
        self._organizar_seleccion = [i for i in seleccion
                                     if 0 <= i < total] \
            or [self._organizar_elegida]
        self._sincronizar_texto_organizar()
        self.actualizar_preview()
        self._actualizar_botones_organizar()

    def _deshacer_organizar(self):
        foto = self._historial_organizar.deshacer(self._foto_organizar())
        if foto is not None:
            self._restaurar_organizar(foto)

    def _rehacer_organizar(self):
        foto = self._historial_organizar.rehacer(self._foto_organizar())
        if foto is not None:
            self._restaurar_organizar(foto)

    def _actualizar_botones_organizar(self):
        if hasattr(self, "boton_deshacer_org"):
            self.boton_deshacer_org.setEnabled(
                self._historial_organizar.puede_deshacer)
            self.boton_rehacer_org.setEnabled(
                self._historial_organizar.puede_rehacer)

    def _duplicar_hoja(self):
        fila = self._organizar_elegida
        if 0 <= fila < len(self._organizar_estado):
            self._registrar_organizar()
            self._organizar_estado.insert(
                fila + 1, dict(self._organizar_estado[fila]))
            self._organizar_elegida = fila + 1
            self._sincronizar_texto_organizar()
            self.actualizar_preview()

    # --- atajos de teclado -----------------------------------------------------
    def _atajo_elemento(self, accion):
        if foco_en_campo():
            return
        if accion == "eliminar" and self.id in (
                "fusionar", "imagenes_pdf"):
            # Supr quita los archivos elegidos (v1.1), como el menú.
            clave = "entradas" if self.id == "fusionar" else "imagenes"
            lista = self._widgets[clave][1].lista
            filas = sorted(
                {lista.row(i) for i in lista.selectedItems()},
                reverse=True)
            if not filas and self.tira.isVisible():
                filas = sorted(
                    {self.tira.row(i)
                     for i in self.tira.selectedItems()}, reverse=True)
            if filas:
                self._registrar_panel()
            for fila in filas:
                if 0 <= fila < lista.count():
                    lista.takeItem(fila)
            if filas:
                self._renumerar_lista(lista)
                self.actualizar_preview()
            return
        if accion == "eliminar" and self.id == "separar" \
                and self.tira.isVisible():
            # Supr desmarca las páginas elegidas (v1.1).
            if self.tira.selectedItems():
                self._registrar_panel()
            self.tira.clearSelection()
            self._al_seleccionar_tira()
            return
        if accion == "eliminar" and self.id == "pdf_imagenes" \
                and self.tira.isVisible():
            # Supr quita las páginas elegidas de la salida (v1.1),
            # como quitar archivos en Fusionar.
            elegidas = {self.tira.item(f).data(Qt.ItemDataRole.UserRole)
                        for f in range(self.tira.count())
                        if self.tira.item(f).isSelected()}
            if elegidas:
                self._registrar_panel()
                quedan = [p for p in self._pdf_imagenes_orden
                          if p not in elegidas]
                self._actualizando = True
                try:
                    self._widgets["seleccion"][1].setText(
                        ", ".join(str(p) for p in quedan))
                finally:
                    self._actualizando = False
                self.actualizar_preview()
            return
        if self.id == "insertar_imagen":
            {"eliminar": self._quitar_firma,
             "duplicar": self._duplicar_firma,
             "copiar": self._copiar_firma,
             "pegar": self._pegar_firma}[accion]()
        elif self.id == "organizar":
            if accion == "eliminar":
                self._quitar_pagina()
            elif accion == "duplicar":
                self._duplicar_hoja()

    def _atajo_mover(self, dx, dy):
        if foco_en_campo():
            return
        if self.id == "insertar_imagen" and self._firma_actual():
            self._registrar_firmas()
            indice = self._firma_elegida or 0
            rect = self._firmas[indice]["rect"]
            self.lienzo.mover_firma_a(rect[0] + dx, rect[1] + dy, indice)
            self.actualizar_preview()

    def _atajo_escape(self):
        if foco_en_campo():
            self.setFocus()
            return
        if self.id == "insertar_imagen":
            self._firma_elegida = None
            self.actualizar_preview()
        elif self.id == "organizar" and self._organizar_completa:
            self._organizar_completa = False
            self.actualizar_preview()
        elif self.id == "separar" and self.tira.isVisible():
            self.tira.clearSelection()
        elif self.id == "organizar":
            self.cuadricula.set_seleccion([])

    def _atajo_pagina(self, delta):
        if foco_en_campo() or not self._pdf_cargado:
            return
        if self.id in HERRAMIENTAS_CON_BARRA:
            self._cambiar_pagina_preview(delta)

    def _atajo_zoom(self, multiplicador):
        if foco_en_campo():
            return
        if self.tira.isVisible() or self.cuadricula.isVisible():
            # En cuadrícula, Ctrl+ +/− es el tamaño de miniatura.
            self._fijar_zoom_cuadricula(
                self._zoom_cuadricula_actual()
                * (1.12 if multiplicador > 1 else 1 / 1.12))
            return
        if not self._pdf_cargado:
            return
        if self.id in HERRAMIENTAS_CON_BARRA:
            self.lienzo.zoom_relativo(multiplicador)

    def _atajo_ajustar(self):
        if foco_en_campo():
            return
        if self.tira.isVisible() or self.cuadricula.isVisible():
            self._fijar_zoom_cuadricula(1.0)
            return
        if not self._pdf_cargado:
            return
        if self.id in HERRAMIENTAS_CON_BARRA:
            self._alternar_ajuste()

    def keyPressEvent(self, evento):
        # R (girar) no va como QShortcut: escribiendo en un campo debe
        # seguir siendo la letra R.
        if not foco_en_campo() and evento.key() == Qt.Key.Key_R \
                and not evento.modifiers():
            if self.id == "insertar_imagen":
                self._girar_firma()
                evento.accept()
                return
            if self.id == "organizar":
                self._girar_pagina()
                evento.accept()
                return
        super().keyPressEvent(evento)

    def _preview_marca_agua(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo("Elige un PDF y aquí verás la marca y los números.")
            return
        texto = self._widgets["texto"][1].text().strip()
        numeros = self._widgets["numeros"][1].isChecked()
        info = info_pdf(ruta)
        total = info["paginas"] if info else 0
        overlays = []
        if texto:
            overlays.append({"tipo": "marca", "texto": texto, "opacidad": 0.18})
        if numeros and total:
            overlays.append(
                {"tipo": "numero", "texto": f"{self._pagina_preview + 1} / {total}"}
            )
        resultado = self._mostrar_pagina(ruta, overlays=overlays)
        if resultado:
            if not texto and not numeros:
                nota = "Escribe un texto de marca o activa los números de página."
            else:
                nota = "Así se verá en cada página (la marca va semitransparente)."
            self._info_archivo(ruta, resultado[0], nota)

    def _preview_recortar(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo(
                "Elige un PDF y arrastra las asas para recortar los "
                "márgenes de la página."
            )
            return
        resultado = self._mostrar_pagina(ruta)
        if not resultado:
            return
        self.lienzo.set_modo("recorte")
        fracciones = {
            lado: self._widgets[lado][1].value() / 100
            for lado in ("izquierda", "derecha", "arriba", "abajo")
        }
        self.lienzo.set_recorte(fracciones)
        nota = (
            "Arrastra las asas naranjas: lo sombreado es el margen que "
            "se recorta de la hoja (en todas las páginas) y lo de "
            "dentro de la línea punteada es lo que queda visible."
        )
        self._info_archivo(ruta, resultado[0], nota)

    def _al_mover_asa_recorte(self, fracciones):
        self._actualizando = True
        try:
            for lado, fraccion in fracciones.items():
                if lado in self._widgets:
                    self._widgets[lado][1].setValue(round(fraccion * 100, 1))
        finally:
            self._actualizando = False

    def _preview_tapar(self):
        ruta = self._entrada()
        if not ruta:
            self._sin_archivo(
                "Elige un PDF y dibuja un rectángulo sobre lo que "
                "quieras borrar, o escribe el texto a buscar."
            )
            return
        textos = [
            t.strip() for t in self._widgets["textos"][1].text().split(";") if t.strip()
        ]
        zonas, total_zonas, faltantes = ({}, 0, [])
        if textos:
            zonas, total_zonas, faltantes = buscar_texto(ruta, textos)
        overlays = [
            {"tipo": "rect", "rect": rect, "relleno": QColor(0, 0, 0)}
            for rect in zonas.get(self._pagina_preview, [])
        ]
        dibujados_esta = [
            (x0, y0, x1, y1)
            for (pagina, x0, y0, x1, y1) in self._rectangulos_dibujados
            if pagina == self._pagina_preview + 1
        ]
        overlays += [
            {
                "tipo": "rect", "rect": rect,
                "relleno": QColor(0, 0, 0), "borde": QColor("#c2410c"),
            }
            for rect in dibujados_esta
        ]
        resultado = self._mostrar_pagina(ruta, overlays=overlays)
        if not resultado:
            return
        self.lienzo.set_modo("redaccion")
        total_dibujados = len(self._rectangulos_dibujados)
        if faltantes:
            nota = (
                "No se encontró: " + ", ".join(f"«{t}»" for t in faltantes)
                + ". Si ejecutas así, no se guardará nada. Revisa que esté "
                "escrito igual que en el PDF (en escaneados no se puede "
                "buscar, pero sí dibujar el rectángulo)."
            )
        elif not textos and not total_dibujados:
            nota = (
                "Arrastra sobre la página para dibujar lo que quieres "
                "borrar, o escribe un texto para buscarlo en todo el PDF."
            )
        else:
            partes = []
            if total_zonas:
                partes.append(f"{total_zonas} zona(s) por texto buscado")
            if total_dibujados:
                partes.append(
                    f"{total_dibujados} rectángulo(s) dibujado(s) "
                    f"({len(dibujados_esta)} en esta página)"
                )
            nota = (
                "Se taparán " + " y ".join(partes)
                + ". El contenido se elimina del archivo, no solo se cubre."
            )
        self._info_archivo(ruta, resultado[0], nota)

    def _al_dibujar_rectangulo(self, rect):
        self._rectangulos_dibujados.append(
            (self._pagina_preview + 1, *rect)
        )
        self._rectangulos_rehacer = []
        self.actualizar_preview()

    def _deshacer_rectangulo(self):
        if self._rectangulos_dibujados:
            self._rectangulos_rehacer.append(
                self._rectangulos_dibujados.pop())
            self.actualizar_preview()

    def _rehacer_rectangulo(self):
        if self._rectangulos_rehacer:
            self._rectangulos_dibujados.append(
                self._rectangulos_rehacer.pop())
            self.actualizar_preview()

    def _borrar_rectangulos(self):
        if self._rectangulos_dibujados:
            self._rectangulos_rehacer = list(
                reversed(self._rectangulos_dibujados))
        self._rectangulos_dibujados = []
        self.actualizar_preview()

    # --- ejecución ---------------------------------------------------------------
    def _recolectar_valores(self):
        valores = {}
        for clave, (tipo, widget) in self._widgets.items():
            if tipo in ("archivos_pdf", "archivos_imagen"):
                valores[clave] = self._rutas_de_lista(clave)
                if not valores[clave]:
                    raise ErrorPDF("Agrega al menos un archivo a la lista.")
            elif tipo in ("archivo_pdf", "archivo_imagen", "salida_pdf", "salida_docx", "carpeta"):
                valores[clave] = widget.campo.text().strip()
                if not valores[clave]:
                    raise ErrorPDF("Falta elegir una ruta de entrada o de salida.")
            elif tipo in ("texto", "contrasena"):
                valores[clave] = widget.text()
                if tipo == "contrasena" and not valores[clave]:
                    raise ErrorPDF("Escribe la contraseña antes de guardar.")
            elif tipo in ("numero", "decimal"):
                valores[clave] = widget.value()
            elif tipo == "combo":
                valores[clave] = widget.currentData()
            elif tipo == "checkbox":
                valores[clave] = widget.isChecked()
        if self.id == "tapar":
            valores["rectangulos"] = list(self._rectangulos_dibujados)
            if not valores["textos"].strip() and not valores["rectangulos"]:
                raise ErrorPDF(
                    "Dibuja al menos un rectángulo sobre la página o "
                    "escribe un texto a tapar."
                )
        if self.id == "insertar_imagen":
            self.actualizar_preview()
            if not self._firmas:
                raise ErrorPDF(
                    "No queda ninguna firma en la página: sube, dibuja "
                    "o escribe una antes de guardar.")
            if self._firmas:
                valores["pagina"] = self._pagina_firmas \
                    or (self._pagina_preview + 1)
                valores["firmas"] = [
                    {"x_cm": f["rect"][0] / CM_A_PTS,
                     "y_cm": f["rect"][1] / CM_A_PTS,
                     "ancho_cm": (f["rect"][2] - f["rect"][0]) / CM_A_PTS,
                     "rotacion": float(f.get("rotacion") or 0),
                     "imagen": f.get("imagen")}
                    for f in self._firmas
                ]
                primera = valores["firmas"][0]
                valores["x_cm"] = primera["x_cm"]
                valores["y_cm"] = primera["y_cm"]
                valores["ancho_cm"] = primera["ancho_cm"]
            valores.setdefault("ancho_cm", 5.0)
        return valores

    def _ejecutar(self):
        try:
            valores = self._recolectar_valores()
        except ErrorPDF as exc:
            QMessageBox.warning(self, "Falta algo", str(exc))
            return
        destino = self._pedir_destino()
        if destino is None:
            return  # canceló en el explorador: no se procesa nada
        for clave, tipo, _etiqueta, *_resto in self.definicion["campos"]:
            if tipo in ("salida_pdf", "salida_docx"):
                valores[clave] = destino
            elif tipo == "carpeta":
                valores[clave] = destino
        self.boton_ejecutar.setEnabled(False)
        self._poner_estado("proceso", "Procesando…")
        self._hilo = QThread(self)
        self._trabajador = _Trabajador(self.definicion["ejecutar"], valores)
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
