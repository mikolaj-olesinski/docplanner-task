import threading
import unittest

from enrich import (
    MAX_CHARS,
    Extraction,
    enrichment_row,
    extract,
    is_budget_error,
    numbered,
    render_markdown,
    source_hash,
    split_units,
)

ORIGINAL = "Opis mieszkania:\n* Balkon od południa\n* Garaż w cenie\n\nCzynsz 650 zł."


class FakeMessage:
    usage_metadata = {"input_tokens": 120, "output_tokens": 80}


class FakeChain:
    def __init__(self, parsed=None, error=None):
        self.parsed, self.error, self.seen = parsed, error, None

    def invoke(self, inputs):
        self.seen = inputs
        if self.error:
            raise self.error
        return {"raw": FakeMessage(), "parsed": self.parsed, "parsing_error": None}


def words(text):
    import re

    return re.findall(r"\w+", text.lower())


class RenderTests(unittest.TestCase):
    def test_headings_bullets_and_paragraphs_keep_every_word(self):
        units = split_units(ORIGINAL)
        markdown = render_markdown(units, {1}, {2, 3})
        self.assertEqual(
            markdown,
            "**Opis mieszkania:**\n\n- Balkon od południa\n- Garaż w cenie\n\nCzynsz 650 zł.",
        )
        self.assertEqual(words(markdown), words(ORIGINAL))

    def test_stray_asterisks_in_the_text_cannot_break_the_bold_markers(self):
        self.assertEqual(
            render_markdown(split_units("**Okazja** teraz"), {1}, set()), "**Okazja teraz**"
        )

    def test_model_numbers_outside_the_text_are_ignored(self):
        self.assertEqual(render_markdown(split_units("Jedna linia"), {7}, {9}), "Jedna linia")

    def test_a_long_line_is_cut_at_sentences_and_joined_back_into_one_paragraph(self):
        text = " ".join(
            f"Zdanie numer {n} jest dość długie, żeby linia przekroczyła próg." for n in range(12)
        )
        units = split_units(text)
        self.assertGreater(len(units), 1)
        self.assertEqual(render_markdown(units, set(), set()), text)

    def test_text_past_the_size_limit_is_not_sent_but_still_rendered(self):
        text = "\n".join(f"Linia {n} " + "słowo " * 20 for n in range(200))
        units = split_units(text)
        sent = numbered(units)
        self.assertLess(len(sent), len(text))
        self.assertEqual(words(render_markdown(units, set(), set())), words(text))
        self.assertLessEqual(len(sent), MAX_CHARS + 200)


class ExtractTests(unittest.TestCase):
    def good(self):
        return Extraction(
            headings=[1],
            bullets=[2, 3],
            balcony=True,
            parking=True,
            monthly_fee_pln=650,
            highlights=[{"label": "Balkon", "value": "tak, południowy"}],
        )

    def test_valid_extraction_renders_markdown_and_counts_tokens(self):
        chain = FakeChain(self.good())
        outcome = extract(chain, 1, "Flat", ORIGINAL)
        self.assertIn("[2] * Balkon od południa", chain.seen["description"])
        self.assertTrue(outcome.markdown.startswith("**Opis mieszkania:**"))
        self.assertEqual((outcome.prompt_tokens, outcome.completion_tokens), (120, 80))
        self.assertEqual(outcome.source_hash, source_hash("Flat", ORIGINAL))
        row = enrichment_row(outcome, "m")
        self.assertEqual(row[2:4], ("succeeded", "m"))
        self.assertEqual(row[4], outcome.markdown)
        self.assertEqual(row[5:10], (True, True, None, 650, None))

    def test_model_failure_becomes_a_failed_row_not_an_exception(self):
        outcome = extract(FakeChain(error=TimeoutError("slow")), 7, "Flat", ORIGINAL)
        row = enrichment_row(outcome, "m")
        self.assertEqual((row[0], row[2], row[11]), (7, "failed", "TimeoutError: slow"))

    def test_an_exhausted_budget_is_not_a_failed_offer_and_stops_the_run(self):
        error = RuntimeError("Budget has been exceeded! Current cost: 5.01, Max budget: 5.0")
        stop = threading.Event()
        first = extract(FakeChain(error=error), 1, "Flat", ORIGINAL, stop)
        chain = FakeChain(self.good())
        second = extract(chain, 2, "Flat", ORIGINAL, stop)

        self.assertTrue(first.budget_exhausted and second.budget_exhausted)
        self.assertTrue(stop.is_set())
        self.assertIsNone(first.error)
        self.assertIsNone(chain.seen)  # the second offer never reached the model

    def test_only_budget_messages_count_as_budget_errors(self):
        self.assertTrue(is_budget_error(RuntimeError("Budget has been exceeded! Max budget: 5.0")))
        self.assertFalse(is_budget_error(TimeoutError("slow")))
        self.assertFalse(is_budget_error(ValueError("bad schema")))

    def test_unparsable_output_is_a_failure(self):
        self.assertIsNone(extract(FakeChain(parsed=None), 1, "Flat", ORIGINAL).extraction)

    def test_a_prose_answer_is_retried_once(self):
        class Flaky(FakeChain):
            def invoke(self, inputs):
                self.calls = getattr(self, "calls", 0) + 1
                return {
                    "raw": FakeMessage(),
                    "parsed": None if self.calls == 1 else self.parsed,
                    "parsing_error": None,
                }

        chain = Flaky(Extraction(balcony=True))
        self.assertTrue(extract(chain, 1, "Flat", ORIGINAL).extraction.balcony)
        self.assertEqual(chain.calls, 2)

    def test_schema_rejects_unknown_condition_and_negative_fee(self):
        with self.assertRaises(ValueError):
            Extraction(property_condition="great")
        with self.assertRaises(ValueError):
            Extraction(monthly_fee_pln=-1)


if __name__ == "__main__":
    unittest.main()
