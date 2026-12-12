import json
import urllib.error
import urllib.request

from app.providers.base import BaseProvider


class OpenAICompatibleProvider(BaseProvider):

    def __init__(self, api_key, model, url):
        super().__init__(api_key, model)
        self.url = url

    def chat(self, messages):
        payload = {
            "model": self.model,
            "messages": messages
        }

        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            },
            method="POST"
        )

        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            if error.code in (401, 403):
                raise PermissionError(f"Error de autenticación HTTP {error.code}") from error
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
