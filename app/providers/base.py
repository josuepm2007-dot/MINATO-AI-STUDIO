from abc import ABC, abstractmethod
import json


DEFAULT_USER_AGENT = "MINATO-AI-STUDIO/1.1"


def format_auth_error(code, detail=""):
    raw = str(detail or "").strip()
    reason = ""
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict):
                    reason = str(err.get("message") or err.get("status") or "").strip()
                elif isinstance(err, str):
                    reason = err.strip()
                if not reason:
                    reason = str(parsed.get("message") or parsed.get("detail") or "").strip()
        except Exception:
            pass
        if not reason:
            reason = " ".join(raw.split())[:220]
    if reason:
        return f"Error de autenticación HTTP {code}: {reason[:220]}"
    return f"Error de autenticación HTTP {code}"


class BaseProvider(ABC):

    def __init__(self, api_key, model):
        self.api_key = str(api_key or "").strip()
        self.model = str(model or "").strip()

    @abstractmethod
    def chat(self, messages):
        pass

    def chat_stream(self, messages):
        text = self.chat(messages)
        if text:
            yield text
