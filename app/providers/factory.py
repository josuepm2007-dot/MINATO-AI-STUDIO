from app.providers.openai_compatible import OpenAICompatibleProvider


class ProviderFactory:

    @staticmethod
    def create(name, config):
        api_key = config.get("key")
        model = config.get("model")
        url = config.get("url")

        if not all([api_key, model, url]):
            raise ValueError(f"Configuración incompleta: {name}")

        supported = ["openai", "deepseek", "groq", "openrouter"]

        if name.lower() not in supported:
            raise ValueError(f"Proveedor no compatible: {name}")

        return OpenAICompatibleProvider(
            api_key=api_key,
            model=model,
            url=url
        )
