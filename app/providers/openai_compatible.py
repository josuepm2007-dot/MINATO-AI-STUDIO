import json
import urllib.error
import urllib.request

from app.providers.base import BaseProvider, DEFAULT_USER_AGENT, format_auth_error


class OpenAICompatibleProvider(BaseProvider):

    def __init__(self, api_key, model, url):
        super().__init__(api_key, model)
        self.url = url

    def _headers(self):
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": DEFAULT_USER_AGENT,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _post(self, payload):
        return urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST"
        )

    def chat(self, messages):
        payload = {
            "model": self.model,
            "messages": messages
        }
        request = self._post(payload)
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
            raise ValueError("Respuesta JSON inválida del proveedor.") from error

        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError("Formato de respuesta inesperado del proveedor.") from error

        if not isinstance(content, str) or not content.strip():
            raise ValueError("El proveedor devolvió una respuesta vacía.")

        return content

    def chat_stream(self, messages):
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        request = self._post(payload)
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                content_type = (response.headers.get("Content-Type", "") or "").lower()
                if "application/json" in content_type and "text/event-stream" not in content_type:
                    result = json.loads(response.read().decode("utf-8"))
                    text = result["choices"][0]["message"]["content"]
                    if not isinstance(text, str) or not text.strip():
                        raise ValueError("El proveedor devolvió una respuesta vacía.")
                    yield text
                    return

                emitted = False
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    if line.startswith("data:"):
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        chunk = delta.get("content")
                        if not chunk and isinstance(choices[0].get("message"), dict):
                            chunk = choices[0]["message"].get("content")
                        if isinstance(chunk, str) and chunk:
                            emitted = True
                            yield chunk
                    elif line.startswith("{") and not emitted:
                        event = json.loads(line)
                        choices = event.get("choices") or []
                        if choices and isinstance(choices[0].get("message"), dict):
                            chunk = choices[0]["message"].get("content", "")
                            if chunk:
                                emitted = True
                                yield chunk
                if not emitted:
                    raise ValueError("El proveedor devolvió un stream vacío.")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            if error.code in (401, 403):
                raise PermissionError(format_auth_error(error.code, detail)) from error
            raise RuntimeError(f"Error HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise ConnectionError(f"Error de conexión: {error.reason}") from error
        except TimeoutError as error:
            raise TimeoutError("Tiempo de espera agotado (90s).") from error
