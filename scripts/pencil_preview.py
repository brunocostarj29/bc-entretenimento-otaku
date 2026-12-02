#!/usr/bin/env python3
"""Generate a non-destructive, paper-toned pencil preview from source images."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

import cv2
import numpy as np

SUPPORTED = {".webp", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
MAX_PIXELS = 40_000_000


def safe_extract(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            member = PurePosixPath(name)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError(f"Caminho inseguro dentro do ZIP: {info.filename}")
            target = (destination / Path(*member.parts)).resolve()
            if root not in target.parents and target != root:
                raise ValueError(f"Destino fora da pasta de extração: {info.filename}")
        zf.extractall(destination)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def paper_texture(height: int, width: int, seed: int) -> np.ndarray:
    """Very subtle warm paper grain; deterministic per source image."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 1.25, (height, width)).astype(np.float32)
    noise = cv2.GaussianBlur(noise, (3, 3), 0.6)
    base = np.empty((height, width, 3), dtype=np.float32)
    base[:] = (247, 245, 238)  # BGR: warm, nearly white paper
    base += noise[:, :, None]
    return np.clip(base, 0, 255).astype(np.uint8)


def make_pencil_versions(image: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Create softer graphite lines and a restrained pastel-pencil color version."""
    height, width = image.shape[:2]
    texture = paper_texture(height, width, seed)

    # Smooth photographic noise before extracting tonal structure.
    softened = cv2.bilateralFilter(image, d=7, sigmaColor=38, sigmaSpace=5)
    gray = cv2.cvtColor(softened, cv2.COLOR_BGR2GRAY)

    # Classic graphite dodge: less aggressive than OpenCV's pencilSketch output.
    inverted = 255 - gray
    blur = cv2.GaussianBlur(inverted, (0, 0), sigmaX=15, sigmaY=15)
    dodge = cv2.divide(gray, 255 - blur, scale=255)
    dodge = cv2.normalize(dodge, None, 8, 255, cv2.NORM_MINMAX)

    # Fine contours are added gently, avoiding the harsh, broken outlines
    # produced by a high-contrast edge filter.
    edges = cv2.Canny(gray, 55, 125)
    edges = cv2.GaussianBlur(edges, (3, 3), 0.7)
    graphite = np.clip(dodge.astype(np.float32) - edges.astype(np.float32) * 0.20, 0, 255)
    graphite = cv2.GaussianBlur(graphite, (3, 3), 0.45)

    # Monochrome graphite on warm paper, with restrained tonal shading.
    shade = np.clip((255.0 - graphite) * 0.72, 0, 105)
    mono = texture.astype(np.float32) - shade[:, :, None]
    mono = np.clip(mono, 0, 255).astype(np.uint8)

    # Soft pastel underpainting, then graphite lines multiplied over it.
    hsv = cv2.cvtColor(softened, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 1] *= 0.38
    hsv[:, :, 2] = np.clip(hsv[:, :, 2] * 0.82 + 38, 0, 255)
    pastel = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    pastel = cv2.addWeighted(pastel, 0.78, texture, 0.22, 0)
    line_factor = np.clip(graphite / 255.0, 0.48, 1.0)[:, :, None]
    color = np.clip(pastel.astype(np.float32) * line_factor, 0, 255).astype(np.uint8)

    # Reintroduce a trace of the paper grain without visible digital speckling.
    color = cv2.addWeighted(color, 0.97, texture, 0.03, 0)
    return mono, color


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-images", type=int, default=8)
    args = parser.parse_args()

    if args.max_images < 1 or args.max_images > 50:
        parser.error("--max-images precisa estar entre 1 e 50.")

    extracted = args.work / "extracted"
    safe_extract(args.zip, extracted)
    files = sorted(p for p in extracted.rglob("*")
                   if p.is_file() and p.suffix.lower() in SUPPORTED)
    if not files:
        raise RuntimeError("Nenhuma imagem compatível foi encontrada no ZIP.")

    inventory, valid = [], []
    for path in files:
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            inventory.append({"arquivo": path.relative_to(extracted).as_posix(),
                              "status": "não foi possível ler"})
            continue
        height, width = image.shape[:2]
        row = {"arquivo": path.relative_to(extracted).as_posix(),
               "largura": width, "altura": height, "sha256": digest(path),
               "status": "inventariada"}
        if width * height > MAX_PIXELS:
            row["status"] = "ignorada: dimensão acima do limite de segurança"
        else:
            valid.append((path, image, row))
        inventory.append(row)

    if not valid:
        raise RuntimeError("Nenhuma imagem válida e dentro do limite de segurança.")

    args.output.mkdir(parents=True, exist_ok=True)
    mono_dir, color_dir = args.output / "lapis-monocromatico", args.output / "lapis-colorido"
    mono_dir.mkdir(parents=True, exist_ok=True)
    color_dir.mkdir(parents=True, exist_ok=True)
    generated = []

    for source, image, row in valid[:args.max_images]:
        mono, color = make_pencil_versions(image, int(row["sha256"][:8], 16))
        relative = source.relative_to(extracted)
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", relative.stem).strip("-")
        prefix = re.sub(r"[^A-Za-z0-9_-]+", "-", str(relative.parent)).strip("-")
        stem = f"{prefix}-{safe_stem}" if prefix and prefix != "." else safe_stem
        mono_path, color_path = mono_dir / f"{stem}-mono.webp", color_dir / f"{stem}-color.webp"
        if not cv2.imwrite(str(mono_path), mono, [cv2.IMWRITE_WEBP_QUALITY, 92]):
            raise RuntimeError(f"Falha ao gravar {mono_path}")
        if not cv2.imwrite(str(color_path), color, [cv2.IMWRITE_WEBP_QUALITY, 92]):
            raise RuntimeError(f"Falha ao gravar {color_path}")
        generated.append({
            "origem": row["arquivo"],
            "dimensoes": f'{row["largura"]}x{row["altura"]}',
            "monocromatico": mono_path.relative_to(args.output).as_posix(),
            "colorido": color_path.relative_to(args.output).as_posix(),
        })
        row["status"] = "processada na amostra"

    (args.output / "inventario.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "manifesto-preview.json").write_text(json.dumps({
        "aviso": "Prévia v2 experimental; os originais não foram alterados.",
        "estilo": "grafite suave, papel quente e cor pastel discreta",
        "total_encontrado": len(files), "total_valido": len(valid),
        "total_processado": len(generated), "imagens": generated,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Imagens encontradas: {len(files)}")
    print(f"Imagens válidas: {len(valid)}")
    print(f"Imagens processadas nesta amostra: {len(generated)}")
    print(f"Prévia v2 criada em: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        raise
