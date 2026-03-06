import httpx
from loguru import logger
from config.settings import settings


class PerplexityClient:
    def __init__(self) -> None:
        if not settings.PERPLEXITY_API_KEY:
            logger.error("PERPLEXITY_API_KEY is not set in .env")
            raise ValueError("Missing PERPLEXITY_API_KEY")
        self.api_key = settings.PERPLEXITY_API_KEY
        self.base_url = "https://api.perplexity.ai"
        self.model = settings.PERPLEXITY_MODEL

    async def generate_response(self, prompt: str, system_message: str | None = None) -> str:
        """Sends the prompt to the Perplexity chat completions API and returns the response text."""
        messages = []
        if system_message:
            messages.append({"role": "system", "content": system_message})
        messages.append({"role": "user", "content": prompt})

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.1,
                        "max_tokens": 1000
                    }
                )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            logger.error(f"Error calling Perplexity: {e}")
            raise
