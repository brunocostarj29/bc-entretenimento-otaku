from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]
ARTICLE = ROOT / "public/artigos/magic-knight-rayearth/index.html"
WORKFLOW = ROOT / ".github/workflows/sync-wordpress.yml"


class LocalArticleImagesTests(unittest.TestCase):
    def test_all_five_article_images_use_existing_local_assets(self):
        soup = BeautifulSoup(ARTICLE.read_text(encoding="utf-8"), "html.parser")
        images = soup.select(".article-content img")
        self.assertEqual(len(images), 5, "O artigo deve manter as cinco imagens internas.")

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
        pages = sorted((ROOT / "public" / "artigos").glob("*/index.html"))
        self.assertEqual(len(pages), 25, "A auditoria deve cobrir os 25 artigos publicados.")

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
