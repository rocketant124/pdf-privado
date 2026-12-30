"""Rotación libre de elementos/firmas y resaltado (v0.5-v0.7).

Semántica v0.7: «rect» es el recuadro SIN girar y «rotacion» acepta
cualquier ángulo en grados horarios sobre el centro del recuadro.
"""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image

from app.core import ErrorPDF, aplicar_edicion, insertar_firmas


class PruebasRotacion(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        self.pdf = self.dir / "doc.pdf"
        doc = fitz.open()
        doc.new_page(width=612, height=792)
        doc.new_page(width=612, height=792)
        doc.save(self.pdf)
        doc.close()
        # Imagen asimétrica: mitad izquierda roja, mitad derecha azul.
        self.imagen = self.dir / "firma.png"
        img = Image.new("RGB", (200, 80), (220, 30, 30))
        for x in range(100, 200):
            for y in range(80):
                img.putpixel((x, y), (30, 30, 220))
        img.save(self.imagen)

    def tearDown(self):
        self._tmp.cleanup()

    def _color_en(self, ruta, x, y, pagina=0):
        doc = fitz.open(ruta)
        try:
            pix = doc[pagina].get_pixmap(
                clip=fitz.Rect(x - 3, y - 3, x + 3, y + 3))
            return pix.pixel(3, 3)
        finally:
            doc.close()

    def test_texto_rotado_90_se_lee_hacia_abajo(self):
        # Girar en sentido horario: el texto se lee de arriba a abajo,
        # dirección (0, 1). El rect es el recuadro sin girar.
        salida = self.dir / "texto90.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "texto", "pagina": 1, "rect": (200, 200, 420, 260),
             "texto": "VERTICAL", "tamano": 18, "color": "#17233b",
             "fuente": "helv", "rotacion": 90},
        ])
        doc = fitz.open(salida)
        try:
            dirs = [l["dir"] for b in doc[0].get_text("dict")["blocks"]
                    if b["type"] == 0 for l in b["lines"]]
            self.assertIn("VERTICAL", doc[0].get_text())
        finally:
            doc.close()
        self.assertTrue(
            any(abs(d[0]) < 0.01 and d[1] > 0.99 for d in dirs), dirs)

    def test_imagen_rotada_90_rojo_arriba_azul_abajo(self):
        # Sin girar: rojo a la izquierda, azul a la derecha. Girada 90°
        # en sentido horario: rojo arriba, azul abajo.
        salida = self.dir / "img90.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "imagen", "pagina": 1, "rect": (200, 250, 400, 330),
             "imagen": str(self.imagen), "rotacion": 90},
        ])
        r_arriba, _, b_arriba = self._color_en(salida, 300, 240)
        r_abajo, _, b_abajo = self._color_en(salida, 300, 340)
        self.assertGreater(r_arriba, 150)
        self.assertLess(b_arriba, 100)
        self.assertGreater(b_abajo, 150)
        self.assertLess(r_abajo, 100)

    def test_flecha_con_puntos_girados(self):
        salida = self.dir / "flecha.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "forma", "pagina": 1, "forma": "flecha",
             "rect": (300, 200, 340, 420),
             "puntos": ((340, 200), (300, 420)),
             "color": "#c2410c", "grosor": 3, "rotacion": 90},
        ])
        doc = fitz.open(salida)
        try:
            self.assertGreaterEqual(len(doc[0].get_drawings()), 1)
        finally:
            doc.close()

    def test_rotacion_invalida(self):
        with self.assertRaises(ErrorPDF):
            aplicar_edicion(self.pdf, self.dir / "x.pdf", [
                {"tipo": "texto", "pagina": 1, "rect": (0, 0, 100, 30),
                 "texto": "Hola", "rotacion": "noventa"},
            ])

    def test_dos_firmas_una_girada(self):
        salida = self.dir / "firmas.pdf"
        insertar_firmas(self.pdf, self.imagen, salida, pagina=2, firmas=[
            {"x_cm": 2, "y_cm": 2, "ancho_cm": 5, "rotacion": 0},
            {"x_cm": 12, "y_cm": 10, "ancho_cm": 2, "rotacion": 90},
        ])
        doc = fitz.open(salida)
        try:
            rects = []
            for xref in {info[0] for info in doc.get_page_images(1)}:
                rects += doc[1].get_image_rects(xref)
            self.assertEqual(len(rects), 2)
            # La girada: recuadro más alto que ancho.
            girada = max(rects, key=lambda r: r.height - r.width)
            self.assertGreater(girada.height, girada.width)
        finally:
            doc.close()
        # Rojo arriba en la firma girada: recuadro sin girar de
        # 12..14 cm x 10..10.8 cm, centro (13, 10.4) cm.
        cm = 72 / 2.54
        r, _, b = self._color_en(salida, 13 * cm, 9.9 * cm, pagina=1)
        self.assertGreater(r, 150)
        self.assertLess(b, 100)

    def test_texto_girado_30(self):
        import math
        salida = self.dir / "texto30.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "texto", "pagina": 1, "rect": (150, 200, 450, 250),
             "texto": "INCLINADO", "tamano": 18, "color": "#17233b",
             "fuente": "helv", "rotacion": 30},
        ])
        doc = fitz.open(salida)
        try:
            dirs = [l["dir"] for b in doc[0].get_text("dict")["blocks"]
                    if b["type"] == 0 for l in b["lines"]]
        finally:
            doc.close()
        esperado = (math.cos(math.radians(30)), math.sin(math.radians(30)))
        self.assertTrue(
            any(abs(d[0] - esperado[0]) < 0.02
                and abs(d[1] - esperado[1]) < 0.02 for d in dirs), dirs)

    def test_imagen_girada_30(self):
        salida = self.dir / "img30.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "imagen", "pagina": 1, "rect": (200, 200, 400, 280),
             "imagen": str(self.imagen), "rotacion": 30},
        ])
        # Centro (300,240); rojo local (-50,0) -> (256.7,215) aprox.
        r, _, b = self._color_en(salida, 257, 215)
        self.assertGreater(r, 150)
        self.assertLess(b, 120)
        r, _, b = self._color_en(salida, 343, 265)
        self.assertGreater(b, 150)
        self.assertLess(r, 120)

    def test_firma_girada_30(self):
        salida = self.dir / "firma30.pdf"
        insertar_firmas(self.pdf, self.imagen, salida, pagina=1, firmas=[
            {"x_cm": 5, "y_cm": 5, "ancho_cm": 6, "rotacion": 30},
        ])
        cm = 72 / 2.54
        # Centro (8, 6.2) cm; rojo local (-1.5cm, 0) girado 30°.
        x = (8 - 1.5 * 0.866) * cm
        y = (6.2 - 1.5 * 0.5) * cm
        r, _, b = self._color_en(salida, x, y)
        self.assertGreater(r, 150)
        self.assertLess(b, 120)

    def test_resaltado_anotacion_y_pixel(self):
        salida = self.dir / "resaltado.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "resaltado", "pagina": 1, "rect": (100, 100, 320, 124),
             "rects": [(100, 100, 320, 112), (100, 112, 240, 124)],
             "color": "#fde047"},
        ])
        doc = fitz.open(salida)
        try:
            pagina = doc[0]
            anotaciones = list(pagina.annots())
            self.assertEqual(len(anotaciones), 1)
            self.assertEqual(anotaciones[0].type[1], "Highlight")
            self.assertAlmostEqual(anotaciones[0].opacity, 0.5, places=2)
        finally:
            doc.close()
        r, g, b = self._color_en(salida, 200, 106)
        self.assertGreater(r, 240)
        self.assertGreater(g, 200)
        self.assertLess(b, 210)

    def test_resaltado_girado_30(self):
        salida = self.dir / "resaltado30.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "resaltado", "pagina": 1, "rect": (100, 100, 300, 120),
             "color": "#fde047", "rotacion": 30},
        ])
        # Centro (200,110); punto local (-60,0) -> (148,80) aprox.
        r, g, b = self._color_en(salida, 148, 80)
        self.assertGreater(r, 240)
        self.assertLess(b, 220)

    def test_forma_girada_30(self):
        salida = self.dir / "forma30.pdf"
        aplicar_edicion(self.pdf, salida, [
            {"tipo": "forma", "pagina": 1, "forma": "rectangulo",
             "rect": (150, 150, 350, 230), "color": "#c2410c",
             "grosor": 3, "rotacion": 30},
            {"tipo": "forma", "pagina": 1, "forma": "elipse",
             "rect": (150, 300, 350, 380), "color": "#0f766e",
             "grosor": 3, "rotacion": -20},
        ])
        doc = fitz.open(salida)
        try:
            self.assertGreaterEqual(len(doc[0].get_drawings()), 2)
        finally:
            doc.close()

    def test_firmas_vacias_error(self):
        with self.assertRaises(ErrorPDF):
            insertar_firmas(self.pdf, self.imagen, self.dir / "y.pdf",
                            pagina=1, firmas=[])


if __name__ == "__main__":
    unittest.main()
