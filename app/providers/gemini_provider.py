import json
import urllib.error
import urllib.request

from app.providers.base import BaseProvider, DEFAULT_USER_AGENT, format_auth_error


class GeminiProvider(BaseProvider):

    def __init__(self, api_key, model, url=None):
        super().__init__(api_key, model)
        self.base_url = (
            url.strip().rstrip("/")
            if url
            else "https://generativelanguage.googleapis.com/v1beta"
        )

    def _endpoint(self, stream=False):
        if ":generateContent" in self.base_url or ":streamGenerateContent" in self.base_url:
            if stream:
                base = self.base_url.replace(":generateContent", ":streamGenerateContent")
                sep = "&" if "?" in base else "?"
                return f"{base}{sep}alt=sse" if "alt=sse" not in base else base
            return self.base_url
        action = "streamGenerateContent?alt=sse" if stream else "generateContent"
        if "/models/" in self.base_url:
            return f"{self.base_url}:{action}"
        model_name = self.model.removeprefix("models/")
        return f"{self.base_url}/models/{model_name}:{action}"

    @staticmethod
    def _build_payload(messages):
        system_parts = []
        contents = []
        for msg in messages:
            role = msg.get("role", "user")
            text = str(msg.get("content", ""))
            if not text:
                continue
            if role == "system":
                system_parts.append({"text": text})
            else:
                gemini_role = "model" if role == "assistant" else "user"
                contents.append({
                    "role": gemini_role,
                    "parts": [{"text": text}],
                })
        if not contents:
            contents.append({"role": "user", "parts": [{"text": ""}]})
        payload = {"contents": contents}
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}
        return payload

    @staticmethod
    def _extract_text(result):
        candidates = result.get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
        )

    def chat(self, messages):
        request = urllib.request.Request(
            self._endpoint(stream=False),
            data=json.dumps(self._build_payload(messages)).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": DEFAULT_USER_AGENT,
                "x-goog-api-key": self.api_key,
            },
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
            raise ValueError("Respuesta JSON inválida de Gemini.") from error

        text = self._extract_text(result)
        if not text.strip():
            raise ValueError("Gemini devolvió una respuesta vacía.")
        return text

    def chat_stream(self, messages):
        request = urllib.request.Request(
            self._endpoint(stream=True),
            data=json.dumps(self._build_payload(messages)).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": DEFAULT_USER_AGENT,
                "x-goog-api-key": self.api_key,
            },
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
                    chunk = self._extract_text(event)
                    if chunk:
                        emitted = True
                        yield chunk
                if not emitted:
                    raise ValueError("Gemini devolvió un stream vacío.")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:500]
            if error.code in (401, 403):
                raise PermissionError(format_auth_error(error.code, detail)) from error
            raise RuntimeError(f"Error HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise ConnectionError(f"Error de conexión: {error.reason}") from error
        except TimeoutError as error:
            raise TimeoutError("Tiempo de espera agotado (90s).") from error
