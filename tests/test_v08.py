"""Pruebas v0.8 del núcleo: firmas distintas y selección de Dividir.

La interfaz (scroll continuo, cuadrícula, selección múltiple,
responsiva) se verifica con smoke offscreen; aquí queda lo que el
núcleo garantiza sin pantalla.
"""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from app.core import separar_pdf, insertar_firmas, parsear_seleccion


class TestV08(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        doc = fitz.open()
        for i in range(6):
            pagina = doc.new_page(width=612, height=792)
            pagina.insert_text((72, 100), f"Pagina {i + 1}", fontsize=20)
        self.pdf = self.dir / "doc.pdf"
        doc.save(self.pdf)
        doc.close()
        self.roja = self.dir / "roja.png"
        Image.new("RGB", (200, 100), (220, 30, 30)).save(self.roja)
        self.azul = self.dir / "azul.png"
        Image.new("RGB", (200, 100), (30, 30, 220)).save(self.azul)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dos_firmas_con_imagenes_distintas(self):
        salida = self.dir / "firmado.pdf"
        insertar_firmas(
            self.pdf, self.roja, salida, pagina=2,
            firmas=[
                {"x_cm": 2, "y_cm": 2, "ancho_cm": 5,
                 "imagen": str(self.roja)},
                {"x_cm": 2, "y_cm": 8, "ancho_cm": 5,
                 "imagen": str(self.azul)},
            ])
        doc = fitz.open(salida)
        try:
            imagenes = doc[1].get_images(full=True)
            self.assertEqual(len(imagenes), 2)
            self.assertEqual(doc[0].get_images(full=True), [])
        finally:
            doc.close()

    def test_dividir_respeta_seleccion_no_contigua(self):
        # Lo que produce la selección múltiple: rango + suelta con Ctrl.
        elegidas = parsear_seleccion("2, 3, 5", 6)
        self.assertEqual(elegidas, [1, 2, 4])
        salida = self.dir / "parte.pdf"
        separar_pdf(self.pdf, salida, seleccion="2, 3, 5")
        doc = fitz.open(salida)
        try:
            textos = [doc[i].get_text() for i in range(doc.page_count)]
        finally:
            doc.close()
        self.assertEqual(len(textos), 3)
        self.assertIn("Pagina 2", textos[0])
        self.assertIn("Pagina 3", textos[1])
        self.assertIn("Pagina 5", textos[2])


if __name__ == "__main__":
    unittest.main()
