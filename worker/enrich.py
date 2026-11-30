"""LLM enrichment: Markdown layout and structured facts from each offer description.

One model call per offer returns a validated `Extraction`. The result is stored once, so the
API and the pages never call the model. Unknown facts stay None (NULL in MySQL).
"""

import argparse
import hashlib
import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from pipeline import ENRICH_QUEUE, ENRICH_TASK, app, database
from pydantic import BaseModel, Field

LOGGER = logging.getLogger(__name__)
MODEL_ALIAS = "listings-llm"
THREADS = 4
ATTEMPTS = 2
# Only this much of a description is sent to the model; the rest is shown as plain paragraphs.
MAX_CHARS = 6000

SYSTEM_PROMPT = """You process one Polish real estate offer. The description is given as numbered lines like "[3] text".

Layout: say which line numbers are section headings (a short label such as "Lokalizacja:" or "OPIS MIESZKANIA") and which
are items of an enumeration (features, rooms, equipment, one per line). Every other line is a normal paragraph. You never
rewrite the text; the program formats it from your line numbers.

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
    headings: list[int] = Field(
        default_factory=list, description="Numbers of lines that are section headings"
    )
    bullets: list[int] = Field(
        default_factory=list, description="Numbers of lines that are items of an enumeration"
    )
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
    markdown: str | None = None
    error: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    # The gateway refused the call because its spending limit is used up. Not a failure of the offer.
    budget_exhausted: bool = False


def is_budget_error(error):
    """LiteLLM answers 'Budget has been exceeded! Current cost: ..., Max budget: ...' once the spending limit is used up."""
    text = str(error).lower()
    return "budget" in text and "exceed" in text


BULLET_MARKER = re.compile(r"^[\s\-*•·–]+")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
LONG_LINE = 400


@dataclass
class Unit:
    text: str
    # False for a sentence cut from a long line: it continues the previous paragraph.
    new_paragraph: bool = True


def split_units(description):
    """Cut a description into the lines the model numbers. Long lines are cut at sentence ends."""
    units = []
    for line in description.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = SENTENCE_END.split(line) if len(line) > LONG_LINE else [line]
        units.extend(Unit(part, new_paragraph=index == 0) for index, part in enumerate(parts))
    return units


def numbered(units):
    """The text sent to the model, cut at MAX_CHARS. Lines past the cut stay plain paragraphs."""
    lines, used = [], 0
    for number, unit in enumerate(units, 1):
        used += len(unit.text)
        if lines and used > MAX_CHARS:
            break
        lines.append(f"[{number}] {unit.text}")
    return "\n".join(lines)


def render_markdown(units, headings, bullets):
    """Format the original lines. Only list markers are stripped, so no word can change."""
    blocks, kind = [], None
    for number, unit in enumerate(units, 1):
        text = unit.text.replace("**", "")
        if number in headings:
            blocks.append(f"**{text}**")
            kind = "heading"
        elif number in bullets:
            item = f"- {BULLET_MARKER.sub('', text) or text}"
            if kind == "bullet":
                blocks[-1] += "\n" + item
            else:
                blocks.append(item)
            kind = "bullet"
        else:
            if kind == "paragraph" and not unit.new_paragraph:
                blocks[-1] += " " + text
            else:
                blocks.append(text)
            kind = "paragraph"
    return "\n\n".join(blocks)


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
    prompt = ChatPromptTemplate.from_messages(
        [("system", SYSTEM_PROMPT), ("human", "Title: {title}\n\nDescription:\n{description}")]
    )
    return prompt | model.with_structured_output(
        Extraction, method="function_calling", include_raw=True
    )


def extract(chain, listing_id, title, description, stop=None):
    """Run one offer through the chain. Never raises: a failure is returned as an outcome.

    `stop` is shared by the offers of one run. When the gateway reports that the budget is gone, the first offer to see it
    sets it and the rest return at once without calling the model, so the run ends quickly and nothing else is billed or
    marked as failed.
    """
    digest = source_hash(title, description)
    if stop is not None and stop.is_set():
        return Outcome(listing_id, digest, budget_exhausted=True)
    try:
        units = split_units(description)
        # Now and then the model answers in prose and makes no tool call. A second try usually works.
        for _attempt in range(ATTEMPTS):
            result = chain.invoke({"title": title, "description": numbered(units)})
            parsed = result["parsed"]
            if parsed is not None:
                break
        if parsed is None:
            reply = str(getattr(result["raw"], "content", ""))[:120]
            raise ValueError(
                f"Model output did not match the schema: {result.get('parsing_error')} {reply!r}"
            )
        usage = getattr(result["raw"], "usage_metadata", None) or {}
        outcome = Outcome(
            listing_id,
            digest,
            parsed,
            prompt_tokens=usage.get("input_tokens", 0),
            completion_tokens=usage.get("output_tokens", 0),
        )
        outcome.markdown = render_markdown(units, set(parsed.headings), set(parsed.bullets))
        return outcome
    except Exception as exc:  # One bad offer must not stop the batch.
        if is_budget_error(exc):
            if stop is not None:
                stop.set()
            return Outcome(listing_id, digest, budget_exhausted=True)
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
        return (
            outcome.listing_id,
            outcome.source_hash,
            "failed",
            model,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            outcome.error,
            0,
            0,
        )
    highlights = json.dumps([item.model_dump() for item in found.highlights], ensure_ascii=False)
    return (
        outcome.listing_id,
        outcome.source_hash,
        "succeeded",
        model,
        outcome.markdown,
        found.balcony,
        found.parking,
        found.elevator,
        found.monthly_fee_pln,
        found.property_condition,
        highlights,
        None,
        outcome.prompt_tokens,
        outcome.completion_tokens,
    )


def pending(cursor, limit=None):
    """Imported offers whose description is new, changed, or failed enrichment."""
    cursor.execute(
        "SELECT l.id, l.title, l.description, e.source_hash, e.status FROM listings l "
        "LEFT JOIN listing_enrichment e ON e.listing_id = l.id "
        "WHERE l.source <> 'manual' AND l.description IS NOT NULL ORDER BY l.id"
    )
    rows = [
        (listing_id, title, description)
        for listing_id, title, description, stored_hash, status in cursor.fetchall()
        if stored_hash != source_hash(title, description) or status != "succeeded"
    ]
    return rows[:limit] if limit else rows


def run(run_id, chain=None, limit=None, model=None):
    """Enrich every pending offer and record the run. Returns the counts."""
    started_at = datetime.now(UTC).replace(tzinfo=None)
    model = model or os.environ.get("LITELLM_MODEL", MODEL_ALIAS)
    with database() as connection, connection.cursor() as cursor:
        work = pending(cursor, limit)
    chain = chain or (build_chain() if work else None)
    stop = threading.Event()
    with ThreadPoolExecutor(THREADS) as pool:
        outcomes = list(pool.map(lambda item: extract(chain, *item, stop), work))
    # Offers that hit the spending limit are left alone, so the next run picks them up once the limit is raised.
    if stop.is_set():
        LOGGER.warning(
            "LiteLLM budget is used up; %d of %d offers were not processed",
            sum(outcome.budget_exhausted for outcome in outcomes),
            len(outcomes),
        )
    outcomes = [outcome for outcome in outcomes if not outcome.budget_exhausted]

    with database() as connection, connection.cursor() as cursor:
        if outcomes:
            cursor.executemany(UPSERT, [enrichment_row(outcome, model) for outcome in outcomes])
        counts = {
            "selected": len(outcomes),
            "succeeded": sum(outcome.extraction is not None for outcome in outcomes),
            "failed": sum(outcome.extraction is None for outcome in outcomes),
            "prompt_tokens": sum(outcome.prompt_tokens for outcome in outcomes),
            "completion_tokens": sum(outcome.completion_tokens for outcome in outcomes),
        }
        cursor.execute(
            "INSERT INTO enrichment_runs (id, selected, succeeded, failed, prompt_tokens, "
            "completion_tokens, model, started_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (run_id, *counts.values(), model, started_at),
        )
        connection.commit()
    return counts


@app.task(name=ENRICH_TASK, bind=True, acks_late=True, max_retries=0)
def enrich_pending(self, limit=None):
    return run(self.request.id, limit=limit)


def enqueue(limit=None):
    with app.producer_or_acquire() as producer:
        return enrich_pending.apply_async(
            args=(limit,), queue=ENRICH_QUEUE, routing_key=ENRICH_QUEUE, producer=producer
        ).id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Queue enrichment of offers that are new or changed."
    )
    parser.add_argument("--limit", type=int, help="process at most this many offers")
    print(enqueue(parser.parse_args().limit or None))
