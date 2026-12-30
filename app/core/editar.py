"""Edición: comprimir, insertar imagen, marca de agua, recortar, tapar datos."""

from .convertir import EXTENSIONES_IMAGEN
from .errores import ErrorPDF
from .utilidades import (
    abrir_pdf,
    punto_visible_a_pdf,
    rect_visible_a_pdf,
    validar_entrada,
    validar_entrada_pdf,
    validar_salida,
)

CM_A_PTS = 72 / 2.54  # 1 pulgada = 72 pts = 2.54 cm

POSICIONES = {
    "arriba-izquierda", "arriba-centro", "arriba-derecha",
    "centro-izquierda", "centro", "centro-derecha",
    "abajo-izquierda", "abajo-centro", "abajo-derecha",
}


def comprimir_pdf(entrada, salida):
    """Recomprime con PyMuPDF (garbage + deflate). Devuelve tamaños.

    En PDF de texto suele bajar bastante; en escaneados puede bajar poco
    porque las imágenes ya vienen comprimidas. Nunca promete un %.
    """
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    antes = ruta.stat().st_size
    doc = abrir_pdf(ruta)
    try:
        doc.save(
            destino,
            garbage=4,
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            use_objstms=1,
        )
    finally:
        doc.close()
    despues = destino.stat().st_size
    reduccion = (1 - despues / antes) * 100 if antes else 0.0
    return {
        "ruta": destino,
        "bytes_antes": antes,
        "bytes_despues": despues,
        "reduccion_porcentaje": round(reduccion, 1),
    }


def insertar_imagen(
    entrada,
    imagen,
    salida,
    pagina=1,
    posicion="abajo-derecha",
    ancho_cm=5.0,
    margen_cm=1.5,
):
    """Inserta una imagen/firma en una página, dentro de la página siempre.

    Corrige el script original: el ancho se pide en cm (no píxeles
    tratados como puntos), la posición es predefinida y el rectángulo
    se calcula desde el tamaño real de la página, así nunca queda fuera.
    """
    ruta = validar_entrada_pdf(entrada)
    ruta_imagen = validar_entrada(imagen, EXTENSIONES_IMAGEN, "imagen a insertar")
    destino = validar_salida([ruta, ruta_imagen], salida, ".pdf")
    if posicion not in POSICIONES:
        raise ErrorPDF(f"Posición no válida: {posicion}. Opciones: {', '.join(sorted(POSICIONES))}")
    if not isinstance(ancho_cm, (int, float)) or ancho_cm <= 0:
        raise ErrorPDF("El ancho de la imagen debe ser mayor que 0 cm.")
    if margen_cm < 0:
        raise ErrorPDF("El margen no puede ser negativo.")

    import pymupdf as fitz
    from PIL import Image

    try:
        with Image.open(ruta_imagen) as img:
            ancho_px, alto_px = img.size
    except Exception as exc:
        raise ErrorPDF(f"No se pudo leer la imagen '{ruta_imagen.name}': {exc}") from exc

    doc = abrir_pdf(ruta)
    try:
        if not isinstance(pagina, int) or pagina < 1 or pagina > doc.page_count:
            raise ErrorPDF(
                f"La página {pagina} no existe: el PDF tiene {doc.page_count} página(s)."
            )
        pagina_pdf = doc[pagina - 1]
        # Coordenadas visibles (página tal como se ve, con su rotación).
        rect_pagina = fitz.Rect(0, 0, pagina_pdf.rect.width, pagina_pdf.rect.height)
        margen = margen_cm * CM_A_PTS

        ancho = ancho_cm * CM_A_PTS
        alto = ancho * (alto_px / ancho_px)
        # Encoger si no cabe con el margen pedido.
        max_ancho = rect_pagina.width - 2 * margen
        max_alto = rect_pagina.height - 2 * margen
        if max_ancho <= 0 or max_alto <= 0:
            raise ErrorPDF("El margen es demasiado grande para esta página.")
        escala = min(1.0, max_ancho / ancho, max_alto / alto)
        ancho, alto = ancho * escala, alto * escala

        vertical, _, horizontal = posicion.partition("-")
        if posicion == "centro":
            vertical = horizontal = "centro"
        if horizontal == "izquierda":
            x0 = rect_pagina.x0 + margen
        elif horizontal == "derecha":
            x0 = rect_pagina.x1 - margen - ancho
        else:
            x0 = rect_pagina.x0 + (rect_pagina.width - ancho) / 2
        if vertical == "arriba":
            y0 = rect_pagina.y0 + margen
        elif vertical == "abajo":
            y0 = rect_pagina.y1 - margen - alto
        else:
            y0 = rect_pagina.y0 + (rect_pagina.height - alto) / 2

        rect = (x0, y0, x0 + ancho, y0 + alto)
        pagina_pdf.insert_image(
            rect_visible_a_pdf(pagina_pdf, rect),
            filename=str(ruta_imagen), keep_proportion=True, overlay=True,
            rotate=pagina_pdf.rotation,
        )
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino


def _rectangulo_libre(rect_pagina, x_cm, y_cm, ancho_cm, ancho_px, alto_px,
                      rotacion=0):
    """Rectángulo (en puntos) para posición libre, siempre dentro de la página.

    x_cm/y_cm se miden desde la esquina superior izquierda de la página.
    Criterio claro: si el ancho pedido no cabe (en ancho o en alto,
    conservando la proporción), la imagen se encoge hasta caber; si la
    posición se sale, se pega al borde más cercano. Nunca queda fuera.
    """
    import pymupdf as fitz

    for nombre, valor in (("x", x_cm), ("y", y_cm), ("ancho", ancho_cm)):
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            raise ErrorPDF(f"La posición/tamaño ({nombre}) debe ser un número en cm.")
        if valor != valor or valor in (float("inf"), float("-inf")):
            raise ErrorPDF(f"La posición/tamaño ({nombre}) debe ser un número válido en cm.")
    if ancho_cm <= 0:
        raise ErrorPDF("El ancho de la imagen debe ser mayor que 0 cm.")

    ancho = ancho_cm * CM_A_PTS
    # El recuadro es el de la imagen SIN girar; el giro (a cualquier
    # ángulo) es sobre su centro al insertar.
    alto = ancho * (alto_px / ancho_px)
    escala = min(1.0, rect_pagina.width / ancho, rect_pagina.height / alto)
    ancho, alto = ancho * escala, alto * escala
    x0 = min(max(rect_pagina.x0 + x_cm * CM_A_PTS, rect_pagina.x0), rect_pagina.x1 - ancho)
    y0 = min(max(rect_pagina.y0 + y_cm * CM_A_PTS, rect_pagina.y0), rect_pagina.y1 - alto)
    return fitz.Rect(x0, y0, x0 + ancho, y0 + alto)


def _validar_rotacion(rotacion):
    """Grados en sentido horario, cualquier ángulo (giro libre)."""
    if isinstance(rotacion, bool) or not isinstance(rotacion, (int, float)) \
            or rotacion != rotacion or rotacion in (float("inf"), float("-inf")):
        raise ErrorPDF(
            f"Rotación no válida: {rotacion!r}. Debe ser un número de grados.")
    rotacion = float(rotacion) % 360
    return rotacion - 360 if rotacion > 180 else rotacion


def insertar_firmas(entrada, imagen, salida, pagina=1, firmas=None):
    """Inserta una o varias copias de la firma/imagen en una página.

    firmas: lista de dicts {"x_cm", "y_cm", "ancho_cm", "rotacion"}.
    Cada firma puede traer su propia "imagen" (v0.8: subir/dibujar/
    escribir otra firma la añade, no reemplaza); sin ella se usa la
    imagen general.
    x_cm/y_cm se miden desde la esquina superior izquierda visible de
    la página hasta la esquina del recuadro SIN girar; ancho_cm es el
    ancho de ese recuadro. rotacion: grados en sentido horario, como
    se ve, a cualquier ángulo (giro libre sobre el centro). Si algo
    se sale, se encoge/pega al borde, igual que la vista previa.
    Devuelve la ruta de salida.
    """
    firmas = list(firmas or [])
    if not firmas:
        raise ErrorPDF("No hay ninguna firma que insertar.")
    ruta = validar_entrada_pdf(entrada)
    ruta_imagen = validar_entrada(imagen, EXTENSIONES_IMAGEN, "imagen a insertar")
    destino = validar_salida([ruta, ruta_imagen], salida, ".pdf")

    from PIL import Image

    try:
        with Image.open(ruta_imagen) as img:
            ancho_px, alto_px = img.size
    except Exception as exc:
        raise ErrorPDF(f"No se pudo leer la imagen '{ruta_imagen.name}': {exc}") from exc
    if ancho_px <= 0 or alto_px <= 0:
        raise ErrorPDF(f"La imagen '{ruta_imagen.name}' tiene tamaño cero.")

    doc = abrir_pdf(ruta)
    try:
        if not isinstance(pagina, int) or isinstance(pagina, bool) \
                or pagina < 1 or pagina > doc.page_count:
            raise ErrorPDF(
                f"La página {pagina} no existe: el PDF tiene {doc.page_count} página(s)."
            )
        pagina_pdf = doc[pagina - 1]
        import pymupdf as fitz

        rect_visible = fitz.Rect(
            0, 0, pagina_pdf.rect.width, pagina_pdf.rect.height
        )
        for firma in firmas:
            rotacion = _validar_rotacion(firma.get("rotacion") or 0)
            ruta_firma = ruta_imagen
            ancho_f, alto_f = ancho_px, alto_px
            if firma.get("imagen"):
                ruta_firma = validar_entrada(
                    firma["imagen"], EXTENSIONES_IMAGEN,
                    "imagen a insertar")
                try:
                    with Image.open(ruta_firma) as img:
                        ancho_f, alto_f = img.size
                except Exception as exc:
                    raise ErrorPDF(
                        f"No se pudo leer la imagen "
                        f"'{ruta_firma.name}': {exc}") from exc
            rect = _rectangulo_libre(
                rect_visible,
                firma.get("x_cm", 1.5), firma.get("y_cm", 1.5),
                firma.get("ancho_cm", 5.0), ancho_f, alto_f,
                rotacion=rotacion,
            )
            # insert_image solo gira en múltiplos de 90: a cualquier
            # ángulo la imagen se rota con PIL y va en su envolvente.
            from .editar_avanzado import _insertar_imagen_girada

            _insertar_imagen_girada(
                pagina_pdf, ruta_firma, rect, {"rotacion": rotacion})
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino


def insertar_imagen_libre(
    entrada,
    imagen,
    salida,
    pagina=1,
    x_cm=1.5,
    y_cm=1.5,
    ancho_cm=5.0,
    rotacion=0,
):
    """Inserta una imagen/firma donde el usuario elija, en el tamaño que desee.

    x_cm/y_cm: distancia desde la esquina superior izquierda de la página
    tal como se ve (si la página viene rotada, desde la esquina visible)
    hasta la esquina superior izquierda de la imagen. ancho_cm: ancho
    deseado; el alto sale de la proporción real de la imagen. Si no cabe
    o la posición se sale, se encoge/pega al borde (ver _rectangulo_libre),
    así lo que se ve en la previsualización es lo que se guarda.
    Devuelve la ruta de salida, igual que insertar_imagen().
    """
    return insertar_firmas(
        entrada, imagen, salida, pagina=pagina,
        firmas=[{"x_cm": x_cm, "y_cm": y_cm, "ancho_cm": ancho_cm,
                 "rotacion": rotacion}],
    )

def marca_agua_y_numeros(
    entrada,
    salida,
    texto_marca=None,
    numeros=True,
    formato_numero="{n} / {total}",
    opacidad=0.18,
    tamano_marca=42,
):
    """Marca de agua de texto diagonal y/o números de página abajo al centro."""
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    texto_marca = (texto_marca or "").strip() or None
    if not texto_marca and not numeros:
        raise ErrorPDF("Activa al menos una cosa: marca de agua o números de página.")
    if not 0 < opacidad <= 1:
        raise ErrorPDF("La opacidad debe estar entre 0 y 1 (por ejemplo 0.18).")

    import pymupdf as fitz

    doc = abrir_pdf(ruta)
    try:
        total = doc.page_count
        for indice in range(total):
            pagina = doc[indice]
            # Tamaño visible de la página (con su rotación aplicada).
            rect = fitz.Rect(0, 0, pagina.rect.width, pagina.rect.height)
            if texto_marca:
                ancho_texto = fitz.get_text_length(texto_marca, fontsize=tamano_marca)
                # Encoger si el texto es más ancho que la diagonal útil.
                tamano = tamano_marca
                if ancho_texto > rect.width * 1.2:
                    tamano = max(10, tamano_marca * (rect.width * 1.2 / ancho_texto))
                    ancho_texto = fitz.get_text_length(texto_marca, fontsize=tamano)
                centro_visible = (rect.width / 2, rect.height / 2)
                punto_visible = (
                    centro_visible[0] - ancho_texto / 2,
                    centro_visible[1] + tamano * 0.35,
                )
                # Diagonal de 45°: insert_text solo acepta rotate en
                # múltiplos de 90, así que se rota con una matriz morph.
                # rotate=pagina.rotation deja la marca derecha al verla.
                pagina.insert_text(
                    punto_visible_a_pdf(pagina, *punto_visible),
                    texto_marca,
                    fontsize=tamano,
                    color=(0.55, 0.55, 0.55),
                    fill_opacity=opacidad,
                    rotate=pagina.rotation,
                    morph=(
                        fitz.Point(*punto_visible_a_pdf(pagina, *centro_visible)),
                        fitz.Matrix(45),
                    ),
                    overlay=True,
                )
            if numeros:
                etiqueta = formato_numero.format(n=indice + 1, total=total)
                ancho_num = fitz.get_text_length(etiqueta, fontsize=10)
                pagina.insert_text(
                    punto_visible_a_pdf(
                        pagina, (rect.width - ancho_num) / 2, rect.height - 24
                    ),
                    etiqueta,
                    fontsize=10,
                    color=(0.25, 0.25, 0.25),
                    rotate=pagina.rotation,
                    overlay=True,
                )
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino


def recortar_margenes(
    entrada,
    salida,
    izquierda=0.0,
    derecha=0.0,
    arriba=0.0,
    abajo=0.0,
    unidad="porcentaje",
):
    """Recorta márgenes por porcentaje del tamaño de página o en puntos.

    Los lados son los de la página tal como se ve (si viene rotada,
    "izquierda" es la izquierda visible) y el porcentaje es de la zona
    visible actual, como en la vista previa. Ajusta el cropbox: el
    contenido fuera del recorte deja de verse, pero sigue dentro del
    archivo (no es una forma de borrar datos; para eso está tapar datos).
    """
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    if unidad not in ("porcentaje", "pts"):
        raise ErrorPDF("La unidad debe ser 'porcentaje' o 'pts'.")
    valores = {"izquierda": izquierda, "derecha": derecha, "arriba": arriba, "abajo": abajo}
    for nombre, valor in valores.items():
        if not isinstance(valor, (int, float)) or valor < 0:
            raise ErrorPDF(f"El recorte de {nombre} no puede ser negativo.")
    if all(v == 0 for v in valores.values()):
        raise ErrorPDF("Indica cuánto recortar en al menos un lado.")

    import pymupdf as fitz

    doc = abrir_pdf(ruta)
    try:
        for pagina in doc:
            ancho_visible = pagina.rect.width
            alto_visible = pagina.rect.height
            if unidad == "porcentaje":
                izq = ancho_visible * izquierda / 100
                der = ancho_visible * derecha / 100
                arr = alto_visible * arriba / 100
                aba = alto_visible * abajo / 100
            else:
                izq, der, arr, aba = izquierda, derecha, arriba, abajo
            if ancho_visible - izq - der < 50 or alto_visible - arr - aba < 50:
                raise ErrorPDF(
                    "El recorte es demasiado grande: dejaría la página casi vacía."
                )
            # Zona que queda visible, convertida a coordenadas internas;
            # set_cropbox espera coordenadas del mediabox, así que se suma
            # el origen del cropbox actual.
            interno = rect_visible_a_pdf(
                pagina, (izq, arr, ancho_visible - der, alto_visible - aba)
            )
            origen = pagina.cropbox
            pagina.set_cropbox(fitz.Rect(
                origen.x0 + interno.x0, origen.y0 + interno.y0,
                origen.x0 + interno.x1, origen.y0 + interno.y1,
            ))
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino


def tapar_datos(entrada, salida, textos=None, rectangulos=None):
    """Redacción real: el contenido tapado se elimina del PDF, no se cubre.

    textos: lista de textos a buscar y tapar en todas las páginas.
            Si alguno no se encuentra, lanza error y NO guarda nada,
            para que nunca creas que algo quedó tapado cuando no fue así.
    rectangulos: lista de tuplas (página_base_1, x0, y0, x1, y1) en puntos
            visibles (como se ve la página, con su rotación aplicada).
    Devuelve cuántas zonas se taparon.
    """
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    textos = [t.strip() for t in (textos or []) if t and t.strip()]
    rectangulos = list(rectangulos or [])
    if not textos and not rectangulos:
        raise ErrorPDF("Escribe al menos un texto a tapar o indica un rectángulo.")

    import pymupdf as fitz

    doc = abrir_pdf(ruta)
    try:
        zonas_por_pagina: dict[int, list] = {}

        for texto in textos:
            encontrados = 0
            for indice in range(doc.page_count):
                for rect in doc[indice].search_for(texto):
                    zonas_por_pagina.setdefault(indice, []).append(rect)
                    encontrados += 1
            if encontrados == 0:
                raise ErrorPDF(
                    f"No se encontró el texto '{texto}' en el PDF. "
                    "No se guardó nada: revisa que esté escrito igual que en el documento "
                    "(en escaneados el texto no se puede buscar)."
                )

        for zona in rectangulos:
            if len(zona) != 5:
                raise ErrorPDF("Cada rectángulo debe ser (página, x0, y0, x1, y1).")
            pagina_num, x0, y0, x1, y1 = zona
            if not isinstance(pagina_num, int) or pagina_num < 1 or pagina_num > doc.page_count:
                raise ErrorPDF(f"El rectángulo apunta a la página {pagina_num}, que no existe.")
            pagina_zona = doc[pagina_num - 1]
            rect_pagina = fitz.Rect(
                0, 0, pagina_zona.rect.width, pagina_zona.rect.height
            )
            rect = fitz.Rect(x0, y0, x1, y1)
            if rect.is_empty or not rect_pagina.contains(rect):
                raise ErrorPDF(
                    f"El rectángulo {tuple(zona[1:])} queda fuera de la página {pagina_num}."
                )
            zonas_por_pagina.setdefault(pagina_num - 1, []).append(
                rect_visible_a_pdf(pagina_zona, rect)
            )

        total_zonas = 0
        for indice, rects in zonas_por_pagina.items():
            pagina = doc[indice]
            for rect in rects:
                pagina.add_redact_annot(rect, fill=(0, 0, 0))
                total_zonas += 1
            pagina.apply_redactions()
        doc.save(destino, garbage=4, deflate=True)
    finally:
        doc.close()
    return total_zonas
