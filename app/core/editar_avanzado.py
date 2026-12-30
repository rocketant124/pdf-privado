"""Edición avanzada: añadir texto, imágenes, formas y dibujos a mano,
y reemplazar texto que ya existe en el documento.

Los elementos son diccionarios simples (fáciles de probar sin interfaz):

    {"tipo": "texto", "pagina": 1, "rect": (x0, y0, x1, y1),
     "texto": "Hola", "fuente": "helv", "fuente_archivo": None,
     "tamano": 14, "color": "#17233b"}
    {"tipo": "imagen", "pagina": 1, "rect": (...), "imagen": ruta}
    {"tipo": "forma", "pagina": 1, "rect": (...),
     "forma": "rectangulo"|"elipse"|"linea"|"flecha",
     "color": "#c2410c", "grosor": 2, "relleno": None}
    {"tipo": "dibujo", "pagina": 1, "trazos": [[(x, y), ...], ...],
     "color": "#17233b", "grosor": 2}
    {"tipo": "reemplazo", "pagina": 1, "rect_original": (...),
     "rect": (...), "texto": "Nuevo", "tamano": 12, "color": "#000000",
     "fuente": "helv", "fuente_archivo": None}
    {"tipo": "resaltado", "pagina": 1, "rect": (...),
     "rects": [(...), ...], "color": "#fde047"}

Todo en puntos VISIBLES del PDF (como se ve la página, con su rotación
aplicada; igual que la vista previa), página base 1. El orden de la
lista es el orden de dibujo (lo último queda encima).

Cada elemento puede traer "rotacion": grados en el sentido de las
agujas del reloj, como se ve, a cualquier ángulo (giro libre tipo
Word, no solo 90°). El "rect" es el recuadro SIN girar y el giro es
sobre su centro. En líneas/flechas los extremos exactos pueden venir
en "puntos" y en dibujos los puntos ya llegan girados (su "rotacion"
es solo informativa y no se vuelve a aplicar).

Límites honestos de reemplazar texto: se borra el texto original con
redacción real y se escribe el nuevo encima con tamaño y color
aproximados. La fuente exacta puede no coincidir con la del documento
y si el texto nuevo es más largo puede no caber o no refluir como en
Word. En escaneados sin capa de texto no hay nada que reemplazar.
"""

from pathlib import Path

from .errores import ErrorPDF
from .utilidades import (
    abrir_pdf,
    punto_pdf_a_visible,
    punto_visible_a_pdf,
    rect_pdf_a_visible,
    rect_visible_a_pdf,
    validar_entrada,
    validar_entrada_pdf,
    validar_salida,
)
from .convertir import EXTENSIONES_IMAGEN

# Fuentes base de PyMuPDF según el tipo de letra pedido.
_FUENTES_BASE = {
    "helv": "helv", "helvetica": "helv", "arial": "helv",
    "sans": "helv", "segoe ui": "helv", "calibri": "helv",
    "tiro": "tiro", "times": "tiro", "times new roman": "tiro",
    "serif": "tiro", "georgia": "tiro", "cambria": "tiro",
    "cour": "cour", "courier": "cour", "courier new": "cour",
    "mono": "cour", "consolas": "cour",
}
_FORMAS = {"rectangulo", "elipse", "linea", "flecha"}
# Variantes negrita/cursiva de las fuentes base (Base-14 de PyMuPDF).
_VARIANTES = {
    "helv": ("hebo", "heit", "hebi"),
    "tiro": ("tibo", "tiit", "tibi"),
    "cour": ("cobo", "coit", "cobi"),
}


def _color_rgb(color):
    """Acepta '#rrggbb', (r, g, b) 0..1 o entero sRGB. Devuelve tupla 0..1."""
    if color is None:
        return (0.0, 0.0, 0.0)
    if isinstance(color, int):
        return (
            ((color >> 16) & 255) / 255,
            ((color >> 8) & 255) / 255,
            (color & 255) / 255,
        )
    if isinstance(color, str):
        texto = color.strip().lstrip("#")
        if len(texto) == 6:
            try:
                return tuple(int(texto[i:i + 2], 16) / 255 for i in (0, 2, 4))
            except ValueError:
                pass
        raise ErrorPDF(f"Color no válido: {color}. Usa el formato #rrggbb.")
    try:
        r, g, b = (float(c) for c in color)
    except (TypeError, ValueError):
        raise ErrorPDF(f"Color no válido: {color!r}.") from None
    return tuple(min(max(c, 0.0), 1.0) for c in (r, g, b))


def color_a_hex(color):
    r, g, b = _color_rgb(color)
    return "#{:02x}{:02x}{:02x}".format(round(r * 255), round(g * 255), round(b * 255))


def _rect(elemento, clave="rect"):
    import pymupdf as fitz

    valor = elemento.get(clave)
    if not valor or len(valor) != 4:
        raise ErrorPDF(f"Un elemento '{elemento.get('tipo')}' no trae su rectángulo.")
    rect = fitz.Rect(*[float(v) for v in valor])
    if rect.width <= 0 or rect.height <= 0:
        # Líneas/flechas pueden ser casi planas: se les da un mínimo.
        if elemento.get("forma") in ("linea", "flecha"):
            rect = fitz.Rect(rect.x0, rect.y0, max(rect.x1, rect.x0 + 1),
                             max(rect.y1, rect.y0 + 1))
        else:
            raise ErrorPDF("Un elemento tiene tamaño cero y no se puede dibujar.")
    return rect


def _fuente_para(pagina, elemento):
    """Devuelve el nombre de fuente a usar en insert_textbox.

    Si viene un archivo de fuente del sistema se incrusta; si no, se
    usa la fuente base de PyMuPDF más parecida a la familia pedida.
    """
    archivo = elemento.get("fuente_archivo")
    if archivo and Path(archivo).is_file():
        alias = "fuente_usuario"
        try:
            pagina.insert_font(fontname=alias, fontfile=str(archivo))
            return alias
        except Exception:
            pass  # si la fuente falla, se cae a la base parecida
    familia = str(elemento.get("fuente") or "helv").strip().lower()
    if familia in _FUENTES_BASE:
        base = _FUENTES_BASE[familia]
    elif any(p in familia for p in ("times", "serif", "georgia", "cambria", "garamond", "book")):
        base = "tiro"
    elif any(p in familia for p in ("courier", "mono", "consolas", "code")):
        base = "cour"
    else:
        base = "helv"
    negrita = bool(elemento.get("negrita"))
    cursiva = bool(elemento.get("cursiva"))
    if negrita or cursiva:
        variante = _VARIANTES[base][2 if (negrita and cursiva)
                                    else 0 if negrita else 1]
        return variante
    return base


def extraer_spans(entrada, pagina=1):
    """Textos existentes de una página, para poder elegirlos y editarlos.

    Devuelve [{texto, rect, tamano, color (#hex), fuente, origen}].
    En escaneados sin capa de texto devuelve lista vacía.
    """
    ruta = validar_entrada_pdf(entrada)
    doc = abrir_pdf(ruta)
    try:
        if not isinstance(pagina, int) or pagina < 1 or pagina > doc.page_count:
            raise ErrorPDF(f"La página {pagina} no existe: el PDF tiene {doc.page_count}.")
        pagina_pdf = doc[pagina - 1]
        datos = pagina_pdf.get_text("dict")
        spans = []
        for bloque in datos.get("blocks", []):
            for linea in bloque.get("lines", []):
                for span in linea.get("spans", []):
                    texto = span.get("text", "")
                    if not texto.strip():
                        continue
                    # bbox/origen vienen sin rotar: se pasan a visibles
                    # para que coincidan con la vista previa.
                    origen = span.get(
                        "origin", (span["bbox"][0], span["bbox"][3]))
                    spans.append({
                        "texto": texto,
                        "rect": rect_pdf_a_visible(pagina_pdf, span["bbox"]),
                        "tamano": float(span.get("size", 12)),
                        "color": color_a_hex(span.get("color", 0)),
                        "fuente": span.get("font", ""),
                        "origen": punto_pdf_a_visible(pagina_pdf, *origen),
                    })
        return spans
    finally:
        doc.close()


def _rotacion(elemento):
    """Rotación visual del elemento en grados (sentido horario).

    Cualquier ángulo vale (giro libre); se normaliza a (-180, 180].
    """
    rotacion = elemento.get("rotacion") or 0
    if isinstance(rotacion, bool) or not isinstance(rotacion, (int, float)) \
            or rotacion != rotacion or rotacion in (float("inf"), float("-inf")):
        raise ErrorPDF(
            f"Rotación no válida: {rotacion!r}. Debe ser un número de grados.")
    rotacion = float(rotacion) % 360
    return rotacion - 360 if rotacion > 180 else rotacion


def _punto_girado(punto, centro, grados):
    """Gira un punto en sentido horario (como se ve) alrededor del centro."""
    import math

    x, y = punto
    cx, cy = centro
    rad = math.radians(grados)
    dx, dy = x - cx, y - cy
    return (cx + dx * math.cos(rad) - dy * math.sin(rad),
            cy + dx * math.sin(rad) + dy * math.cos(rad))


def _centro(rect):
    return ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)


def _morph_giro(pagina, rect_visible, elemento):
    """Morph para girar lo insertado a cualquier ángulo, o None.

    El contenido se inserta derecho (rotate=pagina.rotation, para que
    se vea derecho en páginas rotadas) y el morph lo gira sobre el
    centro del recuadro. Ojo con los signos, verificados por prueba:
    fitz.Matrix(30) gira en sentido CONTRARIO al visual, y en una
    página rotada el eje visual también va girado, así que el ángulo
    del morph es -(rotación visual) siempre (el fixpoint sí se
    convierte a coordenadas internas).
    """
    import pymupdf as fitz

    rotacion = _rotacion(elemento)
    if not rotacion:
        return None
    centro = _centro(rect_visible)
    return (fitz.Point(*punto_visible_a_pdf(pagina, *centro)),
            fitz.Matrix(-rotacion))


def _dibujar_texto(pagina, elemento, rect):
    texto = str(elemento.get("texto") or "")
    if not texto.strip():
        raise ErrorPDF("Un elemento de texto está vacío.")
    tamano = float(elemento.get("tamano") or 14)
    if tamano <= 0:
        raise ErrorPDF("El tamaño de letra debe ser mayor que 0.")
    # Un poco de aire vertical para que el texto no se corte.
    caja_visible = (rect.x0, rect.y0 - tamano * 0.18,
                    rect.x1, max(rect.y1, rect.y0 + tamano * 1.35))
    resultado = pagina.insert_textbox(
        rect_visible_a_pdf(pagina, caja_visible),
        texto,
        fontsize=tamano,
        fontname=_fuente_para(pagina, elemento),
        color=_color_rgb(elemento.get("color")),
        align=int(elemento.get("alineacion") or 0),
        rotate=pagina.rotation,
        morph=_morph_giro(pagina, rect, elemento),
        overlay=True,
    )
    # insert_textbox devuelve el espacio sobrante; negativo = no cupo.
    if elemento.get("subrayado"):
        _subrayar(pagina, elemento, rect, tamano)
    return resultado


def _subrayar(pagina, elemento, rect, tamano):
    """Línea bajo cada renglón (insert_textbox no subraya solo)."""
    import pymupdf as fitz

    fuente = _fuente_para(pagina, elemento)
    alineacion = int(elemento.get("alineacion") or 0)
    dibujo = pagina.new_shape()
    for i, linea in enumerate(str(elemento.get("texto") or "").split("\n")):
        if not linea.strip():
            continue
        ancho = min(
            fitz.get_text_length(linea, fontname=fuente, fontsize=tamano),
            rect.width)
        if alineacion == 1:
            x0 = rect.x0 + (rect.width - ancho) / 2
        elif alineacion == 2:
            x0 = rect.x1 - ancho
        else:
            x0 = rect.x0
        y = rect.y0 + tamano * (1.08 + i * 1.16)
        centro = _centro(rect)
        rotacion = _rotacion(elemento)
        a = _punto_girado((x0, y), centro, rotacion)
        b = _punto_girado((x0 + ancho, y), centro, rotacion)
        dibujo.draw_line(
            fitz.Point(*punto_visible_a_pdf(pagina, *a)),
            fitz.Point(*punto_visible_a_pdf(pagina, *b)))
        dibujo.finish(color=_color_rgb(elemento.get("color")),
                      width=max(0.6, tamano / 16), closePath=False)
    dibujo.commit(overlay=True)


def _dibujar_forma(pagina, elemento, rect):
    import pymupdf as fitz

    forma = elemento.get("forma")
    if forma not in _FORMAS:
        raise ErrorPDF(f"Forma no válida: {forma}. Opciones: {', '.join(sorted(_FORMAS))}.")
    color = _color_rgb(elemento.get("color"))
    relleno = elemento.get("relleno")
    relleno = _color_rgb(relleno) if relleno else None
    grosor = float(elemento.get("grosor") or 2)
    if grosor <= 0:
        raise ErrorPDF("El grosor debe ser mayor que 0.")
    dibujo = pagina.new_shape()
    rotacion = _rotacion(elemento)
    if forma == "rectangulo" and rotacion:
        centro = _centro(rect)
        esquinas = [_punto_girado(pt, centro, rotacion) for pt in (
            (rect.x0, rect.y0), (rect.x1, rect.y0),
            (rect.x1, rect.y1), (rect.x0, rect.y1))]
        dibujo.draw_polyline([
            fitz.Point(*punto_visible_a_pdf(pagina, *pt))
            for pt in esquinas + esquinas[:1]])
    elif forma == "rectangulo":
        dibujo.draw_rect(rect_visible_a_pdf(pagina, rect))
    elif forma == "elipse" and rotacion:
        # Elipse girada: polilínea fina de puntos rotados (se ve igual).
        import math

        centro = _centro(rect)
        puntos = []
        for i in range(49):
            ang = 2 * math.pi * i / 48
            pt = (centro[0] + rect.width / 2 * math.cos(ang),
                  centro[1] + rect.height / 2 * math.sin(ang))
            puntos.append(fitz.Point(*punto_visible_a_pdf(
                pagina, *_punto_girado(pt, centro, rotacion))))
        dibujo.draw_polyline(puntos)
    elif forma == "elipse":
        dibujo.draw_oval(rect_visible_a_pdf(pagina, rect))
    else:
        # Línea/flecha: se convierten los extremos, no el rectángulo,
        # para conservar la dirección (esquina a esquina). Si el
        # elemento trae "puntos" (tras girarlo) mandan esos extremos.
        puntos = elemento.get("puntos")
        if puntos and len(puntos) == 2:
            (ax, ay), (bx, by) = puntos
        else:
            (ax, ay), (bx, by) = (rect.x0, rect.y0), (rect.x1, rect.y1)
        inicio = fitz.Point(*punto_visible_a_pdf(pagina, ax, ay))
        fin = fitz.Point(*punto_visible_a_pdf(pagina, bx, by))
        dibujo.draw_line(inicio, fin)
        if forma == "flecha":
            import math

            angulo = math.atan2(fin.y - inicio.y, fin.x - inicio.x)
            largo = max(10.0, grosor * 5)
            for desvio in (2.65, -2.65):
                punta = fitz.Point(
                    fin.x + largo * math.cos(angulo + desvio),
                    fin.y + largo * math.sin(angulo + desvio),
                )
                dibujo.draw_line(fin, punta)
    dibujo.finish(color=color, fill=relleno, width=grosor, closePath=forma in ("rectangulo", "elipse"))
    dibujo.commit(overlay=True)


def _dibujar_trazo(pagina, elemento):
    import pymupdf as fitz

    trazos = elemento.get("trazos") or []
    puntos_validos = [t for t in trazos if t and len(t) >= 2]
    if not puntos_validos:
        raise ErrorPDF("Un dibujo a mano no trae trazos.")
    color = _color_rgb(elemento.get("color"))
    grosor = float(elemento.get("grosor") or 2)
    if grosor <= 0:
        raise ErrorPDF("El grosor debe ser mayor que 0.")
    dibujo = pagina.new_shape()
    for trazo in puntos_validos:
        puntos = [fitz.Point(*punto_visible_a_pdf(pagina, float(x), float(y)))
                  for x, y in trazo]
        dibujo.draw_polyline(puntos)
        dibujo.finish(color=color, width=grosor, closePath=False)
    dibujo.commit(overlay=True)


def _insertar_imagen_girada(pagina, ruta_imagen, rect, elemento):
    """Imagen a cualquier ángulo.

    insert_image solo gira en múltiplos de 90, así que la imagen se
    rota con PIL (conservando transparencia) y se inserta en el
    recuadro envolvente ya girado, centrada en el mismo centro.
    """
    import io
    import math

    rotacion = _rotacion(elemento)
    if not rotacion:
        pagina.insert_image(
            rect_visible_a_pdf(pagina, rect),
            filename=str(ruta_imagen), keep_proportion=False, overlay=True,
            rotate=pagina.rotation)
        return
    from PIL import Image

    with Image.open(ruta_imagen) as img:
        img = img.convert("RGBA")
        # PIL gira en sentido contrario al visual con ángulo positivo.
        girada = img.rotate(-rotacion, expand=True,
                            resample=Image.Resampling.BICUBIC)
        buffer = io.BytesIO()
        girada.save(buffer, format="PNG")
    rad = math.radians(abs(rotacion))
    ancho_env = rect.width * math.cos(rad) + rect.height * math.sin(rad)
    alto_env = rect.width * math.sin(rad) + rect.height * math.cos(rad)
    cx, cy = _centro(rect)
    envolvente = (cx - ancho_env / 2, cy - alto_env / 2,
                  cx + ancho_env / 2, cy + alto_env / 2)
    pagina.insert_image(
        rect_visible_a_pdf(pagina, envolvente),
        stream=buffer.getvalue(), keep_proportion=False, overlay=True,
        rotate=pagina.rotation)


def _dibujar_resaltado(pagina, elemento):
    """Resaltado translúcido sobre el texto (o rectángulo libre).

    Sin giro va como anotación Highlight de PyMuPDF (la entienden los
    lectores y se ajusta a los rects de línea); girado, como
    polígonos translúcidos, porque la anotación no gira libre.
    """
    import pymupdf as fitz

    rects = elemento.get("rects") or [elemento.get("rect")]
    rects = [tuple(float(v) for v in r) for r in rects if r and len(r) == 4]
    if not rects:
        raise ErrorPDF("Un resaltado no trae su rectángulo.")
    color = _color_rgb(elemento.get("color") or "#fde047")
    rotacion = _rotacion(elemento)
    if not rotacion:
        anotacion = pagina.add_highlight_annot(
            [rect_visible_a_pdf(pagina, r) for r in rects])
        anotacion.set_colors(stroke=color)
        anotacion.set_opacity(0.5)
        anotacion.update()
        return
    base = elemento.get("rect") or (
        min(r[0] for r in rects), min(r[1] for r in rects),
        max(r[2] for r in rects), max(r[3] for r in rects))
    centro = _centro(base)
    dibujo = pagina.new_shape()
    for r in rects:
        esquinas = [_punto_girado(pt, centro, rotacion) for pt in (
            (r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))]
        dibujo.draw_polyline([
            fitz.Point(*punto_visible_a_pdf(pagina, *pt))
            for pt in esquinas + esquinas[:1]])
        dibujo.finish(color=color, fill=color, fill_opacity=0.5,
                      stroke_opacity=0.5, width=0.5, closePath=True)
    dibujo.commit(overlay=True)


def aplicar_edicion(entrada, salida, elementos):
    """Aplica los elementos añadidos/reemplazos y guarda un PDF nuevo.

    Devuelve {"ruta": destino, "aplicados": n, "avisos": [...]}.
    Los avisos cuentan, por ejemplo, textos que no cupieron en su caja.
    Nunca sobrescribe el original.
    """
    ruta = validar_entrada_pdf(entrada)
    elementos = list(elementos or [])
    if not elementos:
        raise ErrorPDF("No hay cambios que guardar: agrega al menos un elemento.")
    destino = validar_salida([ruta], salida, ".pdf")

    doc = abrir_pdf(ruta)
    avisos = []
    try:
        # Validar páginas antes de tocar nada.
        for elemento in elementos:
            pagina_num = elemento.get("pagina", 1)
            if not isinstance(pagina_num, int) or pagina_num < 1 or pagina_num > doc.page_count:
                raise ErrorPDF(
                    f"Un elemento apunta a la página {pagina_num}, que no existe."
                )

        # 1) Reemplazos: primero se borra el texto original (redacción).
        paginas_redactadas = set()
        for elemento in elementos:
            if elemento.get("tipo") == "reemplazo":
                pagina = doc[elemento["pagina"] - 1]
                pagina.add_redact_annot(
                    rect_visible_a_pdf(pagina, _rect(elemento, "rect_original")),
                    fill=(1, 1, 1),
                )
                paginas_redactadas.add(elemento["pagina"] - 1)
        for indice in paginas_redactadas:
            doc[indice].apply_redactions()

        # 2) Todo lo demás en orden de lista (lo último queda encima).
        for elemento in elementos:
            tipo = elemento.get("tipo")
            _rotacion(elemento)  # valida aunque el tipo no la use directo
            pagina = doc[elemento.get("pagina", 1) - 1]
            if tipo in ("texto", "reemplazo"):
                sobrante = _dibujar_texto(pagina, elemento, _rect(elemento))
                # La fuente base (sin archivo de fuente del sistema) solo
                # trae latín-1: €, —, “” y similares saldrían como «?».
                # Acentos y ñ sí caben. Avisar en vez de callarlo.
                archivo = elemento.get("fuente_archivo")
                if not (archivo and Path(archivo).is_file()):
                    raros = sorted({
                        c for c in str(elemento.get("texto") or "")
                        if ord(c) > 255 or 127 < ord(c) < 160
                    })
                    if raros:
                        avisos.append(
                            "Estos caracteres no caben en la fuente base y "
                            "salieron como «?»: " + " ".join(raros)
                            + ". Elige una tipografía del sistema para "
                            "conservarlos."
                        )
                if sobrante < 0:
                    avisos.append(
                        "Un texto no cupo completo en su caja: haz la caja "
                        "más grande o la letra más chica."
                    )
            elif tipo == "imagen":
                ruta_imagen = validar_entrada(
                    elemento.get("imagen"), EXTENSIONES_IMAGEN, "imagen a insertar"
                )
                _insertar_imagen_girada(
                    pagina, ruta_imagen, _rect(elemento), elemento)
            elif tipo == "resaltado":
                _dibujar_resaltado(pagina, elemento)
            elif tipo == "forma":
                _dibujar_forma(pagina, elemento, _rect(elemento))
            elif tipo == "dibujo":
                _dibujar_trazo(pagina, elemento)
            else:
                raise ErrorPDF(f"Tipo de elemento no válido: {tipo}.")
        doc.save(destino, garbage=3, deflate=True)
    finally:
        doc.close()
    return {"ruta": destino, "aplicados": len(elementos), "avisos": avisos}
