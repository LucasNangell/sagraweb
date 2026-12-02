"""Gera os ícones PNG do PWA /arquivo (requer Pillow só na máquina de desenvolvimento).

Rodar: python arquivo/tools/gerar_icones.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "web" / "icons"
BG = (20, 69, 122)        # #14457a
FG = (255, 255, 255)
ACCENT = (125, 211, 252)  # #7dd3fc
BASE = 1024


def draw_symbol(draw: ImageDraw.ImageDraw, scale: float, cx: float, cy: float) -> None:
    """Seta para cima saindo de uma bandeja; ``scale`` = fração do lado ocupada."""
    s = BASE * scale

    def p(x, y):
        return (cx + x * s, cy + y * s)

    stroke = s * 0.085
    # Bandeja (U aberto)
    tray = [p(-0.40, 0.08), p(-0.40, 0.36), p(0.40, 0.36), p(0.40, 0.08)]
    draw.line(tray, fill=FG, width=int(stroke), joint="curve")
    for pt in (tray[0], tray[-1], tray[1], tray[2]):
        r = stroke / 2
        draw.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill=FG)
    # Haste da seta
    draw.rounded_rectangle([*p(-0.06, -0.20), *p(0.06, 0.20)], radius=int(stroke / 2), fill=ACCENT)
    # Ponta da seta
    draw.polygon([p(0.0, -0.44), p(-0.24, -0.16), p(0.24, -0.16)], fill=ACCENT)


def make(size: int, scale: float, name: str) -> None:
    img = Image.new("RGB", (BASE, BASE), BG)
    draw_symbol(ImageDraw.Draw(img), scale, BASE / 2, BASE / 2)
    img.resize((size, size), Image.LANCZOS).save(OUT / name, optimize=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    make(192, 0.62, "icon-192.png")
    make(512, 0.62, "icon-512.png")
    make(512, 0.46, "icon-maskable-512.png")   # conteúdo dentro da zona segura (80%)
    make(180, 0.58, "apple-touch-icon.png")
    print("Ícones gerados em", OUT)


if __name__ == "__main__":
    main()
