import json
import urllib.error
import urllib.request

from app.providers.base import BaseProvider, DEFAULT_USER_AGENT, format_auth_error


class AnthropicProvider(BaseProvider):

    def __init__(self, api_key, model, url="https://api.anthropic.com/v1/messages"):
        super().__init__(api_key, model)
        self.url = url

    @staticmethod
    def _build_payload(messages, stream=False):
        system_texts = []
        filtered = []
        for msg in messages:
            role = msg.get("role", "user")
            content = str(msg.get("content", ""))
            if role == "system":
                if content.strip():
                    system_texts.append(content)
            else:
                filtered.append({
                    "role": "assistant" if role == "assistant" else "user",
                    "content": content,
                })
        payload = {
            "model": None,
            "max_tokens": 4096,
            "messages": filtered or [{"role": "user", "content": ""}],
        }
        if system_texts:
            payload["system"] = "\n\n".join(system_texts)
        if stream:
            payload["stream"] = True
        return payload

    def _headers(self):
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": DEFAULT_USER_AGENT,
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }

    def chat(self, messages):
        payload = self._build_payload(messages, stream=False)
        payload["model"] = self.model
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            if error.code in (401, 403):
                raise PermissionError(format_auth_error(error.code, detail)) from error
            raise RuntimeError(f"Error HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise ConnectionError(f"Error de conexión: {error.reason}") from error
        except TimeoutError as error:
            raise TimeoutError("Tiempo de espera agotado (90s).") from error
        except json.JSONDecodeError as error:
            raise ValueError("Respuesta JSON inválida de Anthropic.") from error

        blocks = result.get("content") or []
        text = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if not text.strip():
            raise ValueError("Anthropic devolvió una respuesta vacía.")
        return text

    def chat_stream(self, messages):
        payload = self._build_payload(messages, stream=True)
        payload["model"] = self.model
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                emitted = False
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") == "content_block_delta":
                        delta = event.get("delta") or {}
                        chunk = delta.get("text", "")
                        if chunk:
                            emitted = True
                            yield chunk
                if not emitted:
                    raise ValueError("Anthropic devolvió un stream vacío.")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            if error.code in (401, 403):
                raise PermissionError(format_auth_error(error.code, detail)) from error
            raise RuntimeError(f"Error HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise ConnectionError(f"Error de conexión: {error.reason}") from error
        except TimeoutError as error:
            raise TimeoutError("Tiempo de espera agotado (90s).") from error
