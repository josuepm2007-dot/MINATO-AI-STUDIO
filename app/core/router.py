import urllib.error

from app.core.settings import load_json
from app.core.logger import get_logger
from app.providers.factory import ProviderFactory


class AIRouter:

    def __init__(self):
        self.logger = get_logger("AIRouter")
        self.providers = {}

    def refresh(self):
        self.providers = load_json("providers.json", {})

    def available_providers(self):
        self.refresh()
        return [
            name for name, config in self.providers.items()
            if config.get("key")
            and config.get("url")
            and config.get("model")
        ]

    def request(self, provider, messages):
        config = self.providers.get(provider)

        if not config:
            raise ValueError(f"Proveedor no configurado: {provider}")

        client = ProviderFactory.create(provider, config)
        return client.chat(messages)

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

                return {
                    "provider": provider,
                    "response": response
                }

            except Exception as error:
                self.logger.exception("Falló proveedor: %s", provider)
                errors.append(f"{provider}: {error}")

        raise RuntimeError(
            "Todos los proveedores fallaron:\n" + "\n".join(errors)
        )
