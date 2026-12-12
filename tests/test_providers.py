import unittest
from unittest.mock import patch

from app.providers.factory import ProviderFactory
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.core.router import AIRouter


class TestProviders(unittest.TestCase):

    def test_factory(self):
        config = {
            "key": "test",
            "model": "test-model",
            "url": "https://example.com"
        }
        client = ProviderFactory.create("openai", config)
        self.assertIsInstance(client, OpenAICompatibleProvider)

    def test_invalid_config(self):
        with self.assertRaises(ValueError):
            ProviderFactory.create("openai", {})

    def test_unsupported_provider(self):
        config = {
            "key": "test",
            "model": "test",
            "url": "https://example.com"
        }
        with self.assertRaises(ValueError):
            ProviderFactory.create("anthropic", config)

    @patch("app.core.router.load_json")
    def test_router_fallback(self, mock_config):
        mock_config.return_value = {
            "openai": {"key": "test", "model": "m", "url": "u"},
            "groq": {"key": "test", "model": "m", "url": "u"}
        }

        router = AIRouter()

        with patch.object(
            router, "request",
            side_effect=[Exception("Error"), "Respuesta correcta"]
        ):
            result = router.ask([{"role": "user", "content": "Hola"}])

        self.assertEqual(result["response"], "Respuesta correcta")
        self.assertEqual(result["provider"], "groq")


if __name__ == "__main__":
    unittest.main()
