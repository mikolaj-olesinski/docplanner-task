import unittest
from decimal import Decimal

from sources import read_source


class FixtureSourceTests(unittest.TestCase):
    def test_sample_a_normalizes_localized_prices_and_rejects_missing_identity(self):
        batch = read_source("sample-a")
        self.assertEqual(batch.fetched, 3)
        self.assertEqual(batch.rejected, 1)
        self.assertEqual(
            batch.listings,
            [("a-1", "Kraków · 42 m²", Decimal("499000.50")), ("a-2", "Łódź · 50 m²", None)],
        )

    def test_sample_b_keeps_its_own_ids_and_parses_numeric_prices(self):
        batch = read_source("sample-b")
        self.assertEqual(batch.fetched, 2)
        self.assertEqual(batch.rejected, 0)
        self.assertEqual(
            batch.listings,
            [("a-1", "Poznań · 37 m²", Decimal("389000.00")), ("b-2", "Gdynia · 44 m²", None)],
        )

    def test_unrecognized_source_is_rejected(self):
        with self.assertRaises(KeyError):
            read_source("../private")
