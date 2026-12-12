import json
import urllib.error
import urllib.request

from app.providers.base import BaseProvider, DEFAULT_USER_AGENT


class OllamaProvider(BaseProvider):

    def __init__(self, model, url="http://127.0.0.1:11434/api/chat", api_key=""):
        super().__init__(api_key, model)
        self.url = url

    def chat(self, messages):
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": DEFAULT_USER_AGENT},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Error HTTP {error.code} en Ollama: {detail}") from error
        except urllib.error.URLError as error:
            raise ConnectionError(f"No se pudo conectar a Ollama local: {error.reason}") from error
        except TimeoutError as error:
            raise TimeoutError("Tiempo de espera agotado con Ollama.") from error
        except json.JSONDecodeError as error:
            raise ValueError("Respuesta JSON inválida de Ollama.") from error

        content = (result.get("message") or {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Ollama devolvió una respuesta vacía.")
        return content

    def chat_stream(self, messages):
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": DEFAULT_USER_AGENT},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                emitted = False
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    chunk = (event.get("message") or {}).get("content", "")
                    if chunk:
                        emitted = True
                        yield chunk
                    if event.get("done"):
                        break
                if not emitted:
                    raise ValueError("Ollama devolvió un stream vacío.")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Error HTTP {error.code} en Ollama: {detail}") from error
        except urllib.error.URLError as error:
            raise ConnectionError(f"No se pudo conectar a Ollama local: {error.reason}") from error
        except TimeoutError as error:
            raise TimeoutError("Tiempo de espera agotado con Ollama.") from error
