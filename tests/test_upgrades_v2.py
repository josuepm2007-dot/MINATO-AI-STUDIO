import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.coder import CodingAgent
from app.agents.permissions import AgentPermissions
from app.core.router import AIRouter
from app.core.secrets import SecretStore
from app.providers.anthropic_provider import AnthropicProvider
from app.providers.factory import ProviderFactory
from app.providers.gemini_provider import GeminiProvider
from app.providers.ollama_provider import OllamaProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.url_utils import is_local_loopback_url, validate_endpoint_url
from app.ui.markdown_renderer import extract_code_blocks, markdown_to_html


class _FakeResponse:
    def __init__(self, lines, content_type="text/event-stream"):
        self._data = [l.encode("utf-8") for l in lines]
        self.headers = {"Content-Type": content_type}

    def read(self):
        return b"".join(self._data)

    def __iter__(self):
        return iter(self._data)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _MemoryKeyring:
    def __init__(self):
        self.store = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        self.store.pop((service, username), None)


class TestUpgradesV2(unittest.TestCase):
    def test_secret_store_keyring_and_fallback(self):
        kr = _MemoryKeyring()
        store = SecretStore(backend=kr)
        self.assertTrue(store.is_available())
        self.assertTrue(store.set_api_key("OpenAI", "sk-secret"))
        self.assertEqual(store.get_api_key("OpenAI", fallback="old"), "sk-secret")
        store.delete_api_key("OpenAI")
        self.assertEqual(store.get_api_key("OpenAI", fallback="old"), "old")

    def test_url_validation_allows_https_and_loopback_only(self):
        self.assertEqual(validate_endpoint_url("https://api.openai.com/v1"), "https://api.openai.com/v1")
        self.assertEqual(validate_endpoint_url("http://127.0.0.1:11434/api/chat"), "http://127.0.0.1:11434/api/chat")
        self.assertEqual(validate_endpoint_url("http://localhost:11434/api/chat"), "http://localhost:11434/api/chat")
        self.assertTrue(is_local_loopback_url("http://127.0.0.1:11434/api/chat"))
        with self.assertRaises(ValueError):
            validate_endpoint_url("http://192.168.1.50:11434/api/chat")
        with self.assertRaises(ValueError):
            validate_endpoint_url("http://example.com/v1")

    def test_factory_creates_gemini_anthropic_and_ollama(self):
        g = ProviderFactory.create("Gemini", {"type": "gemini", "key": "k", "model": "gemini-2.5-flash", "url": "https://generativelanguage.googleapis.com/v1beta"})
        a = ProviderFactory.create("Anthropic", {"type": "anthropic", "key": "k", "model": "claude-3-7-sonnet-latest", "url": "https://api.anthropic.com/v1/messages"})
        o = ProviderFactory.create("Ollama", {"type": "ollama", "key": "", "model": "qwen2.5-coder:7b", "url": "http://127.0.0.1:11434/api/chat"})
        self.assertIsInstance(g, GeminiProvider)
        self.assertIsInstance(a, AnthropicProvider)
        self.assertIsInstance(o, OllamaProvider)

    @patch("urllib.request.urlopen")
    def test_openai_compatible_and_ollama_streaming(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse([
            'data: {"choices":[{"delta":{"content":"Hola "}}]}\n',
            'data: {"choices":[{"delta":{"content":"MINATO"}}]}\n',
            'data: [DONE]\n',
        ])
        client = OpenAICompatibleProvider("k", "m", "https://example.com/v1/chat/completions")
        self.assertEqual("".join(client.chat_stream([{"role": "user", "content": "hi"}])), "Hola MINATO")

        mock_urlopen.return_value = _FakeResponse([
            '{"message":{"content":"Local "},"done":false}\n',
            '{"message":{"content":"OK"},"done":true}\n',
        ])
        ollama = OllamaProvider("qwen2.5-coder:7b")
        self.assertEqual("".join(ollama.chat_stream([{"role": "user", "content": "hi"}])), "Local OK")

    @patch("urllib.request.urlopen")
    def test_gemini_and_anthropic_chat_and_stream(self, mock_urlopen):
        mock_urlopen.return_value = _FakeResponse(
            [json.dumps({"candidates": [{"content": {"parts": [{"text": "Gemini OK"}]}}]})],
            content_type="application/json",
        )
        gem = GeminiProvider("k", "gemini-2.5-flash")
        self.assertEqual(gem.chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]), "Gemini OK")

        mock_urlopen.return_value = _FakeResponse([
            'data: {"type":"content_block_delta","delta":{"text":"Claude "}}\n',
            'data: {"type":"content_block_delta","delta":{"text":"OK"}}\n',
        ])
        ant = AnthropicProvider("k", "claude-3-7-sonnet-latest")
        self.assertEqual("".join(ant.chat_stream([{"role": "user", "content": "hi"}])), "Claude OK")

    @patch("app.core.router.load_json")
    @patch("app.core.router.AIRouter.request_stream")
    def test_router_ask_stream_with_fallback(self, mock_stream, mock_load):
        mock_load.return_value = {
            "OpenAI": {"key": "k1", "url": "https://api.openai.com/v1/chat/completions", "model": "gpt-4o-mini", "priority": 1, "enabled": True},
            "Ollama": {"type": "ollama", "key": "", "url": "http://127.0.0.1:11434/api/chat", "model": "qwen2.5-coder:7b", "priority": 2, "enabled": True},
        }
        def side_effect(provider, messages):
            if provider == "OpenAI":
                raise ConnectionError("Fallo temporal")
            return iter(["Respuesta ", "local"])
        mock_stream.side_effect = side_effect

        router = AIRouter(secret_store=SecretStore(backend=_MemoryKeyring()))
        events = list(router.ask_stream([{"role": "user", "content": "hola"}], preferred="OpenAI"))
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["provider"], "Ollama")
        self.assertEqual(events[-1]["response"], "Respuesta local")

    def test_markdown_renderer_and_code_blocks(self):
        md = "Texto **clave**\n```python\ndef hi():\n    return 1\n```\n`inline`"
        rendered = markdown_to_html(md)
        self.assertIn("<b>clave</b>", rendered)
        self.assertIn("def", rendered)
        blocks = extract_code_blocks(md)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["language"], "python")
        self.assertIn("def hi():", blocks[0]["code"])

    def test_coder_search_replace_edits_and_autonomous_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "tests").mkdir()
            (ws / "calc.py").write_text("def suma(a, b):\n    return a - b\n", encoding="utf-8")
            (ws / "tests" / "test_calc.py").write_text(
                "import unittest\nfrom calc import suma\n\nclass T(unittest.TestCase):\n    def test_s(self):\n        self.assertEqual(suma(2, 3), 5)\n",
                encoding="utf-8",
            )

            denied_agent = CodingAgent(ws, AgentPermissions(read=True, write=True, execute=True))
            with self.assertRaises(PermissionError):
                denied_agent.run_autonomous_cycle(approved_write=False, approved_exec=True)

            agent = CodingAgent(ws, AgentPermissions(read=True, write=True, execute=True))
            patch_json = json.dumps({
                "summary": "Corrige suma",
                "changes": [{
                    "path": "calc.py",
                    "action": "modify",
                    "reason": "Cambiar resta por suma",
                    "edits": [{"search": "return a - b", "replace": "return a + b"}],
                }],
            })
            with patch.object(agent.router, "ask", return_value={"provider": "Ollama", "model": "qwen", "response": patch_json}):
                result = agent.run_autonomous_cycle(task="", approved_write=True, approved_exec=True)

            self.assertTrue(result["ok"])
            self.assertEqual(len(result["applied"]), 1)
            self.assertIn("return a + b", (ws / "calc.py").read_text(encoding="utf-8"))



    def test_providers_send_custom_user_agent_and_format_403_detail(self):
        import io
        import urllib.error

        captured_headers = []

        def fake_urlopen(req, timeout=90):
            captured_headers.append(dict(req.header_items()))
            return _FakeResponse([json.dumps({"choices": [{"message": {"content": "OK"}}]})], content_type="application/json")

        oai = OpenAICompatibleProvider("  k-test  ", "m", "https://api.groq.com/openai/v1/chat/completions")
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            self.assertEqual(oai.chat([{"role": "user", "content": "hi"}]), "OK")
        ua = {k.lower(): v for k, v in captured_headers[0].items()}.get("user-agent", "")
        self.assertIn("MINATO-AI-STUDIO", ua)
        self.assertNotIn("Python-urllib", ua)

        err = urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            403,
            "Forbidden",
            {},
            io.BytesIO(b'{"error":{"message":"Invalid API key or restricted IP"}}'),
        )
        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(PermissionError) as ctx:
                oai.chat([{"role": "user", "content": "hi"}])
        self.assertIn("HTTP 403", str(ctx.exception))
        self.assertIn("Invalid API key or restricted IP", str(ctx.exception))

        gem = GeminiProvider("k", "models/gemini-2.5-flash")
        self.assertTrue(gem._endpoint(stream=False).endswith("/v1beta/models/gemini-2.5-flash:generateContent"))


if __name__ == "__main__":
    unittest.main()
