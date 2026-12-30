"""Pruebas v1.1 del núcleo.

La interfaz (barra directa 1:1, panel de hojas visible con botón al
lado, cuadrículas con scrollbar al borde/marco/zoom, bloque en
Organizar, Supr, sin franja informativa y paridad entre hermanas)
se verifica con smoke offscreen; aquí queda lo que el núcleo
garantiza: el bloque movido al frente se guarda en ese orden y la
firma va a la página destino que la interfaz manda sin recuadro.
"""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from app.core import insertar_imagen_libre, organizar_pdf


def _textos(ruta):
    doc = fitz.open(ruta)
    try:
        return [doc[i].get_text() for i in range(doc.page_count)]
    finally:
        doc.close()


class TestV11(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        doc = fitz.open()
        for i in range(8):
            pagina = doc.new_page(width=612, height=792)
            pagina.insert_text((72, 100), f"Pagina {i + 1}", fontsize=20)
        self.pdf = self.dir / "doc.pdf"
        doc.save(self.pdf)
        doc.close()

    def tearDown(self):
        self._tmp.cleanup()

    def test_bloque_2_y_4_al_frente_se_guarda_asi(self):
        # Seleccionar las hojas 2 y 4 y arrastrar el bloque al frente
        # (v1.1): la permutación resultante es el orden guardado.
        salida = self.dir / "organizado.pdf"
        organizar_pdf(self.pdf, salida, [2, 4, 1, 3, 5, 6, 7, 8])
        textos = _textos(salida)
        self.assertIn("Pagina 2", textos[0])
        self.assertIn("Pagina 4", textos[1])
        self.assertIn("Pagina 1", textos[2])
        self.assertIn("Pagina 3", textos[3])

    def test_firma_en_pagina_destino_sin_recuadro(self):
        # Sin campo «Página»: la interfaz manda la página que se está
        # viendo como destino y la firma cae solo ahí.
        imagen = self.dir / "firma.png"
        Image.new("RGBA", (200, 80), (20, 20, 60, 255)).save(imagen)
        salida = self.dir / "firmado.pdf"
        insertar_imagen_libre(
            self.pdf, imagen, salida, pagina=5,
            x_cm=2.0, y_cm=2.0, ancho_cm=5.0)
        doc = fitz.open(salida)
        try:
            con_imagen = [i + 1 for i in range(doc.page_count)
                          if doc.get_page_images(i)]
        finally:
            doc.close()
        self.assertEqual(con_imagen, [5])


if __name__ == "__main__":
    unittest.main()
