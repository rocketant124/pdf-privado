"""Pruebas v0.9 del núcleo: el orden arrastrado es el orden guardado.

La interfaz (arrastre imán en tira/cuadrícula, un solo número,
deshacer/rehacer visibles en Organizar) se verifica con smoke
offscreen; aquí queda lo que el núcleo garantiza sin pantalla: al
mover el elemento 3 a la posición 1, la salida respeta ese orden.
"""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from app.core import (fusionar_pdfs, imagenes_a_pdf, organizar_pdf,
                      separar_pdf)


def _textos(ruta):
    doc = fitz.open(ruta)
    try:
        return [doc[i].get_text() for i in range(doc.page_count)]
    finally:
        doc.close()


class TestV09(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        doc = fitz.open()
        for i in range(5):
            pagina = doc.new_page(width=612, height=792)
            pagina.insert_text((72, 100), f"Pagina {i + 1}", fontsize=20)
        self.pdf = self.dir / "doc.pdf"
        doc.save(self.pdf)
        doc.close()
        self.partes = []
        for i in range(3):
            doc = fitz.open()
            pagina = doc.new_page(width=612, height=792)
            pagina.insert_text((72, 100), f"Archivo {i + 1}", fontsize=20)
            ruta = self.dir / f"parte{i + 1}.pdf"
            doc.save(ruta)
            doc.close()
            self.partes.append(ruta)
        self.imagenes = []
        for i, color in enumerate([(220, 30, 30), (30, 220, 30),
                                   (30, 30, 220)]):
            ruta = self.dir / f"img{i + 1}.png"
            Image.new("RGB", (200 + 60 * i, 100), color).save(ruta)
            self.imagenes.append(ruta)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dividir_orden_arrastrado_3_a_1(self):
        # Arrastrar la hoja 3 al primer lugar y extraer todo: la
        # selección que escribe la interfaz es "3, 1, 2, 4, 5".
        salida = self.dir / "dividido.pdf"
        separar_pdf(self.pdf, salida, seleccion="3, 1, 2, 4, 5")
        textos = _textos(salida)
        self.assertIn("Pagina 3", textos[0])
        self.assertIn("Pagina 1", textos[1])
        self.assertIn("Pagina 2", textos[2])

    def test_organizar_orden_arrastrado_3_a_1(self):
        salida = self.dir / "organizado.pdf"
        organizar_pdf(self.pdf, salida, [3, 1, 2, 4, 5])
        textos = _textos(salida)
        self.assertIn("Pagina 3", textos[0])
        self.assertIn("Pagina 1", textos[1])
        self.assertIn("Pagina 2", textos[2])

    def test_fusionar_orden_arrastrado_3_a_1(self):
        salida = self.dir / "fusionado.pdf"
        fusionar_pdfs([self.partes[2], self.partes[0], self.partes[1]],
                      salida)
        textos = _textos(salida)
        self.assertIn("Archivo 3", textos[0])
        self.assertIn("Archivo 1", textos[1])
        self.assertIn("Archivo 2", textos[2])

    def test_imagenes_orden_arrastrado_3_a_1(self):
        # Cada imagen tiene ancho distinto: la página resultante
        # conserva la proporción, así que el orden se lee del tamaño
        # de la imagen incrustada en cada página.
        salida = self.dir / "imagenes.pdf"
        imagenes_a_pdf([self.imagenes[2], self.imagenes[0],
                        self.imagenes[1]], salida)
        doc = fitz.open(salida)
        try:
            anchos = []
            for i in range(doc.page_count):
                xref = doc[i].get_images(full=True)[0][0]
                anchos.append(fitz.Pixmap(doc, xref).width)
        finally:
            doc.close()
        self.assertEqual(anchos, [320, 200, 260])


if __name__ == "__main__":
    unittest.main()
