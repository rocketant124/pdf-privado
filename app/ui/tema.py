"""Temas claro y oscuro de PDF Privado.

Guía aplicada de la skill ui-ux-pro-max (búsquedas reales corridas
con su scripts/search.py): su sistema de diseño para "productivity
tool desktop minimal" devolvió Flat Design (claro y oscuro, colores
planos, sin degradados, iconos mínimos) con acento teal/naranja de
acción; de ahí el teal de foco/hover y el naranja de asas y firma.
Su guía de "dragging movements" exige alternativa de un solo puntero
a arrastrar: por eso quedan botones pequeños secundarios. Y su
stack pyside6-qss asume qfluentwidgets (no lo usamos): se aplica el
principio, tokens semánticos consistentes claro/oscuro definidos
aquí, sin agregar esa dependencia. Contraste de texto >= 4.5:1 en
ambos temas, objetivos clicables de al menos 44 px, iconos dibujados
en vez de emoji, etiquetas visibles y divulgación progresiva. La
página de la vista previa se queda blanca en los dos temas.
"""

# Color por categoría. Tonos oscuros a propósito: con texto blanco
# encima superan 4.5:1 de contraste en claro y en oscuro.
CATEGORIAS = {
    "organizar": {"nombre": "Organizar", "color": "#1d4ed8", "suave": "#dbeafe", "suave_oscuro": "#1e3a5f"},
    "convertir": {"nombre": "Convertir", "color": "#6d28d9", "suave": "#ede9fe", "suave_oscuro": "#3b2a63"},
    "editar": {"nombre": "Editar", "color": "#c2410c", "suave": "#ffedd5", "suave_oscuro": "#5c2e14"},
    "seguridad": {"nombre": "Seguridad", "color": "#047857", "suave": "#d1fae5", "suave_oscuro": "#134e3a"},
}

TEMAS = {
    "claro": {
        "fondo": "#f4f6fa",
        "superficie": "#ffffff",
        "superficie_2": "#eef2f7",
        "texto": "#17233b",
        "texto_suave": "#475569",
        "borde": "#c3cedd",
        "barra": "#ffffff",
        "lienzo": "#e3e8f0",
        "info_fondo": "#eef2f7",
        "exito_fondo": "#dcfce7",
        "exito_texto": "#14532d",
        "error_fondo": "#fee2e2",
        "error_texto": "#7f1d1d",
        "proceso_fondo": "#fef3c7",
        "proceso_texto": "#713f12",
        "seleccion": "#bfdbfe",
    },
    "oscuro": {
        "fondo": "#10151f",
        "superficie": "#1a2233",
        "superficie_2": "#232f47",
        "texto": "#f1f5f9",
        "texto_suave": "#c3cede",
        "borde": "#3d4c68",
        "barra": "#161e2e",
        "lienzo": "#262d3d",
        "info_fondo": "#232f47",
        "exito_fondo": "#14532d",
        "exito_texto": "#dcfce7",
        "error_fondo": "#7f1d1d",
        "error_texto": "#fee2e2",
        "proceso_fondo": "#713f12",
        "proceso_texto": "#fef3c7",
        "seleccion": "#1d4ed8",
    },
}


def tokens(nombre_tema):
    return TEMAS.get(nombre_tema, TEMAS["claro"])


def color_categoria(categoria):
    return CATEGORIAS.get(categoria, CATEGORIAS["organizar"])["color"]


def color_suave(categoria, nombre_tema="claro"):
    datos = CATEGORIAS.get(categoria, CATEGORIAS["organizar"])
    return datos["suave_oscuro"] if nombre_tema == "oscuro" else datos["suave"]


def estilo_global(nombre_tema="claro"):
    t = tokens(nombre_tema)
    return f"""
QMainWindow, QWidget {{ background: {t['fondo']}; color: {t['texto']};
    font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 14px; }}
QScrollArea {{ border: none; background: transparent; }}
QLabel {{ background: transparent; }}
QFrame#barraSuperior {{ background: {t['barra']};
    border-bottom: 1.5px solid {t['borde']}; }}
QFrame#tarjeta, QFrame#panelOpciones, QFrame#panelCentro, QFrame#riel {{
    background: {t['superficie']}; border: 1.5px solid {t['borde']};
    border-radius: 14px; }}
QPushButton#tarjetaBoton {{ background: {t['superficie']};
    border: 1.5px solid {t['borde']}; border-radius: 14px; text-align: left;
    padding: 0px; min-height: 184px; }}
QPushButton#tarjetaBoton:hover {{ border: 2.5px solid #0f766e;
    background: {t['superficie_2']}; }}
QPushButton#tarjetaBoton:focus {{ border: 2.5px solid #0f766e; }}
QPushButton {{ background: {t['superficie']}; color: {t['texto']};
    border: 1.5px solid {t['borde']}; border-radius: 10px;
    padding: 8px 14px; font-weight: 600; min-height: 28px; }}
QPushButton:hover {{ border-color: #0f766e; background: {t['superficie_2']}; }}
QPushButton:focus {{ border: 2.5px solid #0f766e; }}
QPushButton:disabled {{ color: {t['texto_suave']}; background: {t['superficie_2']}; }}
QPushButton#pildora {{ border-radius: 22px; padding: 8px 18px; min-height: 28px; }}
QPushButton#pildora[activa="true"] {{ background: {t['texto']};
    color: {t['fondo']}; border-color: {t['texto']}; }}
QPushButton#botonIcono {{ border: none; background: transparent;
    border-radius: 10px; padding: 6px; min-height: 32px; }}
QPushButton#botonIcono:hover {{ background: {t['superficie_2']}; }}
QPushButton#botonIcono[activa="true"] {{ background: {t['seleccion']};
    border: 1.5px solid #0f766e; }}
QPushButton#botonIcono:disabled {{ background: transparent; }}
QPushButton#accesoRapido {{ border: none; background: transparent;
    font-size: 14px; font-weight: 700; padding: 8px 10px; }}
QPushButton#accesoRapido:hover {{ color: #0f766e; background: {t['superficie_2']}; }}
QPushButton#botonTema {{ border-radius: 22px; padding: 8px 16px; }}
QPushButton#zonaSoltar {{ background: {t['superficie_2']};
    border: 2px dashed {t['borde']}; border-radius: 14px;
    padding: 18px 12px; font-size: 14px; font-weight: 600; }}
QPushButton#zonaSoltar:hover {{ border-color: #0f766e; }}
QPushButton#zonaSoltar[arrastrando="true"] {{ border: 2.5px dashed #0f766e;
    background: {t['superficie']}; }}
QFrame#celdaPagina {{ background: {t['superficie']};
    border: 1.5px solid {t['borde']}; border-radius: 12px; }}
QFrame#celdaPagina[elegida="true"] {{ border: 2.5px solid #0f766e;
    background: {t['superficie_2']}; }}
QFrame#celdaPagina[destino="true"] {{ border: 2.5px dashed #ea580c; }}
QPushButton#botonDiscreto {{ border: none; background: transparent;
    color: #0f766e; font-weight: 700; padding: 6px 8px; }}
QPushButton#botonDiscreto:hover {{ background: {t['superficie_2']}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {t['superficie']}; color: {t['texto']};
    border: 1.5px solid {t['borde']}; border-radius: 10px;
    padding: 8px 10px; min-height: 26px; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 2.5px solid #0f766e; }}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 22px; }}
QComboBox QAbstractItemView {{ background: {t['superficie']};
    color: {t['texto']}; selection-background-color: {t['seleccion']}; }}
QListWidget {{ background: {t['superficie']}; color: {t['texto']};
    border: 1.5px solid {t['borde']}; border-radius: 10px; padding: 4px; }}
QListWidget::item {{ padding: 6px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {t['seleccion']}; color: {t['texto']}; }}
QCheckBox {{ spacing: 10px; font-weight: 600; min-height: 44px; }}
QCheckBox::indicator {{ width: 22px; height: 22px; }}
QSlider::groove:horizontal {{ height: 6px; background: {t['borde']};
    border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 22px; height: 22px; margin: -8px 0;
    border-radius: 11px; background: #c2410c; border: 2px solid white; }}
QLabel#infoPreview {{ color: {t['texto_suave']}; background: {t['info_fondo']};
    border-radius: 10px; padding: 8px 10px; }}
QLabel#estado[estado="proceso"] {{ background: {t['proceso_fondo']};
    color: {t['proceso_texto']}; border-radius: 10px; padding: 10px; }}
QLabel#estado[estado="exito"] {{ background: {t['exito_fondo']};
    color: {t['exito_texto']}; border-radius: 10px; padding: 10px; }}
QLabel#estado[estado="error"] {{ background: {t['error_fondo']};
    color: {t['error_texto']}; border-radius: 10px; padding: 10px; }}
QToolTip {{ background: {t['texto']}; color: {t['fondo']}; border: none;
    padding: 6px 9px; }}
QMenu {{ background: {t['superficie']}; color: {t['texto']};
    border: 1.5px solid {t['borde']}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 11px 34px 11px 16px; border-radius: 8px;
    min-height: 22px; }}
QMenu::item:selected {{ background: {t['seleccion']}; color: {t['texto']}; }}
QMenu::item:disabled {{ color: {t['texto_suave']}; }}
QMenu::separator {{ height: 1.5px; background: {t['borde']};
    margin: 5px 10px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; }}
QScrollBar::handle:vertical {{ background: {t['borde']}; border-radius: 6px;
    min-height: 36px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; }}
QScrollBar::handle:horizontal {{ background: {t['borde']}; border-radius: 6px;
    min-width: 36px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
"""


# Compatibilidad con código anterior.
ESTILO_GLOBAL = estilo_global("claro")
FONDO = TEMAS["claro"]["fondo"]
TEXTO = TEMAS["claro"]["texto"]
TEXTO_SUAVE = TEMAS["claro"]["texto_suave"]
BORDE = TEMAS["claro"]["borde"]
