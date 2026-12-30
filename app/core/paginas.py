"""Herramientas de páginas: fusionar, separar/extraer y organizar."""

import re

from .errores import ErrorPDF
from .utilidades import abrir_pdf, validar_entrada_pdf, validar_salida

_BLOQUE = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")


def parsear_seleccion(seleccion: str, total_paginas: int) -> list[int]:
    """Convierte '1, 3, 5-8' en índices base 0, en el orden escrito.

    Estricto a propósito (esto corrige el script original): cualquier
    texto inválido, bloque vacío o página fuera de rango lanza ErrorPDF
    en vez de ignorarse en silencio. Los duplicados se quitan quedándose
    con la primera aparición, así '5, 1' entrega 5 y luego 1.
    """
    if not isinstance(seleccion, str) or not seleccion.strip():
        raise ErrorPDF("Escribe qué páginas quieres, por ejemplo: 1, 3, 5-8")
    if total_paginas < 1:
        raise ErrorPDF("El PDF no tiene páginas.")

    resultado: list[int] = []
    vistos: set[int] = set()
    for bloque in seleccion.split(","):
        bloque = bloque.strip()
        coincidencia = _BLOQUE.match(bloque)
        if not coincidencia:
            raise ErrorPDF(
                f"'{bloque}' no es una página ni un rango válido. "
                "Usa números y rangos, por ejemplo: 1, 3, 5-8"
            )
        inicio = int(coincidencia.group(1))
        fin = int(coincidencia.group(2)) if coincidencia.group(2) else inicio
        if inicio > fin:
            raise ErrorPDF(f"El rango '{bloque}' va al revés: el inicio es mayor que el fin.")
        if inicio < 1 or fin > total_paginas:
            raise ErrorPDF(
                f"'{bloque}' está fuera del PDF, que tiene {total_paginas} página(s)."
            )
        for pagina in range(inicio, fin + 1):
            indice = pagina - 1
            if indice not in vistos:
                vistos.add(indice)
                resultado.append(indice)
    if not resultado:
        raise ErrorPDF("La selección no incluye ninguna página.")
    return resultado


def contar_paginas(entrada) -> int:
    ruta = validar_entrada_pdf(entrada)
    doc = abrir_pdf(ruta)
    try:
        return doc.page_count
    finally:
        doc.close()


def fusionar_pdfs(entradas, salida):
    """Une varios PDF en el orden dado, conservando marcadores si los hay."""
    from pypdf import PdfReader, PdfWriter

    rutas = [validar_entrada_pdf(e) for e in entradas]
    if len(rutas) < 2:
        raise ErrorPDF("Para fusionar necesitas al menos 2 archivos PDF.")
    destino = validar_salida(rutas, salida, ".pdf")

    escritor = PdfWriter()
    lectores = []
    try:
        for ruta in rutas:
            lector = PdfReader(ruta)
            lectores.append(lector)
            if lector.is_encrypted:
                raise ErrorPDF(
                    f"El PDF '{ruta.name}' está protegido con contraseña. "
                    "Desbloquéalo primero."
                )
            if len(lector.pages) == 0:
                raise ErrorPDF(f"El PDF '{ruta.name}' no tiene páginas.")
            # append() conserva el índice/marcadores mejor que add_page().
            escritor.append(lector)
        with open(destino, "wb") as archivo:
            escritor.write(archivo)
    except ErrorPDF:
        raise
    except Exception as exc:
        raise ErrorPDF(f"No se pudieron fusionar los PDF: {exc}") from exc
    finally:
        escritor.close()
        # Cerrar también los lectores: en Windows un PDF abierto bloquea
        # el archivo de entrada hasta que el recolector lo suelta.
        for lector in lectores:
            lector.close()
    return destino


def separar_pdf(entrada, salida, seleccion: str):
    """Extrae las páginas indicadas ('1, 3, 5-8') en el orden escrito."""
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    doc = abrir_pdf(ruta)
    try:
        indices = parsear_seleccion(seleccion, doc.page_count)
        nuevo = doc.__class__()  # documento vacío de PyMuPDF
        try:
            for indice in indices:
                nuevo.insert_pdf(doc, from_page=indice, to_page=indice)
            nuevo.save(destino, garbage=3, deflate=True)
        finally:
            nuevo.close()
    finally:
        doc.close()
    return destino


def organizar_pdf(entrada, salida, orden, rotaciones=None):
    """Reordena/elimina páginas y aplica rotaciones.

    orden: lista de páginas base 1 en el nuevo orden, o texto '3, 1, 2'.
           Las páginas que no aparezcan quedan eliminadas.
    rotaciones: dict {página_base_1: grados} con múltiplos de 90
                (90, 180, 270 o negativos). Se suma a la rotación actual.
    """
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    doc = abrir_pdf(ruta)
    try:
        if isinstance(orden, str):
            indices = parsear_seleccion(orden, doc.page_count)
        else:
            indices = []
            vistos = set()
            for pagina in orden:
                if not isinstance(pagina, int) or isinstance(pagina, bool):
                    raise ErrorPDF(f"El orden debe ser números de página, no: {pagina!r}")
                if pagina < 1 or pagina > doc.page_count:
                    raise ErrorPDF(
                        f"La página {pagina} está fuera del PDF, "
                        f"que tiene {doc.page_count} página(s)."
                    )
                if pagina in vistos:
                    raise ErrorPDF(f"La página {pagina} aparece dos veces en el orden.")
                vistos.add(pagina)
                indices.append(pagina - 1)
            if not indices:
                raise ErrorPDF("El nuevo orden no incluye ninguna página.")

        rotaciones = rotaciones or {}
        for pagina, grados in rotaciones.items():
            if not isinstance(pagina, int) or pagina < 1 or pagina > doc.page_count:
                raise ErrorPDF(f"No se puede rotar la página {pagina}: no existe en el PDF.")
            if grados % 90 != 0:
                raise ErrorPDF(
                    f"La rotación de la página {pagina} debe ser múltiplo de 90, no {grados}."
                )

        doc.select(indices)
        # Tras select(), la posición i corresponde a la página original indices[i].
        for posicion, indice_original in enumerate(indices):
            grados = rotaciones.get(indice_original + 1, 0)
            if grados:
                pagina = doc[posicion]
                pagina.set_rotation((pagina.rotation + grados) % 360)
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino
