"""Checks the real client class against the installed xai-sdk without any network call.
Skipped when xai-sdk is not installed (the other tests never need it)."""
import unittest
from unittest import mock

from cringe_index import grok_client as gc

from .helpers import mk_item

try:
    import xai_sdk
except ImportError:  # pragma: no cover
    xai_sdk = None

LOCAL_KEY = "local-test-placeholder"


class FakeUsage:
    prompt_tokens, completion_tokens, reasoning_tokens = 1000, 500, 4000


class FakeResponse:
    content = '{"incidents": []}'
    usage = FakeUsage()


class FakeChat:
    def __init__(self, fail=None):
        self.messages, self.fail = [], fail

    def append(self, m):
        self.messages.append(m)

    def sample(self):
        if self.fail:
            raise self.fail
        return FakeResponse()


@unittest.skipIf(xai_sdk is None, "xai-sdk not installed")
class SdkTests(unittest.TestCase):
    def client(self):
        return gc.GrokClient(environ={"XAI_API_KEY": LOCAL_KEY})

    def test_request_is_built_the_way_the_plan_says(self):
        seen = {}
        chat = FakeChat()

        class FakeSdkClient:
            def __init__(self, api_key=None):
                seen["key"] = api_key
                self.chat = self

            def create(self, **kw):
                seen.update(kw)
                return chat

        item = mk_item("Acme Foods apologises for ad", "sorry", "https://news.test/a")
        with mock.patch.object(xai_sdk, "Client", FakeSdkClient):
            res = self.client().extract([item])
        self.assertEqual((seen["model"], seen["store_messages"], seen["key"]), ("grok-4.7", False, LOCAL_KEY))
        schema = seen["response_format"].model_json_schema()
        self.assertEqual(list(schema["properties"]), ["incidents"])
        self.assertEqual(len(chat.messages), 2)  # system + user
        self.assertEqual(res.text, '{"incidents": []}')
        self.assertEqual((res.usage.input_tokens, res.usage.output_tokens, res.usage.reasoning_tokens), (1000, 500, 4000))

    def test_errors_become_client_errors_without_the_key(self):
        class FakeSdkClient:
            def __init__(self, api_key=None):
                self.chat = self

            def create(self, **kw):
                return FakeChat(fail=RuntimeError("401 bad credentials " + LOCAL_KEY))

        with mock.patch.object(xai_sdk, "Client", FakeSdkClient):
            with self.assertRaises(gc.ClientError) as cm:
                self.client().extract([mk_item("Acme Foods apologises for ad", "", "https://news.test/b")])
        self.assertNotIn(LOCAL_KEY, str(cm.exception))
        self.assertIn("RuntimeError", str(cm.exception))

    def test_real_sdk_builds_the_request_offline(self):
        c = self.client()
        sdk, system, user, BaseModel, Field = c._sdk()
        batch = c._batch_model(BaseModel, Field)
        chat = sdk.Client(api_key=LOCAL_KEY).chat.create(model="grok-4.7", store_messages=False, response_format=batch)
        self.assertEqual(chat.proto.model, "grok-4.7")
        self.assertFalse(chat.proto.store_messages)
        self.assertIn("incidents", chat.proto.response_format.schema)

    def test_batch_model_enforces_the_same_limits_as_our_code(self):
        c = self.client()
        sdk, system, user, BaseModel, Field = c._sdk()
        batch = c._batch_model(BaseModel, Field)
        good = {"item_id": "a", "brand": "B", "incident_type": "apology", "brand_response": "none", "cringe_score": 3, "evidence_quote": "12345678"}
        batch.model_validate({"incidents": [good]})
        for bad in ({"cringe_score": 6}, {"incident_type": "x"}, {"evidence_quote": "short"}):
            with self.assertRaises(Exception):
                batch.model_validate({"incidents": [{**good, **bad}]})


if __name__ == "__main__":
    unittest.main()
