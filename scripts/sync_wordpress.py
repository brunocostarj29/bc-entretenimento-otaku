#!/usr/bin/env python3

"""Import new public WordPress.com posts into the BC static site."""

from __future__ import annotations

import html
import io
import json
import math
import os
import re
import struct
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image, ImageOps, PngImagePlugin


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
SITE_URL = "https://bcentretenimentootaku.com.br"
GTM_ID = "GTM-MLBW5F4N"

GTM_HEAD = f"""<script>
(function(w,d,s,l,i){{w[l]=w[l]||[];w[l].push({{'gtm.start':
new Date().getTime(),event:'gtm.js'}});var f=d.getElementsByTagName(s)[0],
j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src=
'https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);
}})(window,document,'script','dataLayer','{GTM_ID}');
</script>"""

GTM_BODY = f'<noscript><iframe src="https://www.googletagmanager.com/ns.html?id={GTM_ID}" height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>'

ADSENSE_HEAD = """<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-7292980990333683"
     crossorigin="anonymous"></script>"""


WP_API = os.environ.get(
    "WP_API_URL",
    "https://public-api.wordpress.com/wp/v2/sites/bcentretenimentootakubr.wordpress.com/posts",
)

# Only import posts published after this integration's starting point.
SYNC_AFTER = datetime(2026, 11, 29, tzinfo=timezone.utc)

PER_PAGE = 100
CARDS_PER_PAGE = 8
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def get_json(url: str) -> object:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "BC-Entretenimento-Otaku-Site-Sync/1.0"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_posts() -> list[dict]:
    posts: list[dict] = []
    page = 1

    while True:
        query = urllib.parse.urlencode(
            {"per_page": PER_PAGE, "page": page, "_embed": 1}
        )
        separator = "&" if "?" in WP_API else "?"
        batch = get_json(f"{WP_API}{separator}{query}")

        if not isinstance(batch, list):
            raise RuntimeError(
                "A API do WordPress não retornou uma lista de artigos."
            )

        posts.extend(
            item for item in batch if isinstance(item, dict)
        )

        if len(batch) < PER_PAGE:
            break

        page += 1

    return posts


def rendered_text(value: str) -> str:
    return BeautifulSoup(
        value or "", "html.parser"
    ).get_text(" ", strip=True).replace("\u00a0", " ")


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(timezone.utc)

    except ValueError:
        return None


def date_display(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%d/%m/%Y")


def reading_minutes(content: str) -> int:
    words = len(rendered_text(content).split())
    return max(1, math.ceil(words / 200))


def wp_terms(post: dict) -> list[str]:
    embedded = post.get("_embedded", {})
    groups = (
        embedded.get("wp:term", [])
        if isinstance(embedded, dict)
        else []
    )

    result: list[str] = []

    for group in groups:
        if not isinstance(group, list):
            continue

        for term in group:
            name = term.get("name") if isinstance(term, dict) else None

            if name and name not in result:
                result.append(str(name))

    return result[:12] or ["Anime"]


def wp_image(post: dict) -> str:
    embedded = post.get("_embedded", {})
    media = (
        embedded.get("wp:featuredmedia", [])
        if isinstance(embedded, dict)
        else []
    )

    if media and isinstance(media[0], dict):
        source = media[0].get("source_url")
        if source:
            return str(source)

    content = post.get("content", {}).get("rendered", "")
    image = BeautifulSoup(content, "html.parser").find("img")

    return (
        str(image.get("src"))
        if image and image.get("src")
        else "/assets/images/placeholder.svg"
    )


ORIGINAL_COVER_SLUGS = {
    "magic-knight-rayearth",
    "vinland-saga-analise-anime-thorfinn",
    "nanatsu-no-taizai",
    "frieren-beyond-journeys-end-anime",
    "chainsaw-man",
    "one-punch-man",
    "kimetsu-no-yaiba",
    "shingeki-no-kyojin-guia-completo",
    "hunter-x-hunter",
    "kaiju-no-8-anime",
    "solo-leveling-guia-completo",
    "wind-breaker",
    "jujutsu-kaisen",
    "ikkitousen-battle-vixens",
    "ergo-proxy-anime",
    "mahou-shoujo-madoka-magica",
    "blue-lock-anime",
    "tojima-tanzaburo-wa-kamen-raida-ni-naritai",
    "dekin-no-mogura",
    "mato-seihei-no-slave",
    "bastard-ankoku-no-hakaishin",
    "the-eminence-in-shadow",
    "bungo-stray-dogs",
    "jojos-stardust-crusaders",
    "yomi-no-tsugai",
    "code-geass",
    "hajime-no-ippo",
}

COVER_SIZE = (300, 195)


def normalize_cover(payload: bytes, slug: str) -> bytes:
    """Normalize covers to 300x195 while preserving the full source artwork."""
    try:
        with Image.open(io.BytesIO(payload)) as original:
            original.load()
            image = original.convert("RGBA")
            canvas = Image.new("RGBA", COVER_SIZE, (0, 0, 0, 0))

            image.thumbnail(COVER_SIZE, Image.Resampling.LANCZOS)
            x = (COVER_SIZE[0] - image.width) // 2
            y = (COVER_SIZE[1] - image.height) // 2
            canvas.alpha_composite(image, (x, y))

            output = io.BytesIO()
            pnginfo = PngImagePlugin.PngInfo()
            if slug == "code-geass":
                pnginfo.add_text("cover_source", "wordpress-featured-media-v1")
            canvas.save(output, format="PNG", optimize=True, pnginfo=pnginfo)
            print(f"Capa padronizada: {slug} ({COVER_SIZE[0]}x{COVER_SIZE[1]})")
            return output.getvalue()
    except Exception as exc:
        raise RuntimeError(f"Não foi possível normalizar a capa de {slug}: {exc}") from exc



AD_SENSITIVE_ARTICLE_SLUGS = {
    "ikkitousen-battle-vixens",
    "mato-seihei-no-slave",
    "bastard-ankoku-no-hakaishin",
}


def cover_asset_path(slug: str) -> str:
    """Return only a locally stored copy of a WordPress cover; never editorial substitute art."""
    filename = f"{slug}.png"
    png = PUBLIC / "assets/images/covers" / filename
    if png.is_file() and png.stat().st_size > 4096:
        return "/" + png.relative_to(PUBLIC).as_posix()
    return "/assets/images/placeholder.svg"


def download_featured_cover(post: dict, slug: str) -> str:
    """Always refresh the article cover from its original WordPress media URL."""
    embedded = post.get("_embedded", {})
    media = embedded.get("wp:featuredmedia", []) if isinstance(embedded, dict) else []
    source = media[0].get("source_url") if media and isinstance(media[0], dict) else None

    if not source:
        content_html = post.get("content", {}).get("rendered", "")
        image = BeautifulSoup(content_html, "html.parser").find("img", src=True)
        source = image.get("src") if image else None

    if not source:
        print(f"WordPress sem imagem destacada ou imagem interna para {slug}; usando placeholder neutro.")
        return "/assets/images/placeholder.svg"

    parsed = urllib.parse.urlsplit(str(source))
    host = (parsed.hostname or "").lower()
    is_wordpress_media = (
        parsed.scheme == "https"
        and (
            host == "bcentretenimentootakubr.wordpress.com"
            or host.endswith(".wordpress.com")
            or host == "wp.com"
            or host.endswith(".wp.com")
        )
    )
    if not is_wordpress_media:
        raise RuntimeError(f"Origem de imagem não reconhecida como WordPress para {slug}: {source}")

    request = urllib.request.Request(
        str(source),
        headers={"User-Agent": "BC-Entretenimento-Otaku-Cover-Sync/1.0"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        payload = response.read(8 * 1024 * 1024 + 1)

    if len(payload) > 8 * 1024 * 1024:
        raise RuntimeError(f"Arquivo de capa muito grande para {slug}.")

    normalized = normalize_cover(payload, slug)
    destination = PUBLIC / "assets/images/covers" / f"{slug}.png"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(normalized)
    print(f"Capa WordPress atualizada: {slug} <- {host}")
    return "/" + destination.relative_to(PUBLIC).as_posix()


def normalize_content(content: str, slug: str = "") -> str:
    content = re.sub(
        r"<!--\s*/?wp:.*?-->",
        "",
        content or "",
        flags=re.DOTALL,
    )

    content = content.replace(
        "https://bcentretenimentootakubr.wordpress.com",
        SITE_URL,
    )

    # Keep this site's own static assets as root-relative paths.
    content = re.sub(
        r"https://bcentretenimentootaku\.com\.br(?=/assets/)",
        "",
        content,
    )

    # Redirect legacy dated WordPress article links to the current archive paths.
    legacy_slugs = {
        "jojos-bizarre-adventure-stardust-crusaders-o-arco-que-transformou-a-franquia-em-um-fenomeno-mundial": "jojos-stardust-crusaders",
        "jojos-stardust-crusaders": "jojos-stardust-crusaders",
        "yomi-no-tsugai": "yomi-no-tsugai",
        "yomi-no-tsugai-a-fantasia-de-hiromu-arakawa-em-anime": "yomi-no-tsugai",
        "bastard-ankoku-no-hakaishin-conheca-o-anime-que-une-magia-acao-e-heavy-metal": "bastard-ankoku-no-hakaishin",
        "bastard-ankoku-no-hakaishin": "bastard-ankoku-no-hakaishin",
        "bungo-stray-dogs-quando-literatura-e-acao-se-encontram-em-um-dos-animes-mais-criativos-da-atualidade": "bungo-stray-dogs",
        "bungo-stray-dogs": "bungo-stray-dogs",
        "mato-seihei-no-slave-enredo-personagens-e-tudo-sobre-o-anime": "mato-seihei-no-slave",
        "mato-seihei-no-slave": "mato-seihei-no-slave",
        "the-eminence-in-shadow-conheca-o-anime-que-reinventa-o-conceito-de-poder-nas-sombras": "the-eminence-in-shadow",
        "the-eminence-in-shadow": "the-eminence-in-shadow",
        "dekin-no-mogura-the-earthbound-mole": "dekin-no-mogura",
        "dekin-no-mogura": "dekin-no-mogura",
        "tojima-tanzaburo-wa-kamen-raida-ni-naritai": "tojima-tanzaburo-wa-kamen-raida-ni-naritai",
        "blue-lock-anime": "blue-lock-anime",
        "blue-lock-conheca-o-anime-de-futebol-que-conquistou-fas": "blue-lock-anime",
        "mahou-shoujo-madoka-magica-por-que-o-anime-revolucionou-o-genero-magico": "mahou-shoujo-madoka-magica",
        "mahou-shoujo-madoka-magica": "mahou-shoujo-madoka-magica",
        "ergo-proxy-anime": "ergo-proxy-anime",
        "ergo-proxy-conheca-o-anime-cyberpunk-que-mistura-ficcao-cientifica-misterio-e-filosofia": "ergo-proxy-anime",
        "ikkitousen-battle-vixens": "ikkitousen-battle-vixens",
        "ikkitousen": "ikkitousen-battle-vixens",
        "jujutsu-kaisen": "jujutsu-kaisen",
        "wind-breaker-anime": "wind-breaker",
        "wind-breaker": "wind-breaker",
        "kaiju-no-8-anime": "kaiju-no-8-anime",
        "hunter-x-hunter": "hunter-x-hunter",
        "kimetsu-no-yaiba": "kimetsu-no-yaiba",
        "one-punch-man": "one-punch-man",
        "chainsaw-man": "chainsaw-man",
        "frieren-beyond-journeys-end-anime": "frieren-beyond-journeys-end-anime",
        "nanatsu-no-taizai": "nanatsu-no-taizai",
        "solo-leveling-guia-completo": "solo-leveling-guia-completo",
        "shingeki-no-kyojin-guia-completo": "shingeki-no-kyojin-guia-completo",
        "vinland-saga-analise-anime-thorfinn": "vinland-saga-analise-anime-thorfinn",
        "magic-knight-rayearth": "magic-knight-rayearth",
    }

    soup = BeautifulSoup(content, "html.parser")

    # Preserve the related-article links in Hajime no Ippo even when the
    # WordPress API returns those list items as plain text.
    related_article_links = {
        "Tōjima Tanzaburō: o anime de Kamen Rider que inspira fãs":
            "/artigos/tojima-tanzaburo-wa-kamen-raida-ni-naritai/",
        "Wind Breaker: Um Anime Sobre Lutas, Amizade e Pertencimento":
            "/artigos/wind-breaker/",
        "Kaiju Nº 8: a redenção de Kafka Hibino em um mundo de monstros gigantes":
            "/artigos/kaiju-no-8-anime/",
    }
    normalized_related_links = {
        " ".join(key.replace("\xa0", " ").split()).casefold(): value
        for key, value in related_article_links.items()
    }
    for item in soup.find_all("li"):
        if item.find("a"):
            continue
        label = " ".join(item.get_text(" ", strip=True).replace("\xa0", " ").split())
        normalized_label = " ".join(label.split()).casefold()
        target = normalized_related_links.get(normalized_label)
        if target:
            item.clear()
            link = soup.new_tag("a", href=target)
            link.string = label
            item.append(link)
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href", ""))
        parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").lower()

        # Remove links to fan-maintained wikis, machine-translated proxies,
        # and unofficial streaming sites while preserving their visible text.
        if (
            host.endswith("fandom.com")
            or "translate.goog" in host
            or host.endswith("animeflix.com.br")
            or host.endswith("animesdigital.org")
        ):
            anchor.unwrap()
            continue

        if host in {"bcentretenimentootaku.com.br", "www.bcentretenimentootaku.com.br"}:
            if parsed.path == "/explore-os-artigos/":
                anchor["href"] = "/explorar/"
                continue

            if parsed.path.startswith("/tag/"):
                tag = urllib.parse.unquote(
                    parsed.path.removeprefix("/tag/").strip("/")
                )
                if tag:
                    anchor["href"] = (
                        "/artigos/?tag=" + urllib.parse.quote(tag)
                    )
                continue

            if parsed.path.startswith("/category/"):
                anchor["href"] = "/artigos/"
                continue

            match = re.match(r"^/2026/\d{2}/\d{2}/([^/]+)/?$", parsed.path)
            if match:
                target = legacy_slugs.get(match.group(1))
                if target:
                    anchor["href"] = f"/artigos/{target}/"

    # Hajime no Ippo retains the same inline image sources as WordPress.
    if slug != "hajime-no-ippo":
        # Keep article images only when their source is WordPress media.
        for image in list(soup.find_all("img")):
            source = str(image.get("src", "")).strip()
            parsed_image = urllib.parse.urlsplit(source)
            image_host = (parsed_image.hostname or "").lower()
            wordpress_image = (
                image_host == "bcentretenimentootakubr.wordpress.com"
                or image_host.endswith(".wordpress.com")
                or image_host == "wp.com"
                or image_host.endswith(".wp.com")
                or (
                    image_host in {"bcentretenimentootaku.com.br", "www.bcentretenimentootaku.com.br"}
                    and parsed_image.path.startswith("/wp-content/uploads/")
                )
                or (not image_host and parsed_image.path.startswith("/wp-content/uploads/"))
            )
            if not wordpress_image:
                figure = image.find_parent("figure")
                if figure:
                    figure.decompose()
                else:
                    image.decompose()
            elif not image_host and parsed_image.path.startswith("/wp-content/uploads/"):
                image["src"] = "https://bcentretenimentootakubr.wordpress.com" + parsed_image.path
    
    
    # Remove references that point visitors to unofficial streaming catalogs.
    for paragraph in soup.find_all(["p", "li"]):
        if re.search(
            r"\banimes\s*digital\b|\banimeflix\b",
            paragraph.get_text(" ", strip=True),
            flags=re.IGNORECASE,
        ):
            paragraph.decompose()

    # Remove empty WordPress paragraphs left behind by the editor.
    for paragraph in soup.find_all("p"):
        if not paragraph.get_text(strip=True) and not paragraph.find(["img", "video", "iframe"]):
            paragraph.decompose()

    return soup.decode_contents().strip()


def apply_ad_sense_editorial_review(content: str, slug: str) -> str:
    """Keep anime criticism factual while removing sexualized promotional wording and duplicate art."""
    if slug not in AD_SENSITIVE_ARTICLE_SLUGS:
        return content

    soup = BeautifulSoup(content or "", "html.parser")

    def replace_text(element, value: str) -> None:
        element.clear()
        element.append(value)

    for element in soup.find_all(["p", "li", "h2", "h3"]):
        text = element.get_text(" ", strip=True)
        lowered = text.casefold()

        if slug == "ikkitousen-battle-vixens":
            if "fanservice" in lowered and "vale a pena?" in lowered:
                replace_text(
                    element,
                    "Vale a pena? Anime de luta que aposta em torneios, artes marciais e personagens inspiradas em figuras históricas. A premissa extravagante dá identidade ao espetáculo; o tom visual da adaptação pode não agradar a todos os espectadores. Em resumo, vale começar se os pontos fortes da obra combinam com você. Experimente os primeiros episódios para avaliar se o tom funciona.",
                )
            elif element.name == "li" and ("fanservice" in lowered or "ecchi" in lowered):
                replace_text(element, "Ação, humor e referências históricas.")
            elif "fanservice" in lowered and "franquia possui uma proposta" in lowered:
                replace_text(
                    element,
                    "A franquia possui uma proposta bastante específica e um tom visual próprio, que pode não agradar a todos os espectadores.",
                )
            elif "ecchi" in lowered or "fanservice" in lowered:
                replace_text(
                    element,
                    "As temporadas de televisão foram lançadas entre 2003 e 2010, enquanto os OVAs posteriores expandiram a franquia.",
                )

        elif slug == "mato-seihei-no-slave":
            if "fanservice" in lowered and "vale a pena?" in lowered:
                replace_text(
                    element,
                    "Vale a pena? Fantasia de ação com batalhas de esquadrão e poderes sobrenaturais. A estrutura de equipe oferece espaço para diferentes lutadoras; o humor visual e o tom irreverente podem não agradar a todos. Em resumo, vale começar se os pontos fortes da obra combinam com você. Experimente os primeiros episódios para avaliar se o tom funciona.",
                )
            elif element.name == "h2" and "fanservice" in lowered:
                replace_text(element, "O tom visual e o humor da série")
            elif element.name == "h3" and lowered == "fanservice":
                replace_text(element, "Humor e identidade visual")
            elif "elementos ecchi" in lowered and "mistura" in lowered:
                replace_text(
                    element,
                    "Com uma mistura de ação, fantasia, aventura e comédia, Mato Seihei no Slave apresenta uma história protagonizada por Yuuki Wakura, um jovem que acaba envolvido em uma organização militar formada principalmente por mulheres com habilidades especiais.",
                )
            elif "é impossível falar" in lowered and "fanservice" in lowered:
                replace_text(
                    element,
                    "A adaptação também utiliza humor visual e escolhas de enquadramento que fazem parte de seu tom irreverente.",
                )
            elif "a série utiliza elementos ecchi" in lowered:
                replace_text(
                    element,
                    "Esses recursos aparecem em situações de comédia e na dinâmica entre Yuuki e as integrantes da unidade, enquanto a trama também desenvolve os conflitos em Mato e o sistema de poderes.",
                )
            elif "para quem gosta de obras com bastante fanservice" in lowered:
                replace_text(
                    element,
                    "Para quem gosta de fantasia de ação, personagens com habilidades distintas e batalhas sobrenaturais, esse pode ser um dos principais atrativos da série.",
                )
            elif "quantidade significativa de conteúdo ecchi" in lowered:
                replace_text(
                    element,
                    "O tom visual e o humor da adaptação são elementos que dividem opiniões. A série também desenvolve conflitos e mistérios próprios.",
                )
            elif "se você gosta de" in lowered and "fanservice" in lowered:
                replace_text(
                    element,
                    "Se você gosta de animes de ação, fantasia sobrenatural, poderes especiais, personagens femininas fortes e batalhas estratégicas, Mato Seihei no Slave pode ser uma boa escolha.",
                )
            elif "mistura ação e entretenimento com elementos ecchi" in lowered:
                replace_text(
                    element,
                    "Mato Seihei no Slave não tenta ser apenas mais um anime de batalhas. A obra utiliza seu sistema de poderes, o mundo de Mato e a relação entre Yuuki e Kyouka para construir uma experiência que combina ação, aventura e comédia.",
                )
            elif "combinação de ação, fantasia, poderes sobrenaturais, comédia e fanservice" in lowered:
                replace_text(
                    element,
                    "Mato Seihei no Slave é um anime que chama atenção pela combinação de ação, fantasia, poderes sobrenaturais e comédia.",
                )
            elif "boa dose de fanservice" in lowered:
                replace_text(
                    element,
                    "Se você procura um anime com batalhas sobrenaturais, personagens femininas poderosas e humor, Mato Seihei no Slave certamente merece entrar na sua lista.",
                )
            elif "fanservice" in lowered or "ecchi" in lowered:
                replace_text(
                    element,
                    "A série combina ação, fantasia e comédia com um tom visual bastante particular, que pode dividir opiniões.",
                )

        elif slug == "bastard-ankoku-no-hakaishin":
            if "vale a pena?" in lowered and ("sexualização" in lowered or "sexualizacao" in lowered):
                replace_text(
                    element,
                    "Vale a pena? Para mim, BASTARD!! funciona melhor quando abraça sem vergonha o próprio excesso: magia de escala absurda, um protagonista que entra em cena como se já tivesse vencido e referências ao heavy metal espalhadas pelo mundo. A personalidade de Dark Schneider e o ritmo imprevisível dão ao anime uma energia muito particular. Em compensação, o humor de teor adulto e a violência podem soar datados ou incômodos; a trama também nem sempre dá a todos os personagens o espaço que promete. Recomendo a quem procura fantasia de tom adulto e aceita esse pacote completo — vale experimentar alguns episódios antes de decidir.",
                )
            elif "nudez" in lowered or "o conteúdo adulto merece ser mencionado" in lowered:
                replace_text(
                    element,
                    "A série apresenta violência intensa, humor de teor adulto e situações provocativas que podem não agradar a todos os espectadores. A classificação indicativa varia conforme o país e a plataforma.",
                )

    # Remove old tag links that would keep surfacing the article as sexual-content material.
    for anchor in soup.find_all("a"):
        if anchor.get_text(" ", strip=True).casefold() in {"fanservice", "ecchi"}:
            anchor.decompose()

    # Keep one instance of each original editorial illustration instead of repeating the same art.
    seen_images = set()
    for figure in soup.select("figure.wp-block-image"):
        image = figure.find("img")
        source = image.get("src") if image else None
        if source and source in seen_images:
            figure.decompose()
        elif source:
            seen_images.add(source)

    return soup.decode_contents().strip()



def apply_hajime_editorial_review(content: str) -> str:
    """Remove WordPress inline color wrappers while preserving all editorial links and images."""
    soup = BeautifulSoup(content or "", "html.parser")
    for mark in soup.find_all("mark"):
        mark.unwrap()
    return soup.decode_contents().strip()


def make_post_data(post: dict, published: datetime) -> dict:
    title = rendered_text(
        post.get("title", {}).get("rendered", "")
    )

    slug = re.sub(
        r"[^a-z0-9-]+",
        "-",
        str(post.get("slug", "")).lower(),
    ).strip("-")
    if slug == "kiseijuu-sei-no-kakuritsu-humanidade-sobrevivencia-e-os-limites-da-nossa-natureza":
        slug = "kiseijuu"

    content = normalize_content(
        post.get("content", {}).get("rendered", ""), slug
    )

    excerpt = rendered_text(
        post.get("excerpt", {}).get("rendered", "")
    )

    if not excerpt:
        excerpt = rendered_text(content)[:240].rstrip()

        if len(rendered_text(content)) > 240:
            excerpt += "…"

    meta = post.get("meta", {})
    seo_description = (
        rendered_text(str(meta.get("advanced_seo_description", "")))
        if isinstance(meta, dict)
        else ""
    )
    description = seo_description or excerpt

    if not slug or not title or not content:
        raise ValueError(
            f"Artigo WordPress sem título, conteúdo ou slug: {post.get('id')}"
        )

    content = apply_ad_sense_editorial_review(content, slug)
    if slug == "hajime-no-ippo":
        content = apply_hajime_editorial_review(content)
    tags = wp_terms(post)
    if slug in AD_SENSITIVE_ARTICLE_SLUGS:
        tags = [
            tag for tag in tags
            if tag.casefold() not in {"fanservice", "ecchi"}
        ]

    image = download_featured_cover(post, slug)
    featured_media = (
        post.get("_embedded", {}).get("wp:featuredmedia", [])
        if isinstance(post.get("_embedded", {}), dict)
        else []
    )
    wordpress_alt = (
        str(featured_media[0].get("alt_text", "")).strip()
        if featured_media and isinstance(featured_media[0], dict)
        else ""
    )
    image_alt = wordpress_alt or title

    return {
        "slug": slug,
        "title": title,
        "date": published.isoformat().replace("+00:00", "Z"),
        "modified": post.get("modified_gmt")
        or published.isoformat().replace("+00:00", "Z"),
        "image_alt": image_alt,
        "tags": tags,
        "hero_local": image,
        "content": content,
        "excerpt": excerpt,
        "description": description,
        "date_display": date_display(published),
        "read_minutes": reading_minutes(content),
    }


def set_meta(
    soup: BeautifulSoup,
    selector: str,
    attribute: str,
    value: str,
) -> None:
    tag = soup.select_one(selector)

    if tag:
        tag[attribute] = value


def article_html(post: dict, template: str) -> str:
    # Templates may already contain legacy duplicate DOCTYPE declarations.
    # Remove every declaration before parsing; the function adds exactly one below.
    template = re.sub(r"(?i)<!doctype\s+html\s*>", "", template)
    soup = BeautifulSoup(template, "html.parser")

    title = post["title"]
    description = post.get("description") or post["excerpt"]
    slug = post["slug"]

    url = f"{SITE_URL}/artigos/{slug}/"

    image = post["hero_local"]

    image_url = (
        image
        if image.startswith(("https://", "http://"))
        else f"{SITE_URL}{image}"
    )

    hero_image = soup.select_one(".article-hero img")
    if hero_image:
        hero_image["src"] = image
        hero_image.attrs.pop("srcset", None)
        hero_image.attrs.pop("data-src", None)
        hero_image.attrs.pop("data-orig-file", None)
        hero_image.attrs.pop("data-large-file", None)
        hero_image["alt"] = post["image_alt"]
        hero_image["loading"] = "eager"
        hero_image["decoding"] = "async"

    # Remove legacy WordPress CDN fallbacks from every in-article image.
    for article_image in soup.select(".article-content img, section.related img"):
        for attribute in (
            "srcset",
            "data-src",
            "data-orig-file",
            "data-large-file",
        ):
            article_image.attrs.pop(attribute, None)

    # Related-post cards must use the same original cover assets as their articles.
    for card in soup.select("section.related .post-card"):
        link = card.select_one("a.post-card__image[href]")
        card_image = card.select_one("a.post-card__image img")
        if not link or not card_image:
            continue
        match = re.search(r"/artigos/([^/]+)/?", str(link.get("href", "")))
        if not match:
            continue
        related_slug = match.group(1)
        related_asset = cover_asset_path(related_slug)
        if (PUBLIC / related_asset.lstrip("/")).is_file():
            card_image["src"] = related_asset
            card_image.attrs.pop("srcset", None)
            card_image.attrs.pop("data-src", None)
            card_image.attrs.pop("data-orig-file", None)
            card_image.attrs.pop("data-large-file", None)

    if soup.title:
        soup.title.string = (
            f"{title} — BC Entretenimento Otaku"
        )

    set_meta(
        soup,
        'meta[name="description"]',
        "content",
        description,
    )

    set_meta(
        soup,
        'meta[property="og:title"]',
        "content",
        title,
    )

    set_meta(
        soup,
        'meta[property="og:description"]',
        "content",
        description,
    )

    set_meta(
        soup,
        'meta[property="og:image"]',
        "content",
        image_url,
    )

    set_meta(
        soup,
        'meta[name="twitter:image"]',
        "content",
        image_url,
    )

    canonical = soup.select_one(
        'link[rel="canonical"]'
    )

    if canonical is None:
        canonical = soup.new_tag(
            "link",
            rel="canonical",
        )
        soup.head.append(canonical)

    canonical["href"] = url

    breadcrumb = soup.select_one(".breadcrumbs")

    if breadcrumb and breadcrumb.find_all("span"):
        breadcrumb.find_all("span")[-1].string = title

    eyebrow = soup.select_one(
        ".article-header .eyebrow"
    )

    if eyebrow:
        eyebrow.string = (
            f"ARTIGO · {post['date_display']} · "
            f"{post['read_minutes']} MIN DE LEITURA"
        )

    heading = soup.select_one(
        ".article-header h1"
    )

    if heading:
        heading.string = title

    deck = soup.select_one(".article-deck")

    if deck:
        deck.string = description

    hero = soup.select_one(".article-hero img")

    if hero:
        hero["src"] = image
        hero["alt"] = post["image_alt"]

    body = soup.select_one(".article-content")

    if body:
        tags_block = body.select_one(".article-tags")
        end_block = body.select_one(".article-end")

        for child in list(body.contents):
            if child is not tags_block and child is not end_block:
                child.extract()

        fragment = BeautifulSoup(
            post["content"],
            "html.parser",
        )

        anchor = tags_block or end_block

        for child in list(fragment.contents):
            if anchor:
                anchor.insert_before(child)
            else:
                body.append(child)

        if tags_block:
            tags_block.clear()

            label = soup.new_tag("strong")
            label.string = "Temas:"
            tags_block.append(label)

            for term in post["tags"]:
                link = soup.new_tag(
                    "a",
                    href=f"/artigos/?tag={urllib.parse.quote(term.lower())}",
                )
                link.string = term
                tags_block.append(link)

    # The WordPress body is inserted above, so strip legacy CDN fallbacks after insertion.
    for article_image in soup.select(".article-content img, section.related img"):
        for attribute in (
            "srcset",
            "data-src",
            "data-orig-file",
            "data-large-file",
        ):
            article_image.attrs.pop(attribute, None)

    data = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title,
        "description": description,
        "datePublished": post["date"],
        "dateModified": post["modified"],
        "author": {
            "@type": "Person",
            "name": "Bruno Costa",
        },
        "publisher": {
            "@type": "Organization",
            "name": "BC Entretenimento Otaku",
        },
        "mainEntityOfPage": {
            "@type": "WebPage",
            "@id": url,
        },
        "image": image_url,
    }

    schema = soup.select_one(
        'script[type="application/ld+json"]'
    )

    if schema:
        schema.string = json.dumps(
            data,
            ensure_ascii=False,
        ).replace("</", "<\\/")

    return "<!doctype html>\n" + str(soup)


def card_for(post: dict, soup: BeautifulSoup) -> BeautifulSoup:
    card = soup.new_tag(
        "article",
        attrs={"class": "post-card"},
    )

    href = f"/artigos/{post['slug']}/"

    image_link = soup.new_tag(
        "a",
        attrs={
            "class": "post-card__image",
            "href": href,
        },
    )

    image = soup.new_tag(
        "img",
        src=post["hero_local"],
        alt=post["image_alt"],
    )

    image["loading"] = "lazy"
    image["decoding"] = "async"

    image_link.append(image)

    tag = soup.new_tag(
        "span",
        attrs={"class": "post-card__tag"},
    )

    tag.string = (
        post["tags"][0]
        if post["tags"]
        else "Anime"
    )

    image_link.append(tag)
    card.append(image_link)

    body = soup.new_tag(
        "div",
        attrs={"class": "post-card__body"},
    )

    eyebrow = soup.new_tag(
        "p",
        attrs={"class": "eyebrow"},
    )

    eyebrow.string = (
        f"{post['date_display']} · "
        f"{post['read_minutes']} min de leitura"
    )

    body.append(eyebrow)

    h3 = soup.new_tag("h3")
    title_link = soup.new_tag("a", href=href)
    title_link.string = post["title"]

    h3.append(title_link)
    body.append(h3)

    excerpt = soup.new_tag("p")
    excerpt.string = post["excerpt"]
    body.append(excerpt)

    more = soup.new_tag(
        "a",
        attrs={
            "class": "text-link",
            "href": href,
        },
    )

    more.string = "Continuar lendo ↗"
    body.append(more)

    card.append(body)

    return card


def card_date(card: BeautifulSoup) -> datetime:
    eyebrow = card.select_one(
        ".post-card__body .eyebrow"
    )

    match = re.search(
        r"(\d{2}/\d{2}/\d{4})",
        eyebrow.get_text(" ", strip=True)
        if eyebrow
        else "",
    )

    if match:
        try:
            return datetime.strptime(
                match.group(1),
                "%d/%m/%Y",
            ).replace(tzinfo=timezone.utc)

        except ValueError:
            pass

    return datetime.min.replace(
        tzinfo=timezone.utc
    )


def build_pagination(
    soup: BeautifulSoup,
    current: int,
    pages: int,
) -> None:
    nav = soup.select_one(".pagination")

    if nav is None:
        nav = soup.new_tag(
            "nav",
            attrs={
                "class": "pagination",
                "aria-label": "Paginação",
            },
        )

        section = soup.select_one(".archive-section")

        if section:
            section.append(nav)

    nav.clear()

    for number in range(1, pages + 1):
        href = (
            "/artigos/"
            if number == 1
            else f"/artigos/pagina/{number}/"
        )

        attrs = {
            "href": href,
            "aria-label": f"Página {number}",
            "class": (
                "is-current"
                if number == current
                else ""
            ),
        }

        if number == current:
            attrs["aria-current"] = "page"

        link = soup.new_tag("a", attrs=attrs)
        link.string = str(number)
        nav.append(link)

    if current < pages:
        href = (
            "/artigos/pagina/2/"
            if current == 1
            else f"/artigos/pagina/{current + 1}/"
        )

        next_link = soup.new_tag(
            "a",
            attrs={
                "class": "pagination-next",
                "href": href,
            },
        )

        next_link.string = "Próxima →"
        nav.append(next_link)


def rebuild_archives(
    new_cards: list[BeautifulSoup],
    all_posts: list[dict] | None = None,
) -> None:
    """Rebuild every archive page from the complete metadata index."""

    first = PUBLIC / "artigos/index.html"
    page_two = PUBLIC / "artigos/pagina/2/index.html"
    page_three = PUBLIC / "artigos/pagina/3/index.html"

    def read_archive_template(path: Path) -> BeautifulSoup:
        # Older generated archives contained the literal two-character sequence \\n.
        # Strip that artifact before parsing so it cannot be re-emitted.
        markup = path.read_text(encoding="utf-8").replace("\\n", "")
        return BeautifulSoup(markup, "html.parser")

    templates = [read_archive_template(first)]

    for page in (page_two, page_three):
        templates.append(
            read_archive_template(page)
            if page.exists()
            else read_archive_template(first)
        )

    if all_posts is not None:
        cards = [
            card_for(post, templates[0])
            for post in all_posts
            if post.get("slug")
            and post.get("title")
            and post.get("hero_local")
        ]
    else:
        cards = []
        seen: set[str] = set()
        refreshed_cards = {}

        for card in new_cards:
            anchor = card.select_one(".post-card__image")
            href = anchor.get("href") if anchor else None
            if href:
                refreshed_cards[href] = card

        for template in templates:
            for card in template.select(
                ".archive-section .post-card"
            ):
                anchor = card.select_one(
                    ".post-card__image"
                )
                href = anchor.get("href") if anchor else None

                if href and href not in seen:
                    seen.add(href)
                    replacement = refreshed_cards.get(href)
                    cards.append(
                        BeautifulSoup(
                            str(replacement or card),
                            "html.parser",
                        ).article
                    )

        for card in new_cards:
            anchor = card.select_one(".post-card__image")
            href = anchor.get("href") if anchor else None

            if href and href not in seen:
                seen.add(href)
                cards.append(
                    BeautifulSoup(str(card), "html.parser").article
                )

    cards.sort(
        key=card_date,
        reverse=True,
    )

    total_pages = max(
        1,
        math.ceil(len(cards) / CARDS_PER_PAGE),
    )

    for page_num in range(1, total_pages + 1):
        soup = (
            templates[page_num - 1]
            if page_num <= len(templates)
            else BeautifulSoup(
                str(templates[-1]),
                "html.parser",
            )
        )

        eyebrow = soup.select_one(
            ".archive-section .section-heading .eyebrow"
        )

        if eyebrow:
            eyebrow.string = (
                f"PÁGINA {page_num} DE {total_pages}"
            )

        heading = soup.select_one(
            ".archive-section .section-heading h2"
        )

        if heading:
            heading.string = (
                f"{len(cards)} publicações"
            )

        grid = soup.select_one(
            ".archive-section .post-grid"
        )

        if grid:
            grid.clear()

            for card in cards[
                (page_num - 1) * CARDS_PER_PAGE:
                page_num * CARDS_PER_PAGE
            ]:
                fragment = BeautifulSoup(
                    str(card),
                    "html.parser",
                )
                grid.append(fragment.article)

        build_pagination(
            soup,
            page_num,
            total_pages,
        )

        page_title = (
            "Artigos e análises — BC Entretenimento Otaku"
            if page_num == 1
            else f"Artigos — Página {page_num} — BC Entretenimento Otaku"
        )
        if soup.title:
            soup.title.string = page_title

        canonical = soup.select_one('link[rel="canonical"]')
        if canonical is None:
            canonical = soup.new_tag("link", rel="canonical")
            soup.head.append(canonical)
        canonical["href"] = (
            f"{SITE_URL}/artigos/"
            if page_num == 1
            else f"{SITE_URL}/artigos/pagina/{page_num}/"
        )

        path = (
            first
            if page_num == 1
            else PUBLIC / f"artigos/pagina/{page_num}/index.html"
        )

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        output = "<!doctype html>\n" + str(soup)
        if not path.exists() or path.read_text(encoding="utf-8") != output:
            path.write_text(
                output,
                encoding="utf-8",
            )

def update_article_navigation() -> int:
    """Add newest/oldest article links to every published article page."""

    archive_paths = [
        PUBLIC / "artigos/index.html"
    ]

    archive_paths.extend(
        sorted(
            (PUBLIC / "artigos/pagina").glob("*/index.html"),
            key=lambda p: (
                int(p.parent.name)
                if p.parent.name.isdigit()
                else 0
            ),
        )
    )

    articles = []
    seen = set()

    for archive_path in archive_paths:
        if not archive_path.exists():
            continue

        archive = BeautifulSoup(
            archive_path.read_text(encoding="utf-8"),
            "html.parser",
        )

        for card in archive.select(
            ".archive-section .post-grid .post-card"
        ):
            image_link = card.select_one(
                ".post-card__image[href]"
            )

            title_link = card.select_one(
                ".post-card__body h3 a[href]"
            )

            if not image_link or not title_link:
                continue

            href = str(image_link["href"])

            if href not in seen:
                seen.add(href)

                articles.append(
                    {
                        "href": href,
                        "title": title_link.get_text(
                            " ",
                            strip=True,
                        ),
                    }
                )

    updated = 0

    for page_path in (
        PUBLIC / "artigos"
    ).glob("*/index.html"):

        soup = BeautifulSoup(
            page_path.read_text(encoding="utf-8"),
            "html.parser",
        )

        for old_nav in soup.select(
            "nav.article-pagination"
        ):
            old_nav.decompose()

        current_href = (
            "/artigos/" + page_path.parent.name + "/"
        )

        current_index = next(
            (
                i
                for i, item in enumerate(articles)
                if item["href"] == current_href
            ),
            None,
        )

        if current_index is None:
            continue

        nav = soup.new_tag(
            "nav",
            attrs={
                "class": "article-pagination",
                "aria-label": "Navegação entre artigos",
            },
        )

        for key, label, css_class in (
            (
                "newer",
                "Próximo artigo",
                "article-pagination__newer",
            ),
            (
                "older",
                "Artigo anterior",
                "article-pagination__older",
            ),
        ):

            target_index = (
                current_index - 1
                if key == "newer"
                else current_index + 1
            )

            if (
                target_index < 0
                or target_index >= len(articles)
            ):
                continue

            target = articles[target_index]

            link = soup.new_tag(
                "a",
                attrs={
                    "class": css_class,
                    "href": target["href"],
                },
            )

            caption = soup.new_tag(
                "span",
                attrs={
                    "class": "article-pagination__label"
                },
            )

            caption.string = label
            link.append(caption)
            nav.append(link)

        related = soup.select_one("section.related")
        article = soup.select_one("article.article")

        if related:
            related.insert_before(nav)

        elif article:
            article.insert_after(nav)

        else:
            continue

        page_path.write_text(
            "<!doctype html>\n" + str(soup),
            encoding="utf-8",
        )

        updated += 1

    return updated


def featured_data_from_archive(
    archive: BeautifulSoup,
) -> dict | None:
    """Read the newest article from the first archive page."""

    card = archive.select_one(
        ".archive-section .post-grid .post-card"
    )

    if card is None:
        return None

    image_link = card.select_one(
        ".post-card__image"
    )

    image = (
        image_link.select_one("img")
        if image_link
        else None
    )

    title_link = card.select_one(
        ".post-card__body h3 a"
    )

    eyebrow = card.select_one(
        ".post-card__body .eyebrow"
    )

    if (
        not image_link
        or not title_link
        or not title_link.get("href")
    ):
        return None

    title = title_link.get_text(
        " ",
        strip=True,
    )

    return {
        "href": image_link["href"],
        "image": (
            image.get("src", "/assets/images/placeholder.svg")
            if image
            else "/assets/images/placeholder.svg"
        ),
        "alt": (
            image.get("alt", title)
            if image
            else title
        ),
        "date": (
            eyebrow.get_text(" ", strip=True)
            if eyebrow
            else ""
        ),
        "title": title,
    }


def update_home_feature() -> bool:
    """Keep homepage feature aligned with the newest archive entry."""

    archive_path = PUBLIC / "artigos/index.html"
    home_path = PUBLIC / "index.html"

    archive = BeautifulSoup(
        archive_path.read_text(encoding="utf-8"),
        "html.parser",
    )

    feature_data = featured_data_from_archive(
        archive
    )

    if not feature_data:
        return False

    home = BeautifulSoup(
        home_path.read_text(encoding="utf-8"),
        "html.parser",
    )

    feature = home.select_one(".hero-feature")

    if feature is None:
        return False

    feature["href"] = feature_data["href"]

    image = feature.select_one("img")

    if image:
        image["src"] = feature_data["image"]
        image["alt"] = feature_data["alt"]

    small = feature.select_one(
        ".hero-feature__text small"
    )

    if small:
        small.string = feature_data["date"]

    title = feature.select_one(
        ".hero-feature__text strong"
    )

    if title:
        title.string = feature_data["title"]

    home_path.write_text(
        "<!doctype html>\n" + str(home),
        encoding="utf-8",
    )

    return True


def update_sitemap(slugs: list[str]) -> None:
    path = PUBLIC / "sitemap.xml"

    tree = ET.parse(path)
    root = tree.getroot()

    existing = {
        node.text
        for node in root.findall("sm:url/sm:loc", NS)
    }

    urls = [
        f"{SITE_URL}/",
        f"{SITE_URL}/artigos/",
        f"{SITE_URL}/explorar/",
        f"{SITE_URL}/sobre/",
        f"{SITE_URL}/contato/",
        f"{SITE_URL}/politica-de-privacidade/",
        f"{SITE_URL}/termos-de-uso/",
    ]
    urls.extend(f"{SITE_URL}/artigos/{slug}/" for slug in slugs)

    archive_root = PUBLIC / "artigos/pagina"
    if archive_root.exists():
        for page in sorted(
            archive_root.glob("*/index.html"),
            key=lambda item: int(item.parent.name)
            if item.parent.name.isdigit()
            else 0,
        ):
            if page.parent.name.isdigit():
                urls.append(
                    f"{SITE_URL}/artigos/pagina/{page.parent.name}/"
                )

    for loc in dict.fromkeys(urls):
        if loc in existing:
            continue

        url_node = ET.SubElement(
            root,
            f"{{{NS['sm']}}}url",
        )
        ET.SubElement(
            url_node,
            f"{{{NS['sm']}}}loc",
        ).text = loc
        existing.add(loc)

    tree.write(
        path,
        encoding="utf-8",
        xml_declaration=True,
    )


def load_post_data() -> list[dict]:
    path = PUBLIC / "assets/js/posts-data.js"

    text = path.read_text(
        encoding="utf-8"
    )

    match = re.search(
        r"window\.BC_POSTS\s*=\s*(\[.*\])\s*;?\s*$",
        text,
        flags=re.DOTALL,
    )

    if not match:
        raise RuntimeError(
            "Não foi possível interpretar assets/js/posts-data.js."
        )

    data = json.loads(match.group(1))

    if not isinstance(data, list):
        raise RuntimeError(
            "BC_POSTS não contém uma lista."
        )

    return data


def save_post_data(posts: list[dict]) -> None:
    path = PUBLIC / "assets/js/posts-data.js"

    # O índice público contém somente metadados. O conteúdo integral
    # continua sendo gravado nas páginas individuais em /artigos/<slug>/.
    metadata = [
        {key: value for key, value in post.items() if key != "content"}
        for post in posts
    ]

    path.write_text(
        "window.BC_POSTS = "
        + json.dumps(
            metadata,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + ";\n",
        encoding="utf-8",
    )


FEED_AD_MARKUP = """<div class="feed-ad-slot" aria-label="Publicidade" style="grid-column:1 / -1;width:100%;min-width:0;text-align:center;margin:1.5rem 0;">
<ins class="adsbygoogle"
     style="display:inline-block;width:120px;height:240px"
     data-ad-client="ca-pub-7292980990333683"
     data-ad-slot="1897154458"></ins>
<script>(adsbygoogle = window.adsbygoogle || []).push({});</script>
</div>"""


def install_feed_ads() -> int:
    """Place one responsive AdSense unit inside content grids, never in sidebars."""
    targets = [PUBLIC / "index.html", PUBLIC / "artigos/index.html"]
    targets.extend(sorted((PUBLIC / "artigos/pagina").glob("*/index.html")))
    updated = 0
    for path in targets:
        if not path.exists():
            continue
        original = path.read_text(encoding="utf-8")
        soup = BeautifulSoup(original, "html.parser")
        grid = (
            soup.select_one(".section--latest .post-grid")
            or soup.select_one(".archive-section .post-grid")
        )
        if not grid:
            continue
        for existing in grid.select(":scope > .feed-ad-slot"):
            existing.decompose()
        cards = grid.select(":scope > .post-card")
        if len(cards) < 4:
            continue
        ad = BeautifulSoup(FEED_AD_MARKUP, "html.parser").div
        cards[3].insert_after(ad)
        rendered = "<!doctype html>\n" + str(soup)
        if rendered != original:
            path.write_text(rendered, encoding="utf-8")
            updated += 1
    print(f"Anúncios AdSense inseridos nos feeds: {updated}")
    return updated


 
ARTICLE_AD_MARKUP = """<div class="article-ad-slot" aria-label="Publicidade">
<ins class="adsbygoogle"
     style="display:inline-block;width:120px;height:240px"
     data-ad-client="ca-pub-7292980990333683"
     data-ad-slot="1897154458"></ins>
<script>(adsbygoogle = window.adsbygoogle || []).push({});</script>
</div>"""


def install_article_ads() -> int:
    """Place one compact Display unit after the fourth paragraph of each article."""
    targets = sorted((PUBLIC / "artigos").glob("*/index.html"))
    updated = 0
    for path in targets:
        original = path.read_text(encoding="utf-8")
        soup = BeautifulSoup(original, "html.parser")
        content = soup.select_one(".article-content")
        if not content:
            continue

        for existing in content.select(".article-ad-slot"):
            existing.decompose()

        paragraphs = content.find_all("p")
        if len(paragraphs) < 2:
            continue

        anchor = paragraphs[min(3, len(paragraphs) - 1)]
        ad = BeautifulSoup(ARTICLE_AD_MARKUP, "html.parser").div
        anchor.insert_after(ad)

        rendered = "<!doctype html>\\n" + str(soup)
        if rendered != original:
            path.write_text(rendered, encoding="utf-8")
            updated += 1

    print(f"Anúncios Display inseridos nos artigos: {updated}")
    return updated



def install_gtm_snippet() -> None:
    for path in PUBLIC.rglob("*.html"):
        original = path.read_text(
            encoding="utf-8"
        )

        text = original

        # Normalize every static HTML page to exactly one HTML5 DOCTYPE.
        text = re.sub(
            r"(?i)<!doctype\s+html\s*>",
            "",
            text,
        ).lstrip()
        text = "<!doctype html>\n" + text

        # Keep Google Tag Manager installed.
        if GTM_ID not in text:
            text = re.sub(
                r"</head\s*>",
                GTM_HEAD + "\n</head>",
                text,
                count=1,
                flags=re.IGNORECASE,
            )

            text = re.sub(
                r"(<body\b[^>]*>)",
                r"\1" + GTM_BODY,
                text,
                count=1,
                flags=re.IGNORECASE,
            )

        # Install the approved Google AdSense loader exactly once on every HTML page.
        adsense_pattern = (
            r"""<script\b(?=[^>]*\bsrc\s*=\s*['"][^'"]*adsbygoogle\.js\?client=ca-pub-7292980990333683['"])[^>]*>\s*</script\s*>\s*"""
        )
        text = re.sub(adsense_pattern, "", text, flags=re.IGNORECASE)
        text = re.sub(
            r"</head\s*>",
            ADSENSE_HEAD + "\n</head>",
            text,
            count=1,
            flags=re.IGNORECASE,
        )

        # Remove the unverified legacy Monetag tag; do not inject an unconfirmed zone.
        monetag_pattern = (
            r'<script\b'
            r'(?=[^>]*\bsrc\s*=\s*["\'][^"\']*quge5\.com/88/tag\.min\.js[^"\']*["\'])'
            r'[^>]*>\s*</script\s*>\s*'
        )
        text = re.sub(monetag_pattern, "", text, flags=re.IGNORECASE)

        # Keep shared CSS and JavaScript versions updated.
        text = re.sub(
            r'(/assets/css/style\.css)(?:\?[^"\s>]*)?',
            r"\1?v=7",
            text,
        )

        text = re.sub(
            r'(/assets/js/site\.js)(?:\?[^"\s>]*)?',
            r"\1?v=5",
            text,
        )

        # Render social links in HTML, after footer navigation and before copyright.
        social_nav = """<a href="https://www.facebook.com/bcentretenimentootaku" target="_blank" rel="noopener noreferrer">Facebook</a>
<a href="https://www.instagram.com/bc_entretenimentootaku/" target="_blank" rel="noopener noreferrer">Instagram</a>
<a href="https://www.threads.com/@bc_entretenimentootaku" target="_blank" rel="noopener noreferrer">Threads</a>
<a href="https://x.com/bcpain_otaku" target="_blank" rel="noopener noreferrer">X</a>
<a href="https://t.me/BC_Staff_bot" target="_blank" rel="noopener noreferrer">Telegram</a>
<a href="https://whatsapp.com/channel/0029Vb9LRjh545us1UUjaE3L" target="_blank" rel="noopener noreferrer">WhatsApp</a>"""
        if re.search(r'<nav class="footer-social__links"[^>]*>', text):
            text = re.sub(
                r'(<nav class="footer-social__links"[^>]*>).*?(</nav>)',
                lambda match: match.group(1) + social_nav + match.group(2),
                text,
                count=1,
                flags=re.DOTALL,
            )

        if 'class="footer-social"' not in text:
            social_section = """<div class="footer-social">
<div class="container footer-social__inner">
<span class="footer-social__title">ACOMPANHE NAS REDES</span>
<nav class="footer-social__links" aria-label="Redes sociais do BC Entretenimento Otaku">
<a href="https://www.facebook.com/bcentretenimentootaku" target="_blank" rel="noopener noreferrer">Facebook</a>
<a href="https://www.instagram.com/bc_entretenimentootaku/" target="_blank" rel="noopener noreferrer">Instagram</a>
<a href="https://www.threads.com/@bc_entretenimentootaku" target="_blank" rel="noopener noreferrer">Threads</a>
<a href="https://x.com/bcpain_otaku" target="_blank" rel="noopener noreferrer">X</a>
<a href="https://t.me/BC_Staff_bot" target="_blank" rel="noopener noreferrer">Telegram</a>
<a href="https://whatsapp.com/channel/0029Vb9LRjh545us1UUjaE3L" target="_blank" rel="noopener noreferrer">WhatsApp</a>
</nav>
</div>
</div>
"""
            text = re.sub(
                r'(<div class="container footer-bottom">)',
                social_section + r"\1",
                text,
                count=1,
            )

        if path.relative_to(PUBLIC).as_posix() == "contato/index.html":
            text = text.replace(
                "entre em contato com a nossa equipe pelo Telegram.",
                "entre em contato com a nossa equipe pelo Telegram ou pelo canal do WhatsApp.",
            )
            # Keep only the two channel CTAs, in the requested order.
            contact_buttons = """<a class="button button--primary" href="https://whatsapp.com/channel/0029Vb9LRjh545us1UUjaE3L" target="_blank" rel="noopener noreferrer">Acessar canal do WhatsApp ↗</a>
          <a class="button button--primary" href="https://t.me/BC_Staff_bot" target="_blank" rel="noopener noreferrer">Acessar canal do Telegram ↗</a>"""
            text = re.sub(
                r'<p><strong>Telegram:</strong>.*?</p>\s*<a class="button button--primary" href="https://t\.me/BC_Staff_bot".*?</a>\s*<a class="button button--primary" href="https://whatsapp\.com/channel/0029Vb9LRjh545us1UUjaE3L".*?</a>',
                contact_buttons,
                text,
                count=1,
                flags=re.DOTALL,
            )

        if text != original:
            path.write_text(
                text,
                encoding="utf-8",
            )



def refresh_related_cover_cards() -> int:
    """Refresh related-article thumbnails after every original cover is local."""
    updated = 0
    for page in (PUBLIC / "artigos").glob("*/index.html"):
        if page.parent.name == "pagina":
            continue
        soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
        changed = False
        for card in soup.select("section.related .post-card"):
            link = card.select_one("a.post-card__image[href]")
            image = card.select_one("a.post-card__image img")
            if not link or not image:
                continue
            match = re.search(r"/artigos/([^/]+)/?", str(link.get("href", "")))
            if not match:
                continue
            asset = cover_asset_path(match.group(1))
            if not (PUBLIC / asset.lstrip("/")).is_file():
                continue
            if image.get("src") != asset:
                image["src"] = asset
                changed = True
            for attribute in ("srcset", "data-src", "data-orig-file", "data-large-file"):
                if attribute in image.attrs:
                    image.attrs.pop(attribute, None)
                    changed = True
        if changed:
            page.write_text("<!doctype html>\n" + str(soup), encoding="utf-8")
            updated += 1
    print(f"Cards de artigos relacionados atualizados: {updated}")
    return updated


def update_stylesheet_cache_version() -> None:
    """Keep every generated page on the current shared stylesheet version."""

    pattern = re.compile(r'(/assets/css/style\.css\?v=)\d+')
    for page in PUBLIC.rglob("*.html"):
        content = page.read_text(encoding="utf-8")
        updated = pattern.sub(r"\g<1>10", content)
        if updated != content:
            page.write_text(updated, encoding="utf-8")

def import_new_posts() -> int:
    """Synchronize every published WordPress post, including existing pages."""

    install_gtm_snippet()

    published_posts = fetch_posts()
    local_data = load_post_data()

    # Migrate the previously published Kiseijuu metadata entry to its short URL
    # before building the lookup, so synchronization updates the existing record
    # instead of appending a duplicate article.
    legacy_kiseijuu_slug = "kiseijuu-sei-no-kakuritsu-humanidade-sobrevivencia-e-os-limites-da-nossa-natureza"
    for item in local_data:
        if item.get("slug") == legacy_kiseijuu_slug:
            item["slug"] = "kiseijuu"
            item["hero_local"] = "/assets/images/covers/kiseijuu.png"

    # Keep one metadata record per canonical slug.
    unique_local_data: list[dict] = []
    seen_slugs: set[str] = set()
    for item in local_data:
        item_slug = str(item.get("slug", ""))
        if not item_slug or item_slug in seen_slugs:
            continue
        seen_slugs.add(item_slug)
        unique_local_data.append(item)
    local_data = unique_local_data

    local_by_slug = {
        str(item.get("slug", "")): item
        for item in local_data
        if item.get("slug")
    }

    template_path = PUBLIC / "artigos/one-punch-man/index.html"
    default_template = template_path.read_text(encoding="utf-8")

    home_path = PUBLIC / "index.html"
    home = BeautifulSoup(home_path.read_text(encoding="utf-8"), "html.parser")
    home_grid = home.select_one(".section--latest .post-grid") or home.select_one(".post-grid")

    synchronized: list[dict] = []
    refreshed_cards: list[BeautifulSoup] = []
    changed = 0

    for raw_post in published_posts:
        if raw_post.get("status") not in (None, "publish"):
            continue

        published = parse_date(raw_post.get("date_gmt") or raw_post.get("date"))
        if published is None:
            continue

        slug = str(raw_post.get("slug", "")).strip()
        if slug == "kiseijuu-sei-no-kakuritsu-humanidade-sobrevivencia-e-os-limites-da-nossa-natureza":
            slug = "kiseijuu"
        if not slug:
            continue

        existing = local_by_slug.get(slug)
        remote_modified = parse_date(
            raw_post.get("modified_gmt") or raw_post.get("modified")
        )
        local_modified = parse_date(existing.get("modified")) if existing else None

        page = PUBLIC / f"artigos/{slug}/index.html"

        # Rebuild once when legacy related-card thumbnails remain in the page.
        # Refresh every published article against the current WordPress source.
        # This deliberately bypasses local modification-time caching so changed
        # WordPress covers and inline images are not silently left stale.
        needs_image_refresh = True
        if page.exists():
            current_page = BeautifulSoup(
                page.read_text(encoding="utf-8"),
                "html.parser",
            )
            current_hero = current_page.select_one(".article-hero img")
            expected_hero = cover_asset_path(slug)
            if current_hero and current_hero.get("src") != expected_hero:
                needs_image_refresh = True

            for stale_image in current_page.select(
                ".article-content img, section.related img"
            ):
                if any(
                    attribute in stale_image.attrs
                    for attribute in (
                        "srcset",
                        "data-src",
                        "data-orig-file",
                        "data-large-file",
                    )
                ):
                    needs_image_refresh = True
                    break

            for related_card in current_page.select("section.related .post-card"):
                related_link = related_card.select_one("a.post-card__image[href]")
                related_image = related_card.select_one("a.post-card__image img")
                if not related_link or not related_image:
                    continue
                related_match = re.search(
                    r"/artigos/([^/]+)/?",
                    str(related_link.get("href", "")),
                )
                if not related_match:
                    continue
                related_slug = related_match.group(1)
                expected_related = cover_asset_path(related_slug)
                if related_image.get("src") != expected_related:
                    needs_image_refresh = True
                    break

        if (
            existing
            and remote_modified
            and local_modified
            and remote_modified <= local_modified
            and page.exists()
            and not needs_image_refresh
        ):
            continue

        post = make_post_data(raw_post, published)

        page.parent.mkdir(parents=True, exist_ok=True)
        page_template = (
            page.read_text(encoding="utf-8")
            if page.exists()
            else default_template
        )
        page.write_text(article_html(post, page_template), encoding="utf-8")

        if existing:
            existing.update(post)
        else:
            local_data.append(post)
            local_by_slug[slug] = post

        synchronized.append(post)
        changed += 1

        card = card_for(post, home)
        refreshed_cards.append(card)

        if home_grid:
            href = f"/artigos/{slug}/"
            old_card = home_grid.select_one(
                f'.post-card a.post-card__image[href="{href}"]'
            )
            if old_card:
                old_article = old_card.find_parent("article", class_="post-card")
                if old_article:
                    old_article.replace_with(card)
            elif not existing:
                home_grid.insert(0, card)

    refresh_related_cover_cards()

    if changed:
        home_path.write_text("<!doctype html>\n" + str(home), encoding="utf-8")
        save_post_data(local_data)
        rebuild_archives(refreshed_cards, local_data)
        update_article_navigation()
        update_home_feature()
        update_sitemap([post["slug"] for post in synchronized])

        # Re-run after generating pages to ensure GTM and shared asset versions.
        install_gtm_snippet()
        update_stylesheet_cache_version()

    else:
        print("Nenhuma alteração nova no WordPress.")
        # Mesmo sem novas publicações, reconstrói o arquivo a partir do índice
        # completo para recuperar artigos que possam ter ficado fora da paginação.
        rebuild_archives([], local_data)
        update_article_navigation()
        update_home_feature()
        update_sitemap(
            [item["slug"] for item in local_data if item.get("slug")]
        )
        install_gtm_snippet()
        update_stylesheet_cache_version()

    install_feed_ads()
    install_article_ads()

    print(f"Artigos sincronizados ou atualizados: {changed}")
    return changed

if __name__ == "__main__":
    try:
        import_new_posts()

    except Exception as exc:
        print(
            f"Falha ao sincronizar o WordPress: {exc}",
            file=sys.stderr,
        )
        raise
