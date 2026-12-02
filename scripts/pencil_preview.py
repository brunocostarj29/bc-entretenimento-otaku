#!/usr/bin/env python3
"""Create a non-destructive pencil-sketch preview from a ZIP of source images."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

import cv2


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

    files = sorted(
        p for p in extracted.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED
    )
    if not files:
        raise RuntimeError("Nenhuma imagem compatível foi encontrada no ZIP.")

    inventory = []
    valid = []
    for path in files:
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            inventory.append({"arquivo": path.relative_to(extracted).as_posix(),
                              "status": "não foi possível ler"})
            continue
        height, width = image.shape[:2]
        row = {
            "arquivo": path.relative_to(extracted).as_posix(),
            "largura": width,
            "altura": height,
            "sha256": digest(path),
            "status": "inventariada",
        }
        if width * height > MAX_PIXELS:
            row["status"] = "ignorada: dimensão acima do limite de segurança"
        else:
            valid.append((path, image, row))
        inventory.append(row)

    if not valid:
        raise RuntimeError("Nenhuma imagem válida e dentro do limite de segurança.")

    selected = valid[:args.max_images]
    args.output.mkdir(parents=True, exist_ok=True)
    mono_dir = args.output / "lapis-monocromatico"
    color_dir = args.output / "lapis-colorido"
    mono_dir.mkdir(parents=True, exist_ok=True)
    color_dir.mkdir(parents=True, exist_ok=True)

    generated = []
    for source, image, row in selected:
        gray, color = cv2.pencilSketch(
            image, sigma_s=60, sigma_r=0.07, shade_factor=0.06
        )
        relative = source.relative_to(extracted)
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", relative.stem).strip("-")
        # Flatten subfolders but retain a short source-relative prefix to avoid collisions.
        prefix = re.sub(r"[^A-Za-z0-9_-]+", "-", str(relative.parent)).strip("-")
        stem = f"{prefix}-{safe_stem}" if prefix and prefix != "." else safe_stem
        mono_path = mono_dir / f"{stem}-mono.webp"
        color_path = color_dir / f"{stem}-color.webp"
        if not cv2.imwrite(str(mono_path), gray, [cv2.IMWRITE_WEBP_QUALITY, 90]):
            raise RuntimeError(f"Falha ao gravar {mono_path}")
        if not cv2.imwrite(str(color_path), color, [cv2.IMWRITE_WEBP_QUALITY, 90]):
            raise RuntimeError(f"Falha ao gravar {color_path}")
        generated.append({
            "origem": row["arquivo"],
            "dimensoes": f'{row["largura"]}x{row["altura"]}',
            "monocromatico": mono_path.relative_to(args.output).as_posix(),
            "colorido": color_path.relative_to(args.output).as_posix(),
        })
        row["status"] = "processada na amostra"

    (args.output / "inventario.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.output / "manifesto-preview.json").write_text(
        json.dumps({
            "aviso": "Prévia experimental; os originais não foram alterados.",
            "total_encontrado": len(files),
            "total_valido": len(valid),
            "total_processado": len(generated),
            "imagens": generated,
        }, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Imagens encontradas: {len(files)}")
    print(f"Imagens válidas: {len(valid)}")
    print(f"Imagens processadas nesta amostra: {len(generated)}")
    print(f"Prévia criada em: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        raise
