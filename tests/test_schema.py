import unittest

from cringe_index.schema import BatchError, SchemaError, parse_batch, parse_extraction

GOOD = {"item_id": "abc123", "brand": "Acme Foods", "incident_type": "apology", "brand_response": "apology",
        "cringe_score": 3, "evidence_quote": "apologises for the advert"}


class SchemaTests(unittest.TestCase):
    def bad(self, **over):
        d = dict(GOOD)
        d.update(over)
        with self.assertRaises(SchemaError):
            parse_extraction(d)

    def test_good_record_parses(self):
        self.assertEqual(parse_extraction(GOOD).brand, "Acme Foods")

    def test_not_an_object(self):
        for v in ("text", 5, None, [GOOD]):
            with self.assertRaises(SchemaError):
                parse_extraction(v)

    def test_missing_field(self):
        d = dict(GOOD)
        del d["brand"]
        with self.assertRaises(SchemaError):
            parse_extraction(d)

    def test_extra_field(self):
        self.bad(person="Jane Doe")

    def test_bad_values(self):
        self.bad(incident_type="scandal")
        self.bad(brand_response="shrugged")
        self.bad(cringe_score=0)
        self.bad(cringe_score=6)
        self.bad(cringe_score="3")
        self.bad(cringe_score=3.5)
        self.bad(cringe_score=True)
        self.bad(brand="")
        self.bad(brand="x" * 81)
        self.bad(evidence_quote=None)
        self.bad(item_id=12)

    def test_batch_accepts_fenced_json(self):
        self.assertEqual(parse_batch('```json\n{"incidents": []}\n```'), [])

    def test_batch_rejects_garbage(self):
        for text in ("", "   ", "not json", "[1,2]", '{"incidents": "no"}', '{"other": []}', "{broken", None):
            with self.assertRaises(BatchError):
                parse_batch(text)


if __name__ == "__main__":
    unittest.main()
