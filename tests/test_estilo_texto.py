"""Negrita/cursiva/subrayado/alineación de Editar PDF se guardan de verdad."""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

from app.core import aplicar_edicion


class TestEstiloTexto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.entrada = str(Path(self.tmp.name) / "doc.pdf")
        doc = fitz.open()
        doc.new_page(width=612, height=792)
        doc.save(self.entrada)
        doc.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _aplicar(self, elemento):
        salida = str(Path(self.tmp.name) / "salida.pdf")
        aplicar_edicion(self.entrada, salida, [elemento])
        doc = fitz.open(salida)
        self.addCleanup(doc.close)
        return doc[0]

    def _base(self, **extra):
        elemento = {
            "tipo": "texto", "pagina": 1, "rect": (100, 100, 400, 140),
            "texto": "Hola estilo", "fuente": "Arial", "tamano": 16,
            "color": "#17233b",
        }
        elemento.update(extra)
        return elemento

    def _fuentes(self, pagina):
        return [s["font"] for b in pagina.get_text("dict")["blocks"]
                for linea in b.get("lines", []) for s in linea["spans"]]

    def test_negrita(self):
        pagina = self._aplicar(self._base(negrita=True))
        self.assertTrue(any("Bold" in f for f in self._fuentes(pagina)))

    def test_cursiva(self):
        pagina = self._aplicar(self._base(cursiva=True))
        self.assertTrue(any("Italic" in f or "Oblique" in f
                            for f in self._fuentes(pagina)))

    def test_negrita_cursiva(self):
        pagina = self._aplicar(self._base(negrita=True, cursiva=True))
        self.assertTrue(any("Bold" in f and ("Italic" in f or "Oblique" in f)
                            for f in self._fuentes(pagina)))

    def test_subrayado_dibuja_linea(self):
        pagina = self._aplicar(self._base(subrayado=True))
        self.assertGreaterEqual(len(pagina.get_drawings()), 1)

    def test_alineacion_centro_desplaza(self):
        izquierda = self._aplicar(self._base(alineacion=0))
        x_izq = izquierda.search_for("Hola estilo")[0].x0
        centro = self._aplicar(self._base(alineacion=1))
        x_centro = centro.search_for("Hola estilo")[0].x0
        self.assertGreater(x_centro, x_izq + 20)


if __name__ == "__main__":
    unittest.main()
