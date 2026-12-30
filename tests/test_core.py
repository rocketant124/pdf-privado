"""Pruebas del núcleo: genera sus propios PDF/imágenes y prueba las 13 herramientas.

Correr desde la raíz del proyecto:
    python -m unittest discover -s tests -v
"""

import tempfile
import unittest
import zipfile
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from app.core import (
    ErrorPDF,
    comprimir_pdf,
    desbloquear_pdf,
    extraer_imagenes,
    fusionar_pdfs,
    imagenes_a_pdf,
    insertar_imagen,
    insertar_imagen_libre,
    marca_agua_y_numeros,
    organizar_pdf,
    parsear_seleccion,
    pdf_a_imagenes,
    pdf_a_word,
    proteger_pdf,
    recortar_margenes,
    separar_pdf,
    tapar_datos,
)


def crear_pdf(ruta, textos, con_marcador=False):
    doc = fitz.open()
    for texto in textos:
        pagina = doc.new_page(width=612, height=792)
        pagina.insert_text((72, 100), texto, fontsize=14)
    if con_marcador:
        doc.set_toc([[1, "Capitulo uno", 1], [1, "Capitulo dos", 2]])
    doc.save(ruta)
    doc.close()
    return ruta


def textos_de(ruta):
    doc = fitz.open(ruta)
    try:
        if doc.needs_pass:
            doc.authenticate("clave123")
        return [pagina.get_text() for pagina in doc]
    finally:
        doc.close()


class PruebasNucleo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        self.pdf_a = crear_pdf(
            self.dir / "a.pdf",
            ["Hola pagina A1", "Secreto: clave-9999 fin", "Hola pagina A3"],
            con_marcador=True,
        )
        self.pdf_b = crear_pdf(self.dir / "b.pdf", ["Hola pagina B1", "Hola pagina B2"])
        self.imagen = self.dir / "firma.png"
        Image.new("RGB", (400, 200), (200, 30, 30)).save(self.imagen)
        self.imagen2 = self.dir / "foto.jpg"
        Image.new("RGB", (300, 300), (30, 30, 200)).save(self.imagen2)
        # PDF con una imagen incrustada, para extraer_imagenes.
        self.pdf_con_imagen = self.dir / "con_imagen.pdf"
        doc = fitz.open()
        pagina = doc.new_page(width=612, height=792)
        pagina.insert_text((72, 100), "Con imagen", fontsize=14)
        pagina.insert_image(fitz.Rect(72, 150, 272, 250), filename=str(self.imagen))
        doc.save(self.pdf_con_imagen)
        doc.close()

    def tearDown(self):
        self._tmp.cleanup()

    # --- parser -----------------------------------------------------------
    def test_parser_respeta_orden_y_quita_duplicados(self):
        self.assertEqual(parsear_seleccion("3, 1, 3, 2-3", 5), [2, 0, 1])

    def test_parser_rechaza_invalidos(self):
        for texto in ["", "a", "1,,3", "1, x", "5-2", "0", "6", "1-99", "1.5", "-3"]:
            with self.assertRaises(ErrorPDF, msg=texto):
                parsear_seleccion(texto, 5)

    # --- 13 herramientas ----------------------------------------------------
    def test_fusionar_conserva_paginas_y_marcadores(self):
        salida = fusionar_pdfs([self.pdf_a, self.pdf_b], self.dir / "unido.pdf")
        self.assertEqual(len(textos_de(salida)), 5)
        doc = fitz.open(salida)
        titulos = [entrada[1] for entrada in doc.get_toc()]
        doc.close()
        self.assertIn("Capitulo uno", titulos)

    def test_separar_en_orden_escrito(self):
        salida = separar_pdf(self.pdf_a, self.dir / "sep.pdf", "3, 1")
        textos = textos_de(salida)
        self.assertIn("A3", textos[0])
        self.assertIn("A1", textos[1])

    def test_organizar_y_rotar(self):
        salida = organizar_pdf(self.pdf_a, self.dir / "org.pdf", [3, 1], {3: 90})
        doc = fitz.open(salida)
        self.assertEqual(doc.page_count, 2)
        self.assertEqual(doc[0].rotation, 90)
        self.assertIn("A3", doc[0].get_text())
        doc.close()
        with self.assertRaises(ErrorPDF):
            organizar_pdf(self.pdf_a, self.dir / "org2.pdf", [1, 1])

    def test_comprimir_devuelve_tamanos(self):
        resultado = comprimir_pdf(self.pdf_a, self.dir / "comp.pdf")
        self.assertGreater(resultado["bytes_antes"], 0)
        self.assertGreater(resultado["bytes_despues"], 0)
        self.assertEqual(len(textos_de(resultado["ruta"])), 3)

    def test_pdf_a_word(self):
        salida = pdf_a_word(self.pdf_b, self.dir / "b.docx")
        self.assertGreater(salida.stat().st_size, 0)
        with zipfile.ZipFile(salida) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        self.assertIn("Hola", xml)

    def test_pdf_a_imagenes(self):
        creadas = pdf_a_imagenes(self.pdf_b, self.dir / "imgs", formato="png", dpi=100)
        self.assertEqual(len(creadas), 2)
        for ruta in creadas:
            with Image.open(ruta) as img:
                self.assertGreater(img.width, 500)
        jpg = pdf_a_imagenes(
            self.pdf_b, self.dir / "imgs_jpg", formato="jpg", dpi=72, seleccion="2"
        )
        self.assertEqual(len(jpg), 1)
        self.assertEqual(jpg[0].suffix, ".jpg")

    def test_imagenes_a_pdf(self):
        salida = imagenes_a_pdf(
            [self.imagen, self.imagen2], self.dir / "imgs.pdf", tamano_pagina="carta"
        )
        doc = fitz.open(salida)
        self.assertEqual(doc.page_count, 2)
        doc.close()

    def test_insertar_imagen_dentro_de_pagina(self):
        salida = insertar_imagen(
            self.pdf_a,
            self.imagen,
            self.dir / "firmado.pdf",
            pagina=1,
            posicion="abajo-derecha",
            ancho_cm=30,  # más ancho que la página: debe encogerse, no salirse
        )
        doc = fitz.open(salida)
        self.assertEqual(len(doc[0].get_images()), 1)
        doc.close()
        with self.assertRaises(ErrorPDF):
            insertar_imagen(self.pdf_a, self.imagen, self.dir / "x.pdf", pagina=99)

    def test_insertar_imagen_libre_posicion_exacta(self):
        # Imagen de prueba 400x200 (proporción 2:1) en página carta 612x792.
        salida = insertar_imagen_libre(
            self.pdf_a, self.imagen, self.dir / "libre.pdf",
            pagina=2, x_cm=2.0, y_cm=3.0, ancho_cm=5.0,
        )
        doc = fitz.open(salida)
        rects = doc[1].get_image_rects(doc[1].get_images()[0][0])
        doc.close()
        self.assertEqual(len(rects), 1)
        cm = 72 / 2.54
        self.assertAlmostEqual(rects[0].x0, 2.0 * cm, delta=1.5)
        self.assertAlmostEqual(rects[0].y0, 3.0 * cm, delta=1.5)
        self.assertAlmostEqual(rects[0].width, 5.0 * cm, delta=1.5)
        self.assertAlmostEqual(rects[0].height, 2.5 * cm, delta=1.5)

    def test_insertar_imagen_libre_nunca_fuera_de_pagina(self):
        # Posición imposible y ancho enorme: se encoge y se pega al borde.
        salida = insertar_imagen_libre(
            self.pdf_a, self.imagen, self.dir / "libre2.pdf",
            pagina=1, x_cm=100.0, y_cm=-5.0, ancho_cm=60.0,
        )
        doc = fitz.open(salida)
        rect = doc[0].get_image_rects(doc[0].get_images()[0][0])[0]
        pagina = doc[0].rect
        doc.close()
        self.assertGreaterEqual(rect.x0, pagina.x0 - 0.5)
        self.assertGreaterEqual(rect.y0, pagina.y0 - 0.5)
        self.assertLessEqual(rect.x1, pagina.x1 + 0.5)
        self.assertLessEqual(rect.y1, pagina.y1 + 0.5)
        with self.assertRaises(ErrorPDF):
            insertar_imagen_libre(
                self.pdf_a, self.imagen, self.dir / "libre3.pdf", ancho_cm=0
            )
        with self.assertRaises(ErrorPDF):
            insertar_imagen_libre(
                self.pdf_a, self.imagen, self.dir / "libre4.pdf", x_cm="izquierda"
            )

    def test_marca_agua_y_numeros(self):
        salida = marca_agua_y_numeros(
            self.pdf_a, self.dir / "marca.pdf", texto_marca="CONFIDENCIAL", numeros=True
        )
        textos = textos_de(salida)
        self.assertIn("1 / 3", textos[0])
        self.assertIn("CONFIDENCIAL", textos[0].replace("\n", ""))

    def test_proteger_y_desbloquear(self):
        protegido = proteger_pdf(self.pdf_a, self.dir / "prot.pdf", "clave123")
        doc = fitz.open(protegido)
        self.assertTrue(doc.needs_pass)
        doc.close()
        with self.assertRaises(ErrorPDF):
            desbloquear_pdf(protegido, self.dir / "mal.pdf", "incorrecta")
        self.assertFalse((self.dir / "mal.pdf").exists())
        libre = desbloquear_pdf(protegido, self.dir / "libre.pdf", "clave123")
        doc = fitz.open(libre)
        self.assertFalse(doc.needs_pass)
        self.assertEqual(doc.page_count, 3)
        doc.close()

    def test_extraer_imagenes(self):
        creadas = extraer_imagenes(self.pdf_con_imagen, self.dir / "extraidas")
        self.assertEqual(len(creadas), 1)
        self.assertGreater(creadas[0].stat().st_size, 0)
        ninguna = extraer_imagenes(self.pdf_b, self.dir / "ninguna")
        self.assertEqual(ninguna, [])

    def test_recortar_margenes(self):
        salida = recortar_margenes(
            self.pdf_a, self.dir / "rec.pdf", izquierda=10, derecha=10, arriba=5, abajo=5
        )
        doc = fitz.open(salida)
        self.assertAlmostEqual(doc[0].cropbox.width, 612 * 0.8, delta=1)
        doc.close()
        with self.assertRaises(ErrorPDF):
            recortar_margenes(self.pdf_a, self.dir / "rec2.pdf", izquierda=60, derecha=60)

    def test_tapar_datos_redaccion_real(self):
        salida = self.dir / "tapado.pdf"
        zonas = tapar_datos(self.pdf_a, salida, textos=["clave-9999"])
        self.assertEqual(zonas, 1)
        self.assertNotIn("clave-9999", "".join(textos_de(salida)))
        # Texto no encontrado: error y no se guarda nada.
        with self.assertRaises(ErrorPDF):
            tapar_datos(self.pdf_a, self.dir / "no.pdf", textos=["no-existe-esto"])
        self.assertFalse((self.dir / "no.pdf").exists())
        # Rectángulo válido.
        zonas = tapar_datos(
            self.pdf_a, self.dir / "tapado2.pdf", rectangulos=[(1, 60, 80, 300, 120)]
        )
        self.assertEqual(zonas, 1)

    # --- reglas de la casa --------------------------------------------------
    def test_salida_igual_a_entrada_rechazada(self):
        with self.assertRaises(ErrorPDF):
            separar_pdf(self.pdf_a, self.pdf_a, "1")
        with self.assertRaises(ErrorPDF):
            comprimir_pdf(self.pdf_a, self.pdf_a)
        with self.assertRaises(ErrorPDF):
            fusionar_pdfs([self.pdf_a, self.pdf_b], self.pdf_b)
        # El original sigue intacto.
        self.assertEqual(len(textos_de(self.pdf_a)), 3)

    def test_entrada_inexistente(self):
        with self.assertRaises(ErrorPDF):
            separar_pdf(self.dir / "no-esta.pdf", self.dir / "s.pdf", "1")


if __name__ == "__main__":
    unittest.main()
