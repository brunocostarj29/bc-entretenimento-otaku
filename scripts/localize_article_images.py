#!/usr/bin/env python3
"""Download WordPress-hosted inline article images into the static site's assets."""
from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ARTICLES = ROOT / "public" / "artigos"
PUBLIC = ROOT / "public"
WP_HOSTS = {"bcentretenimentootakubr.wordpress.com"}
MAX_BYTES = 25 * 1024 * 1024
USER_AGENT = "BC-Entretenimento-Otaku-Image-Sync/1.0"


def safe_filename(value: str) -> str:
    value = Path(urllib.parse.unquote(value)).name
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")
    return value or "imagem"


def download_image(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=35) as response:
        content_type = response.headers.get_content_type()
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise RuntimeError(f"Imagem excede o limite de 25 MB: {url}")
    if content_type not in {"image/webp", "image/png", "image/jpeg", "image/gif"}:
        raise RuntimeError(f"Tipo de imagem não permitido ({content_type}): {url}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_bytes(payload)
    try:
        with Image.open(temporary) as image:
            image.verify()
    except Exception:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(f"Arquivo de imagem inválido: {url}")
    temporary.replace(destination)


def localize_page(page: Path) -> int:
    slug = page.parent.name
    soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    changed = 0
    for image in soup.select(".article-content img, section.related img"):
        source = image.get("src")
        if not isinstance(source, str):
            continue
        parsed = urllib.parse.urlsplit(source)
        host = (parsed.hostname or "").lower()
        own_site_hosts = {"bcentretenimentootaku.com.br", "www.bcentretenimentootaku.com.br"}
        is_wordpress_media = (
            (slug == "hajime-no-ippo" and host in {"criticalhits.com.br", "www.criticalhits.com.br", "static.wikia.nocookie.net"})
            or host in WP_HOSTS
            or (
                host in own_site_hosts and parsed.path.startswith("/wp-content/uploads/")
            )
        )
        if parsed.scheme not in {"http", "https"} or not is_wordpress_media:
            # Local assets already on the site's own domain become relative paths.
            if host in own_site_hosts:
                local_path = urllib.parse.unquote(parsed.path)
                if local_path.startswith("/assets/") and (PUBLIC / local_path.lstrip("/")).is_file():
                    image["src"] = local_path
                    changed += 1
            continue

        filename = safe_filename(parsed.path)
        destination = PUBLIC / "assets" / "images" / "editorial" / f"{slug}-wp-{filename}"
        local_path = "/" + destination.relative_to(PUBLIC).as_posix()
        if not destination.is_file() or destination.stat().st_size == 0:
            # Pages does not serve WordPress uploads from the custom domain.
            # Restore the original WordPress.com media host before downloading.
            download_source = source
            if host in own_site_hosts and parsed.path.startswith("/wp-content/uploads/"):
                download_source = urllib.parse.urlunsplit((
                    "https",
                    "bcentretenimentootakubr.wordpress.com",
                    parsed.path,
                    parsed.query,
                    "",
                ))
            download_image(download_source, destination)

        image["src"] = local_path
        for attribute in ("srcset", "data-src", "data-orig-file", "data-large-file"):
            image.attrs.pop(attribute, None)
        changed += 1

    if changed:
        page.write_text(str(soup), encoding="utf-8")
    return changed


def main() -> None:
    total = 0
    for page in sorted(ARTICLES.glob("*/index.html")):
        count = localize_page(page)
        if count:
            print(f"{page.parent.name}: {count} imagem(ns) localizadas")
            total += count
    print(f"Total de imagens verificadas/localizadas: {total}")


if __name__ == "__main__":
    main()
