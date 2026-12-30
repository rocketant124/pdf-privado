"""Pruebas v1.0 del núcleo.

La interfaz (Dividir tipo explorador sin que selección y arrastre se
cancelen, zoom/márgenes de cuadrícula, scroll tipo Word sin saltos
ni negro) se verifica con smoke offscreen; aquí queda lo que el
núcleo garantiza: la selección escrita por la interfaz en el orden
arrastrado es el orden guardado, y un elemento de la página 2 se
guarda en la página 2 aunque el visor se desplace.
"""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

from app.core import aplicar_edicion, separar_pdf


class TestV10(unittest.TestCase):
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

    def test_dividir_seleccion_en_orden_arrastrado(self):
        # Marco marca 1 y 2, Ctrl+clic suma la 5, y la 5 se arrastra
        # al frente: la interfaz escribe "5, 1, 2".
        salida = self.dir / "dividido.pdf"
        separar_pdf(self.pdf, salida, "5, 1, 2")
        doc = fitz.open(salida)
        try:
            textos = [doc[i].get_text().strip()
                      for i in range(doc.page_count)]
        finally:
            doc.close()
        self.assertEqual(textos, ["Pagina 5", "Pagina 1", "Pagina 2"])

    def test_elemento_pagina_2_se_guarda_en_pagina_2(self):
        salida = self.dir / "editado.pdf"
        aplicar_edicion(self.pdf, salida, [{
            "tipo": "texto", "pagina": 2, "rect": (72, 200, 320, 240),
            "texto": "MarcaP2", "tamano": 16, "color": "#111111",
        }])
        doc = fitz.open(salida)
        try:
            self.assertIn("MarcaP2", doc[1].get_text())
            self.assertNotIn("MarcaP2", doc[0].get_text())
            self.assertNotIn("MarcaP2", doc[2].get_text())
        finally:
            doc.close()


if __name__ == "__main__":
    unittest.main()
