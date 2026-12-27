import socket
import threading
import unittest
import urllib.error
from unittest.mock import patch

from llm_client import (
    LLMClient,
    LLMResponseError,
    LLMServiceError,
    LLMTimeoutError,
)
from tests.mock_ollama import MockOllamaHandler, make_server


MESSAGES = lambda text: [{"role": "user", "content": text}]  # noqa: E731


class LLMClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        MockOllamaHandler.quiet = True
        cls.server = make_server(0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def make_client(self, model="mock-qwen2.5:1.5b-instruct", timeout=3.0):
        return LLMClient(f"http://127.0.0.1:{self.port}", model, timeout)

    def test_endpoint_strips_trailing_slash(self):
        client = LLMClient("http://127.0.0.1:1/", "mock", 1.0)
        self.assertEqual(client.endpoint, "http://127.0.0.1:1/api/chat")

    def test_valid_chat_returns_content(self):
        content = self.make_client().chat(MESSAGES("x = 1"))
        self.assertIn("【问题位置】", content)
        self.assertIn("【修改建议】", content)

    def test_example_diagnosis_is_returned(self):
        content = self.make_client().chat(MESSAGES("def calc_total(price, count)"))
        self.assertIn("第2行", content)
        self.assertIn("冒号", content)

    def test_connection_refused_becomes_service_error(self):
        client = self.make_client()
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError(ConnectionRefusedError())):
            with self.assertRaises(LLMServiceError) as ctx:
                client.chat(MESSAGES("x = 1"))
        self.assertIn("无法连接本地模型服务", str(ctx.exception))
        self.assertIn("ollama", str(ctx.exception).lower())

    def test_slow_response_becomes_timeout(self):
        client = self.make_client(timeout=0.15)
        with self.assertRaises(LLMTimeoutError):
            client.chat(MESSAGES("MOCK_SLOW"))

    def test_empty_model_content_becomes_response_error(self):
        with self.assertRaises(LLMResponseError) as ctx:
            self.make_client().chat(MESSAGES("MOCK_EMPTY_CONTENT"))
        self.assertIn("空内容", str(ctx.exception))

    def test_non_json_body_becomes_response_error(self):
        with self.assertRaises(LLMResponseError) as ctx:
            self.make_client().chat(MESSAGES("MOCK_BAD_JSON"))
        self.assertIn("JSON", str(ctx.exception))

    def test_http_500_becomes_service_error(self):
        with self.assertRaises(LLMServiceError) as ctx:
            self.make_client().chat(MESSAGES("MOCK_HTTP_500"))
        self.assertIn("HTTP 500", str(ctx.exception))

    def test_missing_model_is_explained(self):
        with self.assertRaises(LLMServiceError) as ctx:
            self.make_client(model="missing-model").chat(MESSAGES("x = 1"))
        self.assertIn("模型不存在", str(ctx.exception))
        self.assertIn("ollama pull missing-model", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
