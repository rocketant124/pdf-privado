"""Definición de las 14 herramientas v1: campos del panel y cómo ejecutarlas.

Cada herramienta devuelve (mensaje_para_el_usuario, ruta_resultante).
La ruta puede ser None si no hay un único archivo/carpeta que mostrar.
"""

from pathlib import Path

from app.core import (
    ErrorPDF,
    comprimir_pdf,
    desbloquear_pdf,
    extraer_imagenes,
    fusionar_pdfs,
    imagenes_a_pdf,
    insertar_firmas,
    insertar_imagen,
    insertar_imagen_libre,
    marca_agua_y_numeros,
    organizar_pdf,
    pdf_a_imagenes,
    pdf_a_word,
    proteger_pdf,
    recortar_margenes,
    separar_pdf,
    tapar_datos,
)


def _kb(bytes_):
    return f"{bytes_ / 1024:.0f} KB"


def _parsear_rotaciones(texto):
    """'2:90, 3:180' -> {2: 90, 3: 180}. Vacío -> {}."""
    texto = (texto or "").strip()
    if not texto:
        return {}
    rotaciones = {}
    for parte in texto.split(","):
        parte = parte.strip()
        if ":" not in parte:
            raise ErrorPDF(
                f"'{parte}' no es una rotación válida. Usa el formato página:grados, "
                "por ejemplo: 2:90, 3:180"
            )
        pagina, grados = parte.split(":", 1)
        try:
            rotaciones[int(pagina.strip())] = int(grados.strip())
        except ValueError:
            raise ErrorPDF(
                f"'{parte}' no es una rotación válida. Usa el formato página:grados, "
                "por ejemplo: 2:90, 3:180"
            ) from None
    return rotaciones


def _ejecutar_fusionar(v):
    destino = fusionar_pdfs(v["entradas"], v["salida"])
    return f"PDF fusionado guardado en:\n{destino}", destino


def _ejecutar_separar(v):
    destino = separar_pdf(v["entrada"], v["salida"], v["seleccion"])
    return f"Páginas extraídas guardadas en:\n{destino}", destino


def _ejecutar_organizar(v):
    destino = organizar_pdf(
        v["entrada"], v["salida"], v["orden"], _parsear_rotaciones(v["rotaciones"])
    )
    return f"PDF organizado guardado en:\n{destino}", destino


def _ejecutar_comprimir(v):
    resultado = comprimir_pdf(v["entrada"], v["salida"])
    mensaje = (
        f"Antes: {_kb(resultado['bytes_antes'])} · "
        f"Después: {_kb(resultado['bytes_despues'])} "
        f"({resultado['reduccion_porcentaje']}% menos)\n{resultado['ruta']}"
    )
    if resultado["reduccion_porcentaje"] < 5:
        mensaje += (
            "\nNota: bajó poco porque el contenido ya venía comprimido "
            "(pasa mucho con escaneados)."
        )
    return mensaje, resultado["ruta"]


def _ejecutar_pdf_word(v):
    destino = pdf_a_word(v["entrada"], v["salida"])
    return f"Documento Word guardado en:\n{destino}", destino


def _ejecutar_pdf_imagenes(v):
    creadas = pdf_a_imagenes(
        v["entrada"],
        v["carpeta"],
        formato=v["formato"],
        dpi=int(v["dpi"]),
        seleccion=v["seleccion"].strip() or None,
    )
    return f"Se crearon {len(creadas)} imagen(es) en:\n{v['carpeta']}", Path(v["carpeta"])


def _ejecutar_imagenes_pdf(v):
    destino = imagenes_a_pdf(v["imagenes"], v["salida"], tamano_pagina=v["tamano"])
    return f"PDF creado en:\n{destino}", destino


def _ejecutar_insertar(v):
    if v.get("firmas"):
        # Una o varias firmas colocadas arrastrando (clic derecho:
        # girar/duplicar). Todas van en la misma página elegida.
        destino = insertar_firmas(
            v["entrada"], v["imagen"], v["salida"],
            pagina=int(v["pagina"]), firmas=v["firmas"])
        cuantas = len(v["firmas"])
        return (f"{cuantas} firma(s) insertada(s). Resultado en:\n{destino}",
                destino)
    if "x_cm" in v and "y_cm" in v:
        # Posición libre elegida arrastrando en la previsualización.
        destino = insertar_imagen_libre(
            v["entrada"],
            v["imagen"],
            v["salida"],
            pagina=int(v["pagina"]),
            x_cm=float(v["x_cm"]),
            y_cm=float(v["y_cm"]),
            ancho_cm=float(v["ancho_cm"]),
        )
    else:
        destino = insertar_imagen(
            v["entrada"],
            v["imagen"],
            v["salida"],
            pagina=int(v["pagina"]),
            posicion=v.get("posicion", "abajo-derecha"),
            ancho_cm=float(v["ancho_cm"]),
        )
    return f"Imagen insertada. Resultado en:\n{destino}", destino


def _ejecutar_marca(v):
    destino = marca_agua_y_numeros(
        v["entrada"],
        v["salida"],
        texto_marca=v["texto"].strip() or None,
        numeros=bool(v["numeros"]),
    )
    return f"Resultado guardado en:\n{destino}", destino


def _ejecutar_password(v):
    if v["modo"] == "proteger":
        destino = proteger_pdf(v["entrada"], v["salida"], v["contrasena"])
        return f"PDF protegido guardado en:\n{destino}", destino
    destino = desbloquear_pdf(v["entrada"], v["salida"], v["contrasena"])
    return f"PDF desbloqueado guardado en:\n{destino}", destino


def _ejecutar_extraer_imagenes(v):
    creadas = extraer_imagenes(v["entrada"], v["carpeta"])
    if not creadas:
        return (
            "Este PDF no trae imágenes incrustadas que extraer.\n"
            "Si es un escaneo, usa PDF a imágenes para renderizar las páginas.",
            None,
        )
    return f"Se extrajeron {len(creadas)} imagen(es) en:\n{v['carpeta']}", Path(v["carpeta"])


def _ejecutar_recortar(v):
    destino = recortar_margenes(
        v["entrada"],
        v["salida"],
        izquierda=float(v["izquierda"]),
        derecha=float(v["derecha"]),
        arriba=float(v["arriba"]),
        abajo=float(v["abajo"]),
        unidad="porcentaje",
    )
    return f"PDF recortado guardado en:\n{destino}", destino


def _ejecutar_tapar(v):
    textos = [t.strip() for t in v["textos"].split(";") if t.strip()]
    rectangulos = [tuple(z) for z in v.get("rectangulos", [])]
    zonas = tapar_datos(
        v["entrada"], v["salida"], textos=textos, rectangulos=rectangulos
    )
    return (
        f"Se taparon {zonas} zona(s) con redacción real "
        f"(el contenido se eliminó del archivo).\n{v['salida']}",
        Path(v["salida"]),
    )


# Tipos de campo que entiende el panel:
#   archivos_pdf / archivos_imagen: lista con orden editable
#   archivo_pdf / archivo_imagen: un solo archivo
#   texto / contrasena / numero / decimal / combo / checkbox
#   salida_pdf / salida_docx / carpeta: destino
HERRAMIENTAS = [
    {
        "id": "fusionar",
        "categoria": "organizar",
        "accion": "Fusionar",
        "nombre": "Fusionar PDF",
        "descripcion": "Une varios PDF en uno solo.",
        "campos": [
            ("entradas", "archivos_pdf", "Archivos PDF a unir (en orden)"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_fusionar,
    },
    {
        "id": "separar",
        "categoria": "organizar",
        "accion": "Dividir",
        "nombre": "Dividir PDF",
        "descripcion": "Saca las páginas que elijas en un PDF nuevo.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("seleccion", "texto", "Páginas elegidas (ej. 1, 3, 5-8)"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_separar,
    },
    {
        "id": "organizar",
        "categoria": "organizar",
        "accion": "Guardar orden",
        "nombre": "Organizar páginas",
        "descripcion": "Arrastra, gira o quita páginas.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("orden", "texto", "Orden final (avanzado, ej. 3, 1, 2)"),
            ("rotaciones", "texto", "Giros (avanzado, ej. 2:90, 3:180)"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_organizar,
    },
    {
        "id": "comprimir",
        "categoria": "editar",
        "accion": "Comprimir",
        "nombre": "Comprimir PDF",
        "descripcion": "Haz que tu PDF pese menos.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_comprimir,
    },
    {
        "id": "pdf_word",
        "categoria": "convertir",
        "accion": "Convertir",
        "nombre": "PDF a Word",
        "descripcion": "Pasa tu PDF a un Word editable.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("salida", "salida_docx", "Guardar como"),
        ],
        "ejecutar": _ejecutar_pdf_word,
    },
    {
        "id": "pdf_imagenes",
        "categoria": "convertir",
        "accion": "Crear imágenes",
        "nombre": "PDF a imágenes",
        "descripcion": "Convierte cada página en imagen.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("formato", "combo", "Formato", [("PNG", "png"), ("JPG", "jpg")]),
            ("dpi", "numero", "Calidad (DPI)", (36, 600, 150)),
            ("seleccion", "texto", "Páginas (vacío = todas; ej. 1, 3-5)"),
            ("carpeta", "carpeta", "Carpeta de salida"),
        ],
        "ejecutar": _ejecutar_pdf_imagenes,
    },
    {
        "id": "imagenes_pdf",
        "categoria": "convertir",
        "accion": "Crear PDF",
        "nombre": "Imágenes a PDF",
        "descripcion": "Junta tus imágenes en un PDF.",
        "campos": [
            ("imagenes", "archivos_imagen", "Imágenes (en orden)"),
            (
                "tamano",
                "combo",
                "Tamaño de página",
                [("Carta", "carta"), ("A4", "a4"), ("Ajustar a la imagen", "ajustar")],
            ),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_imagenes_pdf,
    },
    {
        "id": "insertar_imagen",
        "categoria": "editar",
        "accion": "Firmar",
        "nombre": "Firmar PDF",
        "descripcion": "Pon tu firma o imagen donde quieras.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("imagen", "archivo_imagen", "Imagen o firma"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_insertar,
    },
    {
        "id": "editar_pdf",
        "categoria": "editar",
        "accion": "Guardar cambios",
        "nombre": "Editar PDF",
        "descripcion": "Añade texto, imágenes y dibujos, o edita el texto.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": None,  # panel propio: app/ui/editor_pdf.py
    },
    {
        "id": "marca_agua",
        "categoria": "editar",
        "accion": "Aplicar",
        "nombre": "Marca de agua y números",
        "descripcion": "Marca diagonal y números de página.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("texto", "texto", "Texto de la marca (vacío = sin marca)"),
            ("numeros", "checkbox", "Agregar números de página"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_marca,
    },
    {
        "id": "password",
        "categoria": "seguridad",
        "accion": "Aplicar",
        "nombre": "Proteger / desbloquear",
        "descripcion": "Pon o quita la contraseña de tu PDF.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            (
                "modo",
                "combo",
                "Acción",
                [("Proteger con contraseña", "proteger"), ("Desbloquear", "desbloquear")],
            ),
            ("contrasena", "contrasena", "Contraseña"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_password,
    },
    {
        "id": "extraer_imagenes",
        "categoria": "convertir",
        "accion": "Extraer",
        "nombre": "Extraer imágenes",
        "descripcion": "Saca las imágenes que trae tu PDF.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("carpeta", "carpeta", "Carpeta de salida"),
        ],
        "ejecutar": _ejecutar_extraer_imagenes,
    },
    {
        "id": "recortar",
        "categoria": "editar",
        "accion": "Recortar página",
        "nombre": "Recortar márgenes de la página",
        "descripcion": "Recorta los bordes de la hoja, no una imagen.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("izquierda", "decimal", "Izquierda (%)", (0.0, 45.0, 5.0)),
            ("derecha", "decimal", "Derecha (%)", (0.0, 45.0, 5.0)),
            ("arriba", "decimal", "Arriba (%)", (0.0, 45.0, 5.0)),
            ("abajo", "decimal", "Abajo (%)", (0.0, 45.0, 5.0)),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_recortar,
    },
    {
        "id": "tapar",
        "categoria": "seguridad",
        "accion": "Tapar datos",
        "nombre": "Tapar datos sensibles",
        "descripcion": "Dibuja o busca lo que quieras borrar.",
        "campos": [
            ("entrada", "archivo_pdf", "PDF de entrada"),
            ("textos", "texto", "Textos a tapar (ej. Juan Pérez; 555-1234)"),
            ("salida", "salida_pdf", "Guardar como"),
        ],
        "ejecutar": _ejecutar_tapar,
    },
]
