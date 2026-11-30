from pathlib import Path
import sys
import unittest

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sync_wordpress


class EditorialAndSocialTests(unittest.TestCase):
    def test_homepage_feature_uses_the_first_article_in_sorted_archive(self):
        archive = BeautifulSoup(
            (ROOT / "public/artigos/index.html").read_text(encoding="utf-8"),
            "html.parser",
        )
        featured = sync_wordpress.featured_data_from_archive(archive)
        self.assertIsNotNone(featured)
        self.assertEqual(featured["href"], "/artigos/magic-knight-rayearth/")
        self.assertIn("Magic Knight Rayearth", featured["title"])

    def test_current_homepage_feature_matches_the_latest_archive_article(self):
        archive = BeautifulSoup(
            (ROOT / "public/artigos/index.html").read_text(encoding="utf-8"),
            "html.parser",
        )
        home = BeautifulSoup(
            (ROOT / "public/index.html").read_text(encoding="utf-8"),
            "html.parser",
        )
        featured = sync_wordpress.featured_data_from_archive(archive)
        feature = home.select_one(".hero-feature")
        self.assertEqual(feature["href"], featured["href"])
        self.assertEqual(feature.select_one("img")["src"], featured["image"])
        self.assertEqual(feature.select_one("strong").get_text(" ", strip=True), featured["title"])

    def test_homepage_feature_updater_changes_link_image_date_and_title(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            archive_html = (
                '<section class="archive-section"><div class="post-grid"><article class="post-card">'
                '<a class="post-card__image" href="/artigos/novo-artigo/"><img src="/assets/new.webp" alt="Nova capa"></a>'
                '<div class="post-card__body"><p class="eyebrow">30/11/2026 · 5 min de leitura</p>'
                '<h3><a href="/artigos/novo-artigo/">Novo artigo</a></h3></div></article></div></section>'
            )
            home_html = (
                '<a class="hero-feature" href="/old/"><img src="/old.webp" alt="Antiga">'
                '<span class="hero-feature__text"><small>Data antiga</small><strong>Artigo antigo</strong></span></a>'
            )
            (root / "artigos").mkdir()
            (root / "artigos/index.html").write_text(archive_html, encoding="utf-8")
            (root / "index.html").write_text(home_html, encoding="utf-8")
            original_public = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                self.assertTrue(sync_wordpress.update_home_feature())
                updated = BeautifulSoup((root / "index.html").read_text(encoding="utf-8"), "html.parser")
                feature = updated.select_one(".hero-feature")
                self.assertEqual(feature["href"], "/artigos/novo-artigo/")
                self.assertEqual(feature.select_one("img")["src"], "/assets/new.webp")
                self.assertEqual(feature.select_one("small").get_text(strip=True), "30/11/2026 · 5 min de leitura")
                self.assertEqual(feature.select_one("strong").get_text(strip=True), "Novo artigo")
            finally:
                sync_wordpress.PUBLIC = original_public

    def test_social_profiles_and_article_share_controls_are_present(self):
        js = (ROOT / "public/assets/js/site.js").read_text(encoding="utf-8")
        for profile in (
            "https://www.facebook.com/bcentretenimentootaku",
            "https://www.instagram.com/bc_entretenimentootaku/",
            "https://www.threads.com/@bc_entretenimentootaku",
            "https://x.com/bcpain1988",
            "https://www.reddit.com/user/bcotaku1988/",
        ):
            self.assertIn(profile, js)
        self.assertIn("article-share", js)
        self.assertIn("Copiar link", js)
        self.assertIn("www.facebook.com/sharer/sharer.php", js)
        self.assertIn("www.reddit.com/submit", js)


    def test_sync_refreshes_shared_asset_versions_on_all_html_pages(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "artigos").mkdir()
            page = root / "artigos/index.html"
            page.write_text(
                '<html><head><link rel="stylesheet" href="/assets/css/style.css?v=6"></head>'
                '<body><script defer src="/assets/js/site.js"></script></body></html>',
                encoding="utf-8",
            )
            original_public = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                sync_wordpress.install_gtm_snippet()
                updated = page.read_text(encoding="utf-8")
                self.assertIn('/assets/css/style.css?v=7', updated)
                self.assertIn('/assets/js/site.js?v=2', updated)
                sync_wordpress.install_gtm_snippet()
                self.assertEqual(page.read_text(encoding="utf-8"), updated)
            finally:
                sync_wordpress.PUBLIC = original_public


if __name__ == "__main__":
    unittest.main()
