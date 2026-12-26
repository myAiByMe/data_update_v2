#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests anti-fuite webtoons (V2.27).

Valide :
  1. _fiche_est_scan_only : panneauScan seul → True ; fiche mixte
     (panneauAnime + panneauScan) → False ; leurres /*…*/ ignorés ;
     lien statique saison-N → False ; template oe- (oePanneauScan) → True ;
  2. scrape_anime lève AnimePageScanOnly sur une fiche webtoon pure SANS
     passer par le dump diag (une fiche webtoon n'est pas une anomalie) ;
  3. cartes fragment.php : le type lu dans la CLASSE du badge
     (as-badge-webtoon → filtrée, as-badge-anime → gardée), le texte de
     badge (V2.26) toujours géré, et anti-fuite bout-en-bout via
     fetch_all_catalogues.

Lancement : python3 -m unittest tests.test_scan_fiches -v
            (depuis la racine du repo Data_Update)
"""
import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scrap  # noqa: E402

SITE = "https://anime-sama.tv/"
SLUG_WT = "after-rebirth-i-used-mirror-reversal-for-vengeance"
URL_WT = f"{SITE}catalogue/{SLUG_WT}/"


# ── 1. Détecteur de fiche scan/webtoon pure ──────────────────────────────

class TestFicheEstScanOnly(unittest.TestCase):
    def test_webtoon_pur_panneau_scan(self):
        html = f'<html data-slug="{SLUG_WT}"><script>' \
               'panneauScan("Chapitre 1", "scan1/vf");' \
               'panneauScan("Chapitre 2", "scan1/vf");</script></html>'
        self.assertTrue(scrap._fiche_est_scan_only(html))

    def test_variants_fonction_scan(self):
        for call in ('panneauScanTome("T1", "scan1/vf")',
                     'panneauWebtoon("Ep 1", "webtoon1/vf")',
                     'oePanneauScan("Ch. 1", "scan1/vf")'):
            with self.subTest(call=call):
                self.assertTrue(scrap._fiche_est_scan_only(f"<script>{call}</script>"))

    def test_fiche_mixte_anime_plus_scan(self):
        # fool-night : 1 saison anime + panneauScan → PAS scan-only
        html = '<script>' \
               'panneauAnime("Saison 1", "saison1/vostfr");' \
               'panneauScan("Chapitre 1", "scan1/vf");</script>'
        self.assertFalse(scrap._fiche_est_scan_only(html))

    def test_leurre_commentaire_ignore(self):
        # anime-sama glisse des /*panneauAnime("nom","url")*/ de leurre :
        # une fiche webtoon avec ce leurre reste scan-only.
        html = '<script>/*panneauAnime("Saison 1", "saison1/vostfr");*/' \
               'panneauScan("Chapitre 1", "scan1/vf");</script>'
        self.assertTrue(scrap._fiche_est_scan_only(html))

    def test_lien_saison_statique_non_scan(self):
        # saisons en liens statiques (fallback S3) → fiche anime à
        # diagnostiquer, JAMAIS exclue par la détection scan.
        html = '<script>panneauScan("Chapitre 1", "scan1/vf");</script>' \
               '<a href="/catalogue/mon-anime/saison-1/vostfr/">S1</a>'
        self.assertFalse(scrap._fiche_est_scan_only(html))

    def test_sans_panneau_scan(self):
        self.assertFalse(scrap._fiche_est_scan_only("<html></html>"))
        self.assertFalse(scrap._fiche_est_scan_only(
            '<script>panneauAnime("Saison 1", "saison1/vostfr");</script>'))
        self.assertFalse(scrap._fiche_est_scan_only(""))


# ── 2. scrape_anime : AnimePageScanOnly sans dump diag ───────────────────

class FakeFicheClient:
    """Assez pour fetch_anime_page : get_with_meta → (html, url)."""

    def __init__(self, html):
        self.html = html

    async def get_with_meta(self, url, **kwargs):
        return self.html, url


FICHE_WEBTOON = f"""
<html><head><title>{SLUG_WT}</title></head><body>
<div class="oe-synopsis"><p id="synopsisText">Un manhua de vengeance.</p></div>
<script>
function panneauScan(nom, url) {{ window.location = OE_BASE + url; }}
panneauScan("Chapitre 1", "scan1/vf");
panneauScan("Chapitre 2", "scan1/vf");
</script></body></html>
"""


class TestScrapeAnimeScanOnly(unittest.TestCase):
    def setUp(self):
        scrap._diag_dump_state["count"] = 0

    def test_scrape_anime_leve_scan_only(self):
        cat = {"url": URL_WT, "name": "After Rebirth",
               "synopsis": "", "image_url": ""}
        client = FakeFicheClient(FICHE_WEBTOON)
        with self.assertRaises(scrap.AnimePageScanOnly):
            asyncio.run(scrap.scrape_anime(client, cat, 123))
        # PAS de dump diag pour une fiche webtoon (pas une anomalie)
        self.assertEqual(scrap._diag_dump_state["count"], 0)


# ── 3. Fragment : type dans la CLASSE des badges ─────────────────────────

class FakeClient:
    def __init__(self, responses):
        self.responses = responses
        self.req_count = 0

    async def get(self, url, **kwargs):
        self.req_count += 1
        return self.responses.get(url, "")


def frag_url(page: int) -> str:
    return f"{SITE}catalogue/fragment.php?page={page}"


def frag_badges_page() -> str:
    """1 carte webtoon (badge CLASSE), 1 anime (badge classe), 1 scans
    (badge TEXTE, V2.26), 1 sans badge (slug simple → défaut Anime)."""
    cards = (
        f'<a class="as-carte" data-nom="After Rebirth" '
        f'data-url="/catalogue/{SLUG_WT}/" data-img="/img/wt.jpg">'
        f'<span class="as-badge-webtoon">VOSTFR</span></a>'
        '<a class="as-carte" data-nom="Frieren" '
        'data-url="/catalogue/frieren/" data-img="/img/f.jpg">'
        '<span class="as-badge-anime">Anime</span></a>'
        '<a class="as-carte" data-nom="One Piece Scan" '
        'data-url="/catalogue/one-piece-scan/" data-img="/img/s.jpg">'
        '<span class="as-badge">Scans</span></a>'
        '<a class="as-carte" data-nom="Zenbleed" '
        'data-url="/catalogue/zenbleed/" data-img="/img/z.jpg"></a>'
    )
    return json.dumps({"liste": f'<div class="grid">{cards}</div>',
                       "total": 4, "pagination": ""})


class TestFragmentBadgesClasse(unittest.TestCase):
    def test_parse_fragment_cards_cats(self):
        entries = scrap._parse_fragment_cards(
            json.loads(frag_badges_page())["liste"], SITE)
        by_name = {e["name"]: e for e in entries}
        self.assertEqual(by_name["After Rebirth"]["categories"], {"Webtoon"})
        self.assertEqual(by_name["Frieren"]["categories"], {"Anime"})
        self.assertEqual(by_name["One Piece Scan"]["categories"], {"Scans"})
        self.assertEqual(by_name["Zenbleed"]["categories"], {"Anime"})

    def test_antifuite_bout_en_bout(self):
        # le webtoon ET le scan sont exclus du catalogue final
        client = FakeClient({frag_url(1): frag_badges_page()})
        entries = asyncio.run(scrap.fetch_all_catalogues(client, SITE))
        names = {e["name"] for e in entries}
        self.assertEqual(names, {"Frieren", "Zenbleed"})


if __name__ == "__main__":
    unittest.main()
