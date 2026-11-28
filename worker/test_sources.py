import unittest
from datetime import datetime
from decimal import Decimal
from unittest import mock

import sources
from listing import MAX_PHOTOS, clean_text, decimal, floor, photo_urls, rooms
from sources import SOURCES, read_source, sample
from web import SourceUnavailable


class NormalizationTests(unittest.TestCase):
    def test_numbers_accept_machine_and_comma_forms_and_reject_noise(self):
        self.assertEqual(decimal("44.47"), Decimal("44.47"))
        self.assertEqual(decimal("44,47"), Decimal("44.47"))
        self.assertEqual(decimal(569000), Decimal("569000.00"))
        self.assertIsNone(decimal("ask"))
        self.assertIsNone(decimal(0))
        self.assertIsNone(decimal(None))

    def test_rooms_and_floors_map_source_codes(self):
        self.assertEqual([rooms("2"), rooms("two"), rooms("TWO"), rooms("more")], [2, 2, 2, None])
        self.assertEqual(
            [floor("floor_3"), floor("ground_floor"), floor("floor_0"), floor("cellar")],
            [3, 0, 0, None],
        )

    def test_description_html_becomes_plain_paragraphs(self):
        self.assertEqual(clean_text("A<br><br>B <b>bold</b>&nbsp;text"), "A\n\nB bold text")
        self.assertIsNone(clean_text("<br />"))


class RobustnessTests(unittest.TestCase):
    def test_lists_and_paragraphs_keep_their_boundaries(self):
        self.assertEqual(clean_text("<ul><li>Balkon</li><li>Garaż</li></ul>"), "Balkon\nGaraż")
        self.assertEqual(clean_text("<p>A</p><p>B</p>"), "A\n\nB")

    def test_non_finite_numbers_are_missing(self):
        self.assertIsNone(decimal("NaN"))
        self.assertIsNone(decimal("Infinity"))

    def test_one_unavailable_detail_page_does_not_fail_the_run(self):
        slugs = ["a", "b", "c"]

        def fetch(slug):
            if slug == "b":
                raise SourceUnavailable("gone")
            return {"slug": slug}

        with (
            mock.patch.object(sources.otodom, "search_slugs", return_value=slugs),
            mock.patch.object(sources.otodom, "fetch_offer", side_effect=fetch),
            mock.patch.object(sources.otodom, "parse_offer", side_effect=lambda r: r["slug"]),
        ):
            batch = read_source("otodom")
        self.assertEqual((batch.fetched, batch.rejected), (3, 1))
        self.assertEqual(sorted(batch.listings), ["a", "c"])


class PhotoUrlTests(unittest.TestCase):
    def test_urls_get_one_cdn_size_lose_duplicates_and_are_capped(self):
        base = "https://ireland.apollo.olxcdn.com/v1/files/a/image"
        self.assertEqual(
            photo_urls([base, base + ";s=184x138", "http://insecure/x", None]),
            [base + ";s=1280x1024"],
        )
        many = [f"https://cdn.example/{n}/image" for n in range(MAX_PHOTOS + 5)]
        self.assertEqual(len(photo_urls(many)), MAX_PHOTOS)


class OtodomFixtureTests(unittest.TestCase):
    def test_offers_are_normalized_and_an_offer_without_id_is_rejected(self):
        batch = read_source("otodom", offline=True)
        self.assertEqual((batch.fetched, batch.rejected, len(batch.listings)), (3, 1, 2))

        first, cross_listed = batch.listings
        self.assertEqual(first.external_id, "9000001")
        self.assertEqual((first.city, first.district), ("Kraków", "Stare Miasto"))
        self.assertEqual(
            (first.price_pln, first.area_m2, first.rooms, first.floor),
            (Decimal("569000.00"), Decimal("50.00"), 2, 2),
        )
        self.assertEqual(
            first.description,
            "Bright flat after renovation.\n\nSecond floor, balcony facing south.",
        )
        self.assertEqual(first.published_at, datetime(2026, 11, 20, 8, 30))
        self.assertEqual((first.market, first.advertiser_type), ("secondary", "private"))
        self.assertIsNone(first.cross_listing_ref)
        self.assertEqual(
            first.photo_urls,
            [
                "https://ireland.apollo.olxcdn.com/v1/files/synthetic-otodom-1/image;s=1280x1024",
                "https://ireland.apollo.olxcdn.com/v1/files/synthetic-otodom-2/image;s=1280x1024",
            ],
        )
        self.assertEqual(cross_listed.photo_urls, [])

        self.assertEqual(
            cross_listed.url, "https://www.otodom.pl/pl/oferta/synthetic-cross-listed-ID0002"
        )
        self.assertIsNone(cross_listed.price_pln)
        self.assertIsNone(cross_listed.rooms)
        self.assertEqual(cross_listed.floor, 0)
        self.assertEqual(cross_listed.cross_listing_ref, "olx:8000002")
        self.assertEqual(cross_listed.published_at, datetime(2026, 11, 21, 9, 0))


class OlxFixtureTests(unittest.TestCase):
    def test_offers_are_normalized_and_foreign_currency_is_not_stored_as_pln(self):
        batch = read_source("olx", offline=True)
        self.assertEqual((batch.fetched, batch.rejected), (2, 0))

        studio, new_build = batch.listings
        self.assertEqual(
            (studio.external_id, studio.city, studio.district),
            ("8000001", "Kraków", "Prądnik Czerwony"),
        )
        self.assertEqual(
            (studio.price_pln, studio.area_m2, studio.rooms, studio.floor),
            (Decimal("399000.00"), Decimal("28.50"), 1, 4),
        )
        self.assertEqual(studio.description, "Studio, 28,5 m2.\n\nAvailable from January.")
        self.assertEqual(studio.advertiser_type, "private")
        self.assertTrue(studio.source_fields["approximateLocation"])
        self.assertEqual(
            studio.photo_urls,
            ["https://ireland.apollo.olxcdn.com:443/v1/files/synthetic-olx-1/image;s=1280x1024"],
        )

        self.assertIsNone(new_build.price_pln)
        self.assertIsNone(new_build.description)
        self.assertIsNone(new_build.district)
        self.assertEqual((new_build.rooms, new_build.floor, new_build.market), (3, 17, "primary"))


class RegistryTests(unittest.TestCase):
    def test_each_source_has_its_own_queue(self):
        self.assertEqual(len({source.queue for source in SOURCES.values()}), len(SOURCES))

    def test_sample_is_repeatable(self):
        pool = list(range(100))
        self.assertEqual(sample(pool, 10), sample(pool, 10))
        self.assertEqual(len(set(sample(pool, 10))), 10)

    def test_unrecognized_source_is_rejected(self):
        with self.assertRaises(KeyError):
            read_source("../private", offline=True)
