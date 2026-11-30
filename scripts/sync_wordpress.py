#!/usr/bin/env python3
"""Import new public WordPress.com posts into the BC static site."""

from __future__ import annotations

import html
import hashlib
import json
import math
import mimetypes
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup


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
WP_API = os.environ.get(
    "WP_API_URL",
    "https://public-api.wordpress.com/wp/v2/sites/bcentretenimentootakubr.wordpress.com/posts",
)
# Only import posts published after this integration's starting point. This
# avoids unexpectedly pulling the whole historic WordPress archive on setup.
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
        query = urllib.parse.urlencode({"per_page": PER_PAGE, "page": page, "_embed": 1})
        separator = "&" if "?" in WP_API else "?"
        batch = get_json(f"{WP_API}{separator}{query}")
        if not isinstance(batch, list):
            raise RuntimeError("A API do WordPress não retornou uma lista de artigos.")
        posts.extend(item for item in batch if isinstance(item, dict))
        if len(batch) < PER_PAGE:
            break
        page += 1
    return posts


def rendered_text(value: str) -> str:
    return BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True)


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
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
    groups = embedded.get("wp:term", []) if isinstance(embedded, dict) else []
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
    media = embedded.get("wp:featuredmedia", []) if isinstance(embedded, dict) else []
    if media and isinstance(media[0], dict):
        source = media[0].get("source_url")
        if source:
            return str(source)
    content = post.get("content", {}).get("rendered", "")
    image = BeautifulSoup(content, "html.parser").find("img")
    return str(image.get("src")) if image and image.get("src") else "/assets/images/placeholder.svg"


def detect_image_format(payload: bytes) -> str | None:
    """Return a safe extension only when the bytes have a recognized image signature.

    Tiny responses are commonly WordPress/theme placeholder assets or HTML error
    bodies returned with an incorrect image content type. Rejecting them avoids
    saving the same 928-byte fallback as dozens of unrelated article images.
    """
    if len(payload) < 2048:
        return None
    if payload.startswith(b"\\xff\\xd8\\xff") and payload.endswith(b"\\xff\\xd9"):
        return ".jpg"
    if payload.startswith(b"\\x89PNG\\r\\n\\x1a\\n") and payload.endswith(b"IEND\\xaeB\\x60\\x82"):
        return ".png"
    if payload.startswith((b"GIF87a", b"GIF89a")) and payload.endswith(b";"):
        return ".gif"
    if payload.startswith(b"RIFF") and payload[8:12] == b"WEBP":
        declared_size = int.from_bytes(payload[4:8], "little") + 8
        if declared_size <= len(payload):
            return ".webp"
    if len(payload) >= 16 and payload[4:8] == b"ftyp" and (
        b"avif" in payload[8:32] or b"avis" in payload[8:32]
    ):
        return ".avif"
    return None


def localize_image(url: str, slug: str) -> str:
    """Download WordPress images only after validating their actual file bytes."""
    url = html.unescape((url or "").strip())
    if not url or url.startswith(("data:", "/", "#")):
        return url
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return url
    host = (parsed.hostname or "").lower()
    allowed = (
        host == "bcentretenimentootaku.com.br"
        or host.endswith(".wordpress.com")
        or host == "wordpress.com"
        or host.endswith(".wp.com")
        or host.endswith(".files.wordpress.com")
    )
    if not allowed:
        return url

    # WordPress media may still exist on the canonical WordPress.com host.
    candidates = [url]
    if host == "bcentretenimentootaku.com.br" and parsed.path.startswith("/wp-content/uploads/"):
        fallback = urllib.parse.urlunparse(
            parsed._replace(netloc="bcentretenimentootakubr.wordpress.com")
        )
        if fallback != url:
            candidates.append(fallback)

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            request = urllib.request.Request(
                candidate,
                headers={"User-Agent": "BC-Entretenimento-Otaku-Site-Sync/1.0"},
            )
            with urllib.request.urlopen(request, timeout=25) as response:
                payload = response.read(15 * 1024 * 1024 + 1)
            if len(payload) > 15 * 1024 * 1024:
                last_error = ValueError("imagem excede 15 MB")
                continue
            extension = detect_image_format(payload)
            if extension is None:
                last_error = ValueError(
                    f"resposta não parece ser uma imagem válida ({len(payload)} bytes)"
                )
                continue

            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
            filename = f"wp-{digest}{extension}"
            destination = PUBLIC / "assets/images" / filename
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Replace a previous invalid/placeholder file instead of trusting
            # that an existing path contains the same valid image.
            if not destination.exists() or detect_image_format(destination.read_bytes()) is None:
                destination.write_bytes(payload)
            return f"/assets/images/{filename}"
        except Exception as exc:
            last_error = exc

    print(f"Não foi possível validar/baixar imagem de {slug}: {url} ({last_error})", file=sys.stderr)
    return url
def localize_srcset(value: str, slug: str) -> str:
    candidates = []
    for candidate in (value or "").split(","):
        parts = candidate.strip().split()
        if not parts:
            continue
        parts[0] = localize_image(parts[0], slug)
        candidates.append(" ".join(parts))
    return ", ".join(candidates)


def normalize_content(content: str, slug: str) -> str:
    content = re.sub(r"<!--\s*/?wp:.*?-->", "", content or "", flags=re.DOTALL)
    content = content.replace(
        "https://bcentretenimentootakubr.wordpress.com",
        SITE_URL,
    )
    soup = BeautifulSoup(content, "html.parser")
    for media in soup.select("img, source"):
        for attribute in ("src", "data-src", "data-lazy-src", "data-orig-file", "data-large-file", "data-medium-file"):
            if media.get(attribute):
                media[attribute] = localize_image(str(media[attribute]), slug)
        for attribute in ("srcset", "data-srcset"):
            if media.get(attribute):
                media[attribute] = localize_srcset(str(media[attribute]), slug)
    return str(soup).strip()


def make_post_data(post: dict, published: datetime) -> dict:
    title = rendered_text(post.get("title", {}).get("rendered", ""))
    content = normalize_content(post.get("content", {}).get("rendered", ""), str(post.get("slug", "")))
    excerpt = rendered_text(post.get("excerpt", {}).get("rendered", ""))
    if not excerpt:
        excerpt = rendered_text(content)[:240].rstrip()
        if len(rendered_text(content)) > 240:
            excerpt += "…"
    slug = re.sub(r"[^a-z0-9-]+", "-", str(post.get("slug", "")).lower()).strip("-")
    if not slug or not title or not content:
        raise ValueError(f"Artigo WordPress sem título, conteúdo ou slug: {post.get('id')}")
    tags = wp_terms(post)
    image = localize_image(wp_image(post), slug)
    return {
        "slug": slug,
        "title": title,
        "date": published.isoformat().replace("+00:00", "Z"),
        "modified": post.get("modified_gmt") or published.isoformat().replace("+00:00", "Z"),
        "image_alt": title,
        "tags": tags,
        "hero_local": image,
        "content": content,
        "excerpt": excerpt,
        "date_display": date_display(published),
        "read_minutes": reading_minutes(content),
    }


def set_meta(soup: BeautifulSoup, selector: str, attribute: str, value: str) -> None:
    tag = soup.select_one(selector)
    if tag:
        tag[attribute] = value


def article_html(post: dict, template: str) -> str:
    soup = BeautifulSoup(template, "html.parser")
    title = post["title"]
    description = post["excerpt"]
    slug = post["slug"]
    url = f"{SITE_URL}/artigos/{slug}/"
    image = post["hero_local"]
    image_url = image if image.startswith(("https://", "http://")) else f"{SITE_URL}{image}"

    if soup.title:
        soup.title.string = f"{title} — BC Entretenimento Otaku"
    set_meta(soup, 'meta[name="description"]', "content", description)
    set_meta(soup, 'meta[property="og:title"]', "content", title)
    set_meta(soup, 'meta[property="og:description"]', "content", description)
    set_meta(soup, 'meta[property="og:image"]', "content", image_url)

    canonical = soup.select_one('link[rel="canonical"]')
    if canonical is None:
        canonical = soup.new_tag("link", rel="canonical")
        soup.head.append(canonical)
    canonical["href"] = url

    breadcrumb = soup.select_one(".breadcrumbs")
    if breadcrumb and breadcrumb.find_all("span"):
        breadcrumb.find_all("span")[-1].string = title
    eyebrow = soup.select_one(".article-header .eyebrow")
    if eyebrow:
        eyebrow.string = f"ARTIGO · {post['date_display']} · {post['read_minutes']} MIN DE LEITURA"
    heading = soup.select_one(".article-header h1")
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
        fragment = BeautifulSoup(post["content"], "html.parser")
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
                link = soup.new_tag("a", href=f"/artigos/?tag={urllib.parse.quote(term.lower())}")
                link.string = term
                tags_block.append(link)

    data = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title,
        "description": description,
        "datePublished": post["date"],
        "dateModified": post["modified"],
        "author": {"@type": "Person", "name": "Bruno Costa"},
        "publisher": {"@type": "Organization", "name": "BC Entretenimento Otaku"},
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
        "image": image_url,
    }
    schema = soup.select_one('script[type="application/ld+json"]')
    if schema:
        schema.string = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return "<!doctype html>\n" + str(soup)


def card_for(post: dict, soup: BeautifulSoup) -> BeautifulSoup:
    card = soup.new_tag("article", attrs={"class": "post-card"})
    href = f"/artigos/{post['slug']}/"
    image_link = soup.new_tag("a", attrs={"class": "post-card__image", "href": href})
    image = soup.new_tag("img", src=post["hero_local"], alt=post["image_alt"])
    image["loading"] = "lazy"
    image["decoding"] = "async"
    image_link.append(image)
    tag = soup.new_tag("span", attrs={"class": "post-card__tag"})
    tag.string = post["tags"][0] if post["tags"] else "Anime"
    image_link.append(tag)
    card.append(image_link)

    body = soup.new_tag("div", attrs={"class": "post-card__body"})
    eyebrow = soup.new_tag("p", attrs={"class": "eyebrow"})
    eyebrow.string = f"{post['date_display']} · {post['read_minutes']} min de leitura"
    body.append(eyebrow)
    h3 = soup.new_tag("h3")
    title_link = soup.new_tag("a", href=href)
    title_link.string = post["title"]
    h3.append(title_link)
    body.append(h3)
    excerpt = soup.new_tag("p")
    excerpt.string = post["excerpt"]
    body.append(excerpt)
    more = soup.new_tag("a", attrs={"class": "text-link", "href": href})
    more.string = "Continuar lendo ↗"
    body.append(more)
    card.append(body)
    return card


def card_date(card: BeautifulSoup) -> datetime:
    eyebrow = card.select_one(".post-card__body .eyebrow")
    match = re.search(r"(\d{2}/\d{2}/\d{4})", eyebrow.get_text(" ", strip=True) if eyebrow else "")
    if match:
        try:
            return datetime.strptime(match.group(1), "%d/%m/%Y").replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.min.replace(tzinfo=timezone.utc)


def build_pagination(soup: BeautifulSoup, current: int, pages: int) -> None:
    nav = soup.select_one(".pagination")
    if nav is None:
        nav = soup.new_tag("nav", attrs={"class": "pagination", "aria-label": "Paginação"})
        section = soup.select_one(".archive-section")
        if section:
            section.append(nav)
    nav.clear()
    for number in range(1, pages + 1):
        href = "/artigos/" if number == 1 else f"/artigos/pagina/{number}/"
        attrs = {"href": href, "aria-label": f"Página {number}", "class": "is-current" if number == current else ""}
        if number == current:
            attrs["aria-current"] = "page"
        link = soup.new_tag("a", attrs=attrs)
        link.string = str(number)
        nav.append(link)
    if current < pages:
        href = "/artigos/pagina/2/" if current == 1 else f"/artigos/pagina/{current + 1}/"
        next_link = soup.new_tag("a", attrs={"class": "pagination-next", "href": href})
        next_link.string = "Próxima →"
        nav.append(next_link)


def rebuild_archives(new_cards: list[BeautifulSoup]) -> None:
    """Rebuild every archive page without truncating the existing catalog."""
    first = PUBLIC / "artigos/index.html"
    if not first.exists():
        raise FileNotFoundError(f"Arquivo-base do arquivo não encontrado: {first}")

    archive_dir = PUBLIC / "artigos"
    page_files = sorted(
        (
            path for path in archive_dir.glob("pagina/*/index.html")
            if path.parent.name.isdigit()
        ),
        key=lambda path: int(path.parent.name),
    )
    templates = [BeautifulSoup(first.read_text(encoding="utf-8"), "html.parser")]
    templates.extend(
        BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for path in page_files
    )

    cards: list[BeautifulSoup] = []
    seen: set[str] = set()
    for template in templates:
        for card in template.select(".archive-section .post-card"):
            anchor = card.select_one(".post-card__image")
            href = anchor.get("href") if anchor else None
            if href and href not in seen:
                seen.add(href)
                cards.append(BeautifulSoup(str(card), "html.parser").article)

    replacements = {}
    for card in new_cards:
        anchor = card.select_one(".post-card__image")
        href = anchor.get("href") if anchor else None
        if href:
            replacements[href] = BeautifulSoup(str(card), "html.parser").article

    if replacements:
        cards = [
            replacements.get(
                (card.select_one(".post-card__image") or {}).get("href"),
                card,
            )
            for card in cards
        ]
    for href, card in replacements.items():
        if href not in seen:
            seen.add(href)
            cards.append(card)

    cards.sort(key=card_date, reverse=True)
    total_pages = max(1, math.ceil(len(cards) / CARDS_PER_PAGE))
    for page_num in range(1, total_pages + 1):
        template_index = min(page_num - 1, len(templates) - 1)
        soup = BeautifulSoup(str(templates[template_index]), "html.parser")
        eyebrow = soup.select_one(".archive-section .section-heading .eyebrow")
        if eyebrow:
            eyebrow.string = f"PÁGINA {page_num} DE {total_pages}"
        heading = soup.select_one(".archive-section .section-heading h2")
        if heading:
            heading.string = f"{len(cards)} publicações"
        grid = soup.select_one(".archive-section .post-grid")
        if grid:
            grid.clear()
            for card in cards[(page_num - 1) * CARDS_PER_PAGE : page_num * CARDS_PER_PAGE]:
                fragment = BeautifulSoup(str(card), "html.parser")
                grid.append(fragment.article)
        build_pagination(soup, page_num, total_pages)
        path = first if page_num == 1 else archive_dir / f"pagina/{page_num}/index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<!doctype html>\\n" + str(soup), encoding="utf-8")

    # Remove only obsolete generated pagination pages; preserve page one.
    for stale_page in page_files:
        if int(stale_page.parent.name) > total_pages:
            stale_page.unlink()
            try:
                stale_page.parent.rmdir()
            except OSError:
                pass


def update_sitemap(slugs: list[str]) -> None:
    path = PUBLIC / "sitemap.xml"
    tree = ET.parse(path)
    root = tree.getroot()
    existing = {node.text for node in root.findall("sm:url/sm:loc", NS)}
    for slug in slugs:
        loc = f"{SITE_URL}/artigos/{slug}/"
        if loc in existing:
            continue
        url_node = ET.SubElement(root, f"{{{NS['sm']}}}url")
        ET.SubElement(url_node, f"{{{NS['sm']}}}loc").text = loc
        existing.add(loc)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def load_post_data() -> list[dict]:
    path = PUBLIC / "assets/js/posts-data.js"
    text = path.read_text(encoding="utf-8")
    match = re.search(r"window\.BC_POSTS\s*=\s*(\[.*\])\s*;?\s*$", text, flags=re.DOTALL)
    if not match:
        raise RuntimeError("Não foi possível interpretar assets/js/posts-data.js.")
    data = json.loads(match.group(1))
    if not isinstance(data, list):
        raise RuntimeError("BC_POSTS não contém uma lista.")
    return data


def save_post_data(posts: list[dict]) -> None:
    path = PUBLIC / "assets/js/posts-data.js"
    path.write_text("window.BC_POSTS = " + json.dumps(posts, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")


def install_gtm_snippet() -> None:
    """Keep the site's Google Tag Manager container on every static page."""
    for path in PUBLIC.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        if GTM_ID not in text:
            text = re.sub(r"</head\s*>", GTM_HEAD + "\n</head>", text, count=1, flags=re.IGNORECASE)
            text = re.sub(r"(<body\b[^>]*>)", r"\1" + GTM_BODY, text, count=1, flags=re.IGNORECASE)
            path.write_text(text, encoding="utf-8")


def import_new_posts() -> int:
    install_gtm_snippet()
    published_posts = fetch_posts()
    remote_by_slug = {
        str(item.get("slug", "")): item
        for item in published_posts
        if item.get("slug")
    }
    local_data = load_post_data()
    template_path = PUBLIC / "artigos/one-punch-man/index.html"
    template = template_path.read_text(encoding="utf-8")
    home_path = PUBLIC / "index.html"
    home = BeautifulSoup(home_path.read_text(encoding="utf-8"), "html.parser")
    home_grid = home.select_one(".post-grid")
    new_posts: list[dict] = []
    changed_cards: list[BeautifulSoup] = []
    updated_count = 0
    data_changed = False

    # Re-localize images already present in the static catalog and refresh posts
    # only when WordPress reports a newer modification timestamp.
    for index, local_post in enumerate(local_data):
        slug = str(local_post.get("slug", ""))
        if not slug:
            continue
        remote = remote_by_slug.get(slug)
        remote_modified = parse_date(remote.get("modified_gmt") or remote.get("modified")) if remote else None
        local_modified = parse_date(local_post.get("modified"))
        post_updated = False
        if remote and remote_modified and (local_modified is None or remote_modified > local_modified):
            published = parse_date(remote.get("date_gmt") or remote.get("date"))
            if published:
                refreshed = make_post_data(remote, published)
                refreshed["modified"] = remote.get("modified_gmt") or remote_modified.isoformat().replace("+00:00", "Z")
                local_post.update(refreshed)
                updated_count += 1
                post_updated = True
                data_changed = True

        old_content = str(local_post.get("content", ""))
        localized_content = normalize_content(old_content, slug)
        if localized_content != old_content:
            local_post["content"] = localized_content
            data_changed = True
        old_hero = str(local_post.get("hero_local", ""))
        localized_hero = localize_image(old_hero, slug) if old_hero.startswith(("http://", "https://")) else old_hero
        if localized_hero != old_hero:
            local_post["hero_local"] = localized_hero
            data_changed = True

        page = PUBLIC / f"artigos/{slug}/index.html"
        if page.exists() and (post_updated or localized_content != old_content or localized_hero != old_hero):
            page.write_text(article_html(local_post, page.read_text(encoding="utf-8")), encoding="utf-8")
            changed_cards.append(card_for(local_post, home))

    # Import only genuinely new posts after the integration's configured start date.
    existing_slugs = {str(post.get("slug", "")) for post in local_data}
    for raw_post in published_posts:
        published = parse_date(raw_post.get("date_gmt") or raw_post.get("date"))
        if published is None or published <= SYNC_AFTER:
            continue
        slug = str(raw_post.get("slug", ""))
        if not slug or slug in existing_slugs or (PUBLIC / f"artigos/{slug}/index.html").exists():
            continue
        post = make_post_data(raw_post, published)
        page = PUBLIC / f"artigos/{post['slug']}/index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(article_html(post, template), encoding="utf-8")
        local_data.append(post)
        new_posts.append(post)
        changed_cards.append(card_for(post, home))
        existing_slugs.add(post["slug"])
        if home_grid:
            home_grid.insert(0, card_for(post, home))

    # Refresh matching cards on the homepage without disturbing its other sections.
    if home_grid:
        for card in changed_cards:
            anchor = card.select_one(".post-card__image")
            href = anchor.get("href") if anchor else None
            if not href:
                continue
            current = home_grid.select_one(f'.post-card__image[href="{href}"]')
            if current:
                current_card = current.find_parent("article", class_="post-card")
                if current_card:
                    current_card.replace_with(card)
    if changed_cards:
        rebuild_archives(changed_cards)
    if data_changed or new_posts:
        save_post_data(local_data)
    if changed_cards or data_changed or new_posts:
        home_path.write_text("<!doctype html>\n" + str(home), encoding="utf-8")
        update_sitemap([post["slug"] for post in new_posts])
        install_gtm_snippet()
    if not changed_cards and not data_changed and not new_posts:
        print("Nenhuma alteração nos artigos do WordPress.")
        return 0
    print(f"Artigos atualizados: {updated_count}; novos artigos importados: {len(new_posts)}")
    return len(new_posts) + updated_count

if __name__ == "__main__":
    try:
        import_new_posts()
    except Exception as exc:
        print(f"Falha ao sincronizar o WordPress: {exc}", file=sys.stderr)
        raise
