import json
import os
import tempfile
from datetime import datetime, timezone

from cringe_index.collect import Filters, Item, item_id

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
SFEEDS = os.path.join(SAMPLES, "feeds.json")
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
FILTERS = Filters()


def mk_item(title, summary="", link=None, sources=1):
    link = link or "https://news.test/" + title.lower().replace(" ", "-")[:40]
    return Item(id=item_id(link), title=title, summary=summary, link=link, source_name="Test News", source_domain="news.test",
                published=datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc), feed="test", source_count=sources)


def rec(item, quote, brand="Acme Foods", itype="apology", resp="apology", score=3, **over):
    d = {"item_id": item.id, "brand": brand, "incident_type": itype, "brand_response": resp, "cringe_score": score, "evidence_quote": quote}
    d.update(over)
    return d


def reply(*records):
    return json.dumps({"incidents": list(records)})


def tmpdir():
    return tempfile.TemporaryDirectory()


def read_tsv(path):
    with open(path, encoding="utf-8") as f:
        rows = [l.rstrip("\n").split("\t") for l in f]
    head, body = rows[0], rows[1:]
    return [dict(zip(head, r)) for r in body]


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
