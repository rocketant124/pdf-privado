"""Conversiones: PDF a Word, PDF a imágenes, imágenes a PDF, extraer imágenes."""

from pathlib import Path

from .errores import ErrorPDF
from .paginas import parsear_seleccion
from .utilidades import (
    abrir_pdf,
    ruta_libre,
    validar_carpeta_salida,
    validar_entrada,
    validar_entrada_pdf,
    validar_salida,
)

EXTENSIONES_IMAGEN = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
TAMANOS_PAGINA = {"carta": (612, 792), "a4": (595, 842)}


def pdf_a_word(entrada, salida):
    """Convierte a .docx con pdf2docx. En PDF escaneados no saca texto (sin OCR)."""
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".docx")
    # Comprobar antes que no esté protegido, para dar un error claro.
    doc = abrir_pdf(ruta)
    doc.close()

    from pdf2docx import Converter

    convertidor = None
    try:
        convertidor = Converter(str(ruta))
        convertidor.convert(str(destino), start=0, end=None)
    except Exception as exc:
        raise ErrorPDF(f"No se pudo convertir a Word: {exc}") from exc
    finally:
        if convertidor is not None:
            convertidor.close()
    if not destino.is_file() or destino.stat().st_size == 0:
        raise ErrorPDF("La conversión a Word no generó ningún archivo.")
    return destino


def pdf_a_imagenes(entrada, carpeta_salida, formato="png", dpi=150, seleccion=None):
    """Renderiza páginas como JPG/PNG. Devuelve la lista de rutas creadas."""
    ruta = validar_entrada_pdf(entrada)
    carpeta = validar_carpeta_salida(carpeta_salida)
    formato = str(formato).lower().lstrip(".")
    if formato in ("jpg", "jpeg"):
        formato, extension = "jpeg", "jpg"
    elif formato == "png":
        extension = "png"
    else:
        raise ErrorPDF("El formato de imagen debe ser PNG o JPG.")
    if not isinstance(dpi, (int, float)) or not 36 <= dpi <= 600:
        raise ErrorPDF("El DPI debe estar entre 36 y 600 (150 es un buen valor).")

    import pymupdf as fitz

    doc = abrir_pdf(ruta)
    creadas: list[Path] = []
    try:
        if seleccion:
            indices = parsear_seleccion(seleccion, doc.page_count)
        else:
            indices = list(range(doc.page_count))
        zoom = dpi / 72.0
        matriz = fitz.Matrix(zoom, zoom)
        for indice in indices:
            pagina = doc[indice]
            pixmap = pagina.get_pixmap(matrix=matriz, alpha=(formato == "png"))
            destino = ruta_libre(
                carpeta, f"{ruta.stem}_pagina-{indice + 1:03d}.{extension}"
            )
            pixmap.save(destino)
            creadas.append(destino)
    finally:
        doc.close()
    return creadas


def imagenes_a_pdf(imagenes, salida, tamano_pagina="carta", margen_pts=36):
    """Crea un PDF con una imagen por página, en el orden dado.

    tamano_pagina: 'carta', 'a4' o 'ajustar' (la página toma el tamaño
    de la imagen a 72 dpi). En carta/A4 la imagen se centra dentro del
    margen conservando su proporción.
    """
    rutas = [validar_entrada(i, EXTENSIONES_IMAGEN, "imagen") for i in imagenes]
    if not rutas:
        raise ErrorPDF("Elige al menos una imagen.")
    destino = validar_salida(rutas, salida, ".pdf")
    tamano_pagina = str(tamano_pagina).lower()
    if tamano_pagina not in (*TAMANOS_PAGINA, "ajustar"):
        raise ErrorPDF("El tamaño de página debe ser 'carta', 'a4' o 'ajustar'.")

    import pymupdf as fitz
    from PIL import Image

    doc = fitz.open()
    try:
        for ruta in rutas:
            try:
                with Image.open(ruta) as imagen:
                    ancho_px, alto_px = imagen.size
            except Exception as exc:
                raise ErrorPDF(f"No se pudo leer la imagen '{ruta.name}': {exc}") from exc
            if ancho_px <= 0 or alto_px <= 0:
                raise ErrorPDF(f"La imagen '{ruta.name}' tiene tamaño cero.")

            if tamano_pagina == "ajustar":
                ancho_pagina, alto_pagina = float(ancho_px), float(alto_px)
                rect = fitz.Rect(0, 0, ancho_pagina, alto_pagina)
            else:
                ancho_pagina, alto_pagina = TAMANOS_PAGINA[tamano_pagina]
                # Carta/A4 en vertical u horizontal según la imagen.
                if ancho_px > alto_px:
                    ancho_pagina, alto_pagina = alto_pagina, ancho_pagina
                disponible_ancho = ancho_pagina - 2 * margen_pts
                disponible_alto = alto_pagina - 2 * margen_pts
                escala = min(disponible_ancho / ancho_px, disponible_alto / alto_px)
                ancho_img, alto_img = ancho_px * escala, alto_px * escala
                x0 = (ancho_pagina - ancho_img) / 2
                y0 = (alto_pagina - alto_img) / 2
                rect = fitz.Rect(x0, y0, x0 + ancho_img, y0 + alto_img)

            pagina = doc.new_page(width=ancho_pagina, height=alto_pagina)
            pagina.insert_image(rect, filename=str(ruta), keep_proportion=True)
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino


def extraer_imagenes(entrada, carpeta_salida):
    """Extrae las imágenes incrustadas tal cual están. Devuelve rutas creadas.

    Si el PDF no trae imágenes incrustadas devuelve lista vacía (la
    interfaz avisa); no es un error.
    """
    ruta = validar_entrada_pdf(entrada)
    carpeta = validar_carpeta_salida(carpeta_salida)
    doc = abrir_pdf(ruta)
    creadas: list[Path] = []
    try:
        vistos: set[int] = set()
        contador = 0
        for numero_pagina in range(doc.page_count):
            for info in doc.get_page_images(numero_pagina, full=True):
                xref = info[0]
                if xref in vistos:
                    continue
                vistos.add(xref)
                try:
                    datos = doc.extract_image(xref)
                except Exception:
                    continue
                if not datos or not datos.get("image"):
                    continue
                contador += 1
                extension = datos.get("ext", "png")
                destino = ruta_libre(
                    carpeta, f"{ruta.stem}_imagen-{contador:03d}.{extension}"
                )
                destino.write_bytes(datos["image"])
                creadas.append(destino)
    finally:
        doc.close()
    return creadas
