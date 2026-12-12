import io
import unittest
import urllib.error
from unittest.mock import patch

from app.core.router import AIRouter
from app.providers.factory import ProviderFactory
from app.providers.openai_compatible import OpenAICompatibleProvider


class TestProviders(unittest.TestCase):
    def test_factory(self):
        config = {
            "key": "test",
            "model": "test-model",
            "url": "https://example.com/v1/chat/completions"
        }
        client = ProviderFactory.create("openai", config)
        self.assertIsInstance(client, OpenAICompatibleProvider)

    def test_invalid_config(self):
        with self.assertRaises(ValueError):
            ProviderFactory.create("openai", {})

    def test_requires_https(self):
        config = {
            "key": "test",
            "model": "test-model",
            "url": "http://example.com/v1/chat/completions"
        }
        with self.assertRaises(ValueError):
            ProviderFactory.create("openai", config)

    def test_unsupported_provider(self):
        config = {
            "key": "test",
            "model": "test",
            "url": "https://example.com"
        }
        with self.assertRaises(ValueError):
            ProviderFactory.create("anthropic", config)

    @patch("app.core.router.load_json")
    def test_available_providers_priority_and_disabled(self, mock_config):
        mock_config.return_value = {
            "groq": {"key": "k1", "model": "m", "url": "https://a.test", "enabled": True, "priority": 2},
            "deepseek": {"key": "k2", "model": "m", "url": "https://b.test", "enabled": False, "priority": 1},
            "openai": {"key": "k3", "model": "m", "url": "https://c.test", "enabled": True, "priority": 1},
            "sin_key": {"key": "", "model": "m", "url": "https://d.test", "enabled": True, "priority": 1},
        }
        router = AIRouter()
        self.assertEqual(router.available_providers(), ["openai", "groq"])

    @patch("app.core.router.load_json")
    def test_router_fallback(self, mock_config):
        mock_config.return_value = {
            "openai": {"key": "test", "model": "m", "url": "https://a.test", "priority": 1},
            "groq": {"key": "test", "model": "m", "url": "https://b.test", "priority": 2}
        }
        router = AIRouter()
        with patch.object(
            router, "request",
            side_effect=[Exception("Error"), "Respuesta correcta"]
        ):
            result = router.ask([{"role": "user", "content": "Hola"}])
        self.assertEqual(result["response"], "Respuesta correcta")
        self.assertEqual(result["provider"], "groq")

    @patch("app.core.router.load_json")
    def test_router_preferred_first_then_fallback(self, mock_config):
        mock_config.return_value = {
            "openai": {"key": "test", "model": "m", "url": "https://a.test", "priority": 1},
            "groq": {"key": "test", "model": "m", "url": "https://b.test", "priority": 2}
        }
        router = AIRouter()
        calls = []

        def fake_request(provider, messages):
            calls.append(provider)
            if provider == "groq":
                raise RuntimeError("Fallo groq")
            return "OK openai"

        with patch.object(router, "request", side_effect=fake_request):
            result = router.ask([{"role": "user", "content": "Hola"}], preferred="groq")

        self.assertEqual(calls, ["groq", "openai"])
        self.assertEqual(result["provider"], "openai")
        self.assertEqual(result["response"], "OK openai")

    def test_openai_compatible_auth_error(self):
        client = OpenAICompatibleProvider("k", "m", "https://example.com")
        err = urllib.error.HTTPError(
            "https://example.com", 401, "Unauthorized", {}, io.BytesIO(b"bad key")
        )
        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(PermissionError):
                client.chat([{"role": "user", "content": "Hola"}])


if __name__ == "__main__":
    unittest.main()
