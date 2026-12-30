"""Casos borde: páginas rotadas, protegido, firma transparente,
acentos y organizar con más de 60 páginas.

La convención del núcleo y la interfaz es coordenadas VISIBLES: la
página tal como se ve, con su rotación aplicada (igual que la vista
previa). Estas pruebas verifican que lo guardado cae donde se ve.
"""

import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageDraw

from app.core import (
    ErrorPDF,
    aplicar_edicion,
    extraer_spans,
    insertar_imagen,
    insertar_imagen_libre,
    marca_agua_y_numeros,
    organizar_pdf,
    proteger_pdf,
    recortar_margenes,
    tapar_datos,
)


def rect_visible(pagina, rect_interno):
    """Rectángulo interno de PyMuPDF -> visible (fórmula independiente)."""
    ancho, alto = pagina.cropbox.width, pagina.cropbox.height
    rotacion = pagina.rotation % 360

    def convertir(x, y):
        if rotacion == 90:
            return (alto - y, x)
        if rotacion == 180:
            return (ancho - x, alto - y)
        if rotacion == 270:
            return (y, ancho - x)
        return (x, y)

    ax, ay = convertir(rect_interno[0], rect_interno[1])
    bx, by = convertir(rect_interno[2], rect_interno[3])
    return (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


class PruebasCasosBorde(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        # Imagen asimétrica: franja verde arriba, rojo izq., azul der.
        self.imagen = self.dir / "asym.png"
        img = Image.new("RGB", (200, 100), (255, 0, 0))
        dibujo = ImageDraw.Draw(img)
        dibujo.rectangle([100, 0, 200, 100], fill=(0, 0, 255))
        dibujo.rectangle([0, 0, 200, 20], fill=(0, 200, 0))
        img.save(self.imagen)

    def tearDown(self):
        self._tmp.cleanup()

    def pdf_rotado(self, rotacion, nombre=None):
        ruta = self.dir / (nombre or f"rot{rotacion}.pdf")
        doc = fitz.open()
        pagina = doc.new_page(width=612, height=792)
        pagina.insert_text((72, 100), "HOLA", fontsize=20)
        pagina.insert_text((72, 700), "PIE", fontsize=20)
        if rotacion:
            pagina.set_rotation(rotacion)
        doc.save(ruta)
        doc.close()
        return ruta

    def assertRectCerca(self, real, esperado, delta=2.0):
        self.assertEqual(len(real), 4)
        for valor, meta in zip(real, esperado):
            self.assertAlmostEqual(valor, meta, delta=delta)

    # --- rotación: firma / imagen -------------------------------------------
    def test_firma_libre_en_pagina_rotada(self):
        for rotacion in (90, 180, 270):
            with self.subTest(rotacion=rotacion):
                src = self.pdf_rotado(rotacion)
                salida = self.dir / f"firma{rotacion}.pdf"
                # Arriba a la izquierda visible: x=1 cm, y=1 cm, ancho 5 cm.
                insertar_imagen_libre(
                    src, self.imagen, salida, x_cm=1, y_cm=1, ancho_cm=5
                )
                doc = fitz.open(salida)
                pagina = doc[0]
                rects = pagina.get_image_rects(doc.get_page_images(0)[0][0])
                visible = rect_visible(pagina, rects[0])
                self.assertRectCerca(visible, (28.3, 28.3, 170.1, 99.2))
                # Y derecha: la franja verde queda arriba al verla.
                pix = pagina.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False)
                arriba = pix.pixel(99, 35)
                abajo_izq = pix.pixel(45, 90)
                abajo_der = pix.pixel(155, 90)
                self.assertGreater(arriba[1], 150)  # verde
                self.assertGreater(abajo_izq[0], 200)  # rojo
                self.assertGreater(abajo_der[2], 200)  # azul
                doc.close()

    def test_imagen_preset_en_pagina_rotada(self):
        for rotacion in (90, 270):
            with self.subTest(rotacion=rotacion):
                src = self.pdf_rotado(rotacion)
                salida = self.dir / f"preset{rotacion}.pdf"
                insertar_imagen(
                    src, self.imagen, salida,
                    posicion="abajo-derecha", ancho_cm=5,
                )
                doc = fitz.open(salida)
                pagina = doc[0]
                rects = pagina.get_image_rects(doc.get_page_images(0)[0][0])
                visible = rect_visible(pagina, rects[0])
                # Abajo a la derecha VISIBLE, dentro de la página 792x612.
                self.assertRectCerca(visible, (607.7, 498.6, 749.5, 569.5))
                doc.close()

    # --- rotación: Editar PDF -------------------------------------------------
    def test_editar_anadir_en_pagina_rotada(self):
        for rotacion in (90, 270):
            with self.subTest(rotacion=rotacion):
                src = self.pdf_rotado(rotacion)
                salida = self.dir / f"editado{rotacion}.pdf"
                aplicar_edicion(src, salida, [
                    {"tipo": "texto", "pagina": 1, "rect": (72, 300, 400, 340),
                     "texto": "NUEVO", "tamano": 20, "color": "#ff0000"},
                    {"tipo": "forma", "pagina": 1, "rect": (72, 380, 200, 440),
                     "forma": "rectangulo", "color": "#ff0000", "grosor": 3},
                    {"tipo": "dibujo", "pagina": 1,
                     "trazos": [[(300, 380), (380, 440)]],
                     "color": "#0000ff", "grosor": 3},
                    {"tipo": "imagen", "pagina": 1, "rect": (450, 80, 620, 165),
                     "imagen": str(self.imagen)},
                ])
                doc = fitz.open(salida)
                pagina = doc[0]
                encontrados = pagina.search_for("NUEVO")
                self.assertTrue(encontrados)
                visible = rect_visible(pagina, encontrados[0])
                self.assertAlmostEqual(visible[0], 72, delta=2)
                self.assertAlmostEqual(visible[1], 294, delta=3)
                # Texto derecho al verlo: más ancho que alto en visible.
                self.assertGreater(visible[2] - visible[0],
                                   visible[3] - visible[1])
                formas = [rect_visible(pagina, d["rect"])
                          for d in pagina.get_drawings()]
                self.assertTrue(any(
                    abs(r[0] - 72) < 2 and abs(r[1] - 380) < 2
                    and abs(r[2] - 200) < 2 and abs(r[3] - 440) < 2
                    for r in formas
                ), formas)
                rects = pagina.get_image_rects(doc.get_page_images(0)[0][0])
                self.assertRectCerca(
                    rect_visible(pagina, rects[0]), (450, 80, 620, 165)
                )
                doc.close()

    def test_editar_texto_existente_en_pagina_rotada(self):
        for rotacion in (90, 270):
            with self.subTest(rotacion=rotacion):
                src = self.pdf_rotado(rotacion)
                span = next(s for s in extraer_spans(src, 1)
                            if s["texto"] == "HOLA")
                # El span viene en coordenadas visibles: en 90° HOLA se
                # ve arriba a la derecha; en 270°, abajo a la izquierda.
                if rotacion == 90:
                    self.assertGreater(span["rect"][0], 600)
                    self.assertLess(span["rect"][1], 200)
                else:
                    self.assertLess(span["rect"][0], 200)
                    self.assertGreater(span["rect"][1], 400)
                salida = self.dir / f"reemplazo{rotacion}.pdf"
                rect_nuevo = (span["rect"][0], span["rect"][1],
                              span["rect"][0] + 170, span["rect"][1] + 32)
                aplicar_edicion(src, salida, [
                    {"tipo": "reemplazo", "pagina": 1,
                     "rect_original": span["rect"], "rect": rect_nuevo,
                     "texto": "CHAU", "tamano": 20},
                ])
                doc = fitz.open(salida)
                texto = doc[0].get_text()
                self.assertIn("CHAU", texto)
                self.assertNotIn("HOLA", texto)
                self.assertIn("PIE", texto)
                doc.close()

    # --- rotación: recortar y tapar -------------------------------------------
    def test_recortar_lados_visibles_en_pagina_rotada(self):
        for rotacion in (90, 270):
            with self.subTest(rotacion=rotacion):
                src = self.pdf_rotado(rotacion)
                salida = self.dir / f"recorte{rotacion}.pdf"
                recortar_margenes(src, salida, izquierda=10)
                doc = fitz.open(salida)
                # Visible 792x612; quitar 10% de la izquierda visible.
                self.assertAlmostEqual(doc[0].rect.width, 712.8, delta=0.5)
                self.assertAlmostEqual(doc[0].rect.height, 612, delta=0.5)
                doc.close()
                salida2 = self.dir / f"recorte-a{rotacion}.pdf"
                recortar_margenes(src, salida2, arriba=10)
                doc = fitz.open(salida2)
                self.assertAlmostEqual(doc[0].rect.width, 792, delta=0.5)
                self.assertAlmostEqual(doc[0].rect.height, 550.8, delta=0.5)
                doc.close()

    def test_tapar_rectangulo_visible_en_pagina_rotada(self):
        for rotacion in (90, 270):
            with self.subTest(rotacion=rotacion):
                src = self.pdf_rotado(rotacion)
                span = next(s for s in extraer_spans(src, 1)
                            if s["texto"] == "HOLA")
                x0, y0, x1, y1 = span["rect"]
                salida = self.dir / f"tapar{rotacion}.pdf"
                zonas = tapar_datos(
                    src, salida,
                    rectangulos=[(1, x0 - 5, y0 - 5, x1 + 5, y1 + 5)],
                )
                self.assertEqual(zonas, 1)
                doc = fitz.open(salida)
                texto = doc[0].get_text()
                self.assertNotIn("HOLA", texto)
                self.assertIn("PIE", texto)
                doc.close()

    def test_marca_y_numero_en_pagina_rotada(self):
        src = self.pdf_rotado(90)
        salida = self.dir / "marca90.pdf"
        marca_agua_y_numeros(src, salida, texto_marca="COPIA", numeros=True)
        doc = fitz.open(salida)
        pagina = doc[0]
        numero = pagina.search_for("1 / 1")
        self.assertTrue(numero)
        visible = rect_visible(pagina, numero[0])
        # Abajo al centro visible (792x612), derecho.
        self.assertAlmostEqual((visible[0] + visible[2]) / 2, 396, delta=3)
        self.assertGreater(visible[1], 550)
        self.assertGreater(visible[2] - visible[0], visible[3] - visible[1])
        doc.close()

    # --- protegido --------------------------------------------------------------
    def test_protegido_error_claro_sin_salida(self):
        src = self.pdf_rotado(0, "plano.pdf")
        protegido = self.dir / "protegido.pdf"
        proteger_pdf(src, protegido, "secreto123")
        casos = [
            ("editar", lambda o: aplicar_edicion(protegido, o, [
                {"tipo": "texto", "pagina": 1, "rect": (72, 300, 300, 340),
                 "texto": "X"},
            ])),
            ("firmar", lambda o: insertar_imagen_libre(
                protegido, self.imagen, o)),
            ("organizar", lambda o: organizar_pdf(protegido, o, [1])),
            ("spans", lambda o: extraer_spans(protegido, 1)),
        ]
        for nombre, funcion in casos:
            with self.subTest(caso=nombre):
                salida = self.dir / f"prot-{nombre}.pdf"
                with self.assertRaises(ErrorPDF) as ctx:
                    funcion(salida)
                self.assertIn("protegido con contraseña", str(ctx.exception))
                self.assertFalse(salida.exists())

    # --- firma transparente -------------------------------------------------------
    def test_firma_png_transparente_no_tapa(self):
        src = self.dir / "contexto.pdf"
        doc = fitz.open()
        pagina = doc.new_page(width=612, height=792)
        pagina.insert_text((72, 200), "TEXTO BAJO LA FIRMA", fontsize=16)
        doc.save(src)
        doc.close()
        firma = self.dir / "firma.png"
        img = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
        ImageDraw.Draw(img).line(
            [(20, 150), (380, 50)], fill=(0, 0, 200, 255), width=8
        )
        img.save(firma)
        salida = self.dir / "firmado.pdf"
        insertar_imagen_libre(src, firma, salida, x_cm=2, y_cm=5, ancho_cm=10)
        doc = fitz.open(salida)
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        # Esquina transparente de la firma: blanco, no negro ni opaco.
        esquina = pix.pixel(int((2 * 72 / 2.54 + 3) * 2),
                            int((5 * 72 / 2.54 + 3) * 2))
        self.assertEqual(esquina, (255, 255, 255))
        self.assertIn("TEXTO BAJO LA FIRMA", doc[0].get_text())
        doc.close()

    # --- acentos --------------------------------------------------------------------
    def test_reemplazo_con_acentos_y_enie(self):
        src = self.dir / "acentos.pdf"
        doc = fitz.open()
        pagina = doc.new_page(width=612, height=792)
        pagina.insert_text((72, 100), "José", fontsize=16)
        doc.save(src)
        doc.close()
        span = extraer_spans(src, 1)[0]
        salida = self.dir / "acentos-out.pdf"
        rect = (span["rect"][0], span["rect"][1],
                span["rect"][0] + 300, span["rect"][3] + 8)
        resultado = aplicar_edicion(src, salida, [
            {"tipo": "reemplazo", "pagina": 1, "rect_original": span["rect"],
             "rect": rect, "texto": "María José Ñúñez", "tamano": 16,
             "fuente": "helv"},
        ])
        self.assertEqual(resultado["avisos"], [])
        doc = fitz.open(salida)
        self.assertIn("María José Ñúñez", doc[0].get_text())
        doc.close()

    def test_caracteres_fuera_de_latin1_avisan(self):
        src = self.pdf_rotado(0, "plano2.pdf")
        salida = self.dir / "euro.pdf"
        resultado = aplicar_edicion(src, salida, [
            {"tipo": "texto", "pagina": 1, "rect": (72, 300, 540, 340),
             "texto": "Precio: 100 €", "tamano": 16, "fuente": "helv"},
        ])
        self.assertTrue(any("€" in aviso for aviso in resultado["avisos"]))

    # --- organizar > 60 ---------------------------------------------------------------
    def test_organizar_mas_de_60_paginas(self):
        src = self.dir / "muchas.pdf"
        doc = fitz.open()
        for i in range(1, 76):
            pagina = doc.new_page(width=612, height=792)
            pagina.insert_text((72, 100), f"PAGINA-{i:02d}", fontsize=20)
        doc.save(src)
        doc.close()
        # Invertir las primeras 60 (las de las miniaturas) y dejar el resto.
        orden = list(range(60, 0, -1)) + list(range(61, 76))
        salida = self.dir / "muchas-out.pdf"
        organizar_pdf(src, salida, orden)
        doc = fitz.open(salida)
        textos = [p.get_text().strip() for p in doc]
        doc.close()
        self.assertEqual(textos, [f"PAGINA-{i:02d}" for i in orden])
        self.assertEqual(len(set(textos)), 75)


if __name__ == "__main__":
    unittest.main()
