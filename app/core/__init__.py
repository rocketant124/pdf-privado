"""Núcleo de PDF Privado: 14 herramientas, sin interfaz y sin red."""

from .convertir import extraer_imagenes, imagenes_a_pdf, pdf_a_imagenes, pdf_a_word
from .editar import (
    comprimir_pdf,
    insertar_firmas,
    insertar_imagen,
    insertar_imagen_libre,
    marca_agua_y_numeros,
    recortar_margenes,
    tapar_datos,
)
from .editar_avanzado import aplicar_edicion, color_a_hex, extraer_spans
from .errores import ErrorPDF
from .paginas import (
    contar_paginas,
    fusionar_pdfs,
    organizar_pdf,
    parsear_seleccion,
    separar_pdf,
)
from .seguridad import desbloquear_pdf, proteger_pdf

__all__ = [
    "ErrorPDF",
    "contar_paginas",
    "parsear_seleccion",
    "fusionar_pdfs",
    "separar_pdf",
    "organizar_pdf",
    "comprimir_pdf",
    "pdf_a_word",
    "pdf_a_imagenes",
    "imagenes_a_pdf",
    "insertar_imagen",
    "insertar_imagen_libre",
    "insertar_firmas",
    "marca_agua_y_numeros",
    "proteger_pdf",
    "desbloquear_pdf",
    "extraer_imagenes",
    "recortar_margenes",
    "tapar_datos",
    "aplicar_edicion",
    "extraer_spans",
    "color_a_hex",
]
