"""Genera el icono propio de PDF Privado: hoja con candado.

Sin assets de terceros: todo se dibuja con Pillow. Produce
assets/icono.png (256x256) y assets/icono.ico (multi-tamaño para
Windows: 16, 24, 32, 48, 64, 128 y 256).

Uso:  python tools/generar_icono.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"

# Paleta de la app: fondo oscuro azulado y acento naranja.
FONDO_ARRIBA = (43, 50, 69, 255)
FONDO_ABAJO = (27, 31, 43, 255)
NARANJA = (232, 89, 12, 255)
NARANJA_CLARO = (247, 120, 45, 255)
HOJA = (250, 250, 248, 255)
HOJA_DOBLEZ = (214, 219, 229, 255)
LINEA = (160, 170, 188, 255)
BLANCO = (255, 255, 255, 255)


def dibujar(tamano: int = 1024) -> Image.Image:
    """Dibuja el icono a `tamano` px (se reduce después con suavizado)."""
    s = tamano / 1024.0

    def p(*coords: float) -> list[float]:
        return [c * s for c in coords]

    img = Image.new("RGBA", (tamano, tamano), (0, 0, 0, 0))

    # Fondo: cuadrado redondeado con degradado vertical.
    fondo = Image.new("RGBA", (tamano, tamano), (0, 0, 0, 0))
    pixeles = fondo.load()
    for y in range(tamano):
        t = y / max(tamano - 1, 1)
        color = tuple(
            round(FONDO_ARRIBA[i] + (FONDO_ABAJO[i] - FONDO_ARRIBA[i]) * t)
            for i in range(3)
        ) + (255,)
        for x in range(tamano):
            pixeles[x, y] = color
    mascara = Image.new("L", (tamano, tamano), 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        p(24, 24, 1000, 1000), radius=200 * s, fill=255
    )
    img.paste(fondo, (0, 0), mascara)

    d = ImageDraw.Draw(img)

    # Hoja blanca con esquina doblada (arriba a la derecha).
    hoja = [(300, 150), (600, 150), (724, 274), (724, 874), (300, 874)]
    d.polygon([tuple(p(x, y)) for x, y in hoja], fill=HOJA)
    d.polygon([tuple(p(x, y)) for x, y in [(600, 150), (600, 274), (724, 274)]],
              fill=HOJA_DOBLEZ)

    # Renglones de texto simulados.
    for i, ancho in enumerate((300, 340, 260, 340, 200)):
        y = 380 + i * 92
        d.rounded_rectangle(p(372, y, 372 + ancho, y + 34), radius=17 * s,
                            fill=LINEA)

    # Candado: círculo naranja abajo a la derecha, encima de la hoja.
    cx, cy, r = 700, 730, 196
    d.ellipse(p(cx - r, cy - r, cx + r, cy + r), fill=NARANJA)
    d.ellipse(p(cx - r, cy - r, cx + r, cy + r), outline=NARANJA_CLARO,
              width=max(2, round(10 * s)))

    # Arco del candado.
    d.arc(p(cx - 82, cy - 150, cx + 82, cy + 14), start=180, end=360,
          fill=BLANCO, width=max(2, round(44 * s)))
    # Cuerpo del candado.
    d.rounded_rectangle(p(cx - 108, cy - 58, cx + 108, cy + 122),
                        radius=34 * s, fill=BLANCO)
    # Ojo de la cerradura.
    d.ellipse(p(cx - 30, cy - 6, cx + 30, cy + 54), fill=NARANJA)
    d.rounded_rectangle(p(cx - 14, cy + 34, cx + 14, cy + 92),
                        radius=14 * s, fill=NARANJA)
    return img


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    grande = dibujar(1024)
    png = grande.resize((256, 256), Image.LANCZOS)
    png.save(ASSETS / "icono.png")
    grande.save(
        ASSETS / "icono.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
               (128, 128), (256, 256)],
    )
    print(f"Icono generado en {ASSETS}")


if __name__ == "__main__":
    main()
