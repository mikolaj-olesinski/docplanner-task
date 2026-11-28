"""LLM enrichment: tidy Markdown text and structured facts from each offer description.

One model call per offer returns a validated `Extraction`. The result is stored once, so the
API and the pages never call the model. Unknown facts stay None (NULL in MySQL).
"""

import argparse
import hashlib
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from pipeline import ENRICH_QUEUE, ENRICH_TASK, app, database

LOGGER = logging.getLogger(__name__)
MODEL_ALIAS = "listings-llm"
THREADS = 4
# Offers longer than this are cut before sending; a cut text cannot be checked, so it gets no Markdown.
MAX_CHARS = 6000

SYSTEM_PROMPT = """You process one Polish real estate offer. Return the requested fields.

description_md: the offer description with Markdown formatting only. Keep EVERY word, in the same order and with the same spelling.
Do not translate, summarize, correct, add or remove words. You may split paragraphs, turn enumerations into "- " bullet lists
and make short section labels bold with **. Do not use numbered lists, headings or tables.

Facts: fill balcony, parking, elevator, monthly_fee_pln and property_condition only when the text says so explicitly.
Use null when the text does not mention it. "No balcony" is false; silence is null. Balcony includes loggia and terrace.
Parking is true for a garage place, a parking space or an underground place. monthly_fee_pln is the monthly rent
for the building (czynsz administracyjny) in PLN, as a number.
property_condition: to_renovate (do remontu), good (dobry stan), renovated (po remoncie), new (stan deweloperski or new build).

highlights: up to 8 short label/value pairs in Polish for a "key features" table, using only facts from the text
(e.g. Balkon: tak, południowy; Ogrzewanie: miejskie). Do not repeat price, area or rooms."""


class Highlight(BaseModel):
    label: str = Field(max_length=40)
    value: str = Field(max_length=120)


class Extraction(BaseModel):
    description_md: str
    balcony: bool | None = None
    parking: bool | None = None
    elevator: bool | None = None
    monthly_fee_pln: int | None = Field(default=None, ge=0, le=100_000)
    property_condition: Literal["to_renovate", "good", "renovated", "new"] | None = None
    highlights: list[Highlight] = Field(default_factory=list, max_length=8)


@dataclass
class Outcome:
    listing_id: int
    source_hash: str
    extraction: Extraction | None = None
    text_kept: bool = False
    error: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


def words(text):
    return re.findall(r"\w+", text.lower())


def preserves_text(original, markdown):
    """True when Markdown only added formatting: the same words in the same order."""
    return words(original) == words(markdown)


def source_hash(title, description):
    return hashlib.sha256(f"{title}\n{description}".encode()).hexdigest()


def build_chain():
    # Imported here so the import worker image loads without the LLM libraries being exercised.
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(
        model=MODEL_ALIAS,
        base_url=os.environ.get("LITELLM_URL", "http://litellm:4000/v1"),
        api_key=os.environ["LITELLM_MASTER_KEY"],
        temperature=0,
        timeout=90,
        max_retries=1,
        # DeepSeek defaults to thinking mode, which rejects a forced tool choice and costs tokens we do not need here.
        extra_body={"thinking": {"type": "disabled"}},
    )
    prompt = ChatPromptTemplate.from_messages([("system", SYSTEM_PROMPT), ("human", "Title: {title}\n\nDescription:\n{description}")])
    return prompt | model.with_structured_output(Extraction, method="function_calling", include_raw=True)


def extract(chain, listing_id, title, description):
    """Run one offer through the chain. Never raises: a failure is returned as an outcome."""
    digest = source_hash(title, description)
    try:
        result = chain.invoke({"title": title, "description": description[:MAX_CHARS]})
        parsed = result["parsed"]
        if parsed is None:
            raise ValueError(f"Model output did not match the schema: {result.get('parsing_error')}")
        usage = getattr(result["raw"], "usage_metadata", None) or {}
        outcome = Outcome(listing_id, digest, parsed, prompt_tokens=usage.get("input_tokens", 0),
                          completion_tokens=usage.get("output_tokens", 0))
        outcome.text_kept = len(description) <= MAX_CHARS and preserves_text(description, parsed.description_md)
        return outcome
    except Exception as exc:  # One bad offer must not stop the batch.
        LOGGER.warning("Enrichment failed for listing %s: %s", listing_id, exc)
        return Outcome(listing_id, digest, error=f"{type(exc).__name__}: {exc}"[:255])


UPSERT = """
    INSERT INTO listing_enrichment
        (listing_id, source_hash, status, model, description_md, balcony, parking, elevator, monthly_fee_pln,
         property_condition, highlights, error_message, prompt_tokens, completion_tokens)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) AS new
    ON DUPLICATE KEY UPDATE
        source_hash = new.source_hash, status = new.status, model = new.model, description_md = new.description_md,
        balcony = new.balcony, parking = new.parking, elevator = new.elevator, monthly_fee_pln = new.monthly_fee_pln,
        property_condition = new.property_condition, highlights = new.highlights, error_message = new.error_message,
        prompt_tokens = new.prompt_tokens, completion_tokens = new.completion_tokens, enriched_at = CURRENT_TIMESTAMP(3)
"""


def enrichment_row(outcome, model):
    found = outcome.extraction
    if found is None:
        return (outcome.listing_id, outcome.source_hash, "failed", model, None, None, None, None, None, None, None,
                outcome.error, 0, 0)
    highlights = json.dumps([item.model_dump() for item in found.highlights], ensure_ascii=False)
    return (outcome.listing_id, outcome.source_hash, "succeeded", model,
            found.description_md if outcome.text_kept else None,
            found.balcony, found.parking, found.elevator, found.monthly_fee_pln, found.property_condition,
            highlights, None, outcome.prompt_tokens, outcome.completion_tokens)


def pending(cursor, limit=None):
    """Offers with a description that were never enriched or whose text changed since."""
    cursor.execute(
        "SELECT l.id, l.title, l.description, e.source_hash, e.status FROM listings l "
        "LEFT JOIN listing_enrichment e ON e.listing_id = l.id WHERE l.description IS NOT NULL ORDER BY l.id"
    )
    rows = [
        (listing_id, title, description)
        for listing_id, title, description, stored_hash, status in cursor.fetchall()
        if stored_hash != source_hash(title, description) or status != "succeeded"
    ]
    return rows[:limit] if limit else rows


def run(run_id, chain=None, limit=None, model=None):
    """Enrich every pending offer and record the run. Returns the counts."""
    started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    model = model or os.environ.get("LITELLM_MODEL", MODEL_ALIAS)
    with database() as connection, connection.cursor() as cursor:
        work = pending(cursor, limit)
    chain = chain or (build_chain() if work else None)
    with ThreadPoolExecutor(THREADS) as pool:
        outcomes = list(pool.map(lambda item: extract(chain, *item), work))

    with database() as connection, connection.cursor() as cursor:
        if outcomes:
            cursor.executemany(UPSERT, [enrichment_row(outcome, model) for outcome in outcomes])
        counts = {
            "selected": len(outcomes),
            "succeeded": sum(outcome.extraction is not None for outcome in outcomes),
            "failed": sum(outcome.extraction is None for outcome in outcomes),
            "text_rejected": sum(outcome.extraction is not None and not outcome.text_kept for outcome in outcomes),
            "prompt_tokens": sum(outcome.prompt_tokens for outcome in outcomes),
            "completion_tokens": sum(outcome.completion_tokens for outcome in outcomes),
        }
        cursor.execute(
            "INSERT INTO enrichment_runs (id, selected, succeeded, failed, text_rejected, prompt_tokens, "
            "completion_tokens, model, started_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (run_id, *counts.values(), model, started_at),
        )
        connection.commit()
    return counts


@app.task(name=ENRICH_TASK, bind=True, acks_late=True, max_retries=0)
def enrich_pending(self, limit=None):
    return run(self.request.id, limit=limit)


def enqueue(limit=None):
    with app.producer_or_acquire() as producer:
        return enrich_pending.apply_async(args=(limit,), queue=ENRICH_QUEUE, routing_key=ENRICH_QUEUE, producer=producer).id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Queue enrichment of offers that are new or changed.")
    parser.add_argument("--limit", type=int, help="process at most this many offers")
    print(enqueue(parser.parse_args().limit or None))
