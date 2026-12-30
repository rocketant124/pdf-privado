"""Ventana principal v0.4: barra superior propia, inicio con filtros
por categoría en píldoras y tarjetas limpias, y navegación a los
paneles tipo editor. Inspiración de layout de la referencia que trajo
Sub, con identidad propia (sin logo ni assets de iLovePDF).
"""

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .herramientas import HERRAMIENTAS
from .iconos import pixmap_icono, pixmap_logo
from .editor_pdf import PanelEditorPDF
from .paneles import PanelHerramienta
from .tema import CATEGORIAS, estilo_global, tokens

FILTROS = [
    ("todos", "Todos"),
    ("organizar", "Organizar"),
    ("convertir", "Convertir"),
    ("editar", "Editar"),
    ("seguridad", "Seguridad"),
]


class VentanaPrincipal(QMainWindow):
    def __init__(self, ajustes=None):
        super().__init__()
        self.setWindowTitle("PDF Privado")
        self.resize(1320, 860)
        self.setMinimumSize(640, 480)  # media pantalla y cuartos (v0.8)
        self.ajustes = ajustes or QSettings("PDF Privado", "PDF Privado")
        self.tema = self.ajustes.value("tema", "claro")
        if self.tema not in ("claro", "oscuro"):
            self.tema = "claro"
        self.filtro_actual = "todos"
        self._tarjetas = {}

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._crear_barra_superior())
        self.pila = QStackedWidget()
        layout.addWidget(self.pila, 1)
        self.setCentralWidget(central)

        self.pila.addWidget(self._crear_inicio())
        self._paneles = {}
        self._vistas = {}
        for definicion in HERRAMIENTAS:
            if definicion["id"] == "editar_pdf":
                panel = PanelEditorPDF(definicion, self._volver)
            else:
                panel = PanelHerramienta(definicion, self._volver)
            self._paneles[definicion["id"]] = panel
            self._vistas[definicion["id"]] = panel
            self.pila.addWidget(panel)

        self.cambiar_tema(self.tema, guardar=False)

    # --- barra superior ------------------------------------------------------
    def _crear_barra_superior(self):
        barra = QFrame()
        barra.setObjectName("barraSuperior")
        fila = QHBoxLayout(barra)
        fila.setContentsMargins(18, 8, 18, 8)
        fila.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(pixmap_logo(42))
        logo.setFixedSize(42, 42)
        fila.addWidget(logo)
        nombre = QLabel("PDF Privado")
        nombre.setStyleSheet("font-size: 21px; font-weight: 800;")
        fila.addWidget(nombre)
        fila.addSpacing(22)

        self._accesos_rapidos = []
        for etiqueta, herramienta_id in (
            ("Unir PDF", "fusionar"),
            ("Dividir PDF", "separar"),
            ("Comprimir PDF", "comprimir"),
        ):
            boton = QPushButton(etiqueta)
            boton.setObjectName("accesoRapido")
            boton.setMinimumHeight(44)
            boton.clicked.connect(
                lambda _=False, id_=herramienta_id: self._abrir(id_)
            )
            fila.addWidget(boton)
            self._accesos_rapidos.append(boton)
        fila.addStretch(1)

        self.boton_tema = QPushButton()
        self.boton_tema.setObjectName("botonTema")
        self.boton_tema.setMinimumHeight(44)
        self.boton_tema.setToolTip("Cambiar entre tema claro y oscuro")
        self.boton_tema.clicked.connect(self._alternar_tema)
        fila.addWidget(self.boton_tema)
        return barra

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        if hasattr(self, "_accesos_rapidos"):
            for boton in self._accesos_rapidos:
                boton.setVisible(self.width() >= 900)
        if hasattr(self, "cuadricula"):
            ancho = max(self.width(), 640)
            columnas = 4 if ancho >= 1180 else 3 if ancho >= 940 else \
                2 if ancho >= 660 else 1
            if columnas != getattr(self, "_columnas_inicio", None):
                self.aplicar_filtro(self.filtro_actual)

    # --- tema ------------------------------------------------------------------
    def _alternar_tema(self):
        self.cambiar_tema("oscuro" if self.tema == "claro" else "claro")

    def cambiar_tema(self, nombre_tema, guardar=True):
        self.tema = nombre_tema if nombre_tema in ("claro", "oscuro") else "claro"
        aplicacion = QApplication.instance()
        if aplicacion is not None:
            aplicacion.setStyleSheet(estilo_global(self.tema))
        self.boton_tema.setText(
            "Tema oscuro" if self.tema == "claro" else "Tema claro"
        )
        for panel in getattr(self, "_paneles", {}).values():
            panel.aplicar_tema(self.tema)
        if guardar:
            self.ajustes.setValue("tema", self.tema)
            self.ajustes.sync()

    # --- inicio ------------------------------------------------------------------
    def _crear_inicio(self):
        contenedor = QWidget()
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(34, 30, 34, 30)
        layout.setSpacing(16)

        titulo = QLabel("Herramientas PDF, sin salir de tu computadora")
        titulo.setWordWrap(True)
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        titulo.setStyleSheet("font-size: 34px; font-weight: 800;")
        layout.addWidget(titulo)

        subtitulo = QLabel(
            "Une, divide, comprime, convierte y firma tus PDF "
            "sin subir tus archivos a ningún servidor. Sin cuentas, "
            "sin internet: todo se procesa aquí, en tu computadora."
        )
        subtitulo.setWordWrap(True)
        subtitulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitulo.setStyleSheet("font-size: 16px;")
        layout.addWidget(subtitulo)

        fila_filtros = QHBoxLayout()
        fila_filtros.setSpacing(10)
        fila_filtros.addStretch(1)
        self._botones_filtro = {}
        for categoria, etiqueta in FILTROS:
            boton = QPushButton(etiqueta)
            boton.setObjectName("pildora")
            boton.setMinimumHeight(44)
            boton.setCursor(Qt.CursorShape.PointingHandCursor)
            boton.clicked.connect(
                lambda _=False, c=categoria: self.aplicar_filtro(c)
            )
            self._botones_filtro[categoria] = boton
            fila_filtros.addWidget(boton)
        fila_filtros.addStretch(1)
        layout.addLayout(fila_filtros)

        self.cuadricula = QGridLayout()
        self.cuadricula.setSpacing(16)
        layout.addLayout(self.cuadricula)
        for definicion in HERRAMIENTAS:
            self._tarjetas[definicion["id"]] = self._crear_tarjeta(definicion)
        self.aplicar_filtro("todos")

        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(contenedor)
        return scroll

    def aplicar_filtro(self, categoria):
        """Muestra solo las tarjetas de la categoría. Devuelve sus ids."""
        self.filtro_actual = categoria
        for clave, boton in self._botones_filtro.items():
            boton.setProperty("activa", "true" if clave == categoria else "false")
            boton.style().unpolish(boton)
            boton.style().polish(boton)
        while self.cuadricula.count():
            self.cuadricula.takeAt(0)
        visibles = []
        # La cuadrícula refluye según el ancho (v0.8): 4 en grande,
        # 2 en media pantalla, 1 en un cuarto angosto.
        ancho = max(self.width(), 640)
        columnas = 4 if ancho >= 1180 else 3 if ancho >= 940 else \
            2 if ancho >= 660 else 1
        self._columnas_inicio = columnas
        for definicion in HERRAMIENTAS:
            if categoria != "todos" and definicion.get("categoria") != categoria:
                self._tarjetas[definicion["id"]].hide()
                continue
            tarjeta = self._tarjetas[definicion["id"]]
            tarjeta.show()
            indice = len(visibles)
            self.cuadricula.addWidget(
                tarjeta, indice // columnas, indice % columnas
            )
            visibles.append(definicion["id"])
        for columna in range(columnas):
            self.cuadricula.setColumnStretch(columna, 1)
        return visibles

    def _crear_tarjeta(self, definicion):
        categoria = definicion.get("categoria", "organizar")
        tarjeta = QPushButton()
        tarjeta.setObjectName("tarjetaBoton")
        tarjeta.setMinimumHeight(184)
        tarjeta.setCursor(Qt.CursorShape.PointingHandCursor)
        tarjeta.setToolTip(definicion["descripcion"])

        interior = QVBoxLayout(tarjeta)
        interior.setContentsMargins(20, 18, 20, 18)
        interior.setSpacing(10)

        icono = QLabel()
        icono.setPixmap(pixmap_icono(definicion["id"], categoria, 56))
        icono.setFixedSize(56, 56)
        interior.addWidget(icono)

        nombre = QLabel(definicion["nombre"])
        nombre.setWordWrap(True)
        nombre.setStyleSheet("font-size: 18px; font-weight: 800;")
        interior.addWidget(nombre)

        descripcion = QLabel(definicion["descripcion"])
        descripcion.setWordWrap(True)
        descripcion.setStyleSheet("font-size: 13.5px;")
        interior.addWidget(descripcion)
        interior.addStretch(1)

        tarjeta.clicked.connect(
            lambda _=False, id_=definicion["id"]: self._abrir(id_)
        )
        return tarjeta

    # --- navegación --------------------------------------------------------------
    def _abrir(self, herramienta_id):
        self.pila.setCurrentWidget(self._vistas[herramienta_id])
        self._paneles[herramienta_id].actualizar_preview()

    def _volver(self):
        self.pila.setCurrentIndex(0)
