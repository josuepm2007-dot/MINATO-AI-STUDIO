import json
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

        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))

        return result["choices"][0]["message"]["content"]
