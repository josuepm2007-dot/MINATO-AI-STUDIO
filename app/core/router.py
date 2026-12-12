from app.core.logger import get_logger
from app.core.secrets import SecretStore
from app.core.settings import load_json
from app.providers.factory import ProviderFactory
from app.providers.url_utils import is_local_loopback_url


class AIRouter:

    def __init__(self, secret_store=None):
        self.logger = get_logger("AIRouter")
        self.secret_store = secret_store or SecretStore()
        self.providers = {}

    def _resolved_config(self, name, config):
        resolved = dict(config or {})
        raw_key = str(resolved.get("key", "") or "")
        key = self.secret_store.get_api_key(name, fallback=raw_key)
        resolved["key"] = key
        return resolved

    def refresh(self):
        raw = load_json("providers.json", {})
        self.providers = {
            name: self._resolved_config(name, cfg)
            for name, cfg in raw.items()
            if isinstance(cfg, dict)
        }

    def available_providers(self):
        self.refresh()

        available = []
        for name, config in self.providers.items():
            if not config.get("enabled", True):
                continue
            url = config.get("url", "")
            model = config.get("model", "")
            if not url or not model:
                continue
            ptype = ProviderFactory.resolve_provider_type(name, config)
            has_key = bool(config.get("key"))
            if has_key or ptype == "ollama" or is_local_loopback_url(url):
                available.append((name, config))

        available.sort(
            key=lambda item: item[1].get("priority", 100)
        )

        return [name for name, config in available]

    def request(self, provider, messages):
        config = self.providers.get(provider)
        if not config:
            raise ValueError(f"Proveedor no configurado: {provider}")
        if not config.get("enabled", True):
            raise PermissionError(f"Proveedor desactivado: {provider}")
        client = ProviderFactory.create(provider, config)
        return client.chat(messages)

    def request_stream(self, provider, messages):
        config = self.providers.get(provider)
        if not config:
            raise ValueError(f"Proveedor no configurado: {provider}")
        if not config.get("enabled", True):
            raise PermissionError(f"Proveedor desactivado: {provider}")
        client = ProviderFactory.create(provider, config)
        return client.chat_stream(messages)

    def ask(self, messages, preferred=None):
        available = self.available_providers()

        if preferred in available:
            available.remove(preferred)
            available.insert(0, preferred)

        if not available:
            raise RuntimeError("No hay proveedores configurados.")

        errors = []

        for provider in available:
            try:
                response = self.request(provider, messages)
                self.logger.info("Respuesta recibida de %s", provider)
                model = self.providers.get(provider, {}).get("model", "")
                return {
                    "provider": provider,
                    "model": model,
                    "response": response
                }
            except Exception as error:
                self.logger.exception("Falló proveedor: %s", provider)
                errors.append(f"{provider}: {error}")

        raise RuntimeError(
            "Todos los proveedores fallaron:\n" + "\n".join(errors)
        )

    def ask_stream(self, messages, preferred=None):
        available = self.available_providers()

        if preferred in available:
            available.remove(preferred)
            available.insert(0, preferred)

        if not available:
            raise RuntimeError("No hay proveedores configurados.")

        errors = []

        for provider in available:
            model = self.providers.get(provider, {}).get("model", "")
            emitted_chunks = []
            try:
                yield {"event": "start", "provider": provider, "model": model}
                for chunk in self.request_stream(provider, messages):
                    if chunk:
                        emitted_chunks.append(chunk)
                        yield {
                            "event": "chunk",
                            "provider": provider,
                            "model": model,
                            "delta": chunk,
                        }
                full_text = "".join(emitted_chunks)
                if not full_text.strip():
                    raise ValueError("El proveedor devolvió una respuesta vacía.")
                self.logger.info("Stream completado de %s", provider)
                yield {
                    "event": "done",
                    "provider": provider,
                    "model": model,
                    "response": full_text,
                }
                return
            except Exception as error:
                self.logger.exception("Falló stream de proveedor: %s", provider)
                errors.append(f"{provider}: {error}")

        raise RuntimeError(
            "Todos los proveedores fallaron:\n" + "\n".join(errors)
        )
