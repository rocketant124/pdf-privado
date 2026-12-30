"""Negrita/cursiva/subrayado/alineación de Editar PDF se guardan de verdad."""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

from app.core import aplicar_edicion


class TestEstiloTexto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.entrada = str(Path(self.tmp.name) / "doc.pdf")
        doc = fitz.open()
        doc.new_page(width=612, height=792)
        doc.save(self.entrada)
        doc.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _aplicar(self, elemento):
        """Aplica la edición y devuelve los datos de la página ya extraídos.

        El documento se cierra aquí mismo, antes de devolver: en Windows
        un PDF abierto bloquea el archivo, y devolver la página viva
        dejaba salida.pdf ocupado al limpiar el temporal en tearDown
        (los addCleanup corren después de tearDown). Además, la prueba
        de alineación aplica dos veces sobre el mismo salida.pdf y la
        segunda escritura chocaba con el documento aún abierto.
        """
        salida = str(Path(self.tmp.name) / "salida.pdf")
        aplicar_edicion(self.entrada, salida, [elemento])
        doc = fitz.open(salida)
        try:
            pagina = doc[0]
            encontrados = pagina.search_for("Hola estilo")
            return {
                "fuentes": self._fuentes(pagina),
                "dibujos": len(pagina.get_drawings()),
                "x_texto": encontrados[0].x0 if encontrados else None,
            }
        finally:
            doc.close()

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
        datos = self._aplicar(self._base(negrita=True))
        self.assertTrue(any("Bold" in f for f in datos["fuentes"]))

    def test_cursiva(self):
        datos = self._aplicar(self._base(cursiva=True))
        self.assertTrue(any("Italic" in f or "Oblique" in f
                            for f in datos["fuentes"]))

    def test_negrita_cursiva(self):
        datos = self._aplicar(self._base(negrita=True, cursiva=True))
        self.assertTrue(any("Bold" in f and ("Italic" in f or "Oblique" in f)
                            for f in datos["fuentes"]))

    def test_subrayado_dibuja_linea(self):
        datos = self._aplicar(self._base(subrayado=True))
        self.assertGreaterEqual(datos["dibujos"], 1)

    def test_alineacion_centro_desplaza(self):
        x_izq = self._aplicar(self._base(alineacion=0))["x_texto"]
        x_centro = self._aplicar(self._base(alineacion=1))["x_texto"]
        self.assertGreater(x_centro, x_izq + 20)


if __name__ == "__main__":
    unittest.main()
