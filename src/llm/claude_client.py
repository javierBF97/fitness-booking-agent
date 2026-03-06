from anthropic import AsyncAnthropic
from loguru import logger
from config.settings import settings


class ClaudeClient:
    def __init__(self) -> None:
        if not settings.ANTHROPIC_API_KEY:
            logger.error("ANTHROPIC_API_KEY is not set in .env")
            raise ValueError("Missing ANTHROPIC_API_KEY")
        self.client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        self.model = settings.CLAUDE_MODEL

    async def generate_response(self, prompt: str, system_message: str | None = None) -> str:
        """Sends the prompt to the Anthropic messages API and returns the response text."""
        kwargs = {
            "model": self.model,
            "max_tokens": 1000,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_message:
            kwargs["system"] = system_message

        try:
            response = await self.client.messages.create(**kwargs)
            return response.content[0].text.strip()
        except Exception as e:
            logger.error(f"Error calling Claude: {e}")
            raise
