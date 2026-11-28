import unittest

from enrich import MAX_CHARS, Extraction, extract, enrichment_row, preserves_text, source_hash

ORIGINAL = "Jasne mieszkanie. Balkon od południa, garaż w cenie.\n\nCzynsz 650 zł."


class FakeMessage:
    usage_metadata = {"input_tokens": 120, "output_tokens": 80}


class FakeChain:
    def __init__(self, parsed=None, error=None):
        self.parsed, self.error = parsed, error

    def invoke(self, _inputs):
        if self.error:
            raise self.error
        return {"raw": FakeMessage(), "parsed": self.parsed, "parsing_error": None}


class TextCheckTests(unittest.TestCase):
    def test_formatting_changes_pass_and_word_changes_fail(self):
        formatted = "Jasne mieszkanie.\n\n- Balkon od południa,\n- **garaż** w cenie.\n\nCzynsz 650 zł."
        self.assertTrue(preserves_text(ORIGINAL, formatted))
        self.assertFalse(preserves_text(ORIGINAL, formatted.replace("Jasne", "Piękne")))
        self.assertFalse(preserves_text(ORIGINAL, "Jasne mieszkanie."))


class ExtractTests(unittest.TestCase):
    def good(self, markdown=ORIGINAL):
        return Extraction(description_md=markdown, balcony=True, parking=True, monthly_fee_pln=650,
                          highlights=[{"label": "Balkon", "value": "tak, południowy"}])

    def test_valid_extraction_keeps_markdown_and_counts_tokens(self):
        outcome = extract(FakeChain(self.good("**Jasne** mieszkanie. Balkon od południa, garaż w cenie.\n\nCzynsz 650 zł.")),
                          1, "Flat", ORIGINAL)
        self.assertTrue(outcome.text_kept)
        self.assertEqual((outcome.prompt_tokens, outcome.completion_tokens), (120, 80))
        self.assertEqual(outcome.source_hash, source_hash("Flat", ORIGINAL))
        row = enrichment_row(outcome, "m")
        self.assertEqual(row[2:4], ("succeeded", "m"))
        self.assertEqual(row[5:10], (True, True, None, 650, None))

    def test_changed_wording_drops_the_markdown_but_keeps_the_facts(self):
        outcome = extract(FakeChain(self.good("Zupełnie inny tekst.")), 1, "Flat", ORIGINAL)
        row = enrichment_row(outcome, "m")
        self.assertFalse(outcome.text_kept)
        self.assertEqual((row[2], row[4], row[5]), ("succeeded", None, True))

    def test_long_text_gets_no_markdown(self):
        long_text = "słowo " * MAX_CHARS
        self.assertFalse(extract(FakeChain(self.good(long_text)), 1, "Flat", long_text).text_kept)

    def test_model_failure_becomes_a_failed_row_not_an_exception(self):
        outcome = extract(FakeChain(error=TimeoutError("slow")), 7, "Flat", ORIGINAL)
        row = enrichment_row(outcome, "m")
        self.assertEqual((row[0], row[2], row[11]), (7, "failed", "TimeoutError: slow"))

    def test_unparsable_output_is_a_failure(self):
        self.assertIsNone(extract(FakeChain(parsed=None), 1, "Flat", ORIGINAL).extraction)

    def test_schema_rejects_unknown_condition_and_negative_fee(self):
        with self.assertRaises(ValueError):
            Extraction(description_md="x", property_condition="great")
        with self.assertRaises(ValueError):
            Extraction(description_md="x", monthly_fee_pln=-1)


if __name__ == "__main__":
    unittest.main()
