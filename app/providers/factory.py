from app.providers.anthropic_provider import AnthropicProvider
from app.providers.gemini_provider import GeminiProvider
from app.providers.ollama_provider import OllamaProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.url_utils import is_local_loopback_url, validate_endpoint_url


class ProviderFactory:

    @staticmethod
    def resolve_provider_type(name, config):
        explicit = str(config.get("type", "") or "").strip().lower()
        if explicit and explicit != "auto":
            return explicit
        lowered = str(name or "").strip().lower()
        url_lower = str(config.get("url", "") or "").strip().lower()
        if "gemini" in lowered or "generativelanguage.googleapis.com" in url_lower:
            return "gemini"
        if "anthropic" in lowered or "claude" in lowered or "api.anthropic.com" in url_lower:
            return "anthropic"
        if "ollama" in lowered or ("/api/chat" in url_lower and is_local_loopback_url(url_lower)):
            return "ollama"
        return "openai_compatible"

    @staticmethod
    def create(name, config):
        api_key = config.get("key", "")
        model = config.get("model", "")
        url = config.get("url", "")

        supported = ["openai", "deepseek", "groq", "openrouter"]
        explicit_type = str(config.get("type", "") or "").strip().lower()
        allowed_types = {"openai_compatible", "gemini", "anthropic", "ollama"}

        if (
            name.lower() not in supported
            and not config.get("compatible")
            and explicit_type not in allowed_types
        ):
            raise ValueError(f"Proveedor no compatible: {name}")

        if not model or not url:
            raise ValueError(f"Configuración incompleta: {name}")

        validated_url = validate_endpoint_url(url)
        provider_type = ProviderFactory.resolve_provider_type(name, config)

        if provider_type != "ollama" and not is_local_loopback_url(validated_url) and not api_key:
            raise ValueError(f"Configuración incompleta: {name}")

        if provider_type == "gemini":
            return GeminiProvider(api_key=api_key, model=model, url=validated_url)
        if provider_type == "anthropic":
            return AnthropicProvider(api_key=api_key, model=model, url=validated_url)
        if provider_type == "ollama":
            return OllamaProvider(model=model, url=validated_url, api_key=api_key)

        return OpenAICompatibleProvider(
            api_key=api_key,
            model=model,
            url=validated_url,
        )
