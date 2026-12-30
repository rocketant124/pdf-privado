"""Pruebas de la edición avanzada (Editar PDF)."""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from app.core import ErrorPDF, aplicar_edicion, extraer_spans


class PruebasEditarAvanzado(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        self.pdf = self.dir / "doc.pdf"
        doc = fitz.open()
        pagina = doc.new_page(width=612, height=792)
        pagina.insert_text((72, 100), "El leon vive en la sabana", fontsize=14)
        pagina.insert_text((72, 140), "Segunda linea intacta", fontsize=12)
        doc.save(self.pdf)
        doc.close()
        self.imagen = self.dir / "foto.png"
        Image.new("RGBA", (200, 100), (30, 120, 200, 255)).save(self.imagen)

    def tearDown(self):
        self._tmp.cleanup()

    def texto(self, ruta):
        doc = fitz.open(ruta)
        try:
            return "\n".join(p.get_text() for p in doc)
        finally:
            doc.close()

    def test_extraer_spans(self):
        spans = extraer_spans(self.pdf, 1)
        textos = [s["texto"] for s in spans]
        self.assertTrue(any("leon" in t for t in textos))
        span = next(s for s in spans if "leon" in s["texto"])
        self.assertAlmostEqual(span["tamano"], 14, delta=0.6)
        self.assertTrue(span["color"].startswith("#"))

    def test_anadir_texto_forma_dibujo_e_imagen(self):
        salida = self.dir / "editado.pdf"
        resultado = aplicar_edicion(self.pdf, salida, [
            {"tipo": "texto", "pagina": 1, "rect": (72, 300, 320, 340),
             "texto": "Texto anadido", "tamano": 16, "color": "#c2410c",
             "fuente": "helv"},
            {"tipo": "forma", "pagina": 1, "rect": (72, 380, 220, 450),
             "forma": "rectangulo", "color": "#1d4ed8", "grosor": 3},
            {"tipo": "forma", "pagina": 1, "rect": (260, 380, 420, 450),
             "forma": "flecha", "color": "#047857", "grosor": 2},
            {"tipo": "dibujo", "pagina": 1,
             "trazos": [[(72, 520), (140, 480), (210, 530)]],
             "color": "#17233b", "grosor": 2.5},
            {"tipo": "imagen", "pagina": 1, "rect": (320, 500, 470, 575),
             "imagen": str(self.imagen)},
        ])
        self.assertEqual(resultado["aplicados"], 5)
        self.assertIn("Texto anadido", self.texto(salida))
        doc = fitz.open(salida)
        try:
            dibujos = doc[0].get_drawings()
            self.assertGreaterEqual(len(dibujos), 3)
            self.assertGreaterEqual(len(doc.get_page_images(0)), 1)
        finally:
            doc.close()

    def test_reemplazar_texto_existente(self):
        span = next(s for s in extraer_spans(self.pdf, 1) if "leon" in s["texto"])
        salida = self.dir / "reemplazado.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "reemplazo", "pagina": 1,
             "rect_original": span["rect"], "rect": span["rect"],
             "texto": "El tigre vive en la selva", "tamano": span["tamano"],
             "color": "#7f1d1d", "fuente": "helv"},
        ])
        texto = self.texto(salida)
        self.assertIn("tigre", texto)
        self.assertNotIn("leon", texto)
        self.assertIn("Segunda linea intacta", texto)
        # El original no se toca.
        self.assertIn("leon", self.texto(self.pdf))

    def test_errores_claros(self):
        with self.assertRaises(ErrorPDF):
            aplicar_edicion(self.pdf, self.dir / "x.pdf", [])
        with self.assertRaises(ErrorPDF):
            aplicar_edicion(self.pdf, self.pdf, [
                {"tipo": "texto", "pagina": 1, "rect": (0, 0, 100, 30),
                 "texto": "Hola"},
            ])
        with self.assertRaises(ErrorPDF):
            aplicar_edicion(self.pdf, self.dir / "y.pdf", [
                {"tipo": "forma", "pagina": 9, "rect": (0, 0, 100, 30),
                 "forma": "rectangulo"},
            ])


if __name__ == "__main__":
    unittest.main()
