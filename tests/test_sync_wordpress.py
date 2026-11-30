import importlib.util
import hashlib
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from bs4 import BeautifulSoup
from PIL import Image

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "sync_wordpress.py"
SPEC = importlib.util.spec_from_file_location("sync_wordpress", MODULE_PATH)
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


def make_card(soup, slug, day):
    card = soup.new_tag("article", attrs={"class": "post-card"})
    link = soup.new_tag("a", attrs={"class": "post-card__image", "href": f"/artigos/{slug}/"})
    card.append(link)
    body = soup.new_tag("div", attrs={"class": "post-card__body"})
    eyebrow = soup.new_tag("p", attrs={"class": "eyebrow"})
    eyebrow.string = f"{day:02d}/11/2026 · 2 min de leitura"
    body.append(eyebrow)
    heading = soup.new_tag("h3")
    heading.string = slug
    body.append(heading)
    card.append(body)
    return card


def make_archive(cards):
    soup = BeautifulSoup(
        '<!doctype html><html><body><section class="archive-section">'
        '<div class="section-heading"><p class="eyebrow"></p><h2></h2></div>'
        '<div class="post-grid"></div><nav class="pagination"></nav>'
        '</section></body></html>',
        "html.parser",
    )
    for card in cards:
        soup.select_one(".post-grid").append(card)
    return soup


class ArchiveRebuildTests(unittest.TestCase):
    def test_preserves_all_existing_pages_and_rebuilds_pagination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "artigos"
            (archive / "pagina/2").mkdir(parents=True)
            (archive / "pagina/3").mkdir(parents=True)
            (archive / "pagina/4").mkdir(parents=True)
            all_cards = []
            for index in range(25):
                soup = BeautifulSoup("", "html.parser")
                all_cards.append(make_card(soup, f"post-{index + 1}", index + 1))
            sync.PUBLIC = root
            (archive / "index.html").write_text(str(make_archive(all_cards[:8])), encoding="utf-8")
            for page in range(2, 5):
                lo, hi = (page - 1) * 8, min(page * 8, len(all_cards))
                (archive / f"pagina/{page}/index.html").write_text(
                    str(make_archive(all_cards[lo:hi])), encoding="utf-8"
                )

            sync.rebuild_archives([])

            observed = []
            for path in [archive / "index.html"] + [
                archive / f"pagina/{n}/index.html" for n in range(2, 5)
            ]:
                parsed = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
                observed.extend(
                    a.get("href") for a in parsed.select(".post-card__image")
                )
            self.assertEqual(len(observed), 25)
            self.assertEqual(len(set(observed)), 25)
            page4 = BeautifulSoup(
                (archive / "pagina/4/index.html").read_text(encoding="utf-8"),
                "html.parser",
            )
            self.assertEqual(len(page4.select(".post-card")), 1)
            self.assertIn("PÁGINA 4 DE 4", page4.get_text(" ", strip=True))

    def test_replaces_existing_card_without_duplicating_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "artigos"
            (archive / "pagina/2").mkdir(parents=True)
            soup = BeautifulSoup("", "html.parser")
            cards = [make_card(soup, f"post-{n}", n) for n in range(1, 10)]
            (archive / "index.html").write_text(str(make_archive(cards[:8])), encoding="utf-8")
            (archive / "pagina/2/index.html").write_text(str(make_archive(cards[8:])), encoding="utf-8")
            replacement_soup = BeautifulSoup("", "html.parser")
            replacement = make_card(replacement_soup, "post-9", 30)
            sync.PUBLIC = root

            sync.rebuild_archives([replacement])

            rebuilt_pages = [archive / "index.html"] + sorted((archive / "pagina").glob("*/index.html"))
            matches = []
            for path in rebuilt_pages:
                parsed = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
                matches.extend(parsed.select('.post-card__image[href="/artigos/post-9/"]'))
            self.assertEqual(len(matches), 1)
            self.assertIn("30/11/2026", matches[0].find_parent("article").get_text(" ", strip=True))

    def test_removes_obsolete_generated_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "artigos"
            (archive / "pagina/2").mkdir(parents=True)
            (archive / "pagina/3").mkdir(parents=True)
            soup = BeautifulSoup("", "html.parser")
            (archive / "index.html").write_text(str(make_archive([make_card(soup, "only-post", 1)])), encoding="utf-8")
            (archive / "pagina/2/index.html").write_text(str(make_archive([])), encoding="utf-8")
            (archive / "pagina/3/index.html").write_text(str(make_archive([])), encoding="utf-8")
            sync.PUBLIC = root

            sync.rebuild_archives([])

            self.assertFalse((archive / "pagina/2/index.html").exists())
            self.assertFalse((archive / "pagina/3/index.html").exists())


class ContentNormalizationTests(unittest.TestCase):
    def test_srcset_localizes_each_candidate_and_keeps_descriptors(self):
        with patch.object(sync, "localize_image", side_effect=lambda url, slug: "/assets/" + url.rsplit("/", 1)[-1]):
            result = sync.localize_srcset("https://cdn.wordpress.com/a.jpg 1x, https://cdn.wordpress.com/b.jpg 2x", "demo")
        self.assertEqual(result, "/assets/a.jpg 1x, /assets/b.jpg 2x")

    def test_normalize_content_processes_img_and_source_attributes(self):
        with patch.object(sync, "localize_image", side_effect=lambda url, slug: "/assets/local.jpg"):
            with patch.object(sync, "localize_srcset", return_value="/assets/local.jpg 1x"):
                result = sync.normalize_content(
                    '<picture><source srcset="https://cdn.wordpress.com/a.jpg 1x">'
                    '<img src="https://cdn.wordpress.com/a.jpg" data-src="https://cdn.wordpress.com/b.jpg"></picture>',
                    "demo",
                )
        parsed = BeautifulSoup(result, "html.parser")
        self.assertEqual(parsed.img["src"], "/assets/local.jpg")
        self.assertEqual(parsed.img["data-src"], "/assets/local.jpg")
        self.assertEqual(parsed.source["srcset"], "/assets/local.jpg 1x")



class ImageDownloadValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        sync.PUBLIC = Path(self.temp.name)

    @staticmethod
    def png_payload():
        pixels = bytes((i * 73 + i // 7) % 256 for i in range(128 * 128 * 3))
        image = Image.frombytes("RGB", (128, 128), pixels)
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    @staticmethod
    def response_with(payload):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = payload
        # Deliberately incorrect MIME: the file signature must be authoritative.
        response.headers.get_content_type.return_value = "text/html"
        return response

    def test_rejects_small_placeholder_or_error_body(self):
        url = "https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/missing.webp"
        with patch.object(sync.urllib.request, "urlopen", return_value=self.response_with(b"x" * 928)):
            result = sync.localize_image(url, "demo")
        self.assertEqual(result, url)
        self.assertFalse((Path(self.temp.name) / "assets/images").exists())

    def test_detects_real_png_from_bytes_not_response_mime(self):
        url = "https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/real-image.png"
        payload = self.png_payload()
        with patch.object(sync.urllib.request, "urlopen", return_value=self.response_with(payload)):
            result = sync.localize_image(url, "demo")
        self.assertTrue(result.startswith("/assets/images/wp-"))
        self.assertTrue(result.endswith(".png"))
        saved = Path(self.temp.name) / result.lstrip("/")
        self.assertEqual(saved.read_bytes(), payload)

    def test_replaces_existing_invalid_placeholder_file(self):
        url = "https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/repaired.png"
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
        destination = Path(self.temp.name) / "assets/images" / f"wp-{digest}.png"
        destination.parent.mkdir(parents=True)
        destination.write_bytes(b"x" * 928)
        payload = self.png_payload()
        with patch.object(sync.urllib.request, "urlopen", return_value=self.response_with(payload)):
            result = sync.localize_image(url, "demo")
        self.assertEqual(result, f"/assets/images/wp-{digest}.png")
        self.assertEqual(destination.read_bytes(), payload)

    def test_rejects_html_even_when_url_ends_in_webp(self):
        url = "https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/fake.webp"
        html_body = b"<!doctype html><html><body>not an image</body></html>" * 80
        with patch.object(sync.urllib.request, "urlopen", return_value=self.response_with(html_body)):
            result = sync.localize_image(url, "demo")
        self.assertEqual(result, url)
        self.assertFalse((Path(self.temp.name) / "assets/images").exists())

if __name__ == "__main__":
    unittest.main()
