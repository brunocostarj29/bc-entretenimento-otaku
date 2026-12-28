from pathlib import Path
import re
import sys
import unittest

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sync_wordpress


class EditorialAndSocialTests(unittest.TestCase):
    def test_contact_page_exposes_whatsapp_channel_button(self):
        contact = (ROOT / "public/contato/index.html").read_text(encoding="utf-8")
        self.assertIn("Acessar canal do WhatsApp", contact)
        self.assertIn("https://whatsapp.com/channel/0029Vb9LRjh545us1UUjaE3L", contact)

    def test_homepage_feature_uses_the_first_article_in_sorted_archive(self):
        archive = BeautifulSoup(
            (ROOT / "public/artigos/index.html").read_text(encoding="utf-8"),
            "html.parser",
        )
        featured = sync_wordpress.featured_data_from_archive(archive)
        self.assertIsNotNone(featured)
        self.assertTrue(featured["href"].startswith("/artigos/"))
        self.assertTrue(featured["title"])

    def test_archive_rebuilder_includes_every_article_in_search_index(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "artigos/pagina/2").mkdir(parents=True)
            (root / "artigos/pagina/3").mkdir(parents=True)
            (root / "assets/js").mkdir(parents=True)

            for relative in (
                "artigos/index.html",
                "artigos/pagina/2/index.html",
                "artigos/pagina/3/index.html",
                "assets/js/posts-data.js",
            ):
                source = ROOT / "public" / relative
                destination = root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

            original_public = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                expected = {
                    post["slug"]
                    for post in sync_wordpress.load_post_data()
                    if post.get("slug")
                }
                sync_wordpress.rebuild_archives([], sync_wordpress.load_post_data())

                archive_paths = [root / "artigos/index.html"]
                archive_paths.extend(
                    sorted((root / "artigos/pagina").glob("*/index.html"))
                )
                found = set()

                for path in archive_paths:
                    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
                    for anchor in soup.select(".archive-section .post-card__image[href]"):
                        href = str(anchor.get("href", ""))
                        parts = href.strip("/").split("/")
                        if len(parts) == 2 and parts[0] == "artigos":
                            found.add(parts[1])

                self.assertSetEqual(found, expected)

                for archive_path in archive_paths:
                    archive_html = archive_path.read_text(encoding="utf-8")
                    self.assertNotIn("\\n", archive_html)

                page_four = BeautifulSoup(
                    (root / "artigos/pagina/4/index.html").read_text(encoding="utf-8"),
                    "html.parser",
                )
                self.assertEqual(
                    page_four.title.get_text(strip=True),
                    "Artigos — Página 4 — BC Entretenimento Otaku",
                )
                self.assertEqual(
                    page_four.select_one('link[rel="canonical"]')["href"],
                    "https://bcentretenimentootaku.com.br/artigos/pagina/4/",
                )
            finally:
                sync_wordpress.PUBLIC = original_public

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
        self.assertEqual(sync_wordpress.rendered_text(feature.select_one("strong").get_text(" ", strip=True)), sync_wordpress.rendered_text(featured["title"]))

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
            "https://x.com/bcpain_otaku",
        ):
            self.assertIn(profile, js)
        self.assertNotIn("https://t.me/BC_Staff_bot", js.split("const siteFooter=")[-1])
        self.assertNotIn("https://whatsapp.com/channel/0029Vb9LRjh545us1UUjaE3L", js)
        for outdated_profile in (
            "https://x.com/bcpain1988",
            "https://bsky.app/profile/bcpain1988.bsky.social",
            "https://www.reddit.com/user/bcentediado1988",
            "https://gravatar.com/brunocosta1988",
        ):
            self.assertNotIn(outdated_profile, js)
        self.assertIn("article-share", js)
        self.assertIn("Copiar link", js)
        self.assertIn("www.facebook.com/sharer/sharer.php", js)
        self.assertIn("t.me/BC_Staff_bot", js)
        self.assertIn("api.whatsapp.com/send", js)


    def test_hajime_editorial_review_preserves_article_images_and_featured_cover_is_separate(self):
        source = (
            '<h2><mark style="color:#ff0">História e personagens</mark></h2>'
            '<p>Veja a <a href="https://www.crunchyroll.com/pt-br/series/example">plataforma oficial</a>. '
            '<a href="https://criticalhits.com.br/referencia">Referência externa</a>.</p>'
            '<figure><img src="https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/2026/12/inline.jpg" alt=""></figure>'
        )
        reviewed = sync_wordpress.apply_hajime_editorial_review(source)
        self.assertIn("<img", reviewed)
        self.assertIn("<figure", reviewed)
        self.assertIn("inline.jpg", reviewed)
        self.assertNotIn("<mark", reviewed)
        self.assertIn("<h2>História e personagens</h2>", reviewed)
        self.assertIn("crunchyroll.com", reviewed)
        self.assertIn("criticalhits.com.br", reviewed)

    def test_normalize_content_cleans_untrusted_and_legacy_links(self):
        source = (
            '<p><a href="https://example.fandom.com/wiki/Personagem">'
            '<strong>Personagem</strong></a> e '
            '<a href="https://bcentretenimentootaku.com.br/2026/08/18/'
            'blue-lock-conheca-o-anime-de-futebol-que-conquistou-fas/">Blue Lock</a>'
            '</p><p>Assista na <a href="https://animesdigital.org/">Animes Digital</a>.</p><p></p>'
        )
        cleaned = sync_wordpress.normalize_content(source)
        self.assertNotIn("fandom.com", cleaned)
        self.assertIn("<strong>Personagem</strong>", cleaned)
        self.assertIn('href="/artigos/blue-lock-anime/"', cleaned)
        self.assertNotIn("<p></p>", cleaned)
        self.assertNotIn("Animes Digital", cleaned)
        self.assertNotIn("animesdigital.org", cleaned)

    def test_normalize_content_keeps_only_wordpress_hosted_images(self):
        source = (
            '<figure><img src="https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/2026/12/original.jpg"></figure>'
            '<figure><img src="https://criticalhits.com.br/wp-content/uploads/2025/05/external.jpg"></figure>'
            '<figure><img src="https://example.com/unrelated.jpg"></figure>'
        )
        cleaned = sync_wordpress.normalize_content(source)
        self.assertIn("original.jpg", cleaned)
        self.assertNotIn("external.jpg", cleaned)
        self.assertNotIn("unrelated.jpg", cleaned)


    def test_sync_refreshes_shared_asset_versions_and_limits_ads_to_content_pages(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "artigos").mkdir()
            archive = root / "artigos/index.html"
            archive.write_text(
                '<html><head><link rel="stylesheet" href="/assets/css/style.css?v=6"></head>'
                '<body><script defer src="/assets/js/site.js"></script></body></html>',
                encoding="utf-8",
            )
            article = root / "artigos/exemplo/index.html"
            article.parent.mkdir(parents=True)
            article.write_text(
                '<html><head></head><body><main>Conteúdo original</main></body></html>',
                encoding="utf-8",
            )
            legal = root / "termos-de-uso/index.html"
            legal.parent.mkdir(parents=True)
            legal.write_text(
                '<html><head></head><body><main>Termos</main></body></html>',
                encoding="utf-8",
            )

            original_public = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                sync_wordpress.install_gtm_snippet()

                archive_text = archive.read_text(encoding="utf-8")
                article_text = article.read_text(encoding="utf-8")
                legal_text = legal.read_text(encoding="utf-8")

                self.assertIn('/assets/css/style.css?v=7', archive_text)
                self.assertIn('/assets/js/site.js?v=6', archive_text)
                self.assertEqual(archive_text.count('adsbygoogle.js?client=ca-pub-7292980990333683'), 1)
                self.assertEqual(article_text.count('adsbygoogle.js?client=ca-pub-7292980990333683'), 1)
                self.assertEqual(legal_text.count('adsbygoogle.js?client=ca-pub-7292980990333683'), 1)

                for page_text in (archive_text, article_text, legal_text):
                    head = re.search(r'<head\b[^>]*>(.*?)</head>', page_text, flags=re.IGNORECASE | re.DOTALL)
                    self.assertIsNotNone(head)
                    self.assertEqual(head.group(1).count('adsbygoogle.js?client=ca-pub-7292980990333683'), 1)

                # Repeated synchronization must not duplicate or reposition the loader.
                sync_wordpress.install_gtm_snippet()
                self.assertEqual(archive.read_text(encoding="utf-8"), archive_text)
                self.assertEqual(article.read_text(encoding="utf-8"), article_text)
            finally:
                sync_wordpress.PUBLIC = original_public




    def test_feed_ads_are_inserted_inside_content_grids_not_sidebars(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "artigos/pagina/2").mkdir(parents=True)
            cards = "".join(
                f'<article class="post-card"><h2>Artigo {index}</h2></article>'
                for index in range(5)
            )
            home = root / "index.html"
            archive = root / "artigos/index.html"
            page_two = root / "artigos/pagina/2/index.html"
            for path, grid_class in (
                (home, "section--latest"),
                (archive, "archive-section"),
                (page_two, "archive-section"),
            ):
                path.write_text(
                    f'<html><body><aside class="sidebar">Barra lateral</aside>'
                    f'<section class="{grid_class}"><div class="post-grid">{cards}</div></section>'
                    f'</body></html>',
                    encoding="utf-8",
                )

            original_public = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                self.assertEqual(sync_wordpress.install_feed_ads(), 3)
                for path in (home, archive, page_two):
                    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
                    grid = soup.select_one(".post-grid")
                    self.assertEqual(len(grid.select(":scope > .feed-ad-slot")), 1)
                    ad = grid.select_one(".feed-ad-slot")
                    self.assertEqual(ad.get("aria-label"), "Publicidade")
                    self.assertEqual(ad.select_one("ins.adsbygoogle")["data-ad-slot"], "1897154458")
                    self.assertEqual(len(soup.select("aside .feed-ad-slot")), 0)
                sync_wordpress.install_feed_ads()
                for path in (home, archive, page_two):
                    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
                    self.assertEqual(len(soup.select(".post-grid > .feed-ad-slot")), 1)
            finally:
                sync_wordpress.PUBLIC = original_public


    def test_social_section_is_rendered_after_footer_navigation_and_before_copyright(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / "index.html"
            page.write_text(
                '<html><head></head><body><footer class="site-footer">'
                '<div class="container footer-top"><nav class="footer-links">'
                '<a href="/artigos/">Artigos</a></nav></div>'
                '<div class="container footer-bottom">Copyright</div>'
                '</footer></body></html>',
                encoding="utf-8",
            )
            original_public = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                sync_wordpress.install_gtm_snippet()
                soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
                footer = soup.select_one(".site-footer")
                children = [child for child in footer.children if getattr(child, "name", None)]
                classes = [child.get("class", []) for child in children]
                social_index = next(i for i, value in enumerate(classes) if "footer-social" in value)
                top_index = next(i for i, value in enumerate(classes) if "footer-top" in value)
                bottom_index = next(i for i, value in enumerate(classes) if "footer-bottom" in value)
                self.assertLess(top_index, social_index)
                self.assertLess(social_index, bottom_index)
                social = footer.select_one(".footer-social")
                self.assertEqual([a.get_text(strip=True) for a in social.select("a")], ["Facebook", "Instagram", "Threads", "X"])
                self.assertEqual(len(footer.select(".footer-social")), 1)
                sync_wordpress.install_gtm_snippet()
                again = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
                self.assertEqual(len(again.select(".footer-social")), 1)
            finally:
                sync_wordpress.PUBLIC = original_public

    def test_article_navigation_links_adjacent_posts_and_handles_boundaries(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory)
            articles = root / "artigos"
            (articles / "pagina/2").mkdir(parents=True)
            slugs = ("novo", "meio", "antigo")
            cards = []
            for slug in slugs:
                page = articles / slug / "index.html"
                page.parent.mkdir(parents=True)
                page.write_text('<html><body><article class="article">Texto</article><section class="related">Relacionados</section></body></html>', encoding="utf-8")
                cards.append('<article class="post-card"><a class="post-card__image" href="/artigos/' + slug + '/"></a><div class="post-card__body"><h3><a href="/artigos/' + slug + '/">' + slug + '</a></h3></div></article>')
            (articles / "index.html").write_text('<section class="archive-section"><div class="post-grid">' + ''.join(cards[:2]) + '</div></section>', encoding="utf-8")
            (articles / "pagina/2/index.html").write_text('<section class="archive-section"><div class="post-grid">' + cards[2] + '</div></section>', encoding="utf-8")
            original = sync_wordpress.PUBLIC
            try:
                sync_wordpress.PUBLIC = root
                self.assertEqual(sync_wordpress.update_article_navigation(), 3)
                newest = BeautifulSoup((articles / "novo/index.html").read_text(encoding="utf-8"), "html.parser")
                middle = BeautifulSoup((articles / "meio/index.html").read_text(encoding="utf-8"), "html.parser")
                oldest = BeautifulSoup((articles / "antigo/index.html").read_text(encoding="utf-8"), "html.parser")
                self.assertIsNone(newest.select_one(".article-pagination__newer"))
                self.assertEqual(newest.select_one(".article-pagination__older")["href"], "/artigos/meio/")
                self.assertEqual(middle.select_one(".article-pagination__newer")["href"], "/artigos/novo/")
                self.assertEqual(middle.select_one(".article-pagination__older")["href"], "/artigos/antigo/")
                self.assertEqual(oldest.select_one(".article-pagination__newer")["href"], "/artigos/meio/")
                self.assertIsNone(oldest.select_one(".article-pagination__older"))
            finally:
                sync_wordpress.PUBLIC = original


    def test_sensitive_anime_articles_use_neutral_cover_art_and_editorial_copy(self):
        for slug in ("ikkitousen-battle-vixens", "mato-seihei-no-slave", "bastard-ankoku-no-hakaishin"):
            asset = sync_wordpress.cover_asset_path(slug)
            self.assertIn(asset, (
                f"/assets/images/covers/{slug}.png",
                "/assets/images/placeholder.svg",
            ))
            self.assertTrue((ROOT / "public" / asset.lstrip("/")).is_file())

        source = (
            '<h2>O fanservice de Mato Seihei no Slave</h2>'
            '<p>A série utiliza elementos ecchi e fanservice como parte recorrente.</p>'
            '<figure class="wp-block-image"><img src="https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/2026/12/mato.jpg"></figure>'
            '<figure class="wp-block-image"><img src="https://bcentretenimentootakubr.wordpress.com/wp-content/uploads/2026/12/mato.jpg"></figure>'
        )
        reviewed = sync_wordpress.apply_ad_sense_editorial_review(
            source,
            "mato-seihei-no-slave",
        )
        self.assertNotIn("fanservice", reviewed.casefold())
        self.assertNotIn("ecchi", reviewed.casefold())
        self.assertIn("O tom visual e o humor da série", reviewed)
        self.assertEqual(reviewed.count("<figure"), 1)

        bastard_source = (
            '<p>Vale a pena? O humor grosseiro, a sexualização e a violência podem afastar parte do público.</p>'
            '<p>O conteúdo adulto merece ser mencionado antes de começar. A série inclui nudez e piadas grosseiras.</p>'
        )
        bastard_reviewed = sync_wordpress.apply_ad_sense_editorial_review(
            bastard_source,
            "bastard-ankoku-no-hakaishin",
        )
        self.assertNotIn("nudez", bastard_reviewed.casefold())
        self.assertNotIn("sexualização", bastard_reviewed.casefold())
        self.assertIn("humor de teor adulto", bastard_reviewed.casefold())

if __name__ == "__main__":
    unittest.main()
