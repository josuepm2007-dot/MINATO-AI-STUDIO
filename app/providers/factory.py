from app.providers.openai_compatible import OpenAICompatibleProvider


class ProviderFactory:

    @staticmethod
    def create(name, config):
        api_key = config.get("key")
        model = config.get("model")
        url = config.get("url")

        supported = ["openai", "deepseek", "groq", "openrouter"]

        if name.lower() not in supported and not config.get("compatible"):
            raise ValueError(f"Proveedor no compatible: {name}")

        if not all([api_key, model, url]):
            raise ValueError(f"Configuración incompleta: {name}")

        if not url.startswith("https://"):
            raise ValueError("El endpoint debe utilizar HTTPS.")

        return OpenAICompatibleProvider(
            api_key=api_key,
            model=model,
            url=url
        )
