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
    noise = rng.normal(0, 0.85, (height, width)).astype(np.float32)
    noise = cv2.GaussianBlur(noise, (3, 3), 0.6)
    base = np.empty((height, width, 3), dtype=np.float32)
    base[:] = (249, 247, 241)  # BGR: warm, nearly white paper
    base += noise[:, :, None]
    return np.clip(base, 0, 255).astype(np.uint8)


def make_pencil_versions(image: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Use edge-preserving abstraction and pencilSketch for a more drawn result."""
    height, width = image.shape[:2]
    texture = paper_texture(height, width, seed)

    # Flatten photographic detail while preserving larger shapes and silhouettes.
    softened = cv2.bilateralFilter(image, d=9, sigmaColor=52, sigmaSpace=7)
    softened = cv2.bilateralFilter(softened, d=7, sigmaColor=42, sigmaSpace=5)

    # OpenCV's pencil renderer supplies actual stroke-like tonal structure.
    # Conservative parameters avoid the harsh black edges seen in the first tests.
    sketch_gray, sketch_color = cv2.pencilSketch(
        softened, sigma_s=60, sigma_r=0.08, shade_factor=0.035
    )

    # Monochrome: convert sketch values into graphite shading on warm paper.
    gray_soft = cv2.cvtColor(softened, cv2.COLOR_BGR2GRAY)
    broad_tone = cv2.GaussianBlur(gray_soft, (0, 0), 2.2)
    graphite_tone = cv2.addWeighted(sketch_gray, 0.78, broad_tone, 0.22, 0)
    # Restore midtone depth without crushing the darkest pencil marks.
    tone = graphite_tone.astype(np.float32)
    tone = np.clip((tone - 128.0) * 1.12 + 128.0, 0, 255)
    shade = np.clip((255.0 - tone) * 0.76, 0, 142)
    mono = np.clip(texture.astype(np.float32) - shade[:, :, None], 0, 255)
    mono = cv2.GaussianBlur(mono, (3, 3), 0.28).astype(np.uint8)

    # Color: restrained pastel underpainting, blended with the pencil renderer.
    hsv = cv2.cvtColor(softened, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 1] *= 0.38
    hsv[:, :, 2] = np.clip(hsv[:, :, 2] * 0.94 + 16, 0, 255)
    pastel = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    pastel = cv2.addWeighted(pastel, 0.82, texture, 0.18, 0)

    # Lift the sketch slightly before blending so shadow areas retain detail.
    sketch_lifted = np.clip(
        sketch_color.astype(np.float32) * 0.93 + 18, 0, 255
    ).astype(np.uint8)
    # Give the pastel underpainting equal influence so colors remain readable.
    color = cv2.addWeighted(sketch_lifted, 0.52, pastel, 0.48, 0)
    color = cv2.addWeighted(color, 0.99, texture, 0.01, 0)
    return mono, color


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-images", type=int, default=8)
    parser.add_argument("--start-index", type=int, default=0,
                         help="Índice inicial da lista ordenada de imagens válidas (começa em 0).")
    args = parser.parse_args()

    if args.max_images < 1 or args.max_images > 50:
        parser.error("--max-images precisa estar entre 1 e 50.")
    if args.start_index < 0 or args.start_index > 49:
        parser.error("--start-index precisa estar entre 0 e 49.")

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

    selected = valid[args.start_index:args.start_index + args.max_images]
    if not selected:
        raise RuntimeError("Nenhuma imagem disponível a partir do índice inicial informado.")

    for source, image, row in selected:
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
        "aviso": "Prévia v4 experimental; os originais não foram alterados.",
        "estilo": "traços de grafite com meios-tons mais definidos, papel quente e cor pastel equilibrada",
        "metodo": "OpenCV pencilSketch com contraste tonal refinado, suavização bilateral e mistura pastel equilibrada",
        "total_encontrado": len(files), "total_valido": len(valid),
        "indice_inicial": args.start_index, "total_processado": len(generated), "imagens": generated,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Imagens encontradas: {len(files)}")
    print(f"Imagens válidas: {len(valid)}")
    print(f"Índice inicial: {args.start_index}")
    print(f"Imagens processadas nesta amostra: {len(generated)}")
    print(f"Prévia v4 criada em: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        raise
