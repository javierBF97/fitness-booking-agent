from openai import AsyncOpenAI
from loguru import logger
from config.settings import settings


class OpenAIClient:
    def __init__(self) -> None:
        if not settings.OPENAI_API_KEY:
            logger.error("OPENAI_API_KEY is not set in .env")
            raise ValueError("Missing OPENAI_API_KEY")
        self.client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self.model = settings.OPENAI_MODEL

    async def generate_response(self, prompt: str, system_message: str | None = None) -> str:
        """Sends the prompt to the OpenAI chat completions API and returns the response text."""
        messages = []
        if system_message:
            messages.append({"role": "system", "content": system_message})
        messages.append({"role": "user", "content": prompt})

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.1,
                max_tokens=1000
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"Error calling OpenAI: {e}")
            raise
