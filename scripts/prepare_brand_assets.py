"""Genera los assets de marca de Harmonia desde `public/`.

Fuente de verdad:
  public/icono.png  → icono de app, favicon y marca de la UI
  public/banner.png → banner de bienvenida y README

Salidas:
  assets/app.ico, assets/app-icon.png, assets/app.png
  assets/icono.png, assets/icono-tight.png, assets/banner.png
  frontend/src/assets/harmonia-icon.png, harmonia-banner.png
  frontend/public/icono.png
"""
from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SRC_ICON = ROOT / "public" / "icono.png"
SRC_BANNER = ROOT / "public" / "banner.png"


def main() -> int:
    if not SRC_ICON.is_file() or not SRC_BANNER.is_file():
        raise SystemExit("Faltan public/icono.png o public/banner.png")

    src = Image.open(SRC_ICON).convert("RGB")
    gray = src.convert("L")
    bbox = gray.point(lambda p: 255 if p > 20 else 0).getbbox()
    if not bbox:
        raise SystemExit("No se pudo detectar el logo dentro de public/icono.png")

    x0, y0, x1, y1 = bbox
    side = max(x1 - x0, y1 - y0) + 80
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    left, top = cx - side // 2, cy - side // 2
    tight = src.crop((left, top, left + side, top + side))

    assets = ROOT / "assets"
    frontend_assets = ROOT / "frontend" / "src" / "assets"
    frontend_public = ROOT / "frontend" / "public"
    for folder in (assets, frontend_assets, frontend_public):
        folder.mkdir(parents=True, exist_ok=True)

    tight.save(assets / "icono-tight.png")
    tight.resize((512, 512), Image.LANCZOS).save(
        frontend_assets / "harmonia-icon.png"
    )
    tight.resize((512, 512), Image.LANCZOS).save(frontend_public / "icono.png")

    rounded = tight.resize((1024, 1024), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (1024, 1024), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 1023, 1023], radius=220, fill=255)
    rounded.putalpha(mask)
    rounded.save(assets / "app-icon.png")
    rounded.save(
        assets / "app.ico",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    shutil.copy2(assets / "app-icon.png", assets / "app.png")

    shutil.copy2(SRC_BANNER, frontend_assets / "harmonia-banner.png")
    shutil.copy2(SRC_BANNER, assets / "banner.png")
    shutil.copy2(SRC_ICON, assets / "icono.png")

    print(f"Brand assets generados: {bbox}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
