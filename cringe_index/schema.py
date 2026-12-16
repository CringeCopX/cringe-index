"""Record shapes and strict validation. Standard library only."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

SCHEMA_VERSION = 3

INCIDENT_TYPES = ("apology", "rebrand", "ad_pulled", "tone_deaf_ad", "ai_slop", "social_gaffe", "other")
BRAND_RESPONSES = ("none", "apology", "non_apology", "doubled_down", "pulled", "unknown")

QUOTE_MIN_CHARS = 8
QUOTE_MAX_CHARS = 160
QUOTE_MAX_WORDS = 20
BRAND_MAX_CHARS = 80

# What the model must return for each incident.
MODEL_FIELDS = ("item_id", "brand", "incident_type", "brand_response", "cringe_score", "evidence_quote")

# What one dataset row holds, in column order.
RECORD_FIELDS = (
    "id",
    "collected_date",
    "published",
    "brand",
    "incident_type",
    "brand_response",
    "cringe_score",
    "evidence_quote",
    "quote_field",
    "source_name",
    "source_link",
    "source_domain",
    "feed_terms",
    "post_id",
    "source_count",
    "single_source",
    "reviewed",
    "model",
    "schema_version",
)


class SchemaError(ValueError):
    """One record from the model has the wrong shape."""


class BatchError(ValueError):
    """The whole model reply is not usable JSON."""


@dataclass(frozen=True)
class Extraction:
    item_id: str
    brand: str
    incident_type: str
    brand_response: str
    cringe_score: int
    evidence_quote: str


def _text(obj: dict, key: str) -> str:
    v = obj[key]
    if not isinstance(v, str):
        raise SchemaError("%s must be text" % key)
    v = v.strip()
    if not v:
        raise SchemaError("%s is empty" % key)
    return v


def parse_extraction(obj) -> Extraction:
    """Validate one record from the model. Raises SchemaError with a short reason."""
    if not isinstance(obj, dict):
        raise SchemaError("record is not an object")
    missing = [k for k in MODEL_FIELDS if k not in obj]
    if missing:
        raise SchemaError("missing field: " + ", ".join(missing))
    extra = sorted(str(k) for k in obj if k not in MODEL_FIELDS)
    if extra:
        raise SchemaError("unexpected field: " + ", ".join(extra)[:60])
    item_id = _text(obj, "item_id")
    brand = _text(obj, "brand")
    if len(brand) > BRAND_MAX_CHARS:
        raise SchemaError("brand is longer than %d characters" % BRAND_MAX_CHARS)
    itype = _text(obj, "incident_type")
    if itype not in INCIDENT_TYPES:
        raise SchemaError("incident_type is not one of the allowed values")
    resp = _text(obj, "brand_response")
    if resp not in BRAND_RESPONSES:
        raise SchemaError("brand_response is not one of the allowed values")
    score = obj["cringe_score"]
    if isinstance(score, bool) or not isinstance(score, int):
        raise SchemaError("cringe_score must be a whole number")
    if not 1 <= score <= 5:
        raise SchemaError("cringe_score must be 1 to 5")
    quote = _text(obj, "evidence_quote")
    return Extraction(item_id, brand, itype, resp, score, quote)


_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*(.*?)\s*```\s*$", re.S)


def parse_batch(text: str) -> list:
    """Turn the model's reply into a list of raw records. Raises BatchError if it is not {"incidents": [...]}."""
    if not isinstance(text, str) or not text.strip():
        raise BatchError("empty reply")
    m = _FENCE.match(text)
    body = m.group(1) if m else text
    try:
        data = json.loads(body)
    except ValueError:
        raise BatchError("reply is not valid JSON")
    if not isinstance(data, dict) or not isinstance(data.get("incidents"), list):
        raise BatchError('reply must be a JSON object with an "incidents" list')
    return data["incidents"]
