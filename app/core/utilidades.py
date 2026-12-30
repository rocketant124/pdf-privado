"""Validaciones compartidas por todas las herramientas.

Reglas de la casa:
- Nunca se sobrescribe el archivo de entrada: la salida debe ser otra ruta.
- Los errores son ErrorPDF con mensaje claro en español, nada de print.
- Todo es local: este módulo no toca la red.
"""

from pathlib import Path

from .errores import ErrorPDF


def _como_ruta(valor) -> Path:
    return Path(valor).expanduser()


def validar_entrada(valor, extensiones=None, descripcion="archivo") -> Path:
    ruta = _como_ruta(valor)
    if not ruta.is_file():
        raise ErrorPDF(f"No se encontró el {descripcion}: {ruta}")
    if extensiones and ruta.suffix.lower() not in extensiones:
        permitidas = ", ".join(sorted(extensiones))
        raise ErrorPDF(
            f"El {descripcion} debe tener una de estas extensiones ({permitidas}): {ruta.name}"
        )
    return ruta


def validar_entrada_pdf(valor) -> Path:
    return validar_entrada(valor, {".pdf"}, "PDF de entrada")


def _es_misma_ruta(a: Path, b: Path) -> bool:
    try:
        if a.resolve() == b.resolve():
            return True
    except OSError:
        pass
    try:
        return a.exists() and b.exists() and a.samefile(b)
    except OSError:
        return False


def validar_salida(entradas, salida, extension=None) -> Path:
    """Valida la ruta de salida y crea su carpeta si no existe.

    Rechaza que la salida sea el mismo archivo que alguna entrada, para
    no destruir nunca el original.
    """
    ruta = _como_ruta(salida)
    if extension and ruta.suffix.lower() != extension:
        raise ErrorPDF(f"El archivo de salida debe terminar en {extension}: {ruta.name}")
    if ruta.is_dir():
        raise ErrorPDF(f"La salida es una carpeta, no un archivo: {ruta}")
    for entrada in entradas:
        if _es_misma_ruta(_como_ruta(entrada), ruta):
            raise ErrorPDF(
                "La salida no puede ser el mismo archivo de entrada: "
                "el original nunca se sobrescribe. Elige otro nombre."
            )
    padre = ruta.parent
    if str(padre) and not padre.exists():
        padre.mkdir(parents=True, exist_ok=True)
    return ruta


def validar_carpeta_salida(carpeta) -> Path:
    ruta = _como_ruta(carpeta)
    if ruta.exists() and not ruta.is_dir():
        raise ErrorPDF(f"La carpeta de salida no es una carpeta: {ruta}")
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def ruta_libre(carpeta: Path, nombre: str) -> Path:
    """Devuelve una ruta que no existe todavía (agrega _1, _2, ...)."""
    candidata = carpeta / nombre
    if not candidata.exists():
        return candidata
    tallo, sufijo = candidata.stem, candidata.suffix
    contador = 1
    while True:
        candidata = carpeta / f"{tallo}_{contador}{sufijo}"
        if not candidata.exists():
            return candidata
        contador += 1


# --- coordenadas visibles vs. coordenadas internas de PyMuPDF ---------------
# La interfaz y el núcleo hablan en coordenadas VISIBLES: origen en la
# esquina superior izquierda de la página tal como se ve (con su rotación
# aplicada) y tamaño pagina.rect. PyMuPDF, en cambio, inserta/busca en
# coordenadas internas SIN rotar (origen en la esquina superior izquierda
# del cropbox sin girar). En páginas sin rotar coinciden; en páginas a
# 90/180/270 hay que convertir, o lo guardado cae en otro lado (y de lado).
# Al insertar texto/imagen además va rotate=pagina.rotation para que el
# contenido quede derecho al ver la página.


def punto_visible_a_pdf(pagina, x, y):
    """Punto visible (como se ve la página) -> punto interno de PyMuPDF."""
    rotacion = pagina.rotation % 360
    ancho = pagina.cropbox.width
    alto = pagina.cropbox.height
    if rotacion == 90:
        return (y, alto - x)
    if rotacion == 180:
        return (ancho - x, alto - y)
    if rotacion == 270:
        return (ancho - y, x)
    return (x, y)


def punto_pdf_a_visible(pagina, x, y):
    """Punto interno de PyMuPDF -> punto visible (como se ve la página)."""
    rotacion = pagina.rotation % 360
    ancho = pagina.cropbox.width
    alto = pagina.cropbox.height
    if rotacion == 90:
        return (alto - y, x)
    if rotacion == 180:
        return (ancho - x, alto - y)
    if rotacion == 270:
        return (y, ancho - x)
    return (x, y)


def rect_visible_a_pdf(pagina, rect):
    """Rectángulo visible (x0, y0, x1, y1) -> fitz.Rect interno."""
    import pymupdf as fitz

    ax, ay = punto_visible_a_pdf(pagina, rect[0], rect[1])
    bx, by = punto_visible_a_pdf(pagina, rect[2], rect[3])
    return fitz.Rect(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


def rect_pdf_a_visible(pagina, rect):
    """Rectángulo interno de PyMuPDF -> tupla visible (x0, y0, x1, y1)."""
    ax, ay = punto_pdf_a_visible(pagina, rect[0], rect[1])
    bx, by = punto_pdf_a_visible(pagina, rect[2], rect[3])
    return (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


def abrir_pdf(ruta: Path):
    """Abre un PDF con PyMuPDF y traduce los fallos a ErrorPDF."""
    import pymupdf as fitz

    try:
        doc = fitz.open(ruta)
    except Exception as exc:  # archivo corrupto o que no es PDF
        raise ErrorPDF(f"No se pudo abrir el PDF '{ruta.name}': {exc}") from exc
    if doc.needs_pass:
        doc.close()
        raise ErrorPDF(
            f"El PDF '{ruta.name}' está protegido con contraseña. "
            "Desbloquéalo primero con la herramienta Proteger / desbloquear."
        )
    if doc.page_count == 0:
        doc.close()
        raise ErrorPDF(f"El PDF '{ruta.name}' no tiene páginas.")
    return doc
