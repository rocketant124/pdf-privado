"""Proteger con contraseña y desbloquear con la contraseña correcta."""

from .errores import ErrorPDF
from .utilidades import validar_entrada_pdf, validar_salida


def proteger_pdf(entrada, salida, contrasena, contrasena_propietario=None):
    """Cifra con AES-256. La contraseña se pide para abrir el PDF."""
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    if not contrasena:
        raise ErrorPDF("Escribe una contraseña para proteger el PDF.")

    import pymupdf as fitz

    try:
        doc = fitz.open(ruta)
    except Exception as exc:
        raise ErrorPDF(f"No se pudo abrir el PDF '{ruta.name}': {exc}") from exc
    try:
        if doc.needs_pass:
            raise ErrorPDF(
                f"El PDF '{ruta.name}' ya está protegido. Desbloquéalo primero "
                "si quieres cambiarle la contraseña."
            )
        permisos = fitz.PDF_PERM_PRINT | fitz.PDF_PERM_ACCESSIBILITY
        doc.save(
            destino,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=contrasena,
            owner_pw=contrasena_propietario or contrasena,
            permissions=permisos,
            garbage=3,
            deflate=True,
        )
    finally:
        doc.close()
    return destino


def desbloquear_pdf(entrada, salida, contrasena):
    """Quita la contraseña si la indicada es la correcta."""
    ruta = validar_entrada_pdf(entrada)
    destino = validar_salida([ruta], salida, ".pdf")
    if not contrasena:
        raise ErrorPDF("Escribe la contraseña actual del PDF.")

    import pymupdf as fitz

    try:
        doc = fitz.open(ruta)
    except Exception as exc:
        raise ErrorPDF(f"No se pudo abrir el PDF '{ruta.name}': {exc}") from exc
    try:
        if not doc.needs_pass:
            raise ErrorPDF(f"El PDF '{ruta.name}' no tiene contraseña: no hay nada que desbloquear.")
        if not doc.authenticate(contrasena):
            raise ErrorPDF("La contraseña no es correcta. No se guardó ningún archivo.")
        doc.save(destino, encryption=fitz.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
    finally:
        doc.close()
    return destino
