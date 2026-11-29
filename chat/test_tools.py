import unittest

import httpx
import tools
from api import ListingsApi


def offer(id, **over):
    return {
        "id": id,
        "title": f"Oferta {id}",
        "city": "Kraków",
        "district": "Podgórze",
        "pricePln": 600000,
        "pricePerM2Pln": 15000,
        "areaM2": 40,
        "rooms": 2,
        "floor": 1,
        "market": "secondary",
        **over,
    }


OFFERS = {
    1: offer(
        1,
        features={
            "balcony": True,
            "parking": True,
            "elevator": None,
            "monthlyFeePln": 600,
            "condition": "good",
            "highlights": [],
        },
    ),
    2: offer(
        2,
        pricePln=640000,
        pricePerM2Pln=15500,
        areaM2=41.3,
        features={"balcony": True, "parking": False, "elevator": True},
    ),
    3: offer(3, district="Krowodrza", pricePln=900000, pricePerM2Pln=22000, areaM2=75, rooms=4),
    4: offer(4, district="Podgórze", pricePln=300000, pricePerM2Pln=None, areaM2=None, rooms=None),
}


def make_api(seen=None, fail=None, mine=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(dict(request.url.params))
        if request.url.path.startswith("/api/me"):
            if request.headers.get("cookie") != "listings_session=tok":
                return httpx.Response(
                    401, json={"title": "No session", "detail": "Start a session first."}
                )
            return httpx.Response(200, json=(mine or {}).get(request.url.path, []))
        if fail:
            return httpx.Response(
                fail, json={"title": "Bad", "detail": "minPrice must not exceed maxPrice."}
            )
        path = request.url.path
        if path == "/api/listings":
            size = int(request.url.params.get("pageSize", 20))
            items = list(OFFERS.values())[:size]
            return httpx.Response(
                200,
                json={
                    "items": items,
                    "page": 1,
                    "pageSize": size,
                    "totalItems": len(items),
                    "totalPages": 1,
                },
            )
        if path == "/api/listings/filters":
            return httpx.Response(200, json={"cities": ["Kraków"]})
        listing_id = int(path.rsplit("/", 1)[1])
        return (
            httpx.Response(200, json=OFFERS[listing_id])
            if listing_id in OFFERS
            else httpx.Response(404, json={"title": "Not found"})
        )

    return ListingsApi(
        httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api")
    )


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_filters_are_sent_under_the_api_names_and_booleans_as_text(self):
        seen = []
        await tools.search_listings(
            make_api(seen), min_price=400000, balcony=True, district=None, limit=3
        )
        self.assertEqual(seen[0], {"minPrice": "400000", "balcony": "true", "pageSize": "3"})

    async def test_unknown_filters_are_dropped(self):
        self.assertEqual(tools.api_params({"drop_table": 1, "city": "Kraków"}), {"city": "Kraków"})

    async def test_result_has_total_facts_and_links(self):
        result = await tools.search_listings(make_api(), limit=2)
        self.assertEqual(result["total"], 2)
        first = result["listings"][0]
        self.assertEqual(
            (first["id"], first["url"], first["features"]["balcony"]), (1, "/oferty/1", True)
        )
        self.assertNotIn("hint", result)

    async def test_empty_result_tells_the_model_not_to_invent_offers(self):
        api = make_api()

        async def empty(params):
            return {"items": [], "page": 1, "pageSize": 8, "totalItems": 0, "totalPages": 0}

        api.search = empty
        result = await tools.search_listings(api)
        self.assertEqual(result["listings"], [])
        self.assertIn("do not invent", result["hint"])

    async def test_api_refusal_becomes_data_the_model_can_read(self):
        result = await tools.search_listings(make_api(fail=400), min_price=9, max_price=1)
        self.assertEqual(result, {"error": "minPrice must not exceed maxPrice."})


class ListingTests(unittest.IsolatedAsyncioTestCase):
    async def test_unknown_id_is_an_error_not_an_exception(self):
        self.assertIn("error", await tools.get_listing(make_api(), 99))
        self.assertIn("error", await tools.get_listing_text(make_api(), 99))

    async def test_missing_facts_stay_null(self):
        result = await tools.get_listing(make_api(), 1)
        self.assertIsNone(result["features"]["elevator"])

    async def test_text_is_cut_and_flagged(self):
        api = make_api()
        OFFERS[1]["description"] = "x" * 50
        try:
            result = await tools.get_listing_text(api, 1, max_chars=10)
        finally:
            del OFFERS[1]["description"]
        self.assertEqual((len(result["description"]), result["truncated"]), (10, True))


class CompareTests(unittest.IsolatedAsyncioTestCase):
    async def test_best_values_are_computed_in_code_and_nulls_are_skipped(self):
        result = await tools.compare_listings(make_api(), [1, 3, 4])
        self.assertEqual(
            result["best"], {"lowest_price": 4, "lowest_price_per_m2": 1, "largest_area": 3}
        )
        elevator = next(r for r in result["rows"] if r["field"] == "Winda")
        self.assertEqual(elevator["values"], {"1": None, "3": None, "4": None})

    async def test_needs_two_to_four_distinct_offers(self):
        self.assertIn("error", await tools.compare_listings(make_api(), [1, 1]))
        self.assertIn("error", await tools.compare_listings(make_api(), [1, 2, 3, 4, 5]))
        self.assertIn("error", await tools.compare_listings(make_api(), [1, 99]))


class SimilarTests(unittest.IsolatedAsyncioTestCase):
    async def test_closest_offer_ranks_first_with_reasons(self):
        result = await tools.find_similar(make_api(), 1, limit=3)
        self.assertEqual(result["similar"][0]["id"], 2)
        self.assertNotIn(1, [s["id"] for s in result["similar"]])
        self.assertIn("ta sama dzielnica (Podgórze)", result["similar"][0]["why"])
        self.assertIn("oba mają: balkon", result["similar"][0]["why"])

    async def test_missing_values_score_zero_instead_of_matching(self):
        score, why = tools.similarity(
            {"district": None, "rooms": None}, {"district": None, "rooms": None}
        )
        self.assertEqual((score, why), (0.0, []))


class StatsTests(unittest.IsolatedAsyncioTestCase):
    async def test_medians_skip_missing_values_and_split_by_district(self):
        result = await tools.price_stats(make_api())
        self.assertEqual(result["count"], 4)
        self.assertEqual(result["matching_offers"], 4)
        self.assertFalse(result["partial"])
        self.assertEqual(result["median_price_pln"], 620000)
        self.assertEqual(result["median_price_per_m2_pln"], 15500)
        podgorze = next(d for d in result["by_district"] if d["district"] == "Podgórze")
        self.assertEqual(podgorze["count"], 3)

    async def test_no_split_when_a_district_is_given(self):
        self.assertNotIn("by_district", await tools.price_stats(make_api(), district="Podgórze"))


class MyOffersTests(unittest.IsolatedAsyncioTestCase):
    async def test_favorites_are_read_with_the_users_token_and_enriched_with_facts(self):
        api = make_api(mine={"/api/me/favorites": [OFFERS[1], OFFERS[3]]})
        result = await tools.my_favorites(api, "tok")
        self.assertEqual([x["id"] for x in result["listings"]], [1, 3])
        self.assertEqual(result["listings"][0]["features"]["balcony"], True)

    async def test_no_favorites_gives_a_hint_instead_of_an_empty_answer(self):
        result = await tools.my_favorites(make_api(), "tok")
        self.assertEqual(result["total"], 0)
        self.assertIn("not saved", result["hint"])

    async def test_without_a_token_or_with_a_wrong_one_the_tools_refuse(self):
        self.assertIn("error", await tools.my_favorites(make_api(), None))
        self.assertIn("error", await tools.recommend_for_me(make_api(), None))
        self.assertEqual(
            await tools.my_favorites(make_api(), "other"), {"error": "Start a session first."}
        )

    async def test_recommendations_keep_the_score_and_the_reasons(self):
        recommended = [
            {
                "listing": OFFERS[2],
                "score": 8.1,
                "similarTo": 1,
                "reasons": ["ta sama dzielnica (Podgórze)"],
            }
        ]
        result = await tools.recommend_for_me(
            make_api(mine={"/api/me/recommendations": recommended}), "tok"
        )
        self.assertEqual(result["recommended"][0]["id"], 2)
        self.assertEqual(
            (result["recommended"][0]["score"], result["recommended"][0]["similar_to_favorite"]),
            (8.1, 1),
        )
        self.assertEqual(result["recommended"][0]["why"], ["ta sama dzielnica (Podgórze)"])
        self.assertEqual((await tools.recommend_for_me(make_api(), "tok"))["total"], 0)


if __name__ == "__main__":
    unittest.main()
