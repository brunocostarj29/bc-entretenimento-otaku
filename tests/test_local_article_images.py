from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
ARTICLE = ROOT / "public/artigos/magic-knight-rayearth/index.html"
WORKFLOW = ROOT / ".github/workflows/sync-wordpress.yml"


class LocalArticleImagesTests(unittest.TestCase):
    def test_rayearth_keeps_only_wordpress_images_as_local_assets(self):
        soup = BeautifulSoup(ARTICLE.read_text(encoding="utf-8"), "html.parser")
        images = soup.select(".article-content img")
        self.assertGreater(len(images), 0, "O artigo deve preservar as imagens que existem no WordPress.")
        for image in images:
            self.assertRegex(
                image.get("src", ""),
                r"^/assets/images/editorial/magic-knight-rayearth-wp-",
                "Imagens internas devem ser cópias locais de arquivos do WordPress.",
            )

        for image in images:
            for attribute in ("src", "data-orig-file", "data-large-file"):
                value = image.get(attribute)
                if not value:
                    continue
                parsed = urlsplit(value)
                self.assertFalse(parsed.scheme or parsed.netloc, f"{attribute} ainda é remoto: {value}")
                self.assertTrue(parsed.path.startswith("/assets/images/"), f"Caminho inesperado: {value}")
                self.assertTrue((ROOT / "public" / parsed.path.lstrip("/")).is_file(), f"Arquivo ausente: {value}")

            srcset = image.get("srcset", "")
            for candidate in re.split(r",\s*", srcset):
                if not candidate.strip():
                    continue
                value = candidate.strip().split()[0]
                parsed = urlsplit(value)
                self.assertFalse(parsed.scheme or parsed.netloc, f"srcset ainda é remoto: {value}")
                self.assertTrue(parsed.path.startswith("/assets/images/"), f"srcset inesperado: {value}")
                self.assertTrue((ROOT / "public" / parsed.path.lstrip("/")).is_file(), f"Arquivo srcset ausente: {value}")

    def test_all_article_pages_use_existing_local_image_assets(self):
        pages = sorted(
            page
            for page in (ROOT / "public" / "artigos").glob("*/index.html")
            if page.parent.name != "pagina"
        )
        posts_data = (ROOT / "public" / "assets" / "js" / "posts-data.js").read_text(encoding="utf-8")
        match = re.search(r"window\.BC_POSTS\s*=\s*(\[.*\])\s*;?", posts_data, re.DOTALL)
        self.assertIsNotNone(match, "O índice de artigos deve conter window.BC_POSTS.")
        posts = __import__("json").loads(match.group(1))
        page_slugs = {page.parent.name for page in pages}
        post_slugs = {post["slug"] for post in posts}
        self.assertEqual(page_slugs, post_slugs, "Cada artigo do índice deve ter sua própria página estática, sem contar páginas de paginação.")

        for page in pages:
            soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
            images = soup.select(".article-hero img, .article-content img, section.related img")
            self.assertTrue(images, f"Nenhuma imagem encontrada em {page}")

            for image in images:
                for attribute in ("src",):
                    value = image.get(attribute)
                    if not value:
                        continue
                    parsed = urlsplit(value)
                    self.assertFalse(
                        parsed.scheme or parsed.netloc,
                        f"{page}: {attribute} ainda é remoto: {value}",
                    )
                    self.assertTrue(
                        parsed.path.startswith("/assets/images/"),
                        f"{page}: caminho inesperado: {value}",
                    )
                    self.assertTrue(
                        (ROOT / "public" / parsed.path.lstrip("/")).is_file(),
                        f"{page}: arquivo de imagem ausente: {value}",
                    )

                for candidate in re.split(r",\s*", image.get("srcset", "")):
                    if not candidate.strip():
                        continue
                    value = candidate.strip().split()[0]
                    parsed = urlsplit(value)
                    self.assertFalse(
                        parsed.scheme or parsed.netloc,
                        f"{page}: srcset ainda é remoto: {value}",
                    )
                    self.assertTrue(
                        (ROOT / "public" / parsed.path.lstrip("/")).is_file(),
                        f"{page}: arquivo srcset ausente: {value}",
                    )

    def test_each_article_keeps_its_own_local_featured_cover(self):
        posts_data = (ROOT / "public" / "assets" / "js" / "posts-data.js").read_text(encoding="utf-8")
        match = re.search(r"window\.BC_POSTS\s*=\s*(\[.*\])\s*;?", posts_data, re.DOTALL)
        self.assertIsNotNone(match, "O índice de artigos deve conter window.BC_POSTS.")
        posts = __import__("json").loads(match.group(1))
        self.assertGreater(len(posts), 0, "O índice deve conter artigos sincronizados.")

        for post in posts:
            slug = post["slug"]
            cover_filenames = [f"{slug}.png"]
            available_cover = next(
                (
                    f"/assets/images/covers/{filename}"
                    for filename in cover_filenames
                    if (ROOT / "public" / "assets" / "images" / "covers" / filename).is_file()
                    and (ROOT / "public" / "assets" / "images" / "covers" / filename).stat().st_size > 4096
                ),
                None,
            )
            expected = available_cover or "/assets/images/placeholder.svg"
            self.assertEqual(post["hero_local"], expected, f"Capa incorreta associada a {slug}.")
            self.assertTrue((ROOT / "public" / expected.lstrip("/")).is_file(), f"Arquivo de capa ausente: {expected}")

            page = ROOT / "public" / "artigos" / slug / "index.html"
            soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
            hero = soup.select_one(".article-hero img")
            self.assertIsNotNone(hero, f"Imagem destacada ausente em {slug}.")
            self.assertEqual(hero.get("src"), expected, f"A capa da página não corresponde ao artigo {slug}.")


    def test_sync_script_removes_legacy_remote_image_attributes(self):
        script = (ROOT / "scripts" / "sync_wordpress.py").read_text(encoding="utf-8")
        for attribute in ("srcset", "data-src", "data-orig-file", "data-large-file"):
            self.assertIn(f'"{attribute}"', script)

    def test_recurring_workflow_does_not_extract_the_old_bundle(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("unzip -o -q setup-bundle.zip", workflow)
        self.assertRegex(workflow, r"(?m)^  push:")
        self.assertIn("python -m unittest discover -s tests -v", workflow)


if __name__ == "__main__":
    unittest.main()
